"""Enrichment candidate selection and source creation."""

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import any_, exists, func, or_, select
from sqlalchemy.orm import Session

from .models.base import RelationType
from .models.entities import WikipediaProject
from .models.politician import Politician, WikipediaLink
from .models.source import PoliticianSource, Source, SourceStatus
from .models.statement import Statement, active_citizenship_conditions
from .models.wikidata import WikidataRelation

MAX_ENRICHMENT_SOURCES = 3


def get_enrichment_cooldown_days() -> int:
    """Return the snapshot re-enrichment cooldown in days."""
    return int(os.getenv("ENRICHMENT_COOLDOWN_DAYS", "365"))


def get_enrichment_cooldown_cutoff() -> datetime:
    """Return the oldest timestamp that still blocks re-enrichment."""
    return datetime.now(UTC) - timedelta(days=get_enrichment_cooldown_days())


def enrichment_interrupted():
    """Stop topping up and allow a fresh attempt on the next explicit request."""
    return or_(
        Source.status.in_(
            (
                SourceStatus.BROWSER_ERROR,
                SourceStatus.ENRICHMENT_ERROR,
                SourceStatus.INTERNAL_ERROR,
            )
        ),
        Source.http_status_code.in_((408, 429)),
        Source.http_status_code.between(500, 599),
    ).is_(True)  # A missing HTTP code must not make the predicate NULL.


def _eligible_links_query(languages: list[str]):
    """Select eligible Wikipedia links in the requested languages."""
    recent_source = exists(
        select(1)
        .select_from(PoliticianSource)
        .join(Source, Source.id == PoliticianSource.source_id)
        .where(
            PoliticianSource.politician_id == WikipediaLink.politician_id,
            Source.wikipedia_project_id == WikipediaLink.wikipedia_project_id,
            Source.fetch_timestamp >= get_enrichment_cooldown_cutoff(),
            ~enrichment_interrupted(),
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
        .where(WikipediaLink.politician_id == politician.id)
        .order_by(WikipediaLink.wikipedia_project_id)
        .limit(MAX_ENRICHMENT_SOURCES)
    ).all()
    sources = []
    for link in links:
        source = Source(url=link.url, wikipedia_project_id=link.wikipedia_project_id)
        db.add(source)
        db.flush()
        politician.sources.append(source)
        sources.append(source)
    return sources


def enrichment_candidates_query(
    languages: list[str],
    countries: list[str] | None = None,
):
    """Rank the least complete politicians first, using languages only for eligibility."""
    eligible = _eligible_links_query(languages).where(
        WikipediaLink.politician_id == Politician.id
    )
    query = (
        Politician.query_base()
        .where(Politician.wikidata_id.isnot(None), eligible.exists())
        .order_by(Politician.completeness_score, Politician.wikidata_id_numeric.desc())
    )
    if countries:
        citizens = select(Statement.politician_id).where(
            *active_citizenship_conditions(Statement, countries=countries)
        )
        query = query.where(
            Politician.id == any_(func.array(citizens.scalar_subquery()))
        )
    return query
