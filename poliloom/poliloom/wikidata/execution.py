"""Execute accepted statement proposals against the Wikibase REST API.

Create proposals are posted as new statements. Targeted proposals patch the
cached statement with guards for its complete fact, rank, and any references
being extended. Execution never rematches or changes the approved operation.
Compatible approvals share one request and contribute their references to it.
"""

import asyncio
import logging
import os
import re
from datetime import UTC, datetime

import httpx2
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import USER_AGENT
from ..models import Action, Politician, Statement
from ..proposals import (
    Mutation,
    fact_key,
    proposal_mutation,
    qualifier_key,
    statement_fact,
    validate_proposal,
)
from .diagnostics import captcha_details, reviewer_permissions
from .document import term_dates_reversed
from .references import is_wikimedia_import, missing_references

logger = logging.getLogger(__name__)

WIKIDATA_API_ROOT = os.getenv(
    "WIKIDATA_API_ROOT", "https://www.wikidata.org/w/rest.php/wikibase/v1"
)


class _NotApplied(Exception):
    """The proposal could not be confirmed. Only include log-safe details."""


class _CaptchaRequired(_NotApplied):
    """Only this rejection warrants checking the write bearer's permissions."""


def _write_failure(response: httpx2.Response, jwt_token: str) -> _NotApplied:
    status = response.status_code
    outcome = "rejected" if 400 <= status < 500 else "unconfirmed"
    reason = f"{outcome}: HTTP {status}"
    request_id = response.headers.get("X-Request-Id", "")
    if (
        re.fullmatch(
            r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", request_id, re.IGNORECASE
        )
        and request_id != jwt_token
    ):
        reason += f" request_id={request_id}"

    try:
        body = response.json()
    except (ValueError, RecursionError):
        return _NotApplied(f"{reason} non-JSON response")
    if not isinstance(body, dict):
        return _NotApplied(f"{reason} unexpected error format")

    code = body.get("code") or body.get("errorKey")
    if code == "captcha-required":
        failure = _CaptchaRequired if status == 403 else _NotApplied
        return failure(f"{reason} code='captcha-required' {captcha_details(body)}")

    # Wikibase puts the specific reason for a 403 here, not in the message.
    # Other context fields can contain statement values and references.
    context = body.get("context")
    translations = body.get("messageTranslations")
    fields = {"code": code}
    if isinstance(context, dict):
        fields["denial_reason"] = context.get("denial_reason")
    fields["message"] = body.get("message")
    if not fields["message"] and isinstance(translations, dict):
        fields["message"] = translations.get("en")
    details = []
    for key, value in fields.items():
        if not isinstance(value, str) or not value:
            continue
        if (jwt_token and jwt_token in value) or re.search(
            r"(?i)\b(authorization|bearer|cookie|access_token|refresh_token)\b", value
        ):
            value = "[redacted]"
        details.append(f"{key}={value[:256]!r}")
    return _NotApplied(
        reason + " " + (" ".join(details) or "unrecognized error response")
    )


def group_actions(actions: list[Action]) -> list[list[Action]]:
    """Group creates by proposed fact and edits by target and reviewed snapshot."""
    groups: dict[tuple[str, str | None, str], list[Action]] = {}
    for action in actions:
        fact = action.before if action.before is not None else action.after
        key = action.subject_id, action.target_wikidata_statement_id, fact_key(fact)
        groups.setdefault(key, []).append(action)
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


def _targeted_mutations(actions: list[Action]) -> list[Mutation]:
    """Apply equivalent edits once, without choosing between competing approvals."""
    distinct = {fact_key(action.after): action for action in actions}
    mutations: dict[str, Mutation] = {}
    for action in distinct.values():
        mutation = proposal_mutation(action.before, action.after)
        if mutation is None:
            continue
        field = "value" if mutation.kind == "value" else mutation.new["property"]["id"]
        if field in mutations:
            raise _NotApplied("not sent: conflicting approved changes")
        mutations[field] = mutation

    start, end = mutations.get("P580"), mutations.get("P582")
    if start and end and term_dates_reversed(start.new, end.new):
        raise _NotApplied("not sent: approved start date is after end date")
    return list(mutations.values())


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
                raise _NotApplied("not sent: cached qualifier missing")
            return {
                "op": "replace",
                "path": f"/qualifiers/{index}",
                "value": mutation.new,
            }
    raise ValueError(f"Unsupported proposal mutation: {mutation.kind}")


