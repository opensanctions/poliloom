"""Tests for the /politicians endpoints (claim/get/search)."""

from datetime import UTC, datetime, timedelta
from unittest.mock import ANY, Mock, patch
from uuid import uuid4

import pytest

from poliloom.api.politicians import claim_politician
from poliloom.models import (
    Action,
    ActionClaim,
    ActionSkip,
    Passage,
    Politician,
    Statement,
)
from poliloom.proposals import statement_fact
from poliloom.scheduling import ScheduledEnrichment
from poliloom.wikidata.date import WikidataDate

from ..conftest import create_with_entity, make_terms


def statement_document(
    statement_id, property_id, content=None, data_type="wikibase-item"
):
    """Build a canonical Wikibase REST statement document."""
    value = {"type": "value"}
    if content is not None:
        value["content"] = content
    return {
        "id": statement_id,
        "rank": "normal",
        "property": {"id": property_id, "data_type": data_type},
        "value": value,
        "qualifiers": [],
        "references": [],
    }


def time_content(date_string):
    """REST time content for a YYYY[-MM[-DD]] string."""
    return WikidataDate.from_date_string(date_string).to_rest_time_content()


def birth_date_statement(statement_id):
    return statement_document(statement_id, "P569", time_content("1970-01-15"), "time")


def proposal_fact(
    property_id, content=None, data_type="wikibase-item", qualifiers=None
):
    """Build the property/value/qualifiers fact carried by an Action."""
    value = {"type": "value"}
    if content is not None:
        value["content"] = content
    return {
        "property": {"id": property_id, "data_type": data_type}
        if data_type
        else {"id": property_id},
        "value": value,
        "qualifiers": qualifiers or [],
    }


def birth_date_fact():
    return proposal_fact("P569", time_content("1970-01-15"), "time")


@pytest.fixture
def create_statement(db_session):
    """Factory to create cached Statement rows."""

    def _create(politician, document):
        statement = Statement(politician_id=politician.id, document=document)
        db_session.add(statement)
        db_session.flush()
        return statement

    return _create


@pytest.fixture
def create_action(db_session):
    """Factory to create pending create-actions with optional evidence."""

    def _create(
        politician,
        after,
        *,
        target_wikidata_statement_id=None,
        before=None,
        sources=(),
        supporting_quotes=None,
        is_accepted=None,
    ):
        action = Action(
            action_key=uuid4().hex,
            politician_id=politician.id,
            target_wikidata_statement_id=target_wikidata_statement_id,
            before=before,
            after=after,
            is_accepted=is_accepted,
        )
        quotes = supporting_quotes or [f"Evidence for action {action.action_key}"]
        action.passages = [
            Passage(politician_id=politician.id, source_id=source.id, quotation=quote)
            for source in sources
            for quote in quotes
        ]
        db_session.add(action)
        db_session.flush()
        return action

    return _create


@pytest.fixture
def politician_with_pending_actions(
    db_session,
    sample_politician,
    sample_position,
    sample_source,
    create_statement,
    create_action,
):
    """Politician with term maps, context statements and pending actions.

    - Politician and position entities carry language-keyed term maps
    - Two context statements (birth date, position)
    - Two pending create actions with evidence on a source without language
      links (unknown-language evidence stays visible to everyone)
    """
    sample_politician.wikidata_entity.labels = {"en": "Test Politician"}
    sample_politician.wikidata_entity.descriptions = {"en": "American test politician"}
    sample_politician.wikidata_entity.aliases = {"en": ["John Doe"]}
    sample_position.wikidata_entity.labels = {"en": "Test Position"}

    create_statement(sample_politician, birth_date_statement("Q123456$birth-1"))
    create_statement(
        sample_politician,
        statement_document("Q123456$position-1", "P39", sample_position.wikidata_id),
    )

    create_action(
        sample_politician,
        birth_date_fact(),
        sources=[sample_source],
        supporting_quotes=["Born on January 15, 1970"],
    )
    create_action(
        sample_politician,
        proposal_fact(
            "P39",
            sample_position.wikidata_id,
            qualifiers=[
                {
                    "property": {"id": "P580", "data_type": "time"},
                    "value": {
                        "type": "value",
                        "content": {"time": "+2020-01-01T00:00:00Z", "precision": 11},
                    },
                }
            ],
        ),
        sources=[sample_source],
        supporting_quotes=["Served as Mayor from 2020 to 2024"],
    )
    db_session.flush()
    return sample_politician


