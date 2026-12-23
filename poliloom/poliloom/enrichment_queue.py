"""Enrichment candidate selection and source creation."""

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import any_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from .models.base import RelationType
from .models.entities import WikipediaProject
from .models.politician import Politician, WikipediaLink
from .models.source import EntitySource, Source, SourceStatus
from .models.statement import Statement, active_citizenship_conditions
from .models.wikidata import WikidataRelation

MAX_ENRICHMENT_SOURCES = 3


def get_enrichment_cooldown_days() -> int:
    """Return the snapshot re-enrichment cooldown in days."""
    return int(os.getenv("ENRICHMENT_COOLDOWN_DAYS", "365"))


def get_enrichment_cooldown_cutoff() -> datetime:
    """Return the oldest timestamp that still blocks re-enrichment."""
    return datetime.now(UTC) - timedelta(days=get_enrichment_cooldown_days())


def _source_cooldown_cutoff():
    """Give interrupted attempts a short cooldown so refreshes cannot loop."""
    interrupted = or_(
        Source.status.in_(
            (
                SourceStatus.BROWSER_ERROR,
                SourceStatus.ENRICHMENT_ERROR,
                SourceStatus.INTERNAL_ERROR,
            )
        ),
        Source.http_status_code.in_((408, 429)),
        Source.http_status_code.between(500, 599),
    )
    return case(
        (interrupted, datetime.now(UTC) - timedelta(hours=1)),
        else_=get_enrichment_cooldown_cutoff(),
    )


def _eligible_links_query(languages: list[str]):
    """Select eligible Wikipedia links in the requested languages."""
    recent_source = exists(
        select(1)
        .select_from(EntitySource)
        .join(Source, Source.id == EntitySource.source_id)
        .where(
            EntitySource.subject_id == WikipediaLink.subject_id,
            Source.wikipedia_project_id == WikipediaLink.wikipedia_project_id,
            Source.fetch_timestamp >= _source_cooldown_cutoff(),
        )
    )
    matching_language = select(WikidataRelation.child_entity_id).where(
        WikidataRelation.relation_type == RelationType.LANGUAGE_OF_WORK,
        WikidataRelation.parent_entity_id.in_(languages),
    )
    # Resolve the small set of matching projects once, so PostgreSQL can walk
    # the ranking index and stop at the first politician with an eligible link.
    projects = (
        select(WikipediaProject.wikidata_id)
        .where(WikipediaProject.wikidata_id.in_(matching_language))
        .cte("projects")
    )
    project_ids = select(projects.c.wikidata_id)
    return select(WikipediaLink).where(
        project_ids.exists(),
        WikipediaLink.wikipedia_project_id
        == any_(func.array(project_ids.scalar_subquery())),
        ~recent_source,
    )


def create_enrichment_sources(
    politician: Politician, db: Session, languages: list[str]
) -> list[Source]:
    """Create fresh source snapshots for requested languages.

    Re-enrichment adds a new snapshot and never mutates old sources. The limit
    bounds one user's fan-out; project QID order makes the selection stable.
    """
    links = db.scalars(
        _eligible_links_query(languages)
        .where(WikipediaLink.subject_id == politician.wikidata_id)
        .order_by(WikipediaLink.wikipedia_project_id)
        .limit(MAX_ENRICHMENT_SOURCES)
    ).all()
    sources = []
    for link in links:
        source = Source(url=link.url, wikipedia_project_id=link.wikipedia_project_id)
        db.add(source)
        db.flush()
        politician.wikidata_entity.sources.append(source)
        sources.append(source)
    return sources


def enrichment_candidates_query(
    languages: list[str],
    countries: list[str] | None = None,
):
    """Rank the least complete politicians first, using languages only for eligibility."""
    eligible = _eligible_links_query(languages).where(
        WikipediaLink.subject_id == Politician.wikidata_id
    )
    query = (
        select(Politician)
        .where(eligible.exists())
        .order_by(
            Politician.completeness_score,
            func.length(Politician.wikidata_id).desc(),
            Politician.wikidata_id.desc(),
        )
    )
    if countries:
        citizens = select(Statement.subject_id).where(
            *active_citizenship_conditions(Statement, countries=countries)
        )
        query = query.where(
            Politician.wikidata_id == any_(func.array(citizens.scalar_subquery()))
        )
    return query