def _cache_statement(db: Session, action: Action, document: dict) -> None:
    Statement.upsert_batch(
        db,
        [{"subject_id": action.subject_id, "document": document}],
    )


def _retire_pending_creates(db: Session, action: Action) -> None:
    """Remove equivalent pending creates without recording a review decision."""
    pending_creates = (
        Action.subject_id == action.subject_id,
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
    db.commit()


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
    response = await client.request(
        method,
        url,
        json=payload,
        headers=_headers(jwt_token, content_type),
    )
    status = response.status_code
    if status != expected_status:
        raise _write_failure(response, jwt_token)
    try:
        document = response.json()
    except (ValueError, RecursionError):
        raise _NotApplied(f"unconfirmed: HTTP {status} invalid JSON") from None
    if not isinstance(document, dict) or not document.get("id"):
        raise _NotApplied(f"unconfirmed: HTTP {status} missing statement ID")
    return document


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
            f"{WIKIDATA_API_ROOT}/entities/items/{action.subject_id}/statements",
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
            Statement.subject_id == action.subject_id,
            Statement.wikidata_statement_id == target_id,
        )
    )
    if target is None:
        raise _NotApplied("not sent: cached target missing")
    cached = target.document
    if cached["rank"] == "deprecated" or fact_key(statement_fact(cached)) != fact_key(
        action.before
    ):
        raise _NotApplied("not sent: cached target deprecated or changed")

    mutations = _targeted_mutations(actions)
    eligible_references = [
        reference
        for reference in _proposed_references(actions)
        if not is_wikimedia_import(reference)
    ]
    additions = missing_references(eligible_references, cached["references"])
    if not mutations and not additions:
        _mark_satisfied(db, actions, target_id)
        return True

    patch = _fact_guards(cached)
    patch.extend(_mutation_operation(mutation, cached) for mutation in mutations)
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


async def _lock_writes(db: Session, subject_id: str) -> None:
    # Waiting on a blocking SQL lock would block the event loop while its holder
    # awaits Wikidata. Release the connection between attempts.
    lock = select(
        func.pg_try_advisory_xact_lock(
            func.hashtextextended(f"poliloom:wikidata:{subject_id}", 0)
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
    failures return False and leave the review decision untouched.

    Raises:
        ValueError: For an empty group or a proposal that does not satisfy the
            proposal invariants.
    """
    if not actions:
        raise ValueError("Cannot apply an empty action group")

    for action in actions:
        if action.is_accepted is not True or action.applied_at is not None:
            raise ValueError(f"Action {action.id} is not an unapplied approval")
        validate_proposal(action)
    if len(group_actions(actions)) != 1:
        raise ValueError(
            "Actions must share a target and snapshot or proposed creation"
        )

    try:
        subject_id = actions[0].subject_id
        await _lock_writes(db, subject_id)
        # The decision was committed before waiting for this subject's writer.
        if not db.scalar(
            select(Politician.wikidata_id).where(Politician.wikidata_id == subject_id)
        ):
            raise _NotApplied("not sent: subject no longer a politician")
        if actions[0].target_wikidata_statement_id is None:
            return await _apply_untargeted(db, actions, jwt_token)
        return await _apply_targeted(db, actions, jwt_token)
    except (_NotApplied, httpx2.RequestError) as exc:
        # A transport exception can include request data. Log only its class.
        if isinstance(
            exc, (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
        ):
            reason = f"not sent: {type(exc).__name__}"
        elif isinstance(exc, httpx2.RequestError):
            reason = f"unconfirmed: {type(exc).__name__}"
        else:
            reason = str(exc)
        first = actions[0]
        target = first.target_wikidata_statement_id
        operation = "PATCH" if target else "POST"
        item = first.subject_id
        prop = first.after["property"]["id"]
        action_ids = [str(action.id) for action in actions]
        reviewer = first.decided_by_user_id
        # Release the advisory lock and connection before any diagnostic GET.
        db.rollback()
        if isinstance(exc, _CaptchaRequired):
            reason += " " + await reviewer_permissions(
                WIKIDATA_API_ROOT, jwt_token, reviewer
            )
        logger.warning(
            "Wikidata %s item=%s property=%s target=%s actions=%s %s",
            operation,
            item,
            prop,
            target or "-",
            action_ids,
            reason,
        )
        return False
    except BaseException:
        db.rollback()
        raise
