"""Tests for applying accepted statement proposals via the Wikibase REST API."""

import asyncio
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx2
import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from poliloom import USER_AGENT
from poliloom.models import (
    Action,
    ActionClaim,
    ActionEvidence,
    ActionSkip,
    Passage,
    Politician,
    Statement,
    WikidataEntity,
)
from poliloom.proposals import statement_fact
from poliloom.wikidata.execution import (
    WIKIDATA_API_ROOT,
    apply_action_group,
    group_actions,
)

from .conftest import create_with_entity, make_passage, make_terms

CALENDAR_MODEL = "http://www.wikidata.org/entity/Q1985727"


def time_content(time, precision):
    return {
        "time": time,
        "precision": precision,
        "calendarmodel": CALENDAR_MODEL,
    }


def time_value(time, precision):
    return {"type": "value", "content": time_content(time, precision)}


def time_qualifier(property_id, time, precision):
    return {
        "property": {"id": property_id, "data_type": "time"},
        "value": time_value(time, precision),
    }


def statement_document(
    statement_id="Q123456$aaaaaaa1-b2c3-4d5e-6f70-809000000000",
    property_id="P569",
    value=None,
    qualifiers=None,
    references=None,
    rank="normal",
):
    return {
        "id": statement_id,
        "rank": rank,
        "property": {"id": property_id, "data_type": "time"},
        "value": value or time_value("+1950-01-01T00:00:00Z", 9),
        "qualifiers": qualifiers or [],
        "references": references or [],
    }


def position_document(
    statement_id="Q123456$bbbbbbb1-b2c3-4d5e-6f70-809000000000",
    qualifiers=None,
    references=None,
    rank="normal",
):
    return {
        "id": statement_id,
        "rank": rank,
        "property": {"id": "P39", "data_type": "wikibase-item"},
        "value": {"type": "value", "content": "Q30185"},
        "qualifiers": qualifiers or [],
        "references": references or [],
    }


def url_reference(url):
    return {
        "parts": [
            {
                "property": {"id": "P854", "data_type": "url"},
                "value": {"type": "value", "content": url},
            }
        ]
    }


def wikimedia_import_reference():
    return {
        "parts": [
            {
                "property": {"id": "P143", "data_type": "wikibase-item"},
                "value": {"type": "value", "content": "Q123"},
            }
        ]
    }


def response(status_code, body=None):
    return httpx2.Response(status_code, json=body)


def userinfo_response(**overrides):
    user = {
        "id": 42,
        "name": "private-user",
        "centralids": {"CentralAuth": 987654321},
        "attachedlocal": {"CentralAuth": True},
        "rights": ["edit", "skipcaptcha"],
        **overrides,
    }
    return response(200, {"query": {"userinfo": user}})


@contextmanager
def mock_api_response(*responses):
    """Patch the execution module's HTTP client with canned responses."""
    with patch("poliloom.wikidata.execution.httpx2.AsyncClient") as mock_client:
        client = mock_client.return_value.__aenter__.return_value
        if len(responses) == 1 and not isinstance(responses[0], BaseException):
            client.request = AsyncMock(return_value=responses[0])
        else:
            client.request = AsyncMock(side_effect=list(responses))
        yield client


@pytest.fixture
def position_entity(db_session):
    """Create the WikidataEntity backing generated P39 statement entity IDs."""
    db_session.add(WikidataEntity(wikidata_id="Q30185"))
    db_session.flush()


@pytest.fixture
def cache_document(db_session, sample_politician):
    def _cache(document):
        db_session.add(
            Statement(subject_id=sample_politician.wikidata_id, document=document)
        )
        db_session.flush()
        return document

    return _cache


@pytest.fixture
def create_action(db_session, sample_politician):
    """Factory to create statement proposals, accepted by default."""

    def _create(
        after,
        *,
        before=None,
        target=None,
        references=None,
        is_accepted=True,
        politician=None,
    ):
        action = Action(
            action_key=uuid4().hex,
            subject_id=(politician or sample_politician).wikidata_id,
            target_wikidata_statement_id=target,
            before=before,
            after=after,
            references_to_add=references or [],
            is_accepted=is_accepted,
        )
        db_session.add(action)
        db_session.flush()
        return action

    return _create


def cached_statement(db_session, document):
    return db_session.scalar(
        select(Statement).where(Statement.wikidata_statement_id == document["id"])
    )


