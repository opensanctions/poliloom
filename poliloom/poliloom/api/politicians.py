"""Politicians API endpoints."""

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, datetime

import httpx2
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, load_only, selectinload

from ..database import get_db_session
from ..enrichment_queue import create_enrichment_sources
from ..models import (
    Action,
    ActionSkip,
    Passage,
    Politician,
    Source,
    WikidataEntity,
)
from ..proposals import action_group_key, fact_key
from ..review_queue import (
    claim_next,
    claim_visible_actions,
    claimable_action_ids,
    source_language_visible,
)
from ..scheduling import (
    process_sources,
    schedule_enrichments,
    top_up_review_queue,
)
from ..sse import DecisionCountEvent, event_bus
from ..wikidata.document import statement_entity_id
from ..wikidata.execution import apply_action_group, group_actions
from .auth import User, get_current_user
from .schemas import (
    ActionEvidenceResponse,
    ActionResponse,
    ClaimPoliticianResponse,
    CreateSourceRequest,
    PatchActionsRequest,
    PatchActionsResponse,
    PoliticianResponse,
    SourceResponse,
    StatementResponse,
    TermMaps,
)
from .stats import decision_count

logger = logging.getLogger(__name__)
router = APIRouter()

# =============================================================================
# Helper function to build politician responses
# =============================================================================


def _locked_subject(qid: str):
    """Membership gates access; all review data belongs to the subject."""
    return (
        select(WikidataEntity)
        .join(Politician)
        .where(Politician.wikidata_id == qid)
        .with_for_update(of=Politician)
    )


def _load_value_entities(
    db: Session, subject: WikidataEntity
) -> dict[str, WikidataEntity]:
    """Load terms for statement and action values in one query."""
    entity_ids = {statement.entity_id for statement in subject.statements}
    entity_ids.update(statement_entity_id(action.after) for action in subject.actions)
    entity_ids.discard(None)
    if not entity_ids:
        return {}
    query = select(WikidataEntity).where(WikidataEntity.wikidata_id.in_(entity_ids))
    return {entity.wikidata_id: entity for entity in db.scalars(query)}


def _build_action_evidence(action: Action) -> list[ActionEvidenceResponse]:
    """Group the action's passages into one evidence entry per source."""
    passages_by_source: dict[Source, list[Passage]] = defaultdict(list)
    for passage in action.passages:
        passages_by_source[passage.source].append(passage)

    return [
        ActionEvidenceResponse(source=source, passages=passages)
        for source, passages in passages_by_source.items()
    ]


def build_politician_response(
    subject: WikidataEntity, entities_by_id: dict[str, WikidataEntity]
) -> PoliticianResponse:
    """Build PoliticianResponse with context statements and reviewable actions."""

    def entity_terms(entity_id: str | None) -> TermMaps | None:
        entity = entities_by_id.get(entity_id)
        return TermMaps.from_entity(entity) if entity is not None else None

    statements = [
        StatementResponse(
            id=statement.id,
            document=statement.document,
            entity_terms=entity_terms(statement.entity_id),
        )
        for statement in subject.statements
    ]

    actions = [
        ActionResponse(
            id=action.id,
            target_wikidata_statement_id=action.target_wikidata_statement_id,
            before=action.before,
            after=action.after,
            references_to_add=action.references_to_add,
            group_key=action_group_key(action),
            change=(
                "add"
                if action.before is None
                else "reference"
                if fact_key(action.before) == fact_key(action.after)
                else "refine"
            ),
            entity_terms=entity_terms(statement_entity_id(action.after)),
            evidence=_build_action_evidence(action),
        )
        for action in subject.actions
    ]

    return PoliticianResponse(
        wikidata_id=subject.wikidata_id,
        terms=TermMaps.from_entity(subject),
        sources=[SourceResponse.model_validate(s) for s in subject.sources],
        statements=statements,
        actions=actions,
    )


# =============================================================================
# Endpoints
# =============================================================================