class TestClaimPoliticianEndpoint:
    """Test the POST /politicians/claim endpoint."""

    def test_returns_next_politician_qid(
        self, client, mock_auth, politician_with_pending_actions
    ):
        """Test that endpoint returns the next politician with pending actions."""
        response = client.post("/politicians/claim?languages=Q1860", headers=mock_auth)

        assert response.status_code == 200
        data = response.json()

        assert data == {"wikidata_id": "Q123456"}

    def test_returns_null_when_no_politicians(self, client, mock_auth):
        """Test that endpoint returns null when no politicians available."""
        response = client.post("/politicians/claim?languages=Q1860", headers=mock_auth)

        assert response.status_code == 200
        data = response.json()

        assert data == {"wikidata_id": None}

    def test_languages_are_required(self, client, mock_auth):
        response = client.post("/politicians/claim", headers=mock_auth)
        assert response.status_code == 422

    def test_requires_authentication(self, client):
        """Test that endpoint requires authentication."""
        response = client.post("/politicians/claim")
        assert response.status_code == 401

    def test_country_filter_requires_matching_citizenship_statement(
        self,
        client,
        mock_auth,
        sample_politician,
        sample_country,
        sample_germany_country,
        create_statement,
        create_action,
    ):
        create_action(sample_politician, birth_date_fact())
        claim_url = "/politicians/claim?languages=Q1860"
        us = f"{claim_url}&countries={sample_country.wikidata_id}"
        germany = f"{claim_url}&countries={sample_germany_country.wikidata_id}"

        response = client.post(us, headers=mock_auth)
        assert response.status_code == 200
        assert response.json() == {"wikidata_id": None}

        create_statement(
            sample_politician,
            statement_document("Q123456$citizen-1", "P27", sample_country.wikidata_id),
        )

        # Check the mismatch before the successful request reserves the action.
        response = client.post(germany, headers=mock_auth)
        assert response.status_code == 200
        assert response.json() == {"wikidata_id": None}

        response = client.post(us, headers=mock_auth)
        assert response.status_code == 200
        assert response.json() == {"wikidata_id": sample_politician.wikidata_id}

    def test_second_request_does_not_reserve_own_live_claim(
        self, client, mock_auth, politician_with_pending_actions
    ):
        first = client.post("/politicians/claim?languages=Q1860", headers=mock_auth)
        second = client.post("/politicians/claim?languages=Q1860", headers=mock_auth)
        assert first.json()["wikidata_id"] == "Q123456"
        assert second.json()["wikidata_id"] is None

    @pytest.mark.asyncio
    async def test_pool_hit_only_enriches_when_floor_is_empty(self):
        user = Mock(user_id="user")
        with (
            patch("poliloom.api.politicians.claim_next", return_value="Q1"),
            patch("poliloom.api.politicians.count_serveable", return_value=1),
            patch("poliloom.api.politicians.asyncio.create_task") as create_task,
        ):
            response = await claim_politician(
                languages=["Q1860"], countries=[], db=Mock(), current_user=user
            )
        assert response.wikidata_id == "Q1"
        create_task.assert_not_called()

    @pytest.mark.asyncio
    async def test_last_pool_candidate_starts_floor_prefetch(self):
        user = Mock(user_id="user")
        task = Mock()
        with (
            patch("poliloom.api.politicians.claim_next", return_value="Q1"),
            patch("poliloom.api.politicians.count_serveable", return_value=0),
            patch(
                "poliloom.api.politicians.asyncio.create_task", return_value=task
            ) as create_task,
        ):
            response = await claim_politician(
                languages=["Q1860"], countries=["Q30"], db=Mock(), current_user=user
            )
            create_task.call_args.args[0].close()
        assert response.wikidata_id == "Q1"
        create_task.assert_called_once()

    @pytest.mark.asyncio
    async def test_empty_pool_returns_politician_whose_sources_are_processing(self):
        user = Mock(user_id="user")
        scheduled = ScheduledEnrichment(
            politician_id="p1", wikidata_id="Q2", source_ids=["s1", "s2"]
        )
        with (
            patch("poliloom.api.politicians.claim_next", return_value=None),
            patch(
                "poliloom.api.politicians.schedule_enrichment", return_value=scheduled
            ) as schedule,
            patch("poliloom.api.politicians.asyncio.create_task") as create_task,
        ):
            response = await claim_politician(
                languages=["Q1860"], countries=["Q30"], db=Mock(), current_user=user
            )
            for call in create_task.call_args_list:
                call.args[0].close()

        assert response.wikidata_id == "Q2"
        schedule.assert_called_once_with(ANY, ["Q1860"], ["Q30"])
        create_task.assert_called_once()

    @pytest.mark.asyncio
    async def test_empty_pool_with_no_candidates_is_all_caught_up(self):
        user = Mock(user_id="user")
        with (
            patch("poliloom.api.politicians.claim_next", return_value=None),
            patch("poliloom.api.politicians.schedule_enrichment", return_value=None),
            patch("poliloom.api.politicians.asyncio.create_task") as create_task,
        ):
            response = await claim_politician(
                languages=["Q1860"], countries=[], db=Mock(), current_user=user
            )
        assert response.wikidata_id is None
        create_task.assert_not_called()


