"""Review decisions and skips for PATCH /politicians/{qid}/actions."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import select

from poliloom.models import Action, ActionClaim, ActionSkip, Politician
from poliloom.sse import DecisionCountEvent
from poliloom.wikidata.date import WikidataDate

from ..conftest import create_with_entity, make_terms


def birth_date(year="1970"):
    return {
        "property": {"id": "P569"},
        "value": {
            "type": "value",
            "content": WikidataDate.from_date_string(year).to_rest_time_content(),
        },
        "qualifiers": [],
    }


def cite(url):
    return [
        {
            "parts": [
                {"property": {"id": "P854"}, "value": {"type": "value", "content": url}}
            ]
        }
    ]


def decision(action, accept=True):
    return {"id": str(action.id), "is_accepted": accept}


@pytest.fixture
def create_action(db_session, sample_politician):
    def create(**fields):
        action = Action(
            **{
                "action_key": uuid4().hex,
                "subject_id": sample_politician.wikidata_id,
                "after": birth_date(),
                **fields,
            }
        )
        db_session.add(action)
        db_session.flush()
        return action

    return create


def submit(client, auth, actions, skips=None, qid="Q123456"):
    body = {"actions": actions}
    if skips is not None:
        body["skips"] = [str(action.id) for action in skips]
    return client.patch(f"/politicians/{qid}/actions", json=body, headers=auth)


@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_accept_commits_decision_and_applies_stored_proposal(
    apply, client, mock_auth, db_session, create_action
):
    before = birth_date()
    after = birth_date("1970-01-15")
    references = cite("https://example.com/bio")
    action = create_action(
        target_wikidata_statement_id="Q123456$birth",
        before=before,
        after=after,
        references_to_add=references,
    )

    async def check_decision(db, group, jwt_token):
        assert group == [action]
        assert action.is_accepted is True
        assert action.decided_by_user_id == "12345"
        assert action.decided_at is not None
        assert jwt_token == "mock_jwt_token_for_testing"
        assert action.target_wikidata_statement_id == "Q123456$birth"
        assert (action.before, action.after, action.references_to_add) == (
            before,
            after,
            references,
        )
        return True

    apply.side_effect = check_decision
    response = submit(client, mock_auth, [decision(action)])

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["errors"] == []
    apply.assert_awaited_once()
    db_session.refresh(action)
    assert action.is_accepted is True


@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_groups_only_approved_equivalent_proposals(
    apply, client, mock_auth, db_session, create_action
):
    apply.return_value = True
    first = create_action(references_to_add=cite("https://example.com/first"))
    second = create_action(references_to_add=cite("https://example.com/second"))
    discarded = create_action(references_to_add=cite("https://example.com/discarded"))
    skipped = create_action(after=birth_date("1972"))
    create_action(references_to_add=cite("https://example.com/other"))
    different = create_action(after=birth_date("1971"))

    response = submit(
        client,
        mock_auth,
        [
            decision(first),
            decision(second),
            decision(discarded, False),
            decision(different),
        ],
        skips=[skipped],
    )

    assert response.json()["errors"] == []
    assert [
        {action.id for action in call.args[1]} for call in apply.await_args_list
    ] == [{first.id, second.id}, {different.id}]
    db_session.refresh(discarded)
    db_session.refresh(skipped)
    assert discarded.is_accepted is False
    assert discarded.decided_at is not None
    assert discarded.applied_at is None
    assert skipped.is_accepted is None
    assert (
        db_session.query(ActionSkip)
        .filter_by(user_id="12345", action_id=skipped.id)
        .count()
        == 1
    )


@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_rejection_does_not_retire_equivalent_pending_creates(
    apply, client, mock_auth, db_session, create_action
):
    rejected = create_action()
    sibling = create_action()

    result = submit(client, mock_auth, [decision(rejected, False)]).json()

    assert result["success"] is True
    apply.assert_not_awaited()
    db_session.refresh(rejected)
    db_session.refresh(sibling)
    assert rejected.is_accepted is False
    assert sibling.is_accepted is None


@pytest.mark.parametrize("failure", [False, ValueError("Wikidata API error")])
@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_apply_failure_does_not_change_successful_decision_response(
    apply, failure, client, mock_auth, db_session, create_action
):
    if isinstance(failure, Exception):
        apply.side_effect = failure
    else:
        apply.return_value = failure
    action = create_action()

    response = submit(client, mock_auth, [decision(action)])

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "message": "Recorded 1 decisions or skips",
        "errors": [],
    }
    apply.assert_awaited_once()
    db_session.refresh(action)
    assert action.is_accepted is True
    assert action.applied_at is action.applied_wikidata_statement_id is None


@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_first_decision_wins_even_after_another_reviewer_claims_the_action(
    apply, client, mock_auth, db_session, create_action
):
    action = create_action()
    expired_at = datetime.now(UTC) - timedelta(days=1)
    original = ActionClaim(action_id=action.id, user_id="12345", claimed_at=expired_at)
    current = ActionClaim(action_id=action.id, user_id="999")
    db_session.add_all([original, current])
    db_session.flush()

    first = submit(client, mock_auth, [decision(action, False)]).json()
    assert first["success"] is True
    assert original.claimed_at == expired_at

    second = submit(client, mock_auth, [decision(action)]).json()
    assert second["errors"] == [f"Action {action.id} is not pending"]
    assert action.is_accepted is False
    assert action.decided_by_user_id == "12345"
    apply.assert_not_awaited()


@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_batch_decides_once_before_processing_skips(
    apply, client, mock_auth, db_session, create_action
):
    first, second, third = (create_action() for _ in range(3))
    result = submit(
        client,
        mock_auth,
        [decision(first, False), decision(first)],
        skips=[first, second, second, third],
    ).json()

    assert result["errors"] == [f"Action {first.id} is not pending"] * 2
    assert first.is_accepted is False
    apply.assert_not_awaited()
    assert set(db_session.scalars(select(ActionSkip.action_id))) == {
        second.id,
        third.id,
    }


@pytest.mark.parametrize("skip", [False, True])
@pytest.mark.parametrize("invalid", ["decided", "other politician"])
def test_existing_actions_must_be_pending_and_belong_to_this_politician(
    skip, invalid, client, mock_auth, db_session, create_action
):
    if invalid == "decided":
        action = create_action(is_accepted=False)
        reason = "is not pending"
    else:
        other = create_with_entity(
            Politician, db_session, "Q777777", make_terms("Other Politician")
        )
        db_session.flush()
        action = create_action(subject_id=other.wikidata_id)
        reason = "does not belong to politician Q123456"

    result = submit(
        client,
        mock_auth,
        [] if skip else [decision(action)],
        skips=[action] if skip else None,
    ).json()

    assert result["success"] is False
    assert result["errors"] == [f"Action {action.id} {reason}"]
    assert db_session.query(ActionSkip).count() == 0
    db_session.refresh(action)
    assert action.is_accepted is (False if invalid == "decided" else None)


@patch("poliloom.sse.EventBus.notify")
@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_missing_actions_are_ignored_in_decisions_and_skips(
    apply, notify, client, mock_auth, db_session, create_action
):
    apply.return_value = True
    missing_decision = Action(id=uuid4())
    missing_skip = Action(id=uuid4())
    accepted = create_action()

    for _ in range(2):
        result = submit(
            client, mock_auth, [decision(missing_decision)], skips=[missing_skip]
        ).json()
        assert result == {
            "success": True,
            "message": "Recorded 0 decisions or skips",
            "errors": [],
        }
    apply.assert_not_awaited()
    notify.assert_not_called()

    result = submit(
        client,
        mock_auth,
        [decision(missing_decision), decision(accepted)],
        skips=[missing_skip],
    ).json()
    assert result == {
        "success": True,
        "message": "Recorded 1 decisions or skips",
        "errors": [],
    }
    db_session.refresh(accepted)
    assert accepted.is_accepted is True
    assert db_session.query(ActionSkip).count() == 0
    apply.assert_awaited_once()
    assert apply.await_args.args[1] == [accepted]
    notify.assert_called_once()
    assert notify.call_args.args[0] == DecisionCountEvent(total=1)


@patch("poliloom.sse.EventBus.notify")
def test_skip_is_undecided_idempotent_and_does_not_broadcast(
    notify, client, mock_auth, db_session, create_action
):
    action = create_action()

    for _ in range(2):
        result = submit(client, mock_auth, [], skips=[action]).json()
        assert result["success"] is True
        assert result["errors"] == []

    assert (
        db_session.query(ActionSkip)
        .filter_by(user_id="12345", action_id=action.id)
        .count()
        == 1
    )
    db_session.refresh(action)
    assert action.is_accepted is action.decided_by_user_id is action.decided_at is None
    notify.assert_not_called()


@patch("poliloom.sse.EventBus.notify")
@patch("poliloom.api.politicians.apply_action_group", new_callable=AsyncMock)
def test_broadcasts_decision_count_after_partial_success(
    apply, notify, client, mock_auth, db_session, create_action
):
    apply.return_value = True
    invalid = create_action(is_accepted=False)
    accepted = create_action()

    result = submit(client, mock_auth, [decision(accepted), decision(invalid)]).json()

    assert result["success"] is False
    assert result["errors"] == [f"Action {invalid.id} is not pending"]
    db_session.refresh(accepted)
    db_session.refresh(invalid)
    assert accepted.is_accepted is True
    assert invalid.is_accepted is False
    notify.assert_called_once()
    assert notify.call_args.args[0] == DecisionCountEvent(total=2)


@pytest.mark.parametrize(
    "patch_body",
    [
        {"is_accepted": True},
        {"id": None, "is_accepted": True},
        {"is_accepted": None},
        {"after": {"rank": "deprecated"}},
        {"kind": "EDIT_STATEMENT", "payload": {"patch": []}},
        {"references_to_add": []},
    ],
)
def test_decisions_require_id_and_decision_and_cannot_replace_proposals(
    patch_body, client, mock_auth, db_session, create_action
):
    action = create_action(references_to_add=cite("https://example.com/bio"))
    body = {"id": str(action.id), **patch_body}
    if patch_body == {"is_accepted": True}:
        del body["id"]

    response = submit(client, mock_auth, [body])

    assert response.status_code == 422
    db_session.refresh(action)
    assert action.is_accepted is None
    assert action.after == birth_date()
    assert action.references_to_add == cite("https://example.com/bio")


def test_empty_request_is_noop(client, mock_auth, sample_politician):
    response = submit(client, mock_auth, [])
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["errors"] == []


def test_nonexistent_politician_returns_404(client, mock_auth):
    assert submit(client, mock_auth, [], qid="Q999999").status_code == 404


def test_requires_authentication(client):
    assert submit(client, None, []).status_code == 401
