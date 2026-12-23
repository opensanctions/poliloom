"""Tests for the stats API endpoint."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from poliloom.models import (
    Action,
    Country,
    Politician,
    Source,
    SourceStatus,
    Statement,
)

from ..conftest import create_with_entity, make_terms


def birth_date_fact():
    """Build the after fact for a birth-date proposal."""
    return {
        "property": {"id": "P569"},
        "value": {
            "type": "value",
            "content": {"time": "+1970-01-15T00:00:00Z", "precision": 11},
        },
        "qualifiers": [],
    }


def create_action(db_session, politician, *, is_accepted=None, decided_at=None):
    """Create an action with an optional decision."""
    action = Action(
        action_key=uuid4().hex,
        subject_id=politician.wikidata_id,
        after=birth_date_fact(),
        is_accepted=is_accepted,
        decided_at=decided_at,
    )
    db_session.add(action)
    return action


def citizenship_document(statement_id, country_qid):
    """Build a canonical P27 citizenship statement document."""
    return {
        "id": statement_id,
        "rank": "normal",
        "property": {"id": "P27", "data_type": "wikibase-item"},
        "value": {"type": "value", "content": country_qid},
    }


def set_terms(entity, *, labels=None, descriptions=None, aliases=None):
    """Set language-keyed term maps on an entity's WikidataEntity."""
    entity.wikidata_entity.labels = labels or {}
    entity.wikidata_entity.descriptions = descriptions or {}
    entity.wikidata_entity.aliases = aliases or {}


def create_citizenship(db_session, politician, country_qid, statement_id):
    """Create a live P27 citizenship statement for a politician."""
    statement = Statement(
        subject_id=politician.wikidata_id,
        document=citizenship_document(statement_id, country_qid),
    )
    db_session.add(statement)
    return statement


def create_enrichment_source(db_session, politician, *, fetch_timestamp):
    """Link a fetched source snapshot to a politician."""
    source = Source(
        url=f"https://example.com/{politician.wikidata_id}",
        fetch_timestamp=fetch_timestamp,
        status=SourceStatus.DONE,
    )
    db_session.add(source)
    db_session.flush()
    source.subjects.append(politician.wikidata_entity)
    return source


class TestDecisionCountEndpoint:
    """Test suite for GET /stats/count endpoint."""

    def test_count_requires_authentication(self, client):
        """Count endpoint should require authentication."""
        response = client.get("/stats/count")
        assert response.status_code == 401

    def test_count_returns_decided_actions_only(self, client, db_session, mock_auth):
        """Count endpoint should count decided actions, not pending ones."""
        politician = create_with_entity(
            Politician, db_session, "Q123", make_terms("Test Politician")
        )
        db_session.flush()

        create_action(
            db_session, politician, is_accepted=True, decided_at=datetime.now(UTC)
        )
        create_action(
            db_session, politician, is_accepted=False, decided_at=datetime.now(UTC)
        )
        create_action(db_session, politician)  # still pending
        db_session.commit()

        response = client.get("/stats/count", headers=mock_auth)
        assert response.status_code == 200

        data = response.json()
        assert data["total"] == 2

    def test_count_returns_zero_when_empty(self, client, db_session, mock_auth):
        """Count endpoint should return 0 when no actions exist."""
        response = client.get("/stats/count", headers=mock_auth)
        assert response.status_code == 200

        data = response.json()
        assert data["total"] == 0