class TestGetPoliticianByQidEndpoint:
    """Test the GET /politicians/{qid} endpoint."""

    def test_returns_politician_with_terms_statements_and_actions(
        self, client, mock_auth, politician_with_pending_actions
    ):
        """Test fetching a politician by QID."""
        response = client.get("/politicians/Q123456?languages=Q1860", headers=mock_auth)

        assert response.status_code == 200
        data = response.json()

        assert data["wikidata_id"] == "Q123456"
        assert data["terms"] == {
            "labels": {"en": "Test Politician"},
            "descriptions": {"en": "American test politician"},
            "aliases": {"en": ["John Doe"]},
        }
        assert "name" not in data
        assert "properties" not in data
        assert len(data["statements"]) == 2
        assert len(data["actions"]) == 2

    def test_returns_404_for_unknown_qid(self, client, mock_auth):
        """Test that 404 is returned for unknown QID."""
        response = client.get(
            "/politicians/Q999999999?languages=Q1860", headers=mock_auth
        )
        assert response.status_code == 404

    def test_requires_authentication(self, client):
        """Test that endpoint requires authentication."""
        response = client.get("/politicians/Q123456")
        assert response.status_code == 401


class TestGetPoliticianStatements:
    """Statement (review context) shape in GET /politicians/{qid}."""

    def test_statement_entity_terms_joined_via_entity_id(
        self, client, mock_auth, politician_with_pending_actions, sample_position
    ):
        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        statements = {s["document"]["id"]: s for s in data["statements"]}

        # Date-valued statements have no value entity
        assert statements["Q123456$birth-1"]["entity_terms"] is None
        # Entity-valued statements join the value entity's term maps
        assert statements["Q123456$position-1"]["entity_terms"]["labels"] == {
            "en": "Test Position"
        }