class TestGrouping:
    def test_equivalent_proposals_group_ignoring_references(self, create_action):
        after = statement_fact(statement_document())
        first = create_action(
            after, references=[url_reference("https://example.com/first")]
        )
        second = create_action(
            after, references=[url_reference("https://example.com/second")]
        )
        different = create_action(
            {
                **after,
                "value": time_value("+1950-05-15T00:00:00Z", 11),
            }
        )

        groups = group_actions([first, second, different])

        assert groups == [[first, second], [different]]

    def test_edits_must_share_a_target_and_reviewed_snapshot(self, create_action):
        before = statement_fact(statement_document())
        after = {**before, "value": time_value("+1950-05-15T00:00:00Z", 11)}
        refine = create_action(after, before=before, target="Q123456$birth")
        cite = create_action(before, before=before, target="Q123456$birth")
        other = create_action(after, before=before, target="Q123456$other")
        changed = create_action(after, before=after, target="Q123456$birth")

        assert group_actions([refine, other, cite, changed]) == [
            [refine, cite],
            [other],
            [changed],
        ]


class TestUntargetedProposal:
    async def test_posts_normal_statement_with_all_references(
        self, db_session, create_action
    ):
        after = statement_fact(statement_document())
        first_reference = url_reference("https://example.com/first")
        second_reference = url_reference("https://example.com/second")
        imported_reference = wikimedia_import_reference()
        action = create_action(
            after,
            references=[first_reference, imported_reference, first_reference],
        )
        other = create_action(after, references=[second_reference])
        created = statement_document(
            references=[first_reference, imported_reference, second_reference]
        )

        with mock_api_response(response(201, created)) as client:
            assert (
                await apply_action_group(db_session, [action, other], "test_jwt_token")
                is True
            )

        client.request.assert_awaited_once_with(
            "POST",
            f"{WIKIDATA_API_ROOT}/entities/items/Q123456/statements",
            json={
                "statement": {
                    "property": after["property"],
                    "value": after["value"],
                    "qualifiers": [],
                    "rank": "normal",
                    "references": [
                        first_reference,
                        imported_reference,
                        second_reference,
                    ],
                }
            },
            headers={
                "Authorization": "Bearer test_jwt_token",
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
            },
        )
        assert action.applied_at is not None
        assert action.applied_at == other.applied_at
        assert action.applied_wikidata_statement_id == created["id"]
        assert other.applied_wikidata_statement_id == created["id"]
        assert cached_statement(db_session, created).document == created

    async def test_success_retires_only_equivalent_pending_creates(
        self, db_session, create_action, sample_source, position_entity
    ):
        qualifiers = [
            time_qualifier("P580", "+1990-01-01T00:00:00Z", 9),
            time_qualifier("P582", "+2000-01-01T00:00:00Z", 9),
        ]
        approved_reference = url_reference("https://example.com/approved")
        created = position_document(
            qualifiers=qualifiers, references=[approved_reference]
        )
        after = statement_fact(created)
        approved = create_action(after, references=[approved_reference])
        sibling = create_action(
            {**after, "qualifiers": qualifiers[::-1]},
            references=[url_reference("https://example.com/unread")],
            is_accepted=None,
        )
        create_action(after, is_accepted=None)
        rejected = create_action(after, is_accepted=False)
        targeted = create_action(
            after, before=after, target="Q123456$existing", is_accepted=None
        )
        near_match = create_action(
            {**after, "qualifiers": qualifiers[:1]}, is_accepted=None
        )
        other = create_with_entity(Politician, db_session, "Q999999", make_terms())
        db_session.flush()
        other_politician_action = create_action(
            after, is_accepted=None, politician=other
        )
        passage = make_passage(
            subject_id=sibling.subject_id,
            source_id=sample_source.id,
            quotation="Held office from 1990 to 2000",
        )
        sibling.passages.append(passage)
        db_session.add_all(
            [
                ActionClaim(action_id=sibling.id, user_id="other-reviewer"),
                ActionSkip(action_id=sibling.id, user_id="skipper"),
                ActionSkip(action_id=near_match.id, user_id="skipper"),
            ]
        )

        with mock_api_response(response(201, created)) as client:
            assert await apply_action_group(db_session, [approved], "token") is True

        client.request.assert_awaited_once()
        assert client.request.await_args.kwargs["json"] == {
            "statement": {**after, "rank": "normal", "references": [approved_reference]}
        }
        assert set(db_session.scalars(select(Action.id))) == {
            approved.id,
            rejected.id,
            targeted.id,
            near_match.id,
            other_politician_action.id,
        }
        assert rejected.is_accepted is False
        assert rejected.applied_at is None
        assert list(db_session.scalars(select(ActionSkip.action_id))) == [near_match.id]
        assert db_session.scalar(select(ActionClaim.id)) is None
        assert db_session.scalar(select(ActionEvidence.action_id)) is None
        assert list(db_session.scalars(select(Passage))) == [passage]

    async def test_failed_create_does_not_retire_pending_sibling(
        self, db_session, create_action
    ):
        after = statement_fact(statement_document())
        approved = create_action(after)
        sibling = create_action(after, is_accepted=None)
        db_session.commit()

        with mock_api_response(response(400)) as client:
            assert await apply_action_group(db_session, [approved], "token") is False

        client.request.assert_awaited_once()
        db_session.refresh(sibling)
        assert sibling.is_accepted is None
        assert approved.is_accepted is True
        assert approved.applied_at is None

    async def test_permission_denied_logs_reason_for_group_without_sensitive_context(
        self, db_session, create_action, caplog
    ):
        actions = [
            create_action(statement_fact(statement_document())) for _ in range(2)
        ]
        db_session.commit()
        denied = response(
            403,
            {
                "code": "permission-denied",
                "message": "Access to resource is denied",
                "context": {
                    "denial_reason": "blocked-ip",
                    "denial_context": {"details": "private context"},
                },
            },
        )
        with mock_api_response(denied) as client:
            assert not await apply_action_group(db_session, actions, "secret-jwt")

        client.request.assert_awaited_once()
        client.get.assert_not_called()
        assert "Wikidata POST item=Q123456 property=P569" in caplog.text
        assert all(str(action.id) in caplog.text for action in actions)
        assert "rejected: HTTP 403" in caplog.text
        assert "permission-denied" in caplog.text
        assert "denial_reason='blocked-ip'" in caplog.text
        assert "Access to resource is denied" in caplog.text
        assert "private context" not in caplog.text
        assert "secret-jwt" not in caplog.text

    @pytest.mark.parametrize(
        "captcha_error, rights, expected",
        [
            ("missing-token", ["edit"], "edit=true skipcaptcha=false"),
            ("forceshowcaptcha", ["edit", "skipcaptcha"], "edit=true skipcaptcha=true"),
        ],
    )
    async def test_captcha_rejection_checks_write_bearer_without_retrying(
        self, db_session, create_action, caplog, captcha_error, rights, expected
    ):
        action = create_action(statement_fact(statement_document()))
        action.decided_by_user_id = "987654321"
        db_session.commit()
        request_id = "ea59c575-6522-4c26-adbd-70627e4ef216"
        rejected = httpx2.Response(
            403,
            headers={"x-request-id": request_id, "Set-Cookie": "private-cookie"},
            json={
                "code": "captcha-required",
                "message": "private challenge",
                "context": {
                    "captcha": {
                        "type": "hcaptcha",
                        "error": captcha_error,
                        "key": "private-key",
                    },
                    "denial_reason": "private details",
                },
            },
        )

        async def lookup(*args, **kwargs):
            assert not db_session.in_transaction()
            return userinfo_response(rights=[*rights, "private-right"])

        with mock_api_response(rejected) as client:
            client.get = AsyncMock(side_effect=lookup)
            assert not await apply_action_group(db_session, [action], "private-jwt")

        client.request.assert_awaited_once()
        client.get.assert_awaited_once()
        read = client.get.await_args
        assert read.args == ("https://www.wikidata.org/w/api.php",)
        assert read.kwargs["params"]["meta"] == "userinfo"
        assert read.kwargs["params"]["uiprop"] == "rights|centralids"
        assert read.kwargs["follow_redirects"] is False
        assert (
            read.kwargs["headers"]["Authorization"]
            == client.request.await_args.kwargs["headers"]["Authorization"]
            == "Bearer private-jwt"
        )
        assert "rejected: HTTP 403" in caplog.text
        assert f"request_id={request_id}" in caplog.text
        assert f"captcha_type=hcaptcha captcha_error={captcha_error}" in caplog.text
        assert f"identity_match=true {expected}" in caplog.text
        assert "private" not in caplog.text
        assert action.decided_by_user_id not in caplog.text
        assert action.is_accepted and action.applied_at is None

    @pytest.mark.parametrize(
        "lookup, match",
        [
            (httpx2.ReadTimeout("private timeout"), "unknown"),
            (response(503, {"message": "private error"}), "unknown"),
            (response(200, {"error": {"code": "private"}}), "unknown"),
            (userinfo_response(id=0, anon=True), "unknown"),
            (userinfo_response(centralids={"CentralAuth": 456}), "false"),
            (userinfo_response(attachedlocal={"CentralAuth": False}), "unknown"),
            (userinfo_response(rights="edit"), "true"),
        ],
    )
    async def test_incomplete_captcha_or_lookup_never_implies_missing_rights(
        self, db_session, create_action, caplog, lookup, match
    ):
        action = create_action(statement_fact(statement_document()))
        action.decided_by_user_id = "987654321"
        db_session.commit()
        rejected = httpx2.Response(
            403,
            headers={"X-Request-Id": "private-header"},
            json={
                "code": "captcha-required",
                "context": {"captcha": {"type": "private-type", "error": ["private"]}},
            },
        )
        with mock_api_response(rejected) as client:
            client.get = AsyncMock(side_effect=[lookup])
            assert not await apply_action_group(db_session, [action], "private-jwt")

        client.request.assert_awaited_once()
        client.get.assert_awaited_once()
        assert (
            "code='captcha-required' captcha_type=unknown captcha_error=unknown"
            in caplog.text
        )
        assert f"identity_match={match} edit=unknown skipcaptcha=unknown" in caplog.text
        assert "request_id=" not in caplog.text
        assert "private" not in caplog.text
        assert action.is_accepted and action.applied_at is None

    @pytest.mark.parametrize(
        "failure, diagnostic",
        [
            (
                httpx2.Response(403, text="<html>private</html>"),
                "rejected: HTTP 403 non-JSON",
            ),
            (
                response(403, {"errorKey": "rest-forbidden", "message": "private-jwt"}),
                "rest-forbidden",
            ),
            (
                response(
                    403,
                    {"messageTranslations": {"en": "Forbidden\nedit", "de": "private"}},
                ),
                r"Forbidden\nedit",
            ),
            (response(503, {"message": "Bearer private"}), "unconfirmed: HTTP 503"),
            (
                response(403, {"code": "captcha-required"}),
                "captcha_type=unknown captcha_error=unknown",
            ),
            (httpx2.Response(201, text="private"), "unconfirmed: HTTP 201"),
            (httpx2.ConnectError("private"), "not sent: ConnectError"),
        ],
    )
    async def test_create_failure_logs_only_safe_diagnostics(
        self, db_session, create_action, caplog, failure, diagnostic
    ):
        action = create_action(statement_fact(statement_document()))
        db_session.commit()
        with mock_api_response(failure) as client:
            assert not await apply_action_group(db_session, [action], "private-jwt")

        client.request.assert_awaited_once()
        assert diagnostic in caplog.text
        assert "private" not in caplog.text
        assert action.is_accepted and action.applied_at is None

    @pytest.mark.parametrize("matches", [1, 2])
    async def test_cached_matches_do_not_change_a_create_into_an_edit(
        self, db_session, create_action, cache_document, matches
    ):
        after = statement_fact(statement_document())
        for index in range(matches):
            cache_document(statement_document(f"Q123456$existing{index}"))
        created = statement_document("Q123456$created")
        action = create_action(after)

        with mock_api_response(response(201, created)) as client:
            assert await apply_action_group(db_session, [action], "token") is True

        client.request.assert_awaited_once()
        assert client.request.await_args.args == (
            "POST",
            f"{WIKIDATA_API_ROOT}/entities/items/Q123456/statements",
        )
        assert action.applied_wikidata_statement_id == created["id"]
        assert cached_statement(db_session, created).document == created