class TestStatsTimeseries:
    """Test suite for the decisions timeseries of GET /stats."""

    def test_stats_requires_authentication(self, client):
        """Stats endpoint should require authentication."""
        response = client.get("/stats")
        assert response.status_code == 401

    def test_stats_returns_empty_data(self, client, db_session, mock_auth):
        """Stats endpoint should return zeroed weeks when no actions exist."""
        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        data = response.json()
        assert "decisions_timeseries" in data
        assert "country_coverage" in data
        assert "cooldown_days" in data
        # Timeseries should have all weeks in cooldown period, even if empty
        assert len(data["decisions_timeseries"]) == data["cooldown_days"] // 7
        assert all(
            point["accepted"] == 0 and point["discarded"] == 0
            for point in data["decisions_timeseries"]
        )
        assert data["country_coverage"] == []

    def test_timeseries_counts_recent_decisions_by_week(
        self, client, db_session, mock_auth, sample_politician
    ):
        now = datetime.now(UTC)
        two_weeks = timedelta(weeks=2)
        for is_accepted, decided_at in [
            (True, now),
            (True, now),
            (False, now),
            (False, now - two_weeks),
            (True, now - timedelta(days=400)),  # outside the cooldown
        ]:
            create_action(
                db_session,
                sample_politician,
                is_accepted=is_accepted,
                decided_at=decided_at,
            )
        create_action(db_session, sample_politician)  # pending, not a decision
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        week_start = now.date() - timedelta(days=now.weekday())
        assert [
            point
            for point in response.json()["decisions_timeseries"]
            if point["accepted"] or point["discarded"]
        ] == [
            {
                "date": (week_start - two_weeks).isoformat(),
                "accepted": 0,
                "discarded": 1,
            },
            {"date": week_start.isoformat(), "accepted": 2, "discarded": 1},
        ]