class TestGetPoliticianActions:
    """Action (review queue) shape and visibility in GET /politicians/{qid}."""

    def test_action_response_shape(
        self, client, mock_auth, politician_with_pending_actions, sample_source
    ):
        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        actions = {a["after"]["property"]["id"]: a for a in data["actions"]}

        birth = actions["P569"]
        assert set(birth) == {
            "id",
            "target_wikidata_statement_id",
            "before",
            "after",
            "references_to_add",
            "group_key",
            "change",
            "entity_terms",
            "evidence",
        }
        assert birth["target_wikidata_statement_id"] is None
        assert birth["before"] is None
        assert birth["after"] == birth_date_fact()
        assert birth["references_to_add"] == []
        assert birth["group_key"]
        assert birth["change"] == "add"
        # Date-valued create actions have no value entity
        assert birth["entity_terms"] is None
        assert len(birth["evidence"]) == 1
        assert set(birth["evidence"][0]) == {"id", "source", "supporting_quotes"}
        assert birth["evidence"][0]["id"] == str(sample_source.id)
        assert birth["evidence"][0]["source"]["id"] == str(sample_source.id)
        assert birth["evidence"][0]["supporting_quotes"] == ["Born on January 15, 1970"]

    def test_action_entity_terms_joined_via_generated_entity_id(
        self, client, mock_auth, politician_with_pending_actions
    ):
        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        actions = {a["after"]["property"]["id"]: a for a in data["actions"]}

        position = actions["P39"]
        assert position["after"]["value"]["content"] == "Q30185"
        assert position["after"]["qualifiers"][0]["property"]["id"] == "P580"
        assert position["entity_terms"]["labels"] == {"en": "Test Position"}
        assert position["evidence"][0]["supporting_quotes"] == [
            "Served as Mayor from 2020 to 2024"
        ]

    def test_targeted_action_response_projects_before_and_keeps_qualifiers(
        self,
        client,
        mock_auth,
        sample_politician,
        create_statement,
        create_action,
    ):
        document = statement_document(
            "Q123456$birth-target",
            "P569",
            time_content("1970"),
            "time",
        )
        document["qualifiers"] = [
            {
                "property": {"id": "P585", "data_type": "time"},
                "value": {
                    "type": "value",
                    "content": time_content("1970"),
                },
            }
        ]
        statement = create_statement(sample_politician, document)
        after = proposal_fact(
            "P569",
            time_content("1970-01-16"),
            "time",
            qualifiers=document["qualifiers"],
        )
        action = create_action(
            sample_politician,
            after,
            target_wikidata_statement_id=statement.wikidata_statement_id,
            before=statement_fact(document),
        )

        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        response = next(a for a in data["actions"] if a["id"] == str(action.id))

        assert response["target_wikidata_statement_id"] == "Q123456$birth-target"
        assert response["before"] == statement_fact(document)
        assert response["after"] == after
        assert response["change"] == "refine"
        assert response["entity_terms"] is None

    def test_decided_actions_excluded(
        self,
        client,
        mock_auth,
        db_session,
        sample_politician,
        sample_source,
        create_action,
    ):
        accepted = create_action(
            sample_politician,
            birth_date_fact(),
            sources=[sample_source],
            is_accepted=True,
        )
        discarded = create_action(
            sample_politician,
            birth_date_fact(),
            sources=[sample_source],
            is_accepted=False,
        )
        pending = create_action(
            sample_politician,
            birth_date_fact(),
            sources=[sample_source],
        )

        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        action_ids = {a["id"] for a in data["actions"]}
        assert str(pending.id) in action_ids
        assert str(accepted.id) not in action_ids
        assert str(discarded.id) not in action_ids

    def test_skipped_actions_hidden_only_for_the_skipping_user(
        self,
        client,
        mock_auth,
        db_session,
        sample_politician,
        sample_source,
        create_action,
    ):
        skipped = create_action(
            sample_politician,
            birth_date_fact(),
            sources=[sample_source],
        )
        db_session.add(ActionSkip(user_id="12345", action_id=skipped.id))
        db_session.flush()

        response = client.get("/politicians/Q123456?languages=Q1860", headers=mock_auth)
        assert str(skipped.id) not in {a["id"] for a in response.json()["actions"]}

        from poliloom.api import app
        from poliloom.api.auth import User, get_current_user

        async def other_user():
            return User(user_id=67890, jwt_token="other-token")

        app.dependency_overrides[get_current_user] = other_user
        try:
            response = client.get(
                "/politicians/Q123456?languages=Q1860", headers=mock_auth
            )
            assert str(skipped.id) in {a["id"] for a in response.json()["actions"]}
        finally:
            app.dependency_overrides.pop(get_current_user, None)

    def test_language_visibility_filters_actions_by_evidence(
        self,
        client,
        mock_auth,
        db_session,
        sample_politician,
        sample_language,
        sample_german_language,
        create_source,
        create_action,
    ):
        english_page = create_source(
            url="https://en.wikipedia.org/test",
            url_hash="en123",
            languages=[sample_language],
        )
        german_page = create_source(
            url="https://de.wikipedia.org/test",
            url_hash="de123",
            languages=[sample_german_language],
        )
        english_action = create_action(
            sample_politician,
            birth_date_fact(),
            sources=[english_page],
        )
        german_action = create_action(
            sample_politician,
            birth_date_fact(),
            sources=[german_page],
        )
        evidenceless = create_action(sample_politician, birth_date_fact())

        english = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        ids = {a["id"] for a in english["actions"]}
        assert str(english_action.id) in ids
        assert str(german_action.id) not in ids
        # Evidenceless actions are visible regardless of language
        assert str(evidenceless.id) in ids

        german = client.get(
            "/politicians/Q123456?languages=Q188", headers=mock_auth
        ).json()
        ids = {a["id"] for a in german["actions"]}
        assert str(german_action.id) in ids
        assert str(english_action.id) not in ids
        assert str(evidenceless.id) in ids

    def test_claim_visibility_filters_actions(
        self,
        client,
        mock_auth,
        db_session,
        sample_politician,
        sample_source,
        create_action,
    ):
        from poliloom.review_queue import get_claim_ttl

        foreign_live = create_action(sample_politician, birth_date_fact())
        own = create_action(sample_politician, birth_date_fact())
        foreign_expired = create_action(sample_politician, birth_date_fact())
        db_session.add(
            ActionClaim(
                user_id="12345",
                action_id=foreign_live.id,
                released_at=datetime.now(UTC),
            )
        )
        db_session.add(ActionClaim(user_id="other", action_id=foreign_live.id))
        db_session.add(ActionClaim(user_id="12345", action_id=own.id))
        db_session.add(
            ActionClaim(
                user_id="other",
                action_id=foreign_expired.id,
                claimed_at=datetime.now(UTC) - get_claim_ttl() - timedelta(seconds=1),
            )
        )
        db_session.flush()

        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        ids = {a["id"] for a in data["actions"]}
        # Live foreign claims hide actions; own claims and expired claims don't
        assert str(foreign_live.id) not in ids
        assert {str(own.id), str(foreign_expired.id)} <= ids

        claims = (
            db_session.query(ActionClaim)
            .filter_by(action_id=foreign_expired.id)
            .order_by(ActionClaim.claimed_at)
            .all()
        )
        assert [claim.user_id for claim in claims] == ["other", "12345"]
        assert claims[0].released_at is not None
        assert claims[1].released_at is None

    def test_get_claims_all_visible_pending_actions(
        self, client, mock_auth, db_session, politician_with_pending_actions
    ):
        response = client.get("/politicians/Q123456?languages=Q1860", headers=mock_auth)
        assert response.status_code == 200

        claimed_ids = {
            claim.action_id
            for claim in db_session.query(ActionClaim).filter_by(user_id="12345")
        }
        action_ids = {action.id for action in politician_with_pending_actions.actions}
        assert claimed_ids == action_ids


