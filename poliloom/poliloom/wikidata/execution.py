"""Execute accepted statement proposals against the Wikibase REST API.

Create proposals are posted as new statements. Targeted proposals patch the
cached statement with guards for its complete fact, rank, and any references
being extended. Execution never rematches or changes the approved operation.
Equivalent approvals share one request and contribute their references to it.
"""

import asyncio
import logging
import os
from datetime import UTC, datetime

import httpx2
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..models import Action, Statement
from ..proposals import (
    Mutation,
    action_group_key,
    fact_key,
    proposal_mutation,
    qualifier_key,
    statement_fact,
    validate_proposal,
)
from .references import is_wikimedia_import, missing_references

logger = logging.getLogger(__name__)

WIKIDATA_API_ROOT = os.getenv(
    "WIKIDATA_API_ROOT", "https://www.wikidata.org/w/rest.php/wikibase/v1"
)
USER_AGENT = "PoliLoom API/0.1.0"


class _Conflict(Exception):
    """The cached statement no longer supports the approved proposal."""


class _ExecutionFailure(Exception):
    """The Wikidata API could not complete the approved proposal."""


def _failure_message(response: httpx2.Response) -> str:
    """Build the concise error message recorded on a failed API response."""
    message = f"Wikidata API returned HTTP {response.status_code}"
    if response.status_code == 409:
        try:
            code = response.json()["code"]
        except (ValueError, KeyError, TypeError):
            code = None
        if code:
            message += f" ({code})"
    return message


def group_actions(actions: list[Action]) -> list[list[Action]]:
    groups: dict[str, list[Action]] = {}
    for action in actions:
        groups.setdefault(action_group_key(action), []).append(action)
    return list(groups.values())


def _proposed_references(actions: list[Action]) -> list[dict]:
    return [reference for action in actions for reference in action.references_to_add]


def _headers(jwt_token: str, content_type: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {jwt_token}",
        "User-Agent": USER_AGENT,
        "Content-Type": content_type,
    }


def _fact_guards(document: dict) -> list[dict]:
    return [
        {"op": "test", "path": "/property", "value": document["property"]},
        {"op": "test", "path": "/value", "value": document["value"]},
        {"op": "test", "path": "/qualifiers", "value": document["qualifiers"]},
        {"op": "test", "path": "/rank", "value": document["rank"]},
    ]


def _mutation_operation(mutation: Mutation, document: dict) -> dict:
    match mutation.kind:
        case "value":
            return {"op": "replace", "path": "/value", "value": mutation.new}
        case "qualifier_append":
            return {"op": "add", "path": "/qualifiers/-", "value": mutation.new}
        case "qualifier_replace":
            old_key = qualifier_key(mutation.old)
            index = next(
                (
                    index
                    for index, qualifier in enumerate(document["qualifiers"])
                    if qualifier_key(qualifier) == old_key
                ),
                None,
            )
            if index is None:
                raise _Conflict(
                    f"Target statement {document['id']} no longer has the proposed qualifier"
                )
            return {
                "op": "replace",
                "path": f"/qualifiers/{index}",
                "value": mutation.new,
            }
    raise ValueError(f"Unsupported proposal mutation: {mutation.kind}")


def _cache_statement(db: Session, action: Action, document: dict) -> None:
    Statement.upsert_batch(
        db,
        [{"politician_id": action.politician_id, "document": document}],
    )


def _retire_pending_creates(db: Session, action: Action) -> None:
    """Remove equivalent pending creates without recording a review decision."""
    pending_creates = (
        Action.politician_id == action.politician_id,
        Action.is_accepted.is_(None),
        Action.target_wikidata_statement_id.is_(None),
        Action.after[("property", "id")].astext == action.after["property"]["id"],
    )
    proposal_key = fact_key(action.after)
    sibling_ids = [
        action_id
        for action_id, candidate_fact in db.execute(
            select(Action.id, Action.after).where(*pending_creates)
        )
        if fact_key(candidate_fact) == proposal_key
    ]
    if sibling_ids:
        db.execute(delete(Action).where(*pending_creates, Action.id.in_(sibling_ids)))


def _mark_satisfied(db: Session, actions: list[Action], statement_id: str) -> None:
    applied_at = datetime.now(UTC)
    for action in actions:
        action.applied_wikidata_statement_id = statement_id
        action.applied_at = applied_at
        action.error = None
    db.commit()


def _record_failure(db: Session, actions: list[Action], message: str) -> None:
    for action in actions:
        action.error = message
    db.commit()
    logger.warning(
        "Applying action group %s failed: %s", [a.id for a in actions], message
    )


