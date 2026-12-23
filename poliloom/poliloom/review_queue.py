"""Claim-based queries for the pending-action review queue."""

import os
from datetime import timedelta

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session

from .models import (
    Action,
    ActionClaim,
    ActionEvidence,
    ActionSkip,
    Passage,
    Politician,
    SourceLanguage,
    Statement,
)


def get_claim_ttl() -> timedelta:
    """Return the amount of time a review claim remains live."""
    return timedelta(minutes=int(os.getenv("CLAIM_TTL_MINUTES", "30")))


def _live_claim():
    return ActionClaim.claimed_at > func.now() - get_claim_ttl()


def source_language_visible(source_id, languages: list[str]):
    """Sources without a known language are visible to everyone."""
    links = select(1).where(SourceLanguage.source_id == source_id)
    return or_(
        links.where(SourceLanguage.language_id.in_(languages)).exists(),
        ~links.exists(),
    )


def reviewable_actions(user_id: str, languages: list[str], *, include_own_claims=False):
    """The queue offers unclaimed work; a visit also shows the reviewer's own work."""
    claims = select(1).where(ActionClaim.action_id == Action.id, _live_claim())
    if include_own_claims:
        claims = claims.where(ActionClaim.user_id != user_id)
    return and_(
        Action.is_accepted.is_(None),
        or_(
            ~exists().where(ActionEvidence.action_id == Action.id),
            Action.passages.any(source_language_visible(Passage.source_id, languages)),
        ),
        ~exists().where(
            ActionSkip.action_id == Action.id, ActionSkip.user_id == user_id
        ),
        ~claims.exists(),
    )


def review_candidates_query(
    user_id: str,
    languages: list[str],
    countries: list[str] | None = None,
):
    """Select politicians with at least one action this reviewer can claim."""
    query = select(Politician.wikidata_id).where(
        exists().where(
            Action.subject_id == Politician.wikidata_id,
            reviewable_actions(user_id, languages),
        )
    )
    if countries:
        query = query.where(
            exists().where(
                Statement.subject_id == Politician.wikidata_id,
                Statement.property_id == "P27",
                Statement.entity_id.in_(countries),
            )
        )
    return query


def claimable_action_ids(
    subject_id: str, user_id: str, languages: list[str], *, include_own_claims=False
):
    # Take the claim FK's key-share lock when reading the action, not at insert.
    # Skip actions already being retired instead of waiting for their deletion.
    return (
        select(Action.id)
        .where(
            Action.subject_id == subject_id,
            reviewable_actions(
                user_id, languages, include_own_claims=include_own_claims
            ),
        )
        .with_for_update(of=Action, read=True, key_share=True, skip_locked=True)
    )


def claim_next(
    db: Session,
    user_id: str,
    languages: list[str],
    countries: list[str] | None = None,
) -> str | None:
    """Atomically claim and return the next deterministic review candidate."""
    candidates = db.scalars(
        review_candidates_query(user_id, languages, countries)
        .order_by(func.length(Politician.wikidata_id), Politician.wikidata_id)
        .limit(5)
    ).all()

    for subject_id in candidates:
        locked = db.scalar(
            select(Politician.wikidata_id)
            .where(Politician.wikidata_id == subject_id)
            .with_for_update(of=Politician)
        )
        if locked is None:
            db.rollback()
            continue

        # Recheck under the subject lock in case another reviewer got here first.
        action_ids = db.scalars(
            claimable_action_ids(subject_id, user_id, languages)
        ).all()
        if not action_ids:
            db.rollback()
            continue

        db.add_all(ActionClaim(action_id=aid, user_id=user_id) for aid in action_ids)
        db.commit()
        return subject_id

    return None


def claim_visible_actions(db: Session, user_id: str, actions: list[Action]) -> None:
    """Claim the actions loaded under the subject lock, renewing only live claims."""
    if not actions:
        return
    visible = {action.id for action in actions}
    renewed = db.scalars(
        update(ActionClaim)
        .where(
            ActionClaim.action_id.in_(visible),
            ActionClaim.user_id == user_id,
            _live_claim(),
        )
        .values(claimed_at=func.now())
        .returning(ActionClaim.action_id)
    )
    db.add_all(
        ActionClaim(action_id=aid, user_id=user_id)
        for aid in visible.difference(renewed)
    )