class TestGetPoliticianSources:
    """Source filtering behavior retained by GET /politicians/{qid}."""

    def test_sources_filtered_by_language(
        self,
        client,
        mock_auth,
        db_session,
        sample_politician,
        sample_language,
        create_source,
    ):
        english = create_source(
            url="https://en.wikipedia.org/wiki/Test_Page",
            url_hash="en-page",
            languages=[sample_language],
        )
        languageless = create_source(url="https://example.com/test", url_hash="test123")
        sample_politician.sources.extend([english, languageless])
        db_session.flush()

        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        source_ids = {s["id"] for s in data["sources"]}
        assert source_ids == {str(english.id), str(languageless.id)}

        data = client.get(
            "/politicians/Q123456?languages=Q188", headers=mock_auth
        ).json()
        source_ids = {s["id"] for s in data["sources"]}
        assert source_ids == {str(languageless.id)}

    def test_language_less_sources_of_other_politicians_are_excluded(
        self,
        client,
        mock_auth,
        db_session,
        sample_politician,
        sample_language,
        create_source,
    ):
        own = create_source(
            url="https://en.wikipedia.org/wiki/Test_Page",
            url_hash="en-page",
            languages=[sample_language],
        )
        own_languageless = create_source(url="https://example.com/own", url_hash="own")
        sample_politician.sources.extend([own, own_languageless])

        other_politician = create_with_entity(
            Politician, db_session, "Q654321", make_terms("Other Politician")
        )
        other_languageless = create_source(
            url="https://example.com/other", url_hash="other"
        )
        other_politician.sources.append(other_languageless)
        db_session.flush()

        data = client.get(
            "/politicians/Q123456?languages=Q1860", headers=mock_auth
        ).json()
        source_ids = {s["id"] for s in data["sources"]}
        assert source_ids == {str(own.id), str(own_languageless.id)}


