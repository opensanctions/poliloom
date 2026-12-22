# PoliLoom Backend

The Python backend for PoliLoom — processes Wikidata dumps, extracts politician data using AI, and serves the evaluation API.

## Requirements

- Python 3.12+ with [uv](https://docs.astral.sh/uv/)
- PostgreSQL, Meilisearch, and a Playwright browser server (on Linux, see [Podman Quadlet setup](../quadlet/README.md))
- Linux or macOS (Windows not supported due to multiprocessing requirements)
- OpenAI API key for the default enrichment models

## Setup

**Upgrading an existing database?** Back up PostgreSQL first. If your database
predates v0.2.7, run `alembic upgrade head` using the
[v0.2.7 release](https://github.com/opensanctions/poliloom/tree/v0.2.7/poliloom)
before upgrading further. That version contains the historical
data migrations. Do not use `alembic stamp` to skip them.

**Existing MHTML archives:** Finish conversion **before** `alembic upgrade head`.
Revision `baf82c87a5d3` removes `sources.url_hash`, which the converter needs.
Stop old writers, keep `POLILOOM_ARCHIVE_ROOT` unchanged and upgrade to
`f5d21fb45f54` first. Run `python -m poliloom.migrate_archives` from
[v0.3.2](https://github.com/opensanctions/poliloom/tree/v0.3.2/poliloom) against
the same database and archive root. It skips completed snapshots. Verify the
converted files and confirm this query returns zero before upgrading further:

```sql
SELECT count(*) FROM sources
WHERE url_hash IS NOT NULL AND snapshot_id IS NULL
  AND status NOT IN ('FETCH_ERROR', 'BROWSER_ERROR');
```

**Historical passage coordinates:** After upgrading to `065150cea0eb`, run the
one-off backfill against the same database and `POLILOOM_ARCHIVE_ROOT`:

```bash
uv run python -m poliloom.migrate_passages > passage-report.txt
```

This updates only missing DOM coordinates, in batches of eight sources by
default (`--workers`). It reads stored standalone HTML without refetching or
rerunning extraction. It selects the first occurrence of repeated text and
reports ambiguous and unmatched passage IDs, pending actions affected by
unmatched passages, and any location collisions. Conflicting and unmatched
passages are left untouched. Nothing is deleted or merged. Archive failures
are reported separately and cause a nonzero exit; fix them and rerun. Keep
each run's report: completed matches are skipped on restart. New extractions
already include coordinates, so the backfill can run alongside enrichment.

Revision `872f0b5acdb1` replaces politician UUIDs with Wikidata QIDs. Plan a
maintenance window: it rewrites the subject tables and indexes and recalculates
action keys. Rollback requires a backup. Upgrade the API and GUI together:
politician responses identify people only by `wikidata_id`, and `source_status`
events carry `wikidata_ids`.

With the required services running, install dependencies and configure the
backend from `poliloom/`:

```bash
uv sync
test -f .env || cp .env.example .env
```

Edit `.env` with your credentials. For the local Quadlets, uncomment
`MEILI_MASTER_KEY` and set it to the same value as in the repository root's
`.env`. The default service addresses already match the Quadlets.

Run the database migrations:

```bash
uv run alembic upgrade head
```

## Agent transcripts

The extractor and editor save Pydantic AI message histories under
`./sessions/<QID>/<agent>/<run_id>.json`, relative to the working directory.
Failed runs save any messages captured before the error. A write failure is
logged without changing the enrichment outcome.

For production, set `POLILOOM_SESSIONS_ROOT=gs://your-bucket/sessions` and
grant the backend write access. Keep the destination private: transcripts
include source text, prompts, tool calls and responses. Load the JSON bytes
with `pydantic_ai.ModelMessagesTypeAdapter.validate_json`.

## Local Meilisearch backup and restore

Run backup commands from the repository root. They enqueue an asynchronous
Meilisearch task and leave the timestamped file in `dumps/`:

```bash
make index-dump
make index-snapshot
```

To restore the latest dump with Podman Quadlet, run the following from the
repository root. **This replaces the current local Meilisearch data.**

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

Run the three import stages in order, using the same extracted file throughout.
Hierarchy scans the dump twice: first to identify parent QIDs, then to refresh
entities and relations. Supporting entities and politicians each scan it once.
Workers take the next available 8 GiB range and stream complete lines; ranges
are independent of the database batch size.

If a scan fails, earlier batches may already be committed. Fix the problem and
rerun that stage and any subsequent stages before garbage collection.

```bash
# Download and extract (one-time, ~100GB download → ~2TB extracted)
uv run poliloom dump-download --output ./dump.json.bz2
uv run poliloom dump-extract --input ./dump.json.bz2 --output ./dump.json

# Import in order
uv run poliloom import-hierarchy --file ./dump.json
uv run poliloom import-entities --file ./dump.json
uv run poliloom import-politicians --file ./dump.json
```

After a successful import, `garbage-collect` removes Wikipedia sitelinks last
refreshed at or before the previous completed dump's publication time. Removing
a sitelink stops future enrichment from that link without deleting past sources
or reviews.

It also checks pending proposals against the remaining statements. It retires
duplicate creations, edits whose target fact changed or disappeared, and
citations with nothing left to add.
It does not generate replacement proposals or write to Wikidata.

### Review claims

Claims distribute pending actions, not permission to decide them. The queue
ignores claims older than `CLAIM_TTL_MINUTES` (default 30) without deleting
history. Any authenticated reviewer can decide a pending action; the first
committed decision wins.

### Extract politician data

Enrichment is demand-driven. After each successful `POST /politicians/claim`,
if the reviewer can claim fewer than three other politicians with their filters,
the server starts one batch of up to three concurrent enrichments. This runs
alongside any enrichment needed for the current politician. A batch that yields
no actions doesn't trigger another batch. Skipped actions don't count for that
reviewer. New work stays unreserved.
Visiting a politician also schedules eligible Wikipedia sources. Automatic
refreshes use `GET /politicians/{qid}?enrich=false` to avoid starting more work.

Each source attempt starts as `processing`. Its final status determines what
happens next:

- `done` means success, even if there were no proposed changes. Only successful
  attempts count toward enrichment coverage.
- `invalid_content` and ordinary `fetch_error` results skip that page. Like
  successful attempts, they block another snapshot for that politician and
  Wikipedia project for `ENRICHMENT_COOLDOWN_DAYS` (default 365).
- `browser_error`, `enrichment_error`, `internal_error`, and `fetch_error` with
  HTTP 408, 429 or 5xx don't start a cooldown. A later request can fetch a fresh
  snapshot; there is no scheduled retry.

Enrichment uses two Pydantic AI agents. Set `OPENAI_API_KEY` for the default
model, `openai-responses:gpt-6-luna`.

- `EXTRACTION_MODEL` (native structured output, `EXTRACTION_THINKING=low`)
  selects contiguous ranges of numbered segments from Pravda's `segment_html`,
  without seeing Wikidata statements. PoliLoom validates the inclusive ranges
  and stores each quotation with its DOM endpoints in the archived HTML.
  Identical text at different locations counts as distinct evidence.
- `EDITOR_MODEL` (native structured output and search tools,
  `EDITOR_THINKING=medium`) reads the politician's accumulated passages and
  cached statements once per batch of new evidence. Its only tools search
  Meilisearch for positions, locations and countries. It returns one list of
  typed actions citing local passage IDs. Validation failures request a
  corrected list, not incremental edits. Only the final valid list creates
  review actions. If editing fails, the passages remain available.

Identical changes backed by the same set of passages are stored once, even
across reviews. After a rejection, a new action for the same change must cite
at least one passage that no prior rejection of that change cited. The review
UI groups equivalent changes and displays quotations by source.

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

A Wikidata entity owns its statements, actions, passages, Wikipedia links and
source associations. `subject_id` is its QID; `entity_id` refers to a value.
Membership in `politicians` controls search, enrichment and review. Removing
membership preserves history. Deleting the entity cascades to its records,
not to shared sources. Dump GC can also expire cached statements independently.

**Key components**:

- `importer/` — Wikidata dump processing
- `enrichment.py` — action persistence and deduplication
- `agent_context.py` — multilingual Wikidata entities for both agents and search tools
- `editor.py` — politician-level Wikidata editor, search tools and validation
- `editor_output.py` — native output schema for the ten supported actions
- `evidence.py` — Verbatim passage extraction and verification
- `api/` — FastAPI endpoints for the evaluation interface
- `models/` — SQLAlchemy database models

See [AGENTS.md](./AGENTS.md) for detailed specifications.
