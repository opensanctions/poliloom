"""API endpoint for community statistics."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import and_, exists, func, select
from sqlalchemy.orm import Session

from ..database import get_db_session
from ..enrichment_queue import (
    get_enrichment_cooldown_cutoff,
    get_enrichment_cooldown_days,
)
from ..models import Action, Politician
from ..models.source import EntitySource, Source, SourceStatus
from ..models.statement import Statement
from ..models.wikidata import WikidataEntity
from .auth import User, get_current_user
from .schemas import TermMaps

router = APIRouter()


class DecisionCountResponse(BaseModel):
    """Response schema for total decided-action count."""

    total: int


def decision_count(db: Session) -> int:
    """Count all decided actions (accepted or discarded)."""
    return db.scalars(
        select(func.count()).select_from(Action).where(Action.is_accepted.is_not(None))
    ).one()


@router.get("/count", response_model=DecisionCountResponse)
async def get_decision_count(
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Get the total number of decided actions."""
    return DecisionCountResponse(total=decision_count(db))


class DecisionTimeseriesPoint(BaseModel):
    """Single point in the decision timeseries."""

    date: str  # ISO date string (YYYY-MM-DD) - start of week
    accepted: int
    discarded: int


class CountryCoverage(BaseModel):
    """Coverage statistics for a country or politicians without citizenship."""

    wikidata_id: str | None  # None for politicians without citizenship
    terms: TermMaps | None  # None for politicians without citizenship
    decided_count: int  # Politicians with actions decided within cooldown period
    enriched_count: int  # Politicians enriched within cooldown period
    total_count: int  # Total politicians (all, regardless of enrichment)


class StatsResponse(BaseModel):
    """Response schema for stats endpoint."""

    decisions_timeseries: list[DecisionTimeseriesPoint]
    country_coverage: list[CountryCoverage]  # Includes a no-citizenship group
    cooldown_days: int


@router.get("", response_model=StatsResponse)
async def get_stats(
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Get community statistics including decision timeseries and country coverage.

    Returns:
    - decisions_timeseries: Weekly counts of accepted/discarded actions
      (keyed by decided_at) for the cooldown period
    - country_coverage: Politicians grouped by live P27 citizenship statements,
      plus a null-terms bucket for politicians without citizenship
    - cooldown_days: The current cooldown period setting in days
    """
    cooldown_days = get_enrichment_cooldown_days()
    cooldown_cutoff = get_enrichment_cooldown_cutoff()

    # 1. Decisions timeseries - weeks within cooldown period
    today = datetime.now(UTC).date()
    current_week_start = today - timedelta(days=today.weekday())
    num_weeks = cooldown_days // 7

    timeseries_query = (
        select(
            func.date_trunc("week", Action.decided_at).label("week"),
            func.count().filter(Action.is_accepted.is_(True)).label("accepted"),
            func.count().filter(Action.is_accepted.is_(False)).label("discarded"),
        )
        .where(
            Action.is_accepted.is_not(None),
            Action.decided_at >= cooldown_cutoff,
        )
        .group_by("week")
    )
    data_by_week = {
        week.date(): (accepted, discarded)
        for week, accepted, discarded in db.execute(timeseries_query)
    }

    decisions_timeseries = []
    for i in range(num_weeks - 1, -1, -1):
        week = current_week_start - timedelta(weeks=i)
        accepted, discarded = data_by_week.get(week, (0, 0))
        decisions_timeseries.append(
            DecisionTimeseriesPoint(
                date=week.isoformat(), accepted=accepted, discarded=discarded
            )
        )

    # 2. Country coverage - all politicians grouped by live P27 citizenship
    # statements. Shows total, enriched (within cooldown), and decided counts.

    # CTE: Politicians with actions decided within cooldown
    decided_politicians_cte = (
        select(Action.subject_id)
        .where(
            Action.is_accepted.is_not(None),
            Action.decided_at >= cooldown_cutoff,
        )
        .distinct()
        .cte("decided_politicians")
    )

    enriched_recently = exists(
        select(1)
        .select_from(EntitySource)
        .join(Source, Source.id == EntitySource.source_id)
        .where(
            EntitySource.subject_id == Politician.wikidata_id,
            Source.fetch_timestamp >= cooldown_cutoff,
            Source.status == SourceStatus.DONE,
        )
    )

    politicians = func.count(Politician.wikidata_id.distinct())
    coverage_counts = (
        select(
            Statement.entity_id.label("wikidata_id"),
            politicians.label("total_count"),
            politicians.filter(enriched_recently).label("enriched_count"),
            func.count(decided_politicians_cte.c.subject_id.distinct()).label(
                "decided_count"
            ),
        )
        .select_from(Politician)
        # LEFT JOIN to live Wikidata P27 citizenship statements
        .outerjoin(
            Statement,
            and_(
                Statement.subject_id == Politician.wikidata_id,
                Statement.property_id == "P27",
            ),
        )
        # LEFT JOIN to decided politicians CTE
        .outerjoin(
            decided_politicians_cte,
            decided_politicians_cte.c.subject_id == Politician.wikidata_id,
        )
        .group_by(Statement.entity_id)
        .subquery("coverage_counts")
    )

    # Terms are joined after aggregating: they depend only on the country QID, and
    # grouping by them sorts every politician row as JSONB.
    coverage_query = (
        select(
            coverage_counts.c.wikidata_id,
            WikidataEntity.labels,
            WikidataEntity.descriptions,
            WikidataEntity.aliases,
            coverage_counts.c.total_count,
            coverage_counts.c.enriched_count,
            coverage_counts.c.decided_count,
        )
        .select_from(coverage_counts)
        # LEFT JOIN to get country terms (NULL when citizenship is absent)
        .outerjoin(
            WikidataEntity,
            WikidataEntity.wikidata_id == coverage_counts.c.wikidata_id,
        )
        .order_by(coverage_counts.c.total_count.desc())
    )

    country_results = db.execute(coverage_query).all()

    country_coverage = [
        CountryCoverage(
            wikidata_id=row.wikidata_id,
            terms=(
                TermMaps(
                    labels=row.labels,
                    descriptions=row.descriptions,
                    aliases=row.aliases,
                )
                if row.labels is not None
                else None
            ),
            decided_count=row.decided_count,
            enriched_count=row.enriched_count,
            total_count=row.total_count,
        )
        for row in country_results
    ]

    return StatsResponse(
        decisions_timeseries=decisions_timeseries,
        country_coverage=country_coverage,
        cooldown_days=cooldown_days,
    )
