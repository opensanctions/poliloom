"""Tests for the claim-based action review queue."""

from datetime import UTC, datetime, timedelta
from itertools import count
from uuid import uuid4

import pytest

from poliloom.models import (
    Action,
    ActionClaim,
    ActionSkip,
)
from poliloom.review_queue import claim_next

from .conftest import make_passage


def birth_date_fact():
    """Build the after fact for a birth-date proposal."""
    return {
        "property": {"id": "P569"},
        "value": {
            "type": "value",
            "content": {"time": "+1980-01-01T00:00:00Z", "precision": 11},
        },
        "qualifiers": [],
    }


@pytest.fixture
def create_action(db_session):
    """Factory to create actions with optional evidence sources."""

    nodes = count()

    def _create(politician, *, sources=(), is_accepted=None):
        action = Action(
            action_key=uuid4().hex,
            subject_id=politician.wikidata_id,
            after=birth_date_fact(),
            is_accepted=is_accepted,
        )
        action.passages = [
            make_passage(
                node=next(nodes),
                subject_id=politician.wikidata_id,
                source_id=source.id,
                quotation=f"Evidence for action {action.action_key}",
            )
            for source in sources
        ]
        db_session.add(action)
        db_session.flush()
        return action

    return _create


class TestReviewQueue:
    def test_claims_basic_serve(
        self, db_session, sample_politician, sample_source, create_action
    ):
        action = create_action(sample_politician, sources=[sample_source])

        assert claim_next(db_session, "user-a", ["Q1860"]) == "Q123456"
        claim = db_session.query(ActionClaim).filter_by(action_id=action.id).one()
        assert claim.user_id == "user-a"
        assert claim_next(db_session, "user-a", ["Q1860"]) is None

    def test_excludes_decided_actions(
        self, db_session, sample_politician, create_action
    ):
        create_action(sample_politician, is_accepted=True)
        create_action(sample_politician, is_accepted=False)
        assert claim_next(db_session, "user", ["Q1860"]) is None

    def test_language_filter_and_evidenceless_visibility(
        self,
        db_session,
        sample_politician,
        sample_language,
        create_source,
        create_action,
    ):
        source = create_source(
            url="https://en.example/test",
            languages=[sample_language],
        )
        create_action(sample_politician, sources=[source])
        assert claim_next(db_session, "user", ["Q188"]) is None
        assert claim_next(db_session, "user", ["Q1860"]) == "Q123456"

        create_action(sample_politician)
        assert claim_next(db_session, "user", ["Q188"]) == "Q123456"

    @pytest.mark.parametrize("languages", [["Q188"], []])
    def test_unknown_source_language_is_visible_to_everyone(
        self,
        languages,
        db_session,
        sample_politician,
        sample_source,
        sample_language,
        create_source,
        create_action,
    ):
        english = create_source("https://en.example/test", languages=[sample_language])
        create_action(sample_politician, sources=[english, sample_source])

        assert claim_next(db_session, "user", languages) == "Q123456"

    def test_country_filter(
        self,
        db_session,
        sample_politician,
        sample_country,
        create_action,
        create_citizenship,
    ):
        create_citizenship(sample_politician, sample_country)
        create_action(sample_politician)
        assert claim_next(db_session, "user", ["Q1860"], ["Q183"]) is None
        assert claim_next(db_session, "user", ["Q1860"], ["Q30"]) == "Q123456"

    def test_skips_are_per_user(
        self, db_session, sample_politician, sample_source, create_action
    ):
        action = create_action(sample_politician, sources=[sample_source])
        db_session.add(ActionSkip(user_id="user-a", action_id=action.id))
        db_session.flush()
        assert claim_next(db_session, "user-a", ["Q1860"]) is None
        assert claim_next(db_session, "user-b", ["Q1860"]) == "Q123456"

    def test_disjoint_languages_can_claim_same_politician(
        self,
        db_session,
        sample_politician,
        sample_language,
        sample_german_language,
        create_source,
        create_action,
    ):
        english = create_source(
            url="https://en.example/claim",
            languages=[sample_language],
        )
        german = create_source(
            url="https://de.example/claim",
            languages=[sample_german_language],
        )
        create_action(sample_politician, sources=[english])
        create_action(sample_politician, sources=[german])

        assert claim_next(db_session, "user-a", ["Q1860"]) == "Q123456"
        assert claim_next(db_session, "user-b", ["Q188"]) == "Q123456"
        assert claim_next(db_session, "user-c", ["Q1860"]) is None

    def test_other_and_own_live_claims_exclude_but_expired_claim_does_not(
        self, db_session, sample_politician, sample_source, create_action
    ):
        action = create_action(sample_politician, sources=[sample_source])
        db_session.add(ActionClaim(user_id="user-a", action_id=action.id))
        db_session.commit()
        assert claim_next(db_session, "user-b", ["Q1860"]) is None
        assert claim_next(db_session, "user-a", ["Q1860"]) is None

        claim = db_session.query(ActionClaim).filter_by(action_id=action.id).one()
        expired_at = datetime.now(UTC) - timedelta(hours=1)
        claim.claimed_at = expired_at
        db_session.commit()
        assert claim_next(db_session, "user-b", ["Q1860"]) == "Q123456"
        claims = (
            db_session.query(ActionClaim)
            .filter_by(action_id=action.id)
            .order_by(ActionClaim.claimed_at)
            .all()
        )
        assert [claim.user_id for claim in claims] == ["user-a", "user-b"]
        assert claims[0].claimed_at == expired_at