class TestStatsCountryCoverage:
    """Test suite for the country coverage of GET /stats."""

    def test_coverage_groups_by_p27_statements(self, client, db_session, mock_auth):
        """Politicians are grouped by their live P27 citizenship statements."""
        us = create_with_entity(Country, db_session, "Q30", make_terms("United States"))
        germany = create_with_entity(Country, db_session, "Q183", make_terms("Germany"))
        db_session.flush()
        set_terms(
            us,
            labels={"en": "United States"},
            descriptions={"en": "country in North America"},
        )
        set_terms(germany, labels={"en": "Germany", "de": "Deutschland"})
        db_session.flush()

        politician1 = create_with_entity(
            Politician, db_session, "Q1", make_terms("Dual Citizen")
        )
        politician2 = create_with_entity(
            Politician, db_session, "Q2", make_terms("American")
        )
        db_session.flush()

        # Multiple citizenship statements for the same country count only once.
        create_citizenship(db_session, politician1, "Q30", "Q1$P27-1")
        create_citizenship(db_session, politician1, "Q183", "Q1$P27-2")
        create_citizenship(db_session, politician1, "Q30", "Q1$P27-3")
        create_citizenship(db_session, politician2, "Q30", "Q2$P27-1")

        # Multiple decisions count only once per politician and country.
        now = datetime.now(UTC)
        create_action(db_session, politician1, is_accepted=True, decided_at=now)
        create_action(db_session, politician1, is_accepted=False, decided_at=now)
        create_enrichment_source(db_session, politician1, fetch_timestamp=now)
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        coverage = {
            entry["wikidata_id"]: entry for entry in response.json()["country_coverage"]
        }
        assert set(coverage) == {"Q30", "Q183"}

        us_entry = coverage["Q30"]
        assert us_entry["terms"] == {
            "labels": {"en": "United States"},
            "descriptions": {"en": "country in North America"},
            "aliases": {},
        }
        assert us_entry["total_count"] == 2
        assert us_entry["decided_count"] == 1
        assert us_entry["enriched_count"] == 1

        germany_entry = coverage["Q183"]
        assert germany_entry["terms"]["labels"] == {
            "en": "Germany",
            "de": "Deutschland",
        }
        assert germany_entry["total_count"] == 1
        assert germany_entry["decided_count"] == 1

        # Resolved names are gone; only term maps are exposed
        assert "name" not in us_entry

    def test_coverage_without_citizenship_bucket(self, client, db_session, mock_auth):
        """Politicians without citizenship statements get a null-terms group."""
        create_with_entity(Country, db_session, "Q30", make_terms("United States"))
        politician = create_with_entity(
            Politician, db_session, "Q1", make_terms("No Country")
        )
        db_session.flush()

        create_action(
            db_session, politician, is_accepted=False, decided_at=datetime.now(UTC)
        )
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        coverage = response.json()["country_coverage"]
        assert len(coverage) == 1
        entry = coverage[0]
        assert entry["wikidata_id"] is None
        assert entry["terms"] is None
        assert entry["total_count"] == 1
        assert entry["decided_count"] == 1

    def test_coverage_ignores_non_citizenship_statements(
        self, client, db_session, mock_auth
    ):
        """Only P27 statements group politicians; P39 statements do not."""
        create_with_entity(Country, db_session, "Q30", make_terms("United States"))
        politician = create_with_entity(
            Politician, db_session, "Q1", make_terms("Official")
        )
        db_session.flush()

        db_session.add(
            Statement(
                subject_id=politician.wikidata_id,
                document={
                    "id": "Q1$P39-1",
                    "rank": "normal",
                    "property": {"id": "P39", "data_type": "wikibase-item"},
                    "value": {"type": "value", "content": "Q30"},
                },
            )
        )
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        coverage = response.json()["country_coverage"]
        assert len(coverage) == 1
        assert coverage[0]["wikidata_id"] is None
        assert coverage[0]["terms"] is None

    def test_coverage_decided_within_cooldown(self, client, db_session, mock_auth):
        """Politicians whose decisions predate the cooldown are not decided."""
        create_with_entity(Country, db_session, "Q30", make_terms("United States"))
        politician = create_with_entity(
            Politician, db_session, "Q1", make_terms("Old Decision")
        )
        db_session.flush()

        create_citizenship(db_session, politician, "Q30", "Q1$P27-1")
        create_action(
            db_session,
            politician,
            is_accepted=True,
            decided_at=datetime.now(UTC) - timedelta(days=400),
        )
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        coverage = response.json()["country_coverage"]
        assert len(coverage) == 1
        assert coverage[0]["wikidata_id"] == "Q30"
        assert coverage[0]["total_count"] == 1
        assert coverage[0]["decided_count"] == 0

    def test_coverage_enriched_within_cooldown(self, client, db_session, mock_auth):
        """Only sources fetched within the cooldown count as enriched."""
        create_with_entity(Country, db_session, "Q30", make_terms("United States"))
        politician = create_with_entity(
            Politician, db_session, "Q1", make_terms("Enriched")
        )
        db_session.flush()

        create_citizenship(db_session, politician, "Q30", "Q1$P27-1")
        create_enrichment_source(
            db_session,
            politician,
            fetch_timestamp=datetime.now(UTC) - timedelta(days=400),
        )
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        coverage = response.json()["country_coverage"]
        assert len(coverage) == 1
        assert coverage[0]["total_count"] == 1
        assert coverage[0]["enriched_count"] == 0

    def test_coverage_excludes_incomplete_attempts(
        self, client, mock_auth, db_session, sample_politician
    ):
        for status in (
            SourceStatus.PROCESSING,
            SourceStatus.ENRICHMENT_ERROR,
            SourceStatus.FETCH_ERROR,
        ):
            sample_politician.wikidata_entity.sources.append(
                Source(url="https://example.com", status=status)
            )
        db_session.commit()
        coverage = client.get("/stats", headers=mock_auth).json()["country_coverage"]
        assert coverage[0]["enriched_count"] == 0

    def test_coverage_enriched_recent_source(self, client, db_session, mock_auth):
        """A source fetched within the cooldown counts as enriched."""
        create_with_entity(Country, db_session, "Q30", make_terms("United States"))
        politician = create_with_entity(
            Politician, db_session, "Q1", make_terms("Enriched")
        )
        db_session.flush()

        create_citizenship(db_session, politician, "Q30", "Q1$P27-1")
        create_enrichment_source(
            db_session, politician, fetch_timestamp=datetime.now(UTC)
        )
        db_session.commit()

        response = client.get("/stats", headers=mock_auth)
        assert response.status_code == 200

        coverage = response.json()["country_coverage"]
        assert len(coverage) == 1
        assert coverage[0]["enriched_count"] == 1