class TestTargetedProposal:
    async def test_target_prefix_can_be_lowercase(
        self, db_session, create_action, cache_document
    ):
        cached = cache_document(statement_document("q123456$legacy"))
        fact = statement_fact(cached)
        reference = url_reference("https://example.com/source")
        action = create_action(
            fact, before=fact, target=cached["id"], references=[reference]
        )
        updated = {**cached, "references": [reference]}

        with mock_api_response(response(200, updated)) as client:
            assert await apply_action_group(db_session, [action], "token") is True

        client.request.assert_awaited_once()
        assert client.request.await_args.args == (
            "PATCH",
            f"{WIKIDATA_API_ROOT}/statements/{cached['id']}",
        )
        assert action.applied_wikidata_statement_id == cached["id"]

    async def test_other_politicians_target_is_rejected_before_write(
        self, db_session, create_action
    ):
        fact = statement_fact(statement_document())
        action = create_action(fact, before=fact, target="Q888$birth")

        with (
            mock_api_response() as client,
            pytest.raises(ValueError, match="does not belong"),
        ):
            await apply_action_group(db_session, [action], "token")

        client.request.assert_not_awaited()
        assert action.applied_wikidata_statement_id is None

    @pytest.mark.parametrize("invalid", ["rank", "property", "two changes"])
    async def test_unsupported_proposal_is_rejected_before_write(
        self, db_session, create_action, invalid
    ):
        cached = statement_document(
            qualifiers=[time_qualifier("P580", "+1950-01-01T00:00:00Z", 9)]
        )
        before = statement_fact(cached)
        after = {**before, "value": time_value("+1950-05-15T00:00:00Z", 11)}
        if invalid == "rank":
            after["rank"] = "deprecated"
            error = "fact must have"
        elif invalid == "property":
            after["property"] = {"id": "P570"}
            error = "cannot change the statement property"
        else:
            after["qualifiers"] = []
            error = "Only one supported"
        action = create_action(after, before=before, target=cached["id"])

        with mock_api_response() as client, pytest.raises(ValueError, match=error):
            await apply_action_group(db_session, [action], "token")

        client.request.assert_not_awaited()

    async def test_citation_conflicts_when_cached_qualifier_multiplicity_changes(
        self, db_session, create_action, cache_document
    ):
        qualifier = {
            "property": {"id": "P1545"},
            "value": {"type": "value", "content": "1"},
        }
        cached = cache_document(statement_document(qualifiers=[qualifier, qualifier]))
        fact = {**statement_fact(cached), "qualifiers": [qualifier]}
        action = create_action(
            fact,
            before=fact,
            target=cached["id"],
            references=[url_reference("https://example.org")],
        )
        db_session.commit()

        with mock_api_response() as client:
            assert await apply_action_group(db_session, [action], "token") is False

        client.request.assert_not_awaited()
        assert action.applied_at is None

    async def test_missing_cached_target_is_a_conflict(self, db_session, create_action):
        fact = statement_fact(statement_document())
        action = create_action(
            fact,
            before=fact,
            target="Q123456$missing",
            references=[url_reference("https://example.com/source")],
        )
        db_session.commit()

        with mock_api_response() as client:
            assert await apply_action_group(db_session, [action], "token") is False

        client.request.assert_not_awaited()
        assert action.applied_at is None
        assert action.applied_wikidata_statement_id is None

    async def test_deprecated_cached_target_is_a_conflict(
        self, db_session, create_action, cache_document
    ):
        cached = cache_document(statement_document(rank="deprecated"))
        fact = statement_fact(cached)
        action = create_action(fact, before=fact, target=cached["id"])
        db_session.commit()

        with mock_api_response() as client:
            assert await apply_action_group(db_session, [action], "token") is False

        client.request.assert_not_awaited()
        assert action.applied_at is None

    @pytest.mark.parametrize("already_after", [False, True])
    async def test_changed_cached_fact_is_a_conflict_not_a_reinterpreted_proposal(
        self, db_session, create_action, cache_document, already_after
    ):
        before = statement_fact(statement_document())
        after = {**before, "value": time_value("+1950-05-15T00:00:00Z", 11)}
        cached = cache_document(
            statement_document(
                value=after["value"]
                if already_after
                else time_value("+1940-01-01T00:00:00Z", 9)
            )
        )
        action = create_action(after, before=before, target=cached["id"])
        db_session.commit()

        with mock_api_response() as client:
            assert await apply_action_group(db_session, [action], "token") is False

        client.request.assert_not_awaited()
        assert action.applied_at is None

    async def test_value_refinement_uses_cached_metadata_for_guards(
        self, db_session, create_action, cache_document
    ):
        existing_reference = url_reference("https://example.com/existing")
        new_reference = url_reference("https://example.com/new")
        cached = cache_document(
            statement_document(
                rank="preferred",
                qualifiers=[time_qualifier("P580", "+1950-01-01T00:00:00Z", 9)],
                references=[existing_reference],
            )
        )
        before = statement_fact(cached)
        after = {**before, "value": time_value("+1950-05-15T00:00:00Z", 11)}
        updated = {
            **cached,
            "value": after["value"],
            "references": [existing_reference, new_reference],
        }
        action = create_action(
            after,
            before=before,
            target=cached["id"],
            references=[
                url_reference("https://example.com/existing"),
                new_reference,
                wikimedia_import_reference(),
            ],
        )

        with mock_api_response(response(200, updated)) as client:
            assert await apply_action_group(db_session, [action], "token") is True

        client.request.assert_awaited_once_with(
            "PATCH",
            f"{WIKIDATA_API_ROOT}/statements/{cached['id']}",
            json={
                "patch": [
                    {"op": "test", "path": "/property", "value": cached["property"]},
                    {"op": "test", "path": "/value", "value": cached["value"]},
                    {
                        "op": "test",
                        "path": "/qualifiers",
                        "value": cached["qualifiers"],
                    },
                    {"op": "test", "path": "/rank", "value": "preferred"},
                    {"op": "replace", "path": "/value", "value": after["value"]},
                    {
                        "op": "test",
                        "path": "/references",
                        "value": [existing_reference],
                    },
                    {"op": "add", "path": "/references/-", "value": new_reference},
                ]
            },
            headers={
                "Authorization": "Bearer token",
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json-patch+json",
            },
        )
        assert action.applied_at is not None
        assert action.applied_wikidata_statement_id == cached["id"]
        assert cached_statement(db_session, updated).document == updated

    async def test_approved_term_dates_share_one_guarded_patch(
        self, db_session, create_action, cache_document, position_entity
    ):
        cached = cache_document(position_document())
        before = statement_fact(cached)
        start = time_qualifier("P580", "+2004-00-00T00:00:00Z", 9)
        end = time_qualifier("P582", "+2008-00-00T00:00:00Z", 9)
        first = url_reference("https://example.com/first")
        second = url_reference("https://example.com/second")
        actions = [
            create_action(
                {**before, "qualifiers": [qualifier]},
                before=before,
                target=cached["id"],
                references=[reference],
            )
            for qualifier, reference in [(start, first), (end, first), (start, second)]
        ]
        updated = {**cached, "qualifiers": [start, end], "references": [first, second]}

        (group,) = group_actions(actions)
        with mock_api_response(response(200, updated)) as client:
            assert await apply_action_group(db_session, group, "token")

        client.request.assert_awaited_once()
        assert client.request.await_args.args == (
            "PATCH",
            f"{WIKIDATA_API_ROOT}/statements/{cached['id']}",
        )
        assert client.request.await_args.kwargs["json"]["patch"] == [
            {"op": "test", "path": "/property", "value": cached["property"]},
            {"op": "test", "path": "/value", "value": cached["value"]},
            {"op": "test", "path": "/qualifiers", "value": []},
            {"op": "test", "path": "/rank", "value": cached["rank"]},
            {"op": "add", "path": "/qualifiers/-", "value": start},
            {"op": "add", "path": "/qualifiers/-", "value": end},
            {"op": "test", "path": "/references", "value": []},
            {"op": "add", "path": "/references/-", "value": first},
            {"op": "add", "path": "/references/-", "value": second},
        ]
        assert cached_statement(db_session, cached).document == updated
        assert all(action.applied_at is not None for action in actions)
        assert all(
            action.applied_wikidata_statement_id == cached["id"] for action in actions
        )

    @pytest.mark.parametrize("other_property", ["P580", "P582"])
    async def test_conflicting_dates_leave_all_approvals_unapplied(
        self, db_session, create_action, cache_document, position_entity, other_property
    ):
        cached = cache_document(position_document())
        before = statement_fact(cached)
        actions = [
            create_action(
                {**before, "qualifiers": [qualifier]},
                before=before,
                target=cached["id"],
            )
            for qualifier in [
                time_qualifier("P580", "+2008-00-00T00:00:00Z", 9),
                time_qualifier(other_property, "+2004-00-00T00:00:00Z", 9),
            ]
        ]
        db_session.commit()

        (group,) = group_actions(actions)
        with mock_api_response() as client:
            assert not await apply_action_group(db_session, group, "token")

        client.request.assert_not_awaited()
        assert all(
            action.is_accepted and action.applied_at is None for action in actions
        )

    async def test_qualifier_replacement_uses_cached_index(
        self,
        db_session,
        create_action,
        cache_document,
        position_entity,
    ):
        old_start = time_qualifier("P580", "+1950-01-01T00:00:00Z", 9)
        new_start = time_qualifier("P580", "+1950-05-15T00:00:00Z", 11)
        end = time_qualifier("P582", "+1951-01-01T00:00:00Z", 9)
        cached = cache_document(position_document(qualifiers=[end, old_start]))
        before = statement_fact(position_document(qualifiers=[old_start, end]))
        after = statement_fact(position_document(qualifiers=[new_start, end]))
        updated = {**cached, "qualifiers": [end, new_start]}
        action = create_action(after, before=before, target=cached["id"])

        with mock_api_response(response(200, updated)) as client:
            assert await apply_action_group(db_session, [action], "token") is True

        client.request.assert_awaited_once()
        assert client.request.await_args.kwargs["json"]["patch"] == [
            {"op": "test", "path": "/property", "value": cached["property"]},
            {"op": "test", "path": "/value", "value": cached["value"]},
            {"op": "test", "path": "/qualifiers", "value": cached["qualifiers"]},
            {"op": "test", "path": "/rank", "value": cached["rank"]},
            {"op": "replace", "path": "/qualifiers/1", "value": new_start},
        ]
        assert cached_statement(db_session, updated).document == updated

    async def test_qualifier_append_uses_cached_fact_guards(
        self,
        db_session,
        create_action,
        cache_document,
        position_entity,
    ):
        start = time_qualifier("P580", "+1950-01-01T00:00:00Z", 9)
        end = time_qualifier("P582", "+1951-01-01T00:00:00Z", 9)
        cached = cache_document(position_document(qualifiers=[start]))
        before = statement_fact(cached)
        after = statement_fact(position_document(qualifiers=[start, end]))
        updated = {**cached, "qualifiers": [start, end]}
        action = create_action(after, before=before, target=cached["id"])

        with mock_api_response(response(200, updated)) as client:
            assert await apply_action_group(db_session, [action], "token") is True

        client.request.assert_awaited_once()
        assert client.request.await_args.kwargs["json"]["patch"] == [
            {"op": "test", "path": "/property", "value": cached["property"]},
            {"op": "test", "path": "/value", "value": cached["value"]},
            {"op": "test", "path": "/qualifiers", "value": cached["qualifiers"]},
            {"op": "test", "path": "/rank", "value": cached["rank"]},
            {"op": "add", "path": "/qualifiers/-", "value": end},
        ]

    async def test_citation_groups_add_only_missing_eligible_references(
        self, db_session, create_action, cache_document
    ):
        existing_reference = url_reference("https://example.com/existing")
        first_reference = url_reference("https://example.com/first")
        second_reference = url_reference("https://example.com/second")
        cached = cache_document(statement_document(references=[existing_reference]))
        fact = statement_fact(cached)
        updated = {
            **cached,
            "references": [existing_reference, first_reference, second_reference],
        }
        first = create_action(
            fact,
            before=fact,
            target=cached["id"],
            references=[
                existing_reference,
                first_reference,
                wikimedia_import_reference(),
            ],
        )
        second = create_action(
            fact,
            before=fact,
            target=cached["id"],
            references=[first_reference, second_reference],
        )

        with mock_api_response(response(200, updated)) as client:
            assert (
                await apply_action_group(db_session, [first, second], "token") is True
            )

        client.request.assert_awaited_once()
        assert client.request.await_args.kwargs["json"]["patch"] == [
            {"op": "test", "path": "/property", "value": cached["property"]},
            {"op": "test", "path": "/value", "value": cached["value"]},
            {"op": "test", "path": "/qualifiers", "value": cached["qualifiers"]},
            {"op": "test", "path": "/rank", "value": cached["rank"]},
            {"op": "test", "path": "/references", "value": [existing_reference]},
            {"op": "add", "path": "/references/-", "value": first_reference},
            {"op": "add", "path": "/references/-", "value": second_reference},
        ]
        assert first.applied_at is not None
        assert first.applied_at == second.applied_at
        assert first.applied_wikidata_statement_id == cached["id"]
        assert second.applied_wikidata_statement_id == cached["id"]

    @pytest.mark.parametrize(
        "references",
        [
            [],
            [url_reference("https://example.com/existing")],
            [wikimedia_import_reference()],
        ],
    )
    async def test_citation_with_no_missing_cached_references_needs_no_write(
        self, db_session, create_action, cache_document, references
    ):
        cached = cache_document(
            statement_document(
                references=[url_reference("https://example.com/existing")]
            )
        )
        fact = statement_fact(cached)
        action = create_action(
            fact, before=fact, target=cached["id"], references=references
        )

        with mock_api_response() as client:
            assert await apply_action_group(db_session, [action], "token") is True

        client.request.assert_not_awaited()
        assert action.applied_at is not None
        assert action.applied_wikidata_statement_id == cached["id"]

    @pytest.mark.parametrize("status", [409, 404])
    async def test_patch_failure_leaves_cache_unchanged_without_retrying(
        self, db_session, create_action, cache_document, status, caplog
    ):
        cached = cache_document(statement_document())
        fact = statement_fact(cached)
        action = create_action(
            fact,
            before=fact,
            target=cached["id"],
            references=[url_reference("https://example.com/new")],
        )

        refinement = create_action(
            {**fact, "value": time_value("+1950-05-15T00:00:00Z", 11)},
            before=fact,
            target=cached["id"],
        )
        db_session.commit()

        rejected = response(status, {"code": "patch-test-failed"})
        with mock_api_response(rejected) as client:
            assert not await apply_action_group(
                db_session, [action, refinement], "token"
            )

        assert "Wikidata PATCH" in caplog.text
        assert cached["id"] in caplog.text
        assert f"rejected: HTTP {status}" in caplog.text
        assert "patch-test-failed" in caplog.text
        client.request.assert_awaited_once()
        assert client.request.await_args.args[0] == "PATCH"
        for approval in (action, refinement):
            assert approval.applied_at is None
            assert approval.applied_wikidata_statement_id is None
        assert cached_statement(db_session, cached).document == cached

    async def test_write_request_failure_leaves_approval_unapplied(
        self, db_session, create_action, cache_document, caplog
    ):
        cached = cache_document(statement_document())
        fact = statement_fact(cached)
        action = create_action(
            fact,
            before=fact,
            target=cached["id"],
            references=[url_reference("https://example.com/new")],
        )

        db_session.commit()

        with mock_api_response(httpx2.ReadTimeout("sensitive details")) as client:
            assert await apply_action_group(db_session, [action], "token") is False

        assert "unconfirmed: ReadTimeout" in caplog.text
        assert "sensitive details" not in caplog.text
        client.request.assert_awaited_once()
        assert client.request.await_args.args[0] == "PATCH"
        assert action.applied_at is None


