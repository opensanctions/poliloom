"""One-off DOM range backfill. Run after Alembic revision 065150cea0eb.

Only matched passages are updated. Run again to retry failures and pick up
passages created during the backfill. No live capture, extraction or deletion.
"""

import asyncio
import re
from collections import Counter, defaultdict
from itertools import batched
from uuid import UUID

import click
from justhtml import JustHTML
from justhtml.transforms import Drop
from pravda import Storage
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from tqdm import tqdm

from .archiving import archive_storage
from .database import get_engine
from .models import Action, ActionEvidence, Passage, Source


async def read_nodes(storage: Storage, path: str | None) -> str:
    if not path:
        raise ValueError("no standalone HTML path")
    html = await storage.read_artifact(path)
    document = JustHTML(
        html.decode(),
        sanitize=False,
        transforms=[Drop("script, style, noscript, template")],
    )
    body = document.query_one("body")
    # Match Pravda's body text-node numbering, including whitespace-only nodes.
    # NUL cannot occur in parsed HTML text. Keep every original character so
    # historical quotes may start or end anywhere, not just at sentence breaks.
    text = body.to_text(separator="\0", strip=False) if body else ""
    if not re.search(r"[^\s\0]", text):
        raise ValueError("no body text in standalone HTML")
    return text


def position(text: str, index: int) -> tuple[int, int]:
    node = text.count("\0", 0, index)
    start = text.rfind("\0", 0, index) + 1
    return node, len(text[start:index].encode("utf-16-le")) // 2


def locate(text: str, passage: Passage) -> str:
    # BeautifulSoup inserted spaces at node boundaries, even inside words.
    # Allow either spelling there, but never discard real inter-word spaces.
    words = passage.quotation.split()
    if not words:
        return "unmatched"
    pattern = re.compile(
        r"[\s\0]+".join(r"\0?".join(map(re.escape, word)) for word in words)
    )
    first = pattern.search(text)
    if first is None:
        return "unmatched"
    passage.start_node, passage.start_offset = position(text, first.start())
    passage.end_node, passage.end_offset = position(text, first.end())
    # Include overlapping occurrences when reporting ambiguity.
    return "ambiguous" if pattern.search(text, first.start() + 1) else "unique"


def report_pending_actions(db: Session, unmatched: set[UUID]) -> None:
    affected = without_evidence = 0
    if unmatched:
        query = (
            select(Action.id, func.array_agg(ActionEvidence.passage_id))
            .join(ActionEvidence)
            .where(Action.is_accepted.is_(None))
            .group_by(Action.id)
        )
        for action_id, ids in db.execute(query):
            lost = unmatched.intersection(ids)
            if lost:
                affected += 1
                without_evidence += len(lost) == len(ids)
                click.echo(
                    f"pending action={action_id} unmatched={len(lost)}/{len(ids)}"
                )
    click.echo(
        f"Pending actions affected: {affected}; losing all evidence: {without_evidence}"
    )


async def migrate(engine: Engine, storage: Storage, workers: int) -> int:
    # Include existing locations on partially migrated sources so a retry
    # cannot assign the same range to a second passage.
    sources = defaultdict(list)
    with Session(engine) as db:
        pending = select(Passage.source_id).where(Passage.start_node.is_(None))
        query = (
            select(Passage, Source.standalone_html)
            .join(Passage.source)
            .where(Passage.source_id.in_(pending))
            .order_by(Passage.source_id, Passage.id)
        )
        for passage, path in db.execute(query):
            sources[passage.source_id, path].append(passage)

    unmatched = set()
    counts = Counter()
    failures = 0
    with Session(engine) as db, tqdm(total=len(sources), unit="source") as progress:
        for batch in batched(sources.items(), workers):
            results = await asyncio.gather(
                *(read_nodes(storage, path) for (_, path), _ in batch),
                return_exceptions=True,
            )
            for ((source_id, _), passages), text in zip(batch, results, strict=True):
                if isinstance(text, Exception):
                    click.echo(f"failed source={source_id} error={text}")
                    failures += 1
                    continue
                locations = defaultdict(list)
                for passage in passages:
                    if passage.start_node is None:
                        outcome = locate(text, passage)
                        if outcome == "unmatched":
                            unmatched.add(passage.id)
                            click.echo(
                                f"unmatched source={source_id} passage={passage.id}"
                            )
                            continue
                    else:
                        outcome = "existing"
                    key = (
                        passage.subject_id,
                        passage.start_node,
                        passage.start_offset,
                        passage.end_node,
                        passage.end_offset,
                    )
                    locations[key].append((passage, outcome))

                # Different historical spellings can describe one occurrence.
                # Leave conflicts untouched until reviewed, including on reruns.
                for group in locations.values():
                    if len(group) > 1:
                        counts["collisions"] += 1
                        ids = ",".join(str(p.id) for p, _ in group)
                        click.echo(f"collision source={source_id} passages={ids}")
                        continue
                    ((passage, outcome),) = group
                    if outcome == "existing":
                        continue
                    counts[outcome] += 1
                    if outcome == "ambiguous":
                        click.echo(f"ambiguous source={source_id} passage={passage.id}")
                    db.add(passage)
            db.commit()
            progress.update(len(batch))

        click.echo(
            f"Passages: {counts['unique']} unique, {counts['ambiguous']} ambiguous (used first), "
            f"{len(unmatched)} unmatched; conflicting locations: {counts['collisions']}; "
            f"failed sources: {failures}"
        )
        report_pending_actions(db, unmatched)
    return failures


@click.command()
@click.option("--workers", type=click.IntRange(min=1), default=8, show_default=True)
def main(workers):
    """Locate historical quotations in stored HTML and report unresolved evidence."""
    failures = asyncio.run(migrate(get_engine(), archive_storage(), workers))
    if failures:
        raise click.ClickException(f"{failures} sources failed; rerun to retry them")


if __name__ == "__main__":
    main()
