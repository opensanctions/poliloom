"""Backfill existing quotations without changing the historical evidence."""

from pravda import Storage

from poliloom.migrate_passages import migrate
from poliloom.models import Action, Passage, Source
from poliloom.proposals import action_key

from .test_actions import date_fact


async def test_locate_historical_quotes_and_retry_failed_archives(
    db_session, sample_politician, sample_source, tmp_path, capsys
):
    storage = Storage.from_url(str(tmp_path))
    html = (
        "<body>\n<style>.unused{}</style><p hidden>😀 She <a>wo</a>n.\n  Again!</p>"
        "<p>Again!</p><table><tr><th>Born</th><td>1962</td></tr></table></body>"
    )
    sample_source.standalone_html = await storage.put_artifact(
        html.encode(), "html", sample_source.url
    )
    missing = Source(url="https://example.org", standalone_html="missing.html")
    qid = sample_politician.wikidata_id
    inline, duplicate, cells, absent = [
        Passage(source=sample_source, subject_id=qid, quotation=q)
        for q in ("She won. Again", "Again!", "Born 1962", "Shewon")
    ]
    retry = Passage(source=missing, subject_id=qid, quotation="Later")
    db_session.add_all([inline, duplicate, cells, absent, retry])
    db_session.flush()
    conn = db_session.connection()
    assert await migrate(conn, storage, workers=2) == 1
    db_session.expire_all()
    report = capsys.readouterr().out
    assert f"failed source={missing.id}" in report
    assert f"unmatched source={sample_source.id} passage={absent.id}" in report
    assert f"ambiguous source={sample_source.id} passage={duplicate.id}" in report
    assert "2 unique, 1 ambiguous (used first), 1 unmatched" in report

    def coordinates(p):
        return p.start_node, p.start_offset, p.end_node, p.end_offset

    # Partial sentences across anchors, UTF-16 offsets, and the first occurrence.
    assert coordinates(inline) == (1, 3, 3, 10)
    assert coordinates(duplicate) == (3, 5, 3, 11)
    assert coordinates(cells) == (5, 0, 6, 4)
    assert coordinates(absent) == coordinates(retry) == (None, None, None, None)

    (tmp_path / "missing.html").write_text("<p>Later</p>")
    assert await migrate(conn, storage, workers=1) == 0
    db_session.expire_all()
    assert "1 unique, 0 ambiguous (used first), 1 unmatched" in capsys.readouterr().out
    assert coordinates(retry) == (0, 0, 0, 5)
    assert inline.quotation == "She won. Again"
    assert coordinates(inline) == (1, 3, 3, 10)


async def test_conflicting_locations_are_reported_not_merged(
    db_session, sample_politician, sample_source, tmp_path, capsys
):
    storage = Storage.from_url(str(tmp_path))
    sample_source.standalone_html = await storage.put_artifact(
        b"<p>She <b>wo</b>n.</p>", "html", sample_source.url
    )
    inline, spaced = [
        Passage(
            source=sample_source, subject_id=sample_politician.wikidata_id, quotation=q
        )
        for q in ("She won.", "She wo n.")
    ]
    db_session.add_all([inline, spaced])
    db_session.flush()
    conn = db_session.connection()
    assert await migrate(conn, storage, workers=1) == 0
    db_session.expire_all()
    report = capsys.readouterr().out
    assert f"collision source={sample_source.id}" in report
    assert str(inline.id) in report and str(spaced.id) in report
    assert inline.start_node is spaced.start_node is None

    # A previous assignment on the same source must also be respected.
    inline.start_node, inline.start_offset = 0, 0
    inline.end_node, inline.end_offset = 2, 2
    db_session.flush()
    assert await migrate(conn, storage, workers=1) == 0
    db_session.expire_all()
    assert "conflicting locations: 1" in capsys.readouterr().out
    assert inline.start_node == 0 and spaced.start_node is None


async def test_report_pending_actions_without_removing_evidence(
    db_session, sample_politician, sample_source, tmp_path, capsys
):
    storage = Storage.from_url(str(tmp_path))
    sample_source.standalone_html = await storage.put_artifact(
        b"<p>1962</p>", "html", sample_source.url
    )
    qid = sample_politician.wikidata_id
    found, absent = [
        Passage(source=sample_source, subject_id=qid, quotation=q)
        for q in ("1962", "1963")
    ]
    db_session.add_all([found, absent])
    db_session.flush()

    def action(year, passages, decision=None):
        result = Action(
            subject_id=qid,
            after=date_fact(year),
            passages=passages,
            is_accepted=decision,
        )
        result.action_key = action_key(result, [p.id for p in passages])
        return result

    partial = action("1962", [found, absent])
    total = action("1963", [absent])
    decided = action("1964", [absent], False)
    db_session.add_all([partial, total, decided])
    db_session.flush()
    assert await migrate(db_session.connection(), storage, workers=1) == 0
    db_session.expire_all()
    report = capsys.readouterr().out
    assert f"pending action={partial.id} unmatched=1/2" in report
    assert f"pending action={total.id} unmatched=1/1" in report
    assert str(decided.id) not in report
    assert "Pending actions affected: 2; losing all evidence: 1" in report
    assert total.passages == decided.passages == [absent]
    assert set(partial.passages) == {found, absent}