class TestConcurrentAdds:
    async def test_separate_concurrent_create_groups_remain_creates(
        self, setup_test_database
    ):
        engine = setup_test_database
        qid = "Q987654"
        first_reference = url_reference("https://example.com/first")
        second_reference = url_reference("https://example.com/second")
        first_created = statement_document(f"{qid}$first", references=[first_reference])
        second_created = statement_document(
            f"{qid}$second", references=[second_reference]
        )
        after = statement_fact(statement_document())
        entered_post = asyncio.Event()
        release_post = asyncio.Event()

        with Session(engine) as seed:
            create_with_entity(Politician, seed, qid, make_terms())
            seed.flush()
            actions = [
                Action(
                    action_key=uuid4().hex,
                    subject_id=qid,
                    before=None,
                    after=after,
                    references_to_add=[reference],
                    is_accepted=True,
                )
                for reference in (first_reference, second_reference)
            ]
            seed.add_all(actions)
            seed.flush()
            first_id, second_id = [action.id for action in actions]
            seed.commit()

        async def respond(method, url, *, json, headers):
            assert method == "POST"
            if headers["Authorization"] == "Bearer first":
                entered_post.set()
                await release_post.wait()
                return response(201, first_created)
            return response(201, second_created)

        try:
            with (
                Session(engine) as first,
                Session(engine) as second,
                mock_api_response() as client,
            ):
                client.request.side_effect = respond
                async with asyncio.TaskGroup() as tasks:
                    first_write = tasks.create_task(
                        apply_action_group(
                            first, [first.get(Action, first_id)], "first"
                        )
                    )
                    await asyncio.wait_for(entered_post.wait(), timeout=5)
                    second_write = tasks.create_task(
                        apply_action_group(
                            second, [second.get(Action, second_id)], "second"
                        )
                    )
                    await asyncio.sleep(0)
                    assert client.request.await_count == 1
                    release_post.set()

                assert first_write.result() and second_write.result()
                assert client.request.await_count == 2
                for call, reference in zip(
                    client.request.await_args_list,
                    [first_reference, second_reference],
                    strict=True,
                ):
                    assert call.args == (
                        "POST",
                        f"{WIKIDATA_API_ROOT}/entities/items/{qid}/statements",
                    )
                    assert call.kwargs["json"] == {
                        "statement": {
                            "property": after["property"],
                            "value": after["value"],
                            "qualifiers": [],
                            "rank": "normal",
                            "references": [reference],
                        }
                    }
                documents = second.scalars(
                    select(Statement.document).where(Statement.subject_id == qid)
                ).all()
                assert sorted(documents, key=lambda document: document["id"]) == [
                    first_created,
                    second_created,
                ]
                assert (
                    first.get(Action, first_id).applied_wikidata_statement_id
                    == first_created["id"]
                )
                assert (
                    second.get(Action, second_id).applied_wikidata_statement_id
                    == second_created["id"]
                )
        finally:
            with Session(engine) as cleanup:
                cleanup.execute(
                    delete(WikidataEntity).where(WikidataEntity.wikidata_id == qid)
                )
                cleanup.commit()


async def test_removed_membership_blocks_approved_write(
    db_session, sample_politician, create_action
):
    action = create_action(statement_fact(statement_document()))
    db_session.delete(sample_politician)
    db_session.commit()
    with mock_api_response() as client:
        assert not await apply_action_group(db_session, [action], "token")
        client.request.assert_not_awaited()
    assert action.is_accepted and action.applied_at is None
