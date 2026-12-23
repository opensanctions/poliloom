"""Enrichment candidate selection and source creation."""

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, any_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from .models.base import RelationType
from .models.entities import WikipediaProject
from .models.politician import Politician, WikipediaLink
from .models.source import EntitySource, Source, SourceStatus
from .models.statement import Statement
from .models.wikidata import WikidataEntity, WikidataRelation
from .source_urls import document_url

MAX_WIKIPEDIA_SOURCES = 3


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


def _eligible_link(languages: list[str]):
    """Match Wikipedia links in the requested languages outside cooldown."""
    recent_source = exists(
        select(1)
        .select_from(EntitySource)
        .join(Source)
        .where(
            EntitySource.subject_id == WikipediaLink.subject_id,
            Source.wikipedia_project_id == WikipediaLink.wikipedia_project_id,
            Source.fetch_timestamp >= _source_cooldown_cutoff(),
        )
    )
    # Match languages per project. Starting from all P407 statements for a
    # common language also pulls in thousands of unrelated works.
    projects = (
        select(WikipediaProject.wikidata_id)
        .join(
            WikidataRelation,
            WikidataRelation.child_entity_id == WikipediaProject.wikidata_id,
        )
        .where(WikidataRelation.relation_type == RelationType.LANGUAGE_OF_WORK)
        .group_by(WikipediaProject.wikidata_id)
        .having(func.bool_or(WikidataRelation.parent_entity_id.in_(languages)))
        .cte("projects")
    )
    project_ids = select(projects.c.wikidata_id)
    # Resolve projects once, short-circuiting the ranking scan on an empty set.
    return and_(
        project_ids.exists(),
        WikipediaLink.wikipedia_project_id
        == any_(func.array(project_ids.scalar_subquery())),
        ~recent_source,
    )


def create_enrichment_sources(
    subject: WikidataEntity, db: Session, languages: list[str]
) -> list[Source]:
    """Create fresh source snapshots for requested languages.

    Re-enrichment adds a new snapshot and never mutates old sources. The limit
    bounds one user's fan-out; project QID order makes the selection stable.
    """
    links = db.scalars(
        select(WikipediaLink)
        .where(
            WikipediaLink.subject_id == subject.wikidata_id, _eligible_link(languages)
        )
        .order_by(WikipediaLink.wikipedia_project_id)
        .limit(MAX_WIKIPEDIA_SOURCES)
    ).all()
    sources = [
        Source(
            url=link.url,
            wikipedia_project_id=link.wikipedia_project_id,
            subjects=[subject],
            source_languages=[],
        )
        for link in links
    ]
    db.add_all(sources)
    db.flush()
    return sources


def create_reference_sources(
    db: Session, subject_id: str, urls: set[str], starting_ids: list[UUID]
) -> list[Source]:
    """Claim new documents under the same politician lock as Wikipedia scheduling."""
    politician = db.get(Politician, subject_id, with_for_update=True)
    if politician is None:
        return []

    # Never revisit a starting page, even with cooldowns disabled.
    recent = db.execute(
        select(Source.url, Source.final_url, Source.permanent_url)
        .join(EntitySource)
        .where(
            EntitySource.subject_id == subject_id,
            or_(
                Source.id.in_(starting_ids),
                Source.fetch_timestamp >= _source_cooldown_cutoff(),
            ),
        )
    )
    unseen = urls.difference(document_url(url) for row in recent for url in row)
    if not unseen:
        return []

    subject = politician.wikidata_entity
    projects = {
        document_url(link.url): link.wikipedia_project_id
        for link in subject.wikipedia_links
    }
    sources = [
        Source(url=url, subjects=[subject], wikipedia_project_id=projects.get(url))
        for url in sorted(unseen)
    ]
    db.add_all(sources)
    db.flush()
    return sources


def enrichment_candidates_query(
    languages: list[str],
    countries: list[str] | None = None,
):
    """Rank the least complete politicians first, using languages only for eligibility."""
    eligible = select(WikipediaLink.subject_id).where(_eligible_link(languages))
    if countries:
        # Probe the subject/project index for these citizens before ranking.
        # A plain IN subquery can walk the entire ranking for sparse matches.
        citizens = select(Statement.subject_id).where(
            Statement.property_id == "P27", Statement.entity_id.in_(countries)
        )
        eligible = eligible.where(
            WikipediaLink.subject_id == any_(func.array(citizens.scalar_subquery()))
        )
    return (
        select(Politician)
        .where(Politician.wikidata_id.in_(eligible))
        .order_by(
            Politician.completeness_score,
            func.length(Politician.wikidata_id).desc(),
            Politician.wikidata_id.desc(),
        )
    )
