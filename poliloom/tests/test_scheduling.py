"""Tests for scheduling module: orchestration of the enrichment pipeline."""

from unittest.mock import patch

import pytest
from pydantic_ai import ModelAPIError
from sqlalchemy import delete, event

from poliloom.archiving import FetchedPage, PageFetchError
from poliloom.models import Action, ActionSkip, Politician, Source, SourceStatus
from poliloom.scheduling import (
    enrich_until_serveable,
    process_sources,
    schedule_enrichment,
)

from .conftest import create_with_entity, make_terms
from .test_actions import date_fact


class TestScheduleEnrichment:
    """Test schedule_enrichment selects a politician and creates sources."""

    def test_returns_none_when_no_politicians(self, db_session):
        assert schedule_enrichment(db_session, ["Q1860"]) is None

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

        result = schedule_enrichment(db_session, ["Q1860"])

        assert result is not None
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

        result = schedule_enrichment(db_session, ["Q1860", "Q188"])

        assert result is not None
        assert result.wikidata_id == english_only.wikidata_id
        (source_id,) = result.source_ids
        assert (
            db_session.get_one(Source, source_id).wikipedia_project_id
            == sample_wikipedia_project.wikidata_id
        )

    def test_returns_none_when_no_wikipedia_links(self, db_session, sample_politician):
        assert schedule_enrichment(db_session, ["Q1860"]) is None


class TestEnrichUntilServeable:
    async def test_skips_only_affect_the_reviewers_own_top_up(
        self, db_session, monkeypatch, sample_politician, sample_wikipedia_link
    ):
        previous = create_with_entity(
            Politician, db_session, "Q99", make_terms("Previous")
        )
        action = Action(
            subject_id=previous.wikidata_id, action_key="old", after=date_fact("1962")
        )
        db_session.add(action)
        db_session.flush()
        db_session.add(ActionSkip(user_id="user-a", action_id=action.id))
        db_session.flush()
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)

        with patch("poliloom.scheduling.process_sources") as process:
            await enrich_until_serveable("user-b", ["Q1860"])
            process.assert_not_awaited()

            await enrich_until_serveable("user-a", ["Q1860"])
            process.assert_awaited_once()
            assert process.await_args.args[1] == sample_politician.wikidata_id

    @pytest.mark.parametrize(
        ("produces_action", "initial_claim", "batches"),
        [
            (True, False, 1),
            (False, False, 2),
            (True, True, 2),  # Newly produced work on the current page is not a spare.
        ],
    )
    async def test_enriches_until_work_is_available_or_candidates_run_out(
        self,
        db_session,
        monkeypatch,
        sample_wikipedia_link,
        sample_wikipedia_project,
        create_wikipedia_link,
        produces_action,
        initial_claim,
        batches,
    ):
        other = create_with_entity(Politician, db_session, "Q99", make_terms("Other"))
        db_session.flush()
        create_wikipedia_link(other, sample_wikipedia_project)
        db_session.flush()
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)

        async def process(source_ids, subject_id):
            if produces_action:
                db_session.add(
                    Action(
                        subject_id=subject_id,
                        action_key=subject_id,
                        after=date_fact("1962"),
                    )
                )
                db_session.flush()
            return True

        with patch(
            "poliloom.scheduling.process_sources", side_effect=process
        ) as enrich:
            initial = (
                schedule_enrichment(db_session, ["Q1860"]) if initial_claim else None
            )
            await enrich_until_serveable("user", ["Q1860"], initial=initial)

        assert enrich.await_count == batches

    @pytest.mark.parametrize("stage", ["fetch", "extract", "edit"])
    async def test_interruption_stops_before_another_batch_and_allows_retry(
        self, db_session, monkeypatch, tmp_path, sample_wikipedia_link, stage
    ):
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
        monkeypatch.setenv("POLILOOM_ARCHIVE_ROOT", str(tmp_path))
        failure = ModelAPIError("test", "provider unavailable")
        with (
            patch(
                "poliloom.archiving.fetch_page",
                return_value=FetchedPage("", "Born 1962"),
            ) as fetch,
            patch(
                "poliloom.archiving.extract_evidence", return_value=["Born 1962"]
            ) as extract,
            patch("poliloom.enrichment.edit", return_value=[]) as edit,
        ):
            if stage == "fetch":
                fetch.side_effect = [
                    PageFetchError("HTTP 429", 429),
                    FetchedPage("", "ok"),
                ]
            elif stage == "extract":
                extract.side_effect = [failure, []]
            else:
                edit.side_effect = [failure, []]
            initial = (
                schedule_enrichment(db_session, ["Q1860"]) if stage == "edit" else None
            )
            await enrich_until_serveable("user", ["Q1860"], initial=initial)
            fetch.assert_awaited_once()
            source = db_session.query(Source).one()
            assert source.status == (
                SourceStatus.FETCH_ERROR
                if stage == "fetch"
                else SourceStatus.ENRICHMENT_ERROR
            )
            retry = schedule_enrichment(db_session, ["Q1860"])
            assert retry.source_ids != [source.id]

    async def test_page_failure_does_not_interrupt_top_up(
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
            "poliloom.archiving.fetch_page", side_effect=PageFetchError("HTTP 404", 404)
        ) as fetch:
            await enrich_until_serveable("user", ["Q1860"])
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

    batch = schedule_enrichment(db_session, ["Q1860"])
    monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
    with patch("poliloom.scheduling.extract_source") as extract:
        assert not await process_sources(batch.source_ids, batch.wikidata_id)
        extract.assert_not_awaited()
    Politician.upsert_batch(db_session, [{"wikidata_id": qid}])
    retry = schedule_enrichment(db_session, ["Q1860"])
    assert retry.source_ids != batch.source_ids
