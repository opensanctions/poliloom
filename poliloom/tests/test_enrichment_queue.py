"""Tests for enrichment candidate selection and source creation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from poliloom.enrichment_queue import (
    create_enrichment_sources,
    create_reference_sources,
    enrichment_candidates_query,
    get_enrichment_cooldown_cutoff,
)
from poliloom.models import (
    Politician,
    RelationType,
    Source,
    SourceStatus,
    Statement,
    WikidataEntity,
    WikidataRelation,
    WikipediaLink,
)

from .conftest import create_with_entity, make_terms
from .test_actions import date_fact, time_value


def _entity_fact(property_id, entity):
    return {
        "property": {"id": property_id, "data_type": "wikibase-item"},
        "value": {"type": "value", "content": entity.wikidata_id},
    }


def _add_statement(db_session, politician, fact):
    statement = Statement(
        subject_id=politician.wikidata_id,
        document={
            "id": f"{politician.wikidata_id}${uuid4()}",
            "rank": "normal",
            **fact,
        },
    )
    db_session.add(statement)
    return statement


def _completeness_score(db_session, politician):
    return db_session.scalar(
        select(Politician.completeness_score).where(
            Politician.wikidata_id == politician.wikidata_id
        )
    )


class TestPoliticianCompletenessScore:
    def test_statement_arriving_during_membership_insert_is_counted(
        self, setup_test_database
    ):
        engine = setup_test_database
        qid = "Q987123"
        with Session(engine) as db, db.begin():
            db.add(WikidataEntity(wikidata_id=qid))

        def add_birth_date():
            with Session(engine) as db, db.begin():
                db.execute(text("SET LOCAL lock_timeout = '5s'"))
                db.add(
                    Statement(
                        subject_id=qid,
                        document={"id": f"{qid}$birth", **date_fact("1962")},
                    )
                )

        try:
            with ThreadPoolExecutor() as pool, Session(engine) as db:
                db.add(Politician(wikidata_id=qid))
                db.flush()
                writer = pool.submit(add_birth_date)
                # Commit only once the other writer has reached our transaction
                # or finished without seeing the uncommitted classification.
                waiting = text("""
                    SELECT 1 FROM pg_locks
                    WHERE transactionid = pg_current_xact_id()::xid AND NOT granted
                """)
                while not writer.done() and not db.scalar(waiting):
                    sleep(0.01)
                db.commit()
                writer.result()
                assert db.get_one(Politician, qid).completeness_score == 3
        finally:
            with Session(engine) as db, db.begin():
                db.execute(
                    delete(WikidataEntity).where(WikidataEntity.wikidata_id == qid)
                )

    def test_weights_each_statement_category_once(
        self,
        db_session,
        sample_politician,
        sample_position,
        sample_country,
        sample_location,
    ):
        assert _completeness_score(db_session, sample_politician) == 0
        for fact, score in [
            (_entity_fact("P39", sample_position), 4),
            (date_fact("1960-05-01"), 7),
            (_entity_fact("P27", sample_country), 9),
            (_entity_fact("P19", sample_location), 10),
            (date_fact("2020-05-01", "P570"), 10),
        ]:
            _add_statement(db_session, sample_politician, fact)
            _add_statement(db_session, sample_politician, fact)
            assert _completeness_score(db_session, sample_politician) == score

    def test_counts_real_start_or_end_times_once_and_tracks_changes(
        self, db_session, sample_politician, sample_position
    ):
        unknown = [{"property": {"id": "P580"}, "value": {"type": "somevalue"}}]
        start = {"property": {"id": "P580"}, "value": time_value("2000-01-01")}
        end = {"property": {"id": "P582"}, "value": time_value("2005-01-01")}
        position = _entity_fact("P39", sample_position)
        first = _add_statement(db_session, sample_politician, position)
        second = _add_statement(
            db_session, sample_politician, {**position, "qualifiers": unknown}
        )
        assert _completeness_score(db_session, sample_politician) == 4

        for qualifiers in ([start], [start, end], [end]):
            second.document = {**second.document, "qualifiers": qualifiers}
            assert _completeness_score(db_session, sample_politician) == 6

        first.document = {**first.document, "qualifiers": [start]}
        assert _completeness_score(db_session, sample_politician) == 6

        db_session.delete(first)
        assert _completeness_score(db_session, sample_politician) == 6

        second.document = {**second.document, "qualifiers": unknown}
        assert _completeness_score(db_session, sample_politician) == 4

        db_session.delete(second)
        assert _completeness_score(db_session, sample_politician) == 0


class TestEnrichmentSourceSelection:
    def test_caps_sources_in_deterministic_project_order(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_project,
        sample_german_wikipedia_project,
        sample_french_wikipedia_project,
        sample_spanish_wikipedia_project,
        create_wikipedia_link,
    ):
        """The workload cap uses deterministic project QID order."""
        # Create four eligible Wikipedia links
        create_wikipedia_link(sample_politician, sample_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_french_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_spanish_wikipedia_project)
        db_session.flush()

        sources = create_enrichment_sources(
            sample_politician.wikidata_entity,
            db_session,
            languages=["Q1860", "Q188", "Q150", "Q1321"],
        )

        assert [source.wikipedia_project_id for source in sources] == [
            "Q328",
            "Q48183",
            "Q8447",
        ]

    def test_filters_languages_and_claimed_projects(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        sample_german_wikipedia_project,
        create_wikipedia_link,
    ):
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        claimed = Source(
            url=sample_wikipedia_link.url,
            wikipedia_project_id=sample_wikipedia_link.wikipedia_project_id,
        )
        claimed.subjects.append(sample_politician.wikidata_entity)
        db_session.add(claimed)
        db_session.flush()

        sources = create_enrichment_sources(
            sample_politician.wikidata_entity,
            db_session,
            languages=["Q1860", "Q188"],
        )
        assert [source.wikipedia_project_id for source in sources] == [
            sample_german_wikipedia_project.wikidata_id
        ]

    def test_reference_cooldown_is_per_politician_and_includes_redirects(
        self, db_session, sample_politician, sample_wikipedia_link
    ):
        subject = sample_politician.wikidata_entity
        subject.sources.extend(
            [
                Source(
                    url="https://example.org/old",
                    final_url="https://example.org/new#intro",
                ),
                Source(
                    url="https://example.org/expired",
                    fetch_timestamp=get_enrichment_cooldown_cutoff()
                    - timedelta(days=1),
                ),
            ]
        )
        db_session.add(
            WikidataEntity(
                wikidata_id="Q42", sources=[Source(url="https://example.org/shared")]
            )
        )
        db_session.flush()
        urls = {
            "https://example.org/old",
            "https://example.org/new",
            "https://example.org/expired",
            "https://example.org/shared",
            sample_wikipedia_link.url,
        }
        sources = create_reference_sources(db_session, subject.wikidata_id, urls, [])
        assert {s.url: s.wikipedia_project_id for s in sources} == {
            "https://example.org/expired": None,
            "https://example.org/shared": None,
            sample_wikipedia_link.url: sample_wikipedia_link.wikipedia_project_id,
        }
        assert not create_reference_sources(db_session, subject.wikidata_id, urls, [])


class TestEnrichmentCandidatesQuery:
    """Tests for enrichment_candidates_query."""

    def test_query_returns_politicians_with_wikipedia_links(
        self, db_session, sample_politician, sample_wikipedia_link
    ):
        """Test that query finds politicians with Wikipedia links."""
        # sample_wikipedia_link fixture creates a Wikipedia link for sample_politician
        query = enrichment_candidates_query(["Q1860"])
        result = db_session.execute(query).scalars().all()

        assert len(result) == 1
        assert result[0].wikidata_id == sample_politician.wikidata_id

    def test_query_prefers_lower_completeness_even_with_lower_qid(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        sample_wikipedia_project,
        sample_country,
        sample_germany_country,
        create_citizenship,
        create_wikipedia_link,
    ):
        more_complete = create_with_entity(
            Politician, db_session, "Q234567", make_terms("More Complete")
        )
        db_session.flush()
        create_wikipedia_link(more_complete, sample_wikipedia_project)

        # Two citizenships are worth less than one birth date.
        create_citizenship(sample_politician, sample_country)
        create_citizenship(sample_politician, sample_germany_country)
        _add_statement(db_session, more_complete, date_fact("1960-05-01"))

        result = db_session.scalars(enrichment_candidates_query(["Q1860"])).all()

        assert [politician.wikidata_id for politician in result] == [
            sample_politician.wikidata_id,
            more_complete.wikidata_id,
        ]

    def test_query_excludes_politicians_without_wikipedia_links(
        self, db_session, sample_politician
    ):
        """Test that query excludes politicians without Wikipedia links."""
        # sample_politician has no Wikipedia links by default
        query = enrichment_candidates_query(["Q1860"])
        result = db_session.execute(query).scalars().all()

        assert len(result) == 0

    @pytest.mark.parametrize("status", [SourceStatus.DONE, SourceStatus.FETCH_ERROR])
    def test_query_includes_link_with_aged_out_source(
        self, db_session, sample_politician, sample_wikipedia_link, status
    ):
        """Aged-out snapshots, including failed ones, become candidates again."""
        source = Source(
            url=sample_wikipedia_link.url,
            wikipedia_project_id=sample_wikipedia_link.wikipedia_project_id,
            fetch_timestamp=get_enrichment_cooldown_cutoff() - timedelta(seconds=1),
            status=status,
        )
        source.subjects.append(sample_politician.wikidata_entity)
        db_session.add(source)
        db_session.flush()

        result = (
            db_session.execute(enrichment_candidates_query(["Q1860"])).scalars().all()
        )

        assert [politician.wikidata_id for politician in result] == [
            sample_politician.wikidata_id
        ]

    @pytest.mark.parametrize(
        ("status", "http_code", "eligible"),
        [
            (SourceStatus.PROCESSING, None, False),
            (SourceStatus.DONE, None, False),
            (SourceStatus.INVALID_CONTENT, None, False),
            (SourceStatus.FETCH_ERROR, None, False),
            (SourceStatus.FETCH_ERROR, 404, False),
            (SourceStatus.FETCH_ERROR, 408, True),
            (SourceStatus.FETCH_ERROR, 429, True),
            (SourceStatus.FETCH_ERROR, 503, True),
            (SourceStatus.BROWSER_ERROR, None, True),
            (SourceStatus.ENRICHMENT_ERROR, None, True),
            (SourceStatus.INTERNAL_ERROR, None, True),
        ],
    )
    def test_only_interrupted_attempts_become_eligible_after_one_hour(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        status,
        http_code,
        eligible,
    ):
        source = Source(
            url=sample_wikipedia_link.url,
            wikipedia_project_id=sample_wikipedia_link.wikipedia_project_id,
            status=status,
            http_status_code=http_code,
            fetch_timestamp=datetime.now(UTC) - timedelta(minutes=59),
        )
        sample_politician.wikidata_entity.sources.append(source)
        db_session.flush()
        assert db_session.scalar(enrichment_candidates_query(["Q1860"])) is None

        source.fetch_timestamp -= timedelta(minutes=2)
        db_session.flush()
        assert (
            bool(db_session.scalar(enrichment_candidates_query(["Q1860"]))) is eligible
        )

    def test_fresh_source_for_another_politician_does_not_block(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        sample_wikipedia_project,
    ):
        """Snapshots are checked per politician, not across the whole project."""
        other = create_with_entity(
            Politician, db_session, "Q999001", make_terms("Other Politician")
        )
        db_session.flush()
        db_session.add(
            WikipediaLink(
                subject_id=other.wikidata_id,
                url="https://en.wikipedia.org/wiki/Other_Politician",
                wikipedia_project_id=sample_wikipedia_project.wikidata_id,
            )
        )
        source = Source(
            url="https://en.wikipedia.org/wiki/Other_Politician",
            wikipedia_project_id=sample_wikipedia_project.wikidata_id,
            fetch_timestamp=datetime.now(UTC),
        )
        source.subjects.append(other.wikidata_entity)
        db_session.add(source)
        db_session.flush()

        result = (
            db_session.execute(enrichment_candidates_query(["Q1860"])).scalars().all()
        )

        assert [politician.wikidata_id for politician in result] == [
            sample_politician.wikidata_id
        ]

    def test_query_excludes_link_without_language_of_work_relation(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        sample_wikipedia_project,
        sample_language,
    ):
        """Projects that cannot create sources are never enrichment candidates."""
        relation = next(
            relation
            for relation in db_session.query(WikidataRelation)
            if (
                relation.parent_entity_id == sample_language.wikidata_id
                and relation.child_entity_id == sample_wikipedia_project.wikidata_id
                and relation.relation_type == RelationType.LANGUAGE_OF_WORK
            )
        )
        db_session.delete(relation)
        db_session.flush()

        assert (
            db_session.execute(enrichment_candidates_query(["Q1860"])).scalars().all()
            == []
        )

    def test_combined_filters_match_any_project_language_and_rank_each_subject_once(
        self,
        db_session,
        sample_politician,
        sample_country,
        sample_germany_country,
        sample_wikipedia_link,
        sample_german_language,
        sample_german_wikipedia_project,
        create_wikipedia_link,
        create_citizenship,
    ):
        create_citizenship(sample_politician, sample_country)
        db_session.add(
            WikidataRelation(
                child_entity_id=sample_wikipedia_link.wikipedia_project_id,
                parent_entity_id=sample_german_language.wikidata_id,
                relation_type=RelationType.LANGUAGE_OF_WORK,
                statement_id="second-language",
            )
        )
        # Only the second language on the same project matches.
        query = enrichment_candidates_query(["Q188"], countries=["Q183", "Q30"])
        assert db_session.scalars(query).all() == [sample_politician]

        # Two matching citizenships and two eligible projects still give one candidate.
        create_citizenship(sample_politician, sample_germany_country)
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        assert db_session.scalars(query).all() == [sample_politician]

    def test_query_excludes_politician_not_matching_country_filter(
        self,
        db_session,
        sample_politician,
        sample_germany_country,
        sample_german_wikipedia_project,
        create_wikipedia_link,
    ):
        """Test that politicians without matching citizenship are excluded."""
        # Note: Germany exists but politician doesn't have German citizenship

        # Create Wikipedia link
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        db_session.flush()

        # Query with German country filter (politician has no German citizenship)
        query = enrichment_candidates_query(["Q188"], countries=["Q183"])
        result = db_session.execute(query).scalars().all()

        assert len(result) == 0

    def test_query_with_language_filter_requires_wikipedia_link(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_project,
        create_wikipedia_link,
    ):
        """Test that language filtering requires Wikipedia link in that language."""
        create_wikipedia_link(sample_politician, sample_wikipedia_project)
        db_session.flush()

        # Query with German language filter
        query = enrichment_candidates_query(languages=["Q188"])
        result = db_session.execute(query).scalars().all()

        assert len(result) == 0

    def test_query_considers_every_requested_language(
        self,
        db_session,
        sample_politician,
        sample_language,
        sample_wikipedia_project,
        sample_german_language,
        sample_german_wikipedia_project,
        sample_french_language,
        sample_french_wikipedia_project,
        sample_spanish_language,
        sample_spanish_wikipedia_project,
        create_wikipedia_link,
    ):
        """Candidate selection does not rank or cap a politician's links."""
        # Create Wikipedia links for all 4 languages for sample_politician
        create_wikipedia_link(sample_politician, sample_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_french_wikipedia_project)
        create_wikipedia_link(sample_politician, sample_spanish_wikipedia_project)
        db_session.flush()

        # Every requested language is considered, regardless of link count.
        query = enrichment_candidates_query(languages=["Q1860"])
        result = db_session.execute(query).scalars().all()
        result_ids = {p.wikidata_id for p in result}
        assert sample_politician.wikidata_id in result_ids

        # Query with German
        query = enrichment_candidates_query(languages=["Q188"])
        result = db_session.execute(query).scalars().all()
        result_ids = {p.wikidata_id for p in result}
        assert sample_politician.wikidata_id in result_ids

        # Query with French
        query = enrichment_candidates_query(languages=["Q150"])
        result = db_session.execute(query).scalars().all()
        result_ids = {p.wikidata_id for p in result}
        assert sample_politician.wikidata_id in result_ids

        # Query with Spanish
        query = enrichment_candidates_query(languages=["Q1321"])
        result = db_session.execute(query).scalars().all()
        result_ids = {p.wikidata_id for p in result}
        assert sample_politician.wikidata_id in result_ids


