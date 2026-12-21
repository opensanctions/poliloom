"""One-off MHTML backfill at Alembic revision 3cdb9051f6b8.

Run `python -m poliloom.migrate_archives --before YYYY-MM-DD` for closed
UTC dates while the old service is live. Run without the cutoff once writes
have stopped. Existing snapshots are skipped and old files are never removed.
"""

import asyncio
import json
import mimetypes
import os
from datetime import UTC, datetime
from itertools import batched
from urllib.parse import urljoin
from uuid import uuid4

import click
from pravda import Snapshot, Storage
from sqlalchemy import Engine, column, select
from sqlalchemy.orm import Session
from tqdm import tqdm
from unmhtml import Document, load_mhtml

from .archiving import extract_permanent_url
from .database import get_engine
from .models import Source, SourceStatus


async def read_document(storage: Storage, source: Source, url_hash: str) -> Document:
    day = source.fetch_timestamp.astimezone(UTC).date()
    try:
        data = await storage.read_artifact(f"{day:%Y/%m/%d}/{url_hash}.mhtml")
    except FileNotFoundError:
        # Some captures crossed midnight between fetch_timestamp and created_at.
        # Only use the other date when the archived revision proves the match.
        created = source.created_at.astimezone(UTC).date()
        if created == day or not source.permanent_url:
            raise
        data = await storage.read_artifact(f"{created:%Y/%m/%d}/{url_hash}.mhtml")
        doc = load_mhtml(data)
        link = extract_permanent_url(doc.html)
        if not link or urljoin(doc.base_url, link) != source.permanent_url:
            raise ValueError("Archived Wikipedia revision does not match") from None
        return doc
    return load_mhtml(data)


async def convert(storage: Storage, source: Source, url_hash: str) -> None:
    doc = await read_document(storage, source, url_hash)
    url = doc.base_url or source.url
    # MHTML records resources, not HTTP traffic. Mark the reconstruction and
    # only populate the HAR fields needed to locate those resources in Pravda.
    entries = []
    for location, resource in doc.resources.items():
        mime = resource.mime_type or "application/octet-stream"
        path = await storage.put_artifact(
            resource.data, mimetypes.guess_extension(mime) or "bin", url
        )
        entries.append(
            {
                "request": {"url": location},
                "response": {"content": {"_file": path, "mimeType": mime}},
            }
        )
    manifest = {"log": {"_source": "mhtml", "entries": entries}}
    snapshot = Snapshot(
        id=uuid4(),
        url=source.url,
        final_url=url,
        captured_at=source.fetch_timestamp,
        http_status=source.http_status_code,
        error=None,
        rendered_html=await storage.put_artifact(doc.html.encode(), "html", url),
        http_archive=await storage.put_artifact(
            json.dumps(manifest).encode(), "har", url
        ),
    )
    source.standalone_html = await snapshot.derive_standalone_html(storage)
    source.record_snapshot(snapshot)


async def migrate(
    engine: Engine, storage: Storage, before: datetime | None, workers: int
) -> int:
    query = select(Source, column("url_hash")).where(
        Source.snapshot_id.is_(None),
        Source.status.not_in([SourceStatus.FETCH_ERROR, SourceStatus.BROWSER_ERROR]),
    )
    if before:
        query = query.where(Source.fetch_timestamp < before)
    # Detach the rows before doing any storage I/O.
    with Session(engine) as db:
        pending = db.execute(query.order_by(Source.fetch_timestamp)).all()
    failures = 0
    with Session(engine) as db, tqdm(total=len(pending), unit="source") as progress:
        for batch in batched(pending, workers):
            results = await asyncio.gather(
                *(convert(storage, source, key) for source, key in batch),
                return_exceptions=True,
            )
            for (source, _), result in zip(batch, results, strict=True):
                if isinstance(result, Exception):
                    progress.write(f"{source.id}: {result}")
                    failures += 1
                else:
                    db.add(source)
            db.commit()
            progress.update(len(batch))
    return failures


@click.command()
@click.option("--before", type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--workers", type=click.IntRange(min=1), default=8, show_default=True)
def main(before, workers):
    """Convert stored MHTML to Pravda snapshots without fetching live pages."""
    storage = Storage.from_url(os.getenv("POLILOOM_ARCHIVE_ROOT", "./archives"))
    if before:
        before = before.replace(tzinfo=UTC)
    failed = asyncio.run(migrate(get_engine(), storage, before, workers))
    if failed:
        raise click.ClickException(f"{failed} sources failed; rerun to retry them")


if __name__ == "__main__":
    main()
