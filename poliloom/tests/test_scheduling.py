"""Tests for scheduling module: orchestration of the enrichment pipeline."""

import asyncio
from unittest.mock import patch

import pytest
from pravda import segment_html
from pydantic_ai import ModelAPIError, ModelResponse, TextPart
from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import delete, event

from poliloom.evidence import evidence_agent
from poliloom.models import Action, ActionSkip, Politician, Source, SourceStatus
from poliloom.scheduling import (
    process_sources,
    schedule_enrichments,
    top_up_review_queue,
)

from .conftest import captured_page, create_with_entity, make_terms
from .test_actions import date_fact


class TestScheduleEnrichments:
    """Test schedule_enrichments selects politicians and creates sources."""

    def test_returns_empty_batch_when_no_politicians(self, db_session):
        assert not schedule_enrichments(db_session, ["Q1860"])

    def test_schedules_politician_with_wikipedia_links(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        sample_country,
        create_citizenship,
    ):
        create_citizenship(sample_politician, sample_country)
        db_session.flush()

        (result,) = schedule_enrichments(db_session, ["Q1860"])

        assert result.wikidata_id == sample_politician.wikidata_id
        assert len(result.source_ids) >= 1

        # Source creation claims the linked Wikipedia project.
        assert len(sample_politician.wikidata_entity.sources) >= 1

        # Sources should be created as PROCESSING (server_default)
        pages = db_session.query(Source).filter(Source.id.in_(result.source_ids)).all()
        assert all(p.status == SourceStatus.PROCESSING for p in pages)

    def test_breaks_completeness_ties_by_numeric_qid_not_article_count(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_project,
        sample_german_wikipedia_project,
        create_wikipedia_link,
    ):
        create_wikipedia_link(sample_politician, sample_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        # Q1000000 sorts higher numerically but lower lexicographically than Q123456.
        english_only = create_with_entity(
            Politician, db_session, "Q1000000", make_terms("English Only")
        )
        db_session.flush()
        create_wikipedia_link(english_only, sample_wikipedia_project)

        (result,) = schedule_enrichments(db_session, ["Q1860", "Q188"])

        assert result.wikidata_id == english_only.wikidata_id
        (source_id,) = result.source_ids
        assert (
            db_session.get_one(Source, source_id).wikipedia_project_id
            == sample_wikipedia_project.wikidata_id
        )

    def test_returns_empty_batch_when_no_wikipedia_links(
        self, db_session, sample_politician
    ):
        assert not schedule_enrichments(db_session, ["Q1860"])


class TestTopUpReviewQueue:
    async def test_three_ready_does_nothing_but_two_starts_one_concurrent_batch(
        self,
        db_session,
        monkeypatch,
        sample_wikipedia_link,
        sample_wikipedia_project,
        create_wikipedia_link,
    ):
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
        current = sample_wikipedia_link.subject_id
        for qid in ["Q10", "Q11", "Q12"]:
            create_with_entity(Politician, db_session, qid, make_terms(qid))
            db_session.flush()
            action = Action(subject_id=qid, action_key=qid, after=date_fact("1962"))
            db_session.add(action)
            if qid == "Q12":
                db_session.flush()
                db_session.add(ActionSkip(user_id="user-a", action_id=action.id))

        for qid in ["Q20", "Q21", "Q22", "Q23"]:
            politician = create_with_entity(
                Politician, db_session, qid, make_terms(qid)
            )
            db_session.flush()
            create_wikipedia_link(politician, sample_wikipedia_project)
        db_session.flush()

        started = []

        async def process(source_ids, subject_id):
            started.append(subject_id)
            await asyncio.sleep(0)
            assert len(started) == 3  # All start before any finish.

        with patch("poliloom.scheduling.process_sources", side_effect=process):
            await top_up_review_queue("user-b", ["Q1860"], None, current)
            assert not started
            await top_up_review_queue("user-a", ["Q1860"], None, current)

        # No actions produced: don't loop or enrich the current politician again.
        assert set(started) == {"Q21", "Q22", "Q23"}

    @pytest.mark.parametrize("stage", ["fetch", "extract", "edit"])
    async def test_interrupted_source_does_not_trigger_an_immediate_retry(
        self, db_session, monkeypatch, sample_wikipedia_link, stage
    ):
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
        failure = ModelAPIError("test", "provider unavailable")
        with (
            patch(
                "poliloom.archiving.Pravda.capture",
                return_value=await captured_page(
                    sample_wikipedia_link.url,
                    "Born 1962",
                    status=429 if stage == "fetch" else 200,
                ),
            ) as fetch,
            patch(
                "poliloom.archiving.extract_evidence",
                return_value=([segment_html(b"Born 1962")], set()),
            ) as extract,
            patch("poliloom.enrichment.edit", return_value=[]) as edit,
        ):
            if stage == "extract":
                extract.side_effect = failure
            elif stage == "edit":
                edit.side_effect = failure
            await top_up_review_queue("user", ["Q1860"], None, "Q99")
            fetch.assert_awaited_once()
            source = db_session.query(Source).one()
            assert source.status == (
                SourceStatus.FETCH_ERROR
                if stage == "fetch"
                else SourceStatus.ENRICHMENT_ERROR
            )
            assert not schedule_enrichments(db_session, ["Q1860"])

    async def test_top_up_processes_a_partial_batch_when_fewer_candidates_remain(
        self,
        db_session,
        monkeypatch,
        sample_wikipedia_link,
        sample_wikipedia_project,
        create_wikipedia_link,
    ):
        other = create_with_entity(Politician, db_session, "Q99", make_terms("Other"))
        db_session.flush()
        create_wikipedia_link(other, sample_wikipedia_project)
        db_session.flush()
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
        with patch(
            "poliloom.archiving.Pravda.capture",
            return_value=await captured_page(sample_wikipedia_link.url, status=404),
        ) as fetch:
            await top_up_review_queue("user", ["Q1860"], None, "Q100")
        assert fetch.await_count == 2


async def test_removed_membership_interrupts_scheduled_work_without_fetching(
    db_session, sample_politician, sample_wikipedia_link, monkeypatch
):
    # Remove membership as soon as the scheduler releases its row lock, before
    # it returns the IDs needed to finish the committed source attempt.
    conn = db_session.connection()
    qid = sample_politician.wikidata_id

    @event.listens_for(db_session, "after_commit", once=True)
    def remove_membership(session):
        conn.execute(delete(Politician).where(Politician.wikidata_id == qid))

    (batch,) = schedule_enrichments(db_session, ["Q1860"])
    monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
    with patch("poliloom.scheduling.extract_source") as extract:
        await process_sources(batch.source_ids, batch.wikidata_id)
        extract.assert_not_awaited()
    assert (
        db_session.get_one(Source, batch.source_ids[0]).status
        == SourceStatus.INTERNAL_ERROR
    )
    Politician.upsert_batch(db_session, [{"wikidata_id": qid}])
    assert not schedule_enrichments(db_session, ["Q1860"])


async def test_extracts_starting_pages_concurrently_and_follows_only_direct_references(
    db_session, sample_politician, monkeypatch
):
    monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
    # Even with no cooldown, a link back to a starting page must not be followed.
    monkeypatch.setenv("ENRICHMENT_COOLDOWN_DAYS", "0")
    roots = [Source(url=f"https://example.org/{n}") for n in range(4)]
    sample_politician.wikidata_entity.sources.extend(roots)
    db_session.flush()
    pages = {
        roots[0].url: (
            '<p>Appointed 2001.</p><a href="https://example.org/1#office">Profile</a>'
        ),
        roots[1].url: '<a href="https://gov.example/bio#early">Biography</a>',
        roots[2].url: '<a href="https://gov.example/bio#late">Biography</a>',
        roots[3].url: '<a href="https://gov.example/bio">Biography</a>',
        "https://gov.example/bio": '<p>Born 1962.</p><a href="/order">Decree</a>',
    }

    async def capture(url):
        await asyncio.sleep(0)
        assert fetch.await_count >= len(roots)  # All start before any finish.
        return await captured_page(url, pages[url])

    async def respond(messages, info):
        prompt = next(
            p.content for p in messages[0].parts if isinstance(p, UserPromptPart)
        )
        if "Biography" in prompt:
            output = '{"passages":[],"references":[0]}'
        else:
            output = '{"passages":[{"first":0,"last":0}],"references":[1]}'
        return ModelResponse(parts=[TextPart(output)])

    edited = []

    async def edit(db, politician, passages):
        edited.append({p.quotation for p in passages})
        return []

    with (
        patch("poliloom.archiving.Pravda.capture", side_effect=capture) as fetch,
        evidence_agent.override(model=FunctionModel(respond)),
        patch("poliloom.enrichment.edit", side_effect=edit),
    ):
        await process_sources([s.id for s in roots], sample_politician.wikidata_id)

    assert sorted(call.args[0] for call in fetch.await_args_list) == sorted(pages)
    assert edited == [{"Born 1962.", "Appointed 2001."}]
    db_session.expire_all()
    sources = sample_politician.wikidata_entity.sources
    assert {s.url for s in sources} == set(pages)
    assert all(s.status == SourceStatus.DONE for s in sources)