class TestCreateEnrichmentSources:
    def test_filters_languages_and_does_not_duplicate(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_link,
        sample_german_wikipedia_project,
        create_wikipedia_link,
    ):
        create_wikipedia_link(sample_politician, sample_german_wikipedia_project)
        db_session.flush()

        sources = create_enrichment_sources(
            sample_politician.wikidata_entity, db_session, languages=["Q1860"]
        )
        assert [source.wikipedia_project_id for source in sources] == [
            sample_wikipedia_link.wikipedia_project_id
        ]
        assert (
            create_enrichment_sources(
                sample_politician.wikidata_entity, db_session, languages=["Q1860"]
            )
            == []
        )

    def test_aged_out_source_creates_new_snapshot(
        self, db_session, sample_politician, sample_wikipedia_link
    ):
        """Re-enrichment preserves the old snapshot and creates a new source."""
        old_source = Source(
            url=sample_wikipedia_link.url,
            wikipedia_project_id=sample_wikipedia_link.wikipedia_project_id,
            fetch_timestamp=get_enrichment_cooldown_cutoff() - timedelta(seconds=1),
            status=SourceStatus.FETCH_ERROR,
        )
        old_source.subjects.append(sample_politician.wikidata_entity)
        db_session.add(old_source)
        db_session.flush()
        old_source_id = old_source.id
        old_fetch_timestamp = old_source.fetch_timestamp

        sources = create_enrichment_sources(
            sample_politician.wikidata_entity, db_session, languages=["Q1860"]
        )
        db_session.flush()

        assert len(sources) == 1
        assert sources[0].id != old_source_id
        old_source = db_session.get(Source, old_source_id)
        assert old_source.fetch_timestamp == old_fetch_timestamp
        assert old_source.status == SourceStatus.FETCH_ERROR
        assert len(sample_politician.wikidata_entity.sources) == 2
