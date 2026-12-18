"""Tests for scheduling module: orchestration of the enrichment pipeline."""

from unittest.mock import patch

import pytest

from poliloom.models import Action, ActionSkip, Politician, Source, SourceStatus
from poliloom.scheduling import (
    ScheduledEnrichment,
    enrich_until_serveable,
    process_enrichment,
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
        assert result.politician_id == sample_politician.id
        assert result.wikidata_id == sample_politician.wikidata_id
        assert len(result.source_ids) >= 1

        # Source creation claims the linked Wikipedia project.
        assert len(sample_politician.sources) >= 1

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
        sample_politician.wikidata_id_numeric = 123456
        create_wikipedia_link(sample_politician, sample_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        # Q1000000 sorts higher numerically but lower lexicographically than Q123456.
        english_only = create_with_entity(
            Politician, db_session, "Q1000000", make_terms("English Only")
        )
        english_only.wikidata_id_numeric = 1000000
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


class TestProcessEnrichment:
    @pytest.mark.asyncio
    async def test_processes_every_scheduled_source(self):
        scheduled = ScheduledEnrichment(
            politician_id="p1", wikidata_id="Q1", source_ids=["s1", "s2"]
        )
        with patch("poliloom.scheduling._extract_source", return_value=0) as process:
            await process_enrichment(scheduled)

        assert process.await_count == 2
        process.assert_any_await("s1", "p1")
        process.assert_any_await("s2", "p1")


class TestEnrichUntilServeable:
    async def test_skips_only_affect_the_reviewers_own_top_up(
        self, db_session, monkeypatch, sample_politician, sample_wikipedia_link
    ):
        previous = create_with_entity(
            Politician, db_session, "Q99", make_terms("Previous")
        )
        action = Action(politician=previous, action_key="old", after=date_fact("1962"))
        db_session.add(action)
        db_session.flush()
        db_session.add(ActionSkip(user_id="user-a", action_id=action.id))
        db_session.flush()
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)

        with patch("poliloom.scheduling.process_enrichment") as process:
            await enrich_until_serveable("user-b", ["Q1860"])
            process.assert_not_awaited()

            await enrich_until_serveable("user-a", ["Q1860"])
            process.assert_awaited_once()
            assert process.await_args.args[0].politician_id == sample_politician.id

    @pytest.mark.parametrize("produces_action", [True, False])
    async def test_enriches_until_work_is_available_or_candidates_run_out(
        self,
        db_session,
        monkeypatch,
        sample_wikipedia_link,
        sample_wikipedia_project,
        create_wikipedia_link,
        produces_action,
    ):
        other = create_with_entity(Politician, db_session, "Q99", make_terms("Other"))
        db_session.flush()
        create_wikipedia_link(other, sample_wikipedia_project)
        db_session.flush()
        monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)

        async def process(scheduled):
            if produces_action:
                db_session.add(
                    Action(
                        politician_id=scheduled.politician_id,
                        action_key="new",
                        after=date_fact("1962"),
                    )
                )
                db_session.flush()

        with patch(
            "poliloom.scheduling.process_enrichment", side_effect=process
        ) as enrich:
            await enrich_until_serveable("user", ["Q1860"])

        assert enrich.await_count == (1 if produces_action else 2)
