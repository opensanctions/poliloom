"""Subject history across the UUID migration and changes of classification."""

import json
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import delete, select, text

from poliloom.enrichment import store_actions
from poliloom.enrichment_queue import enrichment_candidates_query
from poliloom.models import (
    Action,
    ActionEvidence,
    EntitySource,
    Passage,
    Politician,
    Source,
    Statement,
    WikidataEntity,
    WikipediaLink,
)
from poliloom.review_queue import claim_next

from .test_actions import date_fact


@pytest.fixture
def upgrade_subjects(db_session):
    """Exercise the data migration in a transaction-local, populated old schema."""
    conn = db_session.connection()
    conn.exec_driver_sql("CREATE SCHEMA legacy_subjects")
    conn.exec_driver_sql("SET LOCAL search_path = legacy_subjects")
    scripts = ScriptDirectory("alembic")
    migration = scripts.get_revision("872f0b5acdb1")
    with Operations.context(MigrationContext.configure(conn)):
        for step in reversed(
            list(scripts.walk_revisions(head=migration.down_revision))
        ):
            step.module.upgrade()

        def upgrade_to_head():
            # The assertions below use the current ORM, not the historical schema.
            for step in reversed(
                list(scripts.iterate_revisions("heads", migration.down_revision))
            ):
                step.module.upgrade()

        yield upgrade_to_head


def test_migration_preserves_history_and_rekeys_decisions(db_session, upgrade_subjects):
    db = db_session
    db.execute(
        text("INSERT INTO wikidata_entities (wikidata_id) VALUES ('Q42'), ('Q328')")
    )
    db.execute(text("INSERT INTO politicians (wikidata_id) VALUES ('Q42')"))
    db.execute(text("INSERT INTO wikipedia_projects (wikidata_id) VALUES ('Q328')"))
    db.execute(
        text("""
        INSERT INTO wikipedia_links (politician_id, wikipedia_project_id, url)
        SELECT id, 'Q328', 'https://en.wikipedia.org/wiki/Test' FROM politicians
    """)
    )
    db.execute(text("INSERT INTO sources (url) VALUES ('https://example.org')"))
    db.execute(
        text("""
        INSERT INTO politician_sources (politician_id, source_id)
        SELECT p.id, s.id FROM politicians p CROSS JOIN sources s
    """)
    )
    db.execute(
        text("""
        INSERT INTO passages (politician_id, source_id, quotation)
        SELECT p.id, s.id, 'Born in 1962' FROM politicians p CROSS JOIN sources s
    """)
    )
    old = datetime(2000, 1, 1, tzinfo=UTC)
    fact = date_fact("1962")
    # Keep the rejected proposal distinct from the cache so deduplication
    # depends on the migrated action key, not the applicability check.
    document = {
        "id": "Q42$birth",
        "rank": "normal",
        "references": [],
        **date_fact("1961"),
    }
    db.execute(
        text("""
        INSERT INTO statements (politician_id, document, updated_at)
        SELECT id, :doc, :old FROM politicians
    """),
        {"doc": json.dumps(document), "old": old},
    )
    action_id = db.scalar(
        text("""
        INSERT INTO actions (politician_id, action_key, after, is_accepted, updated_at)
        SELECT id, 'legacy-key', :fact, false, :old FROM politicians RETURNING id
    """),
        {"fact": json.dumps(fact), "old": old},
    )
    db.execute(
        text(
            "INSERT INTO action_evidence SELECT a.id, p.id FROM actions a CROSS JOIN passages p"
        )
    )

    upgrade_subjects()

    politician = db.get_one(Politician, "Q42")
    assert politician.completeness_score == 3
    subject = politician.wikidata_entity
    assert subject.statements[0].updated_at == old
    assert subject.wikipedia_links[0].wikipedia_project_id == "Q328"
    (action,) = subject.actions
    assert action.id == action_id and action.updated_at == old
    (passage,) = action.passages
    assert passage.subject == subject and subject.sources == [passage.source]
    duplicate = Action(
        subject_id="Q42", after=fact, passages=[passage], references_to_add=[]
    )
    store_actions(db, politician, [duplicate])
    assert db.scalars(select(Action.is_accepted)).all() == [False]

    # Delete the actual entity, not just its membership. The migration creates
    # the passage cascade before the action cascade, as on production.
    db.execute(delete(WikidataEntity).where(WikidataEntity.wikidata_id == "Q42"))
    for model in (
        Politician,
        Statement,
        WikipediaLink,
        Action,
        ActionEvidence,
        Passage,
        EntitySource,
    ):
        assert db.scalar(select(model)) is None
    assert db.scalar(select(Source.url)) == "https://example.org"


