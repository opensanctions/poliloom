"""Exercise the v0.5.0 cutover with historical evidence in the test transaction."""

from datetime import UTC, datetime

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import select

from poliloom.models import Action, Passage
from poliloom.proposals import action_key

from .conftest import make_passage
from .test_actions import date_fact


def test_cleanup_preserves_decisions_and_rekeys_actions(
    db_session, sample_politician, sample_source
):
    # Recreate the nullable columns from v0.5.0 in this test's transaction.
    conn = db_session.connection()
    for name in ("start_node", "start_offset", "end_node", "end_offset"):
        conn.exec_driver_sql(f"ALTER TABLE passages ALTER COLUMN {name} DROP NOT NULL")

    qid = sample_politician.wikidata_id
    missing = Passage(subject_id=qid, source=sample_source, quotation="Unlocated")
    kept = make_passage(subject_id=qid, source=sample_source, quotation="Born 1962")
    db_session.add_all([missing, kept])
    db_session.flush()
    decided_at = datetime(2026, 1, 1, tzinfo=UTC)
    refs = [{"parts": []}]
    for year, decision, passages in [
        ("1960", True, [missing]),
        ("1961", False, [missing]),
        ("1962", None, [missing, kept]),
    ]:
        action = Action(
            subject_id=qid,
            after=date_fact(year),
            is_accepted=decision,
            decided_by_user_id="reviewer" if decision is not None else None,
            decided_at=decided_at if decision is not None else None,
            applied_at=decided_at if decision else None,
            references_to_add=refs,
            passages=passages,
        )
        action.action_key = action_key(action, [p.id for p in passages])
        db_session.add(action)

    db_session.flush()
    with Operations.context(MigrationContext.configure(conn)):
        ScriptDirectory("alembic").get_revision("3e4f8ec802b9").module.upgrade()
    db_session.expire_all()

    assert db_session.scalars(select(Passage)).all() == [kept]
    accepted, rejected, pending = db_session.scalars(
        select(Action).order_by(Action.after)
    )
    assert accepted.is_accepted is True and accepted.applied_at == decided_at
    assert rejected.is_accepted is False
    for action in (accepted, rejected):
        assert (
            action.decided_by_user_id == "reviewer" and action.decided_at == decided_at
        )
        assert action.passages == [] and action.action_key == action_key(action, [])
        assert action.references_to_add == refs
    assert pending.is_accepted is None and pending.passages == [kept]
    assert pending.action_key == action_key(pending, [kept.id])
