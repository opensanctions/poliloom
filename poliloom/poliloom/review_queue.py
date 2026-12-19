"""Claim-based queries for the pending-action review queue."""

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import (
    Action,
    ActionClaim,
    ActionSkip,
    Passage,
    Politician,
    SourceLanguage,
    Statement,
)
from .models.statement import active_citizenship_conditions


def get_claim_ttl() -> timedelta:
    """Return the amount of time a review claim remains live."""
    return timedelta(minutes=int(os.getenv("CLAIM_TTL_MINUTES", "30")))


def claim_cutoff() -> datetime:
    return datetime.now(UTC) - get_claim_ttl()


def language_visible(action_model, languages: list[str] | None):
    """Return the shared action language-visibility SQL predicate."""
    if languages is None:
        return True

    source_languages = select(1).where(SourceLanguage.source_id == Passage.source_id)
    return or_(
        ~action_model.passages.any(),
        action_model.passages.any(
            or_(
                source_languages.where(
                    SourceLanguage.language_id.in_(languages)
                ).exists(),
                ~source_languages.exists(),
            )
        ),
    )


def pending(action_model=Action):
    """Return the shared pending-action SQL predicate."""
    return action_model.is_accepted.is_(None)


def not_skipped(action_model, user_id: str):
    """Return a predicate excluding actions skipped by ``user_id``."""
    return ~exists(
        select(1).where(
            ActionSkip.action_id == action_model.id,
            ActionSkip.user_id == user_id,
        )
    )


def live_claim_conditions(action_id, *, user_id=None, cutoff=None):
    """Return conditions matching an unreleased, unexpired claim."""
    conditions = [
        ActionClaim.action_id == action_id,
        ActionClaim.claimed_at > (cutoff or claim_cutoff()),
        ActionClaim.released_at.is_(None),
    ]
    if user_id is not None:
        conditions.append(ActionClaim.user_id == user_id)
    return conditions


def live_claim(action_model=Action, *, user_id=None, cutoff=None):
    """Return an EXISTS predicate for a live claim."""
    return exists(
        select(1).where(
            *live_claim_conditions(action_model.id, user_id=user_id, cutoff=cutoff)
        )
    )


def no_live_claim(action_model=Action, *, cutoff=None):
    """Return a predicate excluding actions with any live claim."""
    return ~live_claim(action_model, cutoff=cutoff)


def available_to_user(action_model, user_id: str, *, cutoff=None):
    """Return a predicate allowing unclaimed actions or this user's claims."""
    cutoff = cutoff or claim_cutoff()
    return or_(
        no_live_claim(action_model, cutoff=cutoff),
        live_claim(action_model, user_id=user_id, cutoff=cutoff),
    )


def _serveable_actions(subject_id, user_id: str, languages: list[str], *, cutoff):
    return select(Action.id).where(
        Action.subject_id == subject_id,
        pending(Action),
        language_visible(Action, languages),
        not_skipped(Action, user_id),
        no_live_claim(Action, cutoff=cutoff),
    )


def review_candidates_query(
    user_id: str,
    languages: list[str],
    countries: list[str] | None = None,
    *,
    cutoff: datetime | None = None,
):
    """Select politicians with at least one action this reviewer can claim."""
    query = select(Politician.wikidata_id).where(
        _serveable_actions(
            Politician.wikidata_id, user_id, languages, cutoff=cutoff
        ).exists()
    )
    if countries:
        query = query.where(
            exists(
                select(1).where(
                    *active_citizenship_conditions(
                        Statement,
                        subject_id=Politician.wikidata_id,
                        countries=countries,
                    )
                )
            )
        )
    return query


def _release_expired_claims(db: Session, cutoff: datetime, *, subject_id=None) -> None:
    conditions = [
        ActionClaim.claimed_at <= cutoff,
        ActionClaim.released_at.is_(None),
    ]
    if subject_id is not None:
        conditions.append(
            ActionClaim.action_id.in_(
                select(Action.id).where(Action.subject_id == subject_id)
            )
        )
    db.execute(update(ActionClaim).where(*conditions).values(released_at=func.now()))


def claim_next(
    db: Session,
    user_id: str,
    languages: list[str],
    countries: list[str] | None = None,
) -> str | None:
    """Atomically claim and return the next deterministic review candidate."""
    cutoff = claim_cutoff()
    candidates = db.scalars(
        review_candidates_query(user_id, languages, countries, cutoff=cutoff)
        .order_by(func.length(Politician.wikidata_id), Politician.wikidata_id)
        .limit(5)
    ).all()

    for subject_id in candidates:
        try:
            locked = db.scalar(
                select(Politician.wikidata_id)
                .where(Politician.wikidata_id == subject_id)
                .with_for_update(of=Politician)
            )
            if locked is None:
                db.rollback()
                continue

            # Release expired claims before acquiring their action again.
            _release_expired_claims(db, cutoff)
            action_ids = db.scalars(
                _serveable_actions(subject_id, user_id, languages, cutoff=cutoff)
            ).all()
            if not action_ids:
                db.rollback()
                continue

            db.add_all(
                [
                    ActionClaim(action_id=action_id, user_id=user_id)
                    for action_id in action_ids
                ]
            )
            db.flush()
            db.commit()
            return subject_id
        except IntegrityError:
            db.rollback()

    return None


def claim_visible_actions(
    db: Session,
    user_id: str,
    politician: Politician,
    languages: list[str],
) -> None:
    """Claim all rendered pending actions while its politician is locked."""
    cutoff = claim_cutoff()
    politician_action_ids = select(Action.id).where(
        Action.subject_id == politician.wikidata_id
    )
    _release_expired_claims(db, cutoff, subject_id=politician.wikidata_id)
    db.execute(
        update(ActionClaim)
        .where(
            ActionClaim.user_id == user_id,
            ActionClaim.released_at.is_(None),
            ActionClaim.action_id.in_(politician_action_ids),
        )
        .values(claimed_at=func.now())
    )
    claimed_ids = select(ActionClaim.action_id).where(ActionClaim.released_at.is_(None))
    action_ids = db.scalars(
        select(Action.id).where(
            Action.subject_id == politician.wikidata_id,
            pending(Action),
            language_visible(Action, languages),
            not_skipped(Action, user_id),
            Action.id.notin_(claimed_ids),
        )
    ).all()
    db.add_all(
        [ActionClaim(action_id=action_id, user_id=user_id) for action_id in action_ids]
    )


def refresh_claims(db: Session, user_id: str, subject_id) -> None:
    """Refresh this user's claims for one politician."""
    db.execute(
        update(ActionClaim)
        .where(
            ActionClaim.user_id == user_id,
            ActionClaim.released_at.is_(None),
            ActionClaim.action_id.in_(
                select(Action.id).where(Action.subject_id == subject_id)
            ),
        )
        .values(claimed_at=func.now())
    )