def test_membership_gates_work_not_history(
    db_session,
    client,
    mock_auth,
    sample_politician,
    sample_wikipedia_link,
    sample_source,
    sample_country,
    create_citizenship,
):
    db = db_session
    qid = sample_politician.wikidata_id
    subject = sample_politician.wikidata_entity
    subject.sources.append(sample_source)
    create_citizenship(sample_politician, sample_country)
    passage = Passage(subject_id=qid, source=sample_source, quotation="Born 1962")
    for key, decision in [("pending", None), ("decided", True)]:
        db.add(
            Action(
                subject_id=qid,
                after=date_fact("1962"),
                action_key=key,
                is_accepted=decision,
                passages=[passage],
            )
        )
    db.flush()
    db.delete(sample_politician)
    db.commit()

    assert claim_next(db, "user", ["Q1860"]) is None
    assert not db.scalar(enrichment_candidates_query(["Q1860"]))
    assert qid not in db.scalars(WikidataEntity.search_index_query()).all()
    with patch.object(Politician, "find_similar", return_value=[qid]):
        search = client.get(
            "/entities/search?type=politician&q=test", headers=mock_auth
        )
        assert search.json() == []
    assert (
        client.get(f"/politicians/{qid}?languages=Q1860", headers=mock_auth).status_code
        == 404
    )
    assert client.get("/countries", headers=mock_auth).json() == []
    assert client.get("/languages", headers=mock_auth).json() == []
    assert client.get("/stats", headers=mock_auth).json()["country_coverage"] == []
    assert client.get("/stats/count", headers=mock_auth).json() == {"total": 1}

    Politician.upsert_batch(db, [{"wikidata_id": qid}])
    assert db.get_one(Politician, qid).completeness_score == 2
    assert db.scalar(enrichment_candidates_query(["Q1860"])).wikidata_id == qid
    assert claim_next(db, "user", ["Q1860"]) == qid
    assert subject.sources == [sample_source]
    assert subject.wikipedia_links == [sample_wikipedia_link]
    assert {a.is_accepted for a in subject.actions} == {None, True}
    assert all(a.passages == [passage] for a in subject.actions)


def test_manual_orphan_cleanup_protects_each_independent_reference(
    db_session,
    sample_source,
    sample_wikipedia_project,
):
    db = db_session
    db.add_all(WikidataEntity(wikidata_id=f"Q{i}") for i in range(1, 8))
    db.flush()
    db.add_all(
        [
            Statement(
                subject_id="Q1", document={"id": "Q1$birth", **date_fact("1962")}
            ),
            Action(
                subject_id="Q2",
                action_key="decided",
                is_accepted=False,
                after={"property": {"id": "P39"}, "value": {"content": "Q3"}},
            ),
            Passage(subject_id="Q4", source=sample_source, quotation="Born 1962"),
            WikipediaLink(
                subject_id="Q5",
                wikipedia_project=sample_wikipedia_project,
                url="https://example.org",
            ),
            EntitySource(subject_id="Q6", source_id=sample_source.id),
        ]
    )
    db.flush()
    assert WikidataEntity.cleanup_orphaned(db) == 1
    assert db.get(WikidataEntity, "Q7") is None