@pytest.mark.usefixtures("mock_find_similar")
@pytest.mark.parametrize("search", [False, True], ids=["get", "search"])
def test_action_evidence_groups_passages_by_source(
    client,
    mock_auth,
    db_session,
    sample_politician,
    sample_language,
    sample_german_language,
    create_source,
    create_action,
    search,
):
    english = create_source("https://en.example/test", languages=[sample_language])
    german = create_source(
        "https://de.example/test", languages=[sample_german_language]
    )
    english_quotes = [
        "Born on January 15, 1970",
        "His date of birth is 15 January 1970",
    ]
    german_quote = "Geboren am 15. Januar 1970"
    action = create_action(
        sample_politician,
        birth_date_fact(),
        sources=[english],
        supporting_quotes=english_quotes,
    )
    action.passages.append(
        Passage(
            politician_id=sample_politician.id,
            source_id=german.id,
            quotation=german_quote,
        )
    )
    db_session.flush()

    path = (
        "/politicians/search?q=Test%20Politician"
        if search
        else "/politicians/Q123456?languages=Q1860"
    )
    response = client.get(path, headers=mock_auth)

    assert response.status_code == 200
    politician = response.json()[0] if search else response.json()
    [returned_action] = politician["actions"]
    evidence = returned_action["evidence"]
    assert len(evidence) == 2
    by_id = {entry["id"]: entry for entry in evidence}
    for source, language, quotes in [
        (english, sample_language, english_quotes),
        (german, sample_german_language, [german_quote]),
    ]:
        entry = by_id[str(source.id)]
        assert entry["source"]["id"] == str(source.id)
        assert entry["source"]["language_qids"] == [language.wikidata_id]
        assert sorted(entry["supporting_quotes"]) == sorted(quotes)


@pytest.mark.usefixtures("mock_find_similar")
class TestSearchPoliticiansEndpoint:
    """Test the GET /politicians/search endpoint."""

    def test_search_returns_terms_statements_and_actions(
        self,
        client,
        mock_auth,
        db_session,
        sample_source,
        create_statement,
        create_action,
    ):
        """Test searching politicians by label."""
        politician = create_with_entity(
            Politician,
            db_session,
            "Q999888",
            make_terms("Unique Search Test Name"),
        )
        db_session.add(politician)
        db_session.flush()

        create_statement(politician, birth_date_statement("Q999888$birth-1"))
        pending = create_action(
            politician,
            birth_date_fact(),
            sources=[sample_source],
        )
        decided = create_action(
            politician,
            birth_date_fact(),
            is_accepted=True,
        )
        db_session.flush()

        response = client.get(
            "/politicians/search?q=Unique%20Search%20Test", headers=mock_auth
        )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) >= 1

        entry = next(p for p in data if p["wikidata_id"] == "Q999888")
        assert entry["terms"]["labels"] == {"en": "Unique Search Test Name"}
        assert [s["document"]["id"] for s in entry["statements"]] == ["Q999888$birth-1"]
        action_ids = {a["id"] for a in entry["actions"]}
        assert str(pending.id) in action_ids
        assert str(decided.id) not in action_ids
        evidence = next(a for a in entry["actions"] if a["id"] == str(pending.id))[
            "evidence"
        ]
        assert evidence[0]["source"]["id"] == str(sample_source.id)

    def test_search_does_not_claim_or_schedule_enrichment(self, client, mock_auth):
        with (
            patch("poliloom.api.politicians.claim_next") as claim,
            patch("poliloom.api.politicians.schedule_enrichment") as schedule,
        ):
            response = client.get("/politicians/search?q=test", headers=mock_auth)

        assert response.status_code == 200
        claim.assert_not_called()
        schedule.assert_not_called()

    def test_search_requires_query(self, client, mock_auth):
        """Test that search endpoint requires a query parameter."""
        response = client.get("/politicians/search", headers=mock_auth)
        assert response.status_code == 422  # Validation error

    def test_search_requires_authentication(self, client):
        """Test that search endpoint requires authentication."""
        response = client.get("/politicians/search?q=test")
        assert response.status_code == 401
