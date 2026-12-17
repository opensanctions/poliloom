"""Exercise the data migration inside the test transaction on a private schema."""

from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text

from poliloom.models import Action, ActionClaim, ActionSkip, Passage
from poliloom.proposals import action_key

from .test_actions import date_fact


@pytest.fixture
def old_schema(db_session):
    conn = db_session.connection()
    conn.execute(text("CREATE SCHEMA passage_migration"))
    conn.execute(text("SET LOCAL search_path TO passage_migration"))
    for name in ("politicians", "sources"):
        conn.execute(text(f"CREATE TABLE {name} (id uuid PRIMARY KEY)"))
    for name in ("actions", "action_claims", "action_skips"):
        conn.execute(text(f"CREATE TABLE {name} (LIKE public.{name} INCLUDING ALL)"))
    conn.execute(text("ALTER TABLE actions DROP COLUMN action_key"))
    for table in ("action_claims", "action_skips"):
        conn.execute(
            text(
                f"ALTER TABLE {table} ADD FOREIGN KEY (action_id) REFERENCES actions ON DELETE CASCADE"
            )
        )
    conn.execute(
        text("""CREATE TABLE action_evidence (
        action_id uuid REFERENCES actions ON DELETE CASCADE,
        source_id uuid REFERENCES sources, supporting_quotes varchar[],
        created_at timestamptz DEFAULT now())""")
    )
    scripts = ScriptDirectory.from_config(Config("alembic.ini"))
    with Operations.context(MigrationContext.configure(conn)):
        scripts.get_revision("4976ef6db0a8").module.upgrade()
        yield scripts.get_revision("2210003f3103").module.upgrade


def test_backfill_converts_only_review_quotes_and_preserves_history(
    db_session, old_schema
):
    db = db_session
    person, source = uuid4(), uuid4()
    db.execute(text("INSERT INTO politicians VALUES (:id)"), {"id": person})
    db.execute(text("INSERT INTO sources VALUES (:id)"), {"id": source})
    db.execute(
        text("""WITH e AS (
        INSERT INTO extractions(politician_id, source_id, model, version, usage)
        VALUES (:person,:source,'test','test','{}') RETURNING id)
        INSERT INTO passages(extraction_id,ordinal,quotation) SELECT id,0,'Transient' FROM e"""),
        {"person": person, "source": source},
    )
    original, duplicate, rejected, empty = [uuid4() for _ in range(4)]
    for id_ in (original, duplicate, rejected, empty):
        db.execute(
            Action.__table__.insert().values(
                id=id_,
                politician_id=person,
                after=date_fact("1962"),
                is_accepted=False if id_ == rejected else None,
            )
        )
        if id_ == empty:
            continue
        quotes = ["Born 1962", "Born 1962"]
        if id_ == rejected:
            quotes.append("Other context")
        db.execute(
            text(
                "INSERT INTO action_evidence(action_id,source_id,supporting_quotes) VALUES (:id,:source,:quotes)"
            ),
            {"id": id_, "source": source, "quotes": quotes},
        )
        if id_ != rejected:
            db.add(ActionSkip(action_id=id_, user_id="u"))
            db.add(ActionClaim(action_id=id_, user_id="u", released_at=text("now()")))
    db.flush()
    old_schema()
    assert not inspect(db.connection()).has_table("extractions")
    assert db.query(Passage).count() == 2
    assert db.query(Action).count() == 3
    assert db.get(Action, empty).passages == []
    reviewed = db.get(Action, rejected)
    assert reviewed.is_accepted is False
    assert {p.quotation for p in reviewed.passages} == {"Born 1962", "Other context"}
    assert all(
        p.source_id == source and p.politician_id == person for p in reviewed.passages
    )
    assert reviewed.action_key == action_key(
        reviewed, [p.id for p in reviewed.passages]
    )
    pending = db.scalars(
        select(Action).where(Action.id.in_([original, duplicate]))
    ).one()
    assert pending.passages[0] in reviewed.passages
    assert db.query(ActionClaim).filter_by(action_id=pending.id).count() == 2
    assert db.query(ActionSkip).one().action_id == pending.id


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        ("decisions", "review history"),
        ("references", "conflicting references"),
        ("claims", "unreleased claims"),
        ("missing quotes", "without any quotation"),
    ],
)
def test_unsafe_backfill_aborts_without_losing_original_records(
    db_session, old_schema, problem, message
):
    db = db_session
    person, source = uuid4(), uuid4()
    db.execute(text("INSERT INTO politicians VALUES (:id)"), {"id": person})
    db.execute(text("INSERT INTO sources VALUES (:id)"), {"id": source})
    for i in range(2):
        action_id = uuid4()
        db.execute(
            Action.__table__.insert().values(
                id=action_id,
                politician_id=person,
                after=date_fact("1962"),
                is_accepted=bool(i) if problem == "decisions" else None,
                references_to_add=[{"parts": []}]
                if i and problem == "references"
                else [],
            )
        )
        db.execute(
            text(
                "INSERT INTO action_evidence(action_id,source_id,supporting_quotes) VALUES (:id,:source,:quotes)"
            ),
            {
                "id": action_id,
                "source": source,
                "quotes": None if problem == "missing quotes" else ["Born 1962"],
            },
        )
        if problem == "claims":
            db.add(ActionClaim(action_id=action_id, user_id=str(i)))
    with pytest.raises(ValueError, match=message), db.begin_nested():
        db.connection()  # Start the savepoint before Alembic uses the connection.
        old_schema()
    assert db.scalar(text("SELECT count(*) FROM actions")) == 2
    assert db.scalar(text("SELECT count(*) FROM action_evidence")) == 2
    assert inspect(db.connection()).has_table("extractions")
