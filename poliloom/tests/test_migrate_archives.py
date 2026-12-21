"""Historical evidence moves without live capture or re-extraction."""

import json
from datetime import UTC, datetime

from pravda import Storage

from poliloom.migrate_archives import migrate
from poliloom.models import Source, SourceStatus

MHTML = b"""MIME-Version: 1.0
Content-Type: multipart/related; boundary="page"

--page
Content-Type: text/html; charset="utf-8"
Content-Location: https://example.org/redirected

<html><body><li id="t-permalink"><a href="/wiki?oldid=123">Revision</a></li>
<img src="cid:image"></body></html>
--page
Content-Type: image/png
Content-Location: cid:image

image
--page--
"""


async def test_backfill_recovers_only_matching_revisions_and_resumes(
    db_session, tmp_path
):
    captured = datetime(2025, 12, 16, 23, 40, tzinfo=UTC)
    created = datetime(2025, 12, 17, 0, 40, tzinfo=UTC)
    sources = [
        Source(
            url=f"https://example.org/{revision}",
            permanent_url=f"https://example.org/wiki?oldid={revision}",
            status=SourceStatus.DONE,
            fetch_timestamp=captured,
            created_at=created,
        )
        for revision in (123, 456)
    ]
    db_session.add_all(sources)
    db_session.flush()
    matched, other = sources
    folder = tmp_path / "2025/12/17"
    folder.mkdir(parents=True)
    for source in sources:
        (folder / f"{source.url_hash}.mhtml").write_bytes(MHTML)
    storage = Storage.from_url(str(tmp_path))
    conn = db_session.connection()
    assert await migrate(conn, storage, None, workers=2) == 1
    db_session.expire_all()
    assert other.snapshot_id is None
    assert matched.status == SourceStatus.DONE
    assert matched.fetch_timestamp == captured
    assert matched.final_url == "https://example.org/redirected"
    assert matched.http_status_code is None
    snapshot_id = matched.snapshot_id
    assert snapshot_id is not None
    manifest = json.loads(await storage.read_artifact(matched.http_archive))
    assert manifest["log"]["_source"] == "mhtml"
    assert b"data:image/png;base64,aW1hZ2U=" in await storage.read_artifact(
        matched.standalone_html
    )

    (folder / f"{other.url_hash}.mhtml").write_bytes(
        MHTML.replace(b"oldid=123", b"oldid=456")
    )
    assert await migrate(conn, storage, None, workers=2) == 0
    db_session.expire_all()
    assert other.snapshot_id is not None
    assert matched.snapshot_id == snapshot_id


async def test_live_backfill_leaves_open_dates_and_failed_fetches_alone(
    db_session, tmp_path
):
    before = datetime(2026, 12, 19, tzinfo=UTC)
    closed = Source(
        url="https://example.org/closed",
        fetch_timestamp=datetime(2026, 12, 18, 23, 59, tzinfo=UTC),
        status=SourceStatus.ENRICHMENT_ERROR,
    )
    current = Source(url="https://example.org/open", fetch_timestamp=before)
    failed = Source(
        url="https://example.org/failure",
        fetch_timestamp=closed.fetch_timestamp,
        status=SourceStatus.FETCH_ERROR,
        http_status_code=404,
    )
    db_session.add_all([closed, current, failed])
    db_session.flush()
    folder = tmp_path / "2026/12/18"
    folder.mkdir(parents=True)
    (folder / f"{closed.url_hash}.mhtml").write_bytes(MHTML)
    storage = Storage.from_url(str(tmp_path))
    assert await migrate(db_session.connection(), storage, before, workers=1) == 0
    db_session.expire_all()
    assert closed.standalone_html is not None
    assert closed.status == SourceStatus.ENRICHMENT_ERROR
    assert current.snapshot_id is None
    assert failed.snapshot_id is None
