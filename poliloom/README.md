# PoliLoom Backend

The Python backend for PoliLoom — processes Wikidata dumps, extracts politician data using AI, and serves the evaluation API.

## Requirements

- Python 3.12+ with [uv](https://docs.astral.sh/uv/)
- PostgreSQL
- Meilisearch
- Linux or macOS (Windows not supported due to multiprocessing requirements)
- OpenAI API key for the default enrichment models

## Setup

```bash
# Install dependencies
uv sync

# Start PostgreSQL (from project root)
cd .. && docker compose up -d postgres

# On Linux, PostgreSQL and Meilisearch can instead run as rootless systemd
# user services through Podman Quadlet. See ../quadlet/README.md.

# Copy and configure environment
cp .env.example .env
# Edit .env with your credentials

# Run database migrations
uv run alembic upgrade head
```

## Local Meilisearch backup and restore

Run backup commands from the repository root. They enqueue an asynchronous
Meilisearch task and leave the timestamped file in `dumps/`:

```bash
make index-dump
make index-snapshot
```

Restoring replaces the current local Meilisearch data. For Docker Compose:

```bash
DUMP=$(basename "$(ls -t dumps/*.dump | head -n1)")
docker compose stop meilisearch
docker compose rm -f meilisearch
docker volume rm poliloom_meilisearch_data
docker compose run --rm meilisearch meilisearch --import-dump "/dumps/$DUMP"
docker compose up -d meilisearch
```

For Podman Quadlet:

```bash
DUMP=$(basename "$(ls -t dumps/*.dump | head -n1)")
systemctl --user stop poliloom-meilisearch
podman volume rm poliloom-meilisearch
podman run --rm \
  --volume poliloom-meilisearch:/meili_data \
  --volume "$PWD/dumps:/dumps:z" \
  docker.io/getmeili/meilisearch:v1.53.1 \
  meilisearch --import-dump "/dumps/$DUMP"
systemctl --user start poliloom-meilisearch
```

To restore a snapshot instead, select a `.snapshot` file and replace
`--import-dump` with `--import-snapshot`. Snapshots must come from the same
Meilisearch version.

## Usage

### Import Wikidata

PoliLoom uses a three-pass strategy to process the Wikidata dump:

```bash
# Download and extract (one-time, ~100GB download → ~2TB extracted)
uv run poliloom dump-download --output ./dump.json.bz2
uv run poliloom dump-extract --input ./dump.json.bz2 --output ./dump.json

# Import in order
uv run poliloom import-hierarchy --file ./dump.json
uv run poliloom import-entities --file ./dump.json
uv run poliloom import-politicians --file ./dump.json
```

### Extract politician data

Enrichment is demand-driven: `POST /politicians/claim` claims and serves
politicians with pending Actions in the user's selected languages, and
background enrichment tops up
to one serveable politician per filter combo when the pool runs dry. Each
(politician, Wikipedia project) gets a fresh snapshot after
`ENRICHMENT_COOLDOWN_DAYS` (default 365).

Enrichment uses two Pydantic AI agents. Set `OPENAI_API_KEY` for the default
model, `openai-responses:gpt-6-luna`.

- `EXTRACTION_MODEL` (native structured output, `EXTRACTION_THINKING=low`)
  collects passages per source, without seeing Wikidata statements. Quotations
  must match the normalized source text. Whitespace is repaired only for a
  unique whole-token match.
- `EDITOR_MODEL` (native structured output and search tools,
  `EDITOR_THINKING=medium`) reads the politician's accumulated passages and
  cached statements once per batch of new evidence. Its only tools search
  Meilisearch for positions, locations and countries. It returns one list of
  typed actions citing local passage IDs. Validation failures request a
  corrected list, not incremental edits. Only the final valid list creates
  review actions. If editing fails, the passages remain available.

Identical changes backed by the same set of passages are stored once, even
across reviews. Different evidence creates a separate action. The review UI
continues to group equivalent changes and display quotations by source.

**Upgrading from 0.2.6:** back up PostgreSQL before `alembic upgrade head`.
Revision `2210003f3103` is one-way. It replaces the transitional extractions
and their passages with the original quotations from action evidence. These
are carried over as recorded, without re-extraction. Exact duplicate pending
actions are consolidated. The migration stops for source links without quotes
or duplicate actions with multiple decisions, multiple unreleased claims or
conflicting references. `EDITOR_MODEL` and `EDITOR_THINKING` replace the old
`MAPPING_*` settings.

### Run the API server

```bash
uv run uvicorn poliloom.api:app --reload
```

API documentation available at http://localhost:8000/docs

All CLI commands support `--help` for detailed options. See `.env.example` for configuration.

### Diagnosing a rejected Wikidata edit

A saved approval is not proof of a successful Wikidata edit. In [#177](https://github.com/opensanctions/poliloom/issues/177), Wikibase returned `403 captcha-required` even for a reviewer whose **public** account listed `skipcaptcha`. The effective OAuth rights and specific challenge reason for those earlier requests are unknown.

On this rejection, PoliLoom makes one read-only `userinfo` request with the write bearer. It compares the attached central account with the saved reviewer and logs `identity_match`, `edit` and `skipcaptcha`. `unknown` is not `false`. This is a snapshot just after rejection, not proof of what Wikimedia evaluated during the save.

- `captcha_error=missing-token` means a missing **hCaptcha** token, not a missing OAuth bearer.
- `captcha_error=forceshowcaptcha` means Wikimedia required an explicit challenge. It does not identify which rule triggered it.
- If present, `request_id` is the **write** response's `X-Request-Id`. Give Wikimedia the ID, UTC time, operation, item and allowlisted diagnostics to correlate the rejection with their logs. Never share credentials, raw headers, profiles or challenge data.

No edit is retried. Do not replay saved approvals or send a test edit to investigate without separate agreement.

## Development

```bash
# Run tests
uv run pytest

# Format and lint
uv run ruff check --fix .
uv run ruff format .

# Create database migration
uv run alembic revision --autogenerate -m "Description"
```

## Architecture

**Data flow**: Wikidata dump → PostgreSQL → AI enrichment → Evaluation API → GUI

**Key components**:

- `importer/` — Wikidata dump processing
- `enrichment.py` — action persistence and deduplication
- `editor.py` — politician-level Wikidata editor, search tools and validation
- `editor_output.py` — native output schema for the ten supported actions
- `evidence.py` — Verbatim passage extraction and verification
- `api/` — FastAPI endpoints for the evaluation interface
- `models/` — SQLAlchemy database models

See [AGENTS.md](./AGENTS.md) for detailed specifications.