async def _write(
    client: httpx2.AsyncClient,
    method: str,
    url: str,
    payload: dict,
    expected_status: int,
    jwt_token: str,
) -> dict:
    content_type = (
        "application/json-patch+json" if method == "PATCH" else "application/json"
    )
    try:
        response = await client.request(
            method,
            url,
            json=payload,
            headers=_headers(jwt_token, content_type),
        )
    except httpx2.RequestError as exc:
        raise _ExecutionFailure(f"Wikidata API request failed: {exc}") from exc
    if response.status_code != expected_status:
        raise _ExecutionFailure(_failure_message(response))
    return response.json()


async def _apply_untargeted(
    db: Session,
    actions: list[Action],
    jwt_token: str,
) -> bool:
    action = actions[0]
    statement = {
        "property": action.after["property"],
        "value": action.after["value"],
        "qualifiers": action.after["qualifiers"],
        "rank": "normal",
        "references": missing_references(_proposed_references(actions), []),
    }
    async with httpx2.AsyncClient(timeout=30.0) as client:
        document = await _write(
            client,
            "POST",
            f"{WIKIDATA_API_ROOT}/entities/items/"
            f"{action.politician.wikidata_id}/statements",
            {"statement": statement},
            201,
            jwt_token,
        )

    _cache_statement(db, action, document)
    _retire_pending_creates(db, action)
    _mark_satisfied(db, actions, document["id"])
    logger.info("Applied action group %s", [str(action.id) for action in actions])
    return True


async def _apply_targeted(
    db: Session,
    actions: list[Action],
    jwt_token: str,
) -> bool:
    action = actions[0]
    target_id = action.target_wikidata_statement_id
    target = db.scalar(
        select(Statement).where(
            Statement.politician_id == action.politician_id,
            Statement.wikidata_statement_id == target_id,
        )
    )
    if target is None:
        raise _Conflict(f"Target statement {target_id} is no longer cached")
    cached = target.document
    if cached["rank"] == "deprecated":
        raise _Conflict(f"Target statement {target_id} is deprecated")
    if fact_key(statement_fact(cached)) != fact_key(action.before):
        raise _Conflict(
            f"Target statement {target_id} no longer matches the proposed fact"
        )

    mutation = proposal_mutation(action.before, action.after)
    eligible_references = [
        reference
        for reference in _proposed_references(actions)
        if not is_wikimedia_import(reference)
    ]
    additions = missing_references(eligible_references, cached["references"])
    if mutation is None and not additions:
        _mark_satisfied(db, actions, target_id)
        return True

    patch = _fact_guards(cached)
    if mutation is not None:
        patch.append(_mutation_operation(mutation, cached))
    if additions:
        patch.extend(
            [
                {"op": "test", "path": "/references", "value": cached["references"]},
                *(
                    {"op": "add", "path": "/references/-", "value": reference}
                    for reference in additions
                ),
            ]
        )

    async with httpx2.AsyncClient(timeout=30.0) as client:
        document = await _write(
            client,
            "PATCH",
            f"{WIKIDATA_API_ROOT}/statements/{target_id}",
            {"patch": patch},
            200,
            jwt_token,
        )

    _cache_statement(db, action, document)
    _mark_satisfied(db, actions, document["id"])
    logger.info("Applied action group %s", [str(action.id) for action in actions])
    return True


async def _lock_writes(db: Session, politician_id) -> None:
    # Waiting on a blocking SQL lock would block the event loop while its holder
    # awaits Wikidata. Release the connection between attempts.
    lock = select(
        func.pg_try_advisory_xact_lock(
            func.hashtextextended(f"poliloom:wikidata:{politician_id}", 0)
        )
    )
    while not db.scalar(lock):
        db.rollback()
        await asyncio.sleep(0.05)


async def apply_action_group(
    db: Session, actions: list[Action], jwt_token: str
) -> bool:
    """Apply one approved group without changing its operation or target.

    Targeted writes use JSON Patch guards from the cache. Successful groups
    record their statement ID and application timestamp. Conflicts and API
    failures record an error and leave the review decision untouched.

    Raises:
        ValueError: For an empty group or a proposal that does not satisfy the
            proposal invariants.
    """
    if not actions:
        raise ValueError("Cannot apply an empty action group")

    for action in actions:
        if action.is_accepted is not True or action.applied_at is not None:
            raise ValueError(f"Action {action.id} is not an unapplied approval")
        validate_proposal(action, action.politician.wikidata_id)

    try:
        await _lock_writes(db, actions[0].politician_id)
        try:
            if actions[0].target_wikidata_statement_id is None:
                return await _apply_untargeted(db, actions, jwt_token)
            return await _apply_targeted(db, actions, jwt_token)
        except (_Conflict, _ExecutionFailure) as exc:
            _record_failure(db, actions, str(exc))
            return False
    except BaseException:
        db.rollback()
        raise