@router.post("/claim", response_model=ClaimPoliticianResponse)
async def claim_politician(
    languages: list[str] = Query(...),
    countries: list[str] = Query(default=[]),
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Return a review candidate and top up the shared queue in the background.

    When no actions are serveable, the returned politician has newly created
    processing sources. Its page displays source progress while extraction runs.
    """
    user_id = str(current_user.user_id)
    country_filter = countries or None
    qid = await run_in_threadpool(claim_next, db, user_id, languages, country_filter)
    if qid is None:
        scheduled = await run_in_threadpool(
            schedule_enrichments, db, languages, country_filter
        )
        if not scheduled:
            return ClaimPoliticianResponse()

        (current,) = scheduled
        qid = current.wikidata_id
        asyncio.create_task(process_sources(current.source_ids, qid))

    asyncio.create_task(top_up_review_queue(user_id, languages, country_filter, qid))
    return ClaimPoliticianResponse(wikidata_id=qid)


@router.get("/{qid}", response_model=PoliticianResponse)
async def get_politician(
    qid: str,
    languages: list[str] = Query(
        ...,
        description="Filter actions by language QIDs",
    ),
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Fetch a single politician by Wikidata QID.

    All statements are returned as review context; actions are the
    pending ones visible to this user (language-visible, not skipped, and
    unclaimed or claimed by them). Creates sources for eligible Wikipedia
    projects matching the requested languages, scheduling their background
    processing.
    """
    user_id = str(current_user.user_id)
    action_filter = Action.id.in_(
        claimable_action_ids(qid, user_id, languages, include_own_claims=True)
    )
    # The loader folds extra criteria into the relationship's secondary join.
    # Pass the rule as set membership so that join stays a single conjunct.
    visible_source_ids = select(Source.id).where(
        source_language_visible(Source.id, languages)
    )
    sources = WikidataEntity.sources.and_(Source.id.in_(visible_source_ids))
    subject = db.scalar(
        _locked_subject(qid)
        .options(
            selectinload(WikidataEntity.statements),
            selectinload(WikidataEntity.actions.and_(action_filter))
            .selectinload(Action.passages)
            .joinedload(Passage.source)
            .selectinload(Source.source_languages),
            selectinload(sources).selectinload(Source.source_languages),
        )
        .execution_options(populate_existing=True)
    )
    if subject is None:
        raise HTTPException(status_code=404, detail="Politician not found")

    claim_visible_actions(db, user_id, subject.actions)
    source_ids = [s.id for s in create_enrichment_sources(subject, db, languages)]

    response = build_politician_response(subject, _load_value_entities(db, subject))

    db.commit()
    if source_ids:
        asyncio.create_task(process_sources(source_ids, qid))

    return response


@router.patch("/{qid}/actions", response_model=PatchActionsResponse)
async def patch_actions(
    qid: str,
    request: PatchActionsRequest,
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Record submitted actions and skips for a politician.

    Claims distribute work, but the first decision on a pending action wins.
    Accepted actions are applied to Wikidata after the decisions are committed. Write
    failures do not affect the decision response.
    Skips hide a pending action for the current user without deciding it.
    Missing actions (for example, retired duplicates) are ignored in both lists.
    """
    if db.get(Politician, qid, with_for_update=True) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Politician with QID {qid} not found",
        )

    user_id = str(current_user.user_id)
    # Lock once in a stable order, but apply decisions in request order before skips.
    submitted = [(item.id, item.is_accepted) for item in request.actions]
    submitted.extend((skip_id, None) for skip_id in request.skips)
    locked = (
        select(Action)
        .where(Action.id.in_([aid for aid, _ in submitted]))
        .options(load_only(Action.subject_id, Action.is_accepted))
        .order_by(Action.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    actions = {action.id: action for action in db.scalars(locked)}

    errors = []
    accepted_ids = []
    skips = []
    decided = 0
    for action_id, decision in submitted:
        action = actions.get(action_id)
        if action is None:
            continue
        if action.subject_id != qid:
            errors.append(f"Action {action_id} does not belong to politician {qid}")
        elif action.is_accepted is not None:
            errors.append(f"Action {action_id} is not pending")
        elif decision is None:
            skips.append({"user_id": user_id, "action_id": action_id})
        else:
            action.is_accepted = decision
            action.decided_by_user_id = user_id
            action.decided_at = datetime.now(UTC)
            decided += 1
            if decision:
                accepted_ids.append(action_id)

    if skips:
        db.execute(
            pg_insert(ActionSkip).on_conflict_do_nothing(
                index_elements=["action_id", "user_id"]
            ),
            skips,
        )
    if decided:
        event_bus.notify(DecisionCountEvent(total=decision_count(db)), db)
    db.commit()

    # The commit expires the locked rows. Fetch full proposals only for approvals.
    accepted = []
    if accepted_ids:
        query = select(Action).where(Action.id.in_(accepted_ids))
        approvals = {action.id: action for action in db.scalars(query)}
        accepted = [approvals[aid] for aid in accepted_ids if aid in approvals]
    for action_group in group_actions(accepted):
        try:
            await apply_action_group(db, action_group, current_user.jwt_token)
        except (SQLAlchemyError, httpx2.HTTPError, ValueError, KeyError) as exc:
            # The decision is already committed; discard any partial cache update.
            db.rollback()
            logger.error(
                "Wikidata application unconfirmed for %s: %s", qid, type(exc).__name__
            )

    return PatchActionsResponse(
        success=not errors,
        message=f"Recorded {decided + len(skips)} decisions or skips",
        errors=errors,
    )


@router.post(
    "/{qid}/sources",
    response_model=SourceResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_source(
    qid: str,
    request: CreateSourceRequest,
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Add a source link to a politician. Creates a Source and
    processes it in the background (fetch + extract). Returns 202 immediately.
    """
    subject = db.scalar(
        _locked_subject(qid).options(load_only(WikidataEntity.wikidata_id))
    )
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Politician with QID {qid} not found",
        )

    source = Source(
        url=request.url, user_id=str(current_user.user_id), subjects=[subject]
    )
    db.add(source)
    db.flush()
    response = SourceResponse(id=source.id, url=source.url, status=source.status)
    db.commit()

    asyncio.create_task(process_sources([response.id], qid))
    return response
