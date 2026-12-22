"""Subject history when politician membership or the entity itself is removed."""

from unittest.mock import patch

from sqlalchemy import delete, select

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

from .conftest import make_passage
from .test_actions import date_fact


def test_deleting_entity_removes_history_but_keeps_source(
    db_session, sample_politician, sample_wikipedia_link, sample_source
):
    qid = sample_politician.wikidata_id
    sample_politician.wikidata_entity.sources.append(sample_source)
    db_session.add(
        Statement(subject_id=qid, document={"id": f"{qid}$birth", **date_fact("1962")})
    )
    db_session.add(
        Action(
            subject_id=qid,
            action_key="decided",
            after=date_fact("1962"),
            is_accepted=False,
            passages=[
                make_passage(
                    subject_id=qid, source=sample_source, quotation="Born 1962"
                )
            ],
        )
    )
    db_session.flush()

    db_session.execute(delete(WikidataEntity).where(WikidataEntity.wikidata_id == qid))
    for model in (
        Politician,
        Statement,
        WikipediaLink,
        Action,
        ActionEvidence,
        Passage,
        EntitySource,
    ):
        assert db_session.scalar(select(model)) is None
    assert db_session.scalar(select(Source.id)) == sample_source.id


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
    passage = make_passage(subject_id=qid, source=sample_source, quotation="Born 1962")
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
            make_passage(subject_id="Q4", source=sample_source, quotation="Born 1962"),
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
