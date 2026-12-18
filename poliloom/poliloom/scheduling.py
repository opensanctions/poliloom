"""Scheduling: orchestration of the enrichment pipeline."""

import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from .archiving import extract_source
from .database import get_engine
from .enrichment import enrich_politician
from .enrichment_queue import (
    MAX_ENRICHMENT_SOURCES,
    create_enrichment_sources,
    enrichment_candidates_query,
)
from .models import (
    Politician,
    Source,
    SourceStatus,
)
from .review_queue import review_candidates_query

logger = logging.getLogger(__name__)


@dataclass
class ScheduledEnrichment:
    """Result of scheduling a politician for enrichment."""

    politician_id: UUID
    wikidata_id: str
    source_ids: list[UUID]


def schedule_enrichment(
    db: Session,
    languages: list[str],
    countries: list[str] | None = None,
) -> ScheduledEnrichment | None:
    """Pick the next politician and create sources for its Wikipedia links.

    Returns:
        ScheduledEnrichment if a politician was found, None otherwise.
    """
    query = (
        enrichment_candidates_query(
            languages=languages,
            countries=countries,
        )
        .limit(1)
        .with_for_update(of=Politician, skip_locked=True)
    )

    politician = db.scalars(query).first()

    if not politician:
        return None

    try:
        sources = create_enrichment_sources(politician, db, languages=languages)

        if not sources:
            db.commit()
            return None

        logger.info(
            f"Processing {len(sources)} Wikipedia sources for "
            f"{politician.wikidata_entity.resolved_label}: "
            f"{[f'{s.wikipedia_project_id} ({s.url})' for s in sources]}"
        )

        db.commit()

        return ScheduledEnrichment(
            politician_id=politician.id,
            wikidata_id=politician.wikidata_id,
            source_ids=[s.id for s in sources],
        )

    except SQLAlchemyError as e:
        logger.error(
            f"Error scheduling enrichment for politician {politician.wikidata_id}: {e}"
        )
        db.rollback()
        return None


async def _extract_source(source_id: UUID, politician_id: UUID) -> int:
    with Session(get_engine()) as db:
        source = db.get_one(Source, source_id)
        politician = db.get_one(Politician, politician_id)
        return await extract_source(db, source, politician)


async def process_sources(source_ids: list[UUID], politician_id: UUID) -> int:
    """Capture a batch concurrently, then run one editor on all available evidence."""
    # A CSV or multilingual Wikipedia batch can contain many pages. Bound
    # concurrent browsers and extraction requests for this politician.
    slots = asyncio.Semaphore(MAX_ENRICHMENT_SOURCES)

    async def extract(source_id: UUID) -> int:
        async with slots:
            return await _extract_source(source_id, politician_id)

    counts = await asyncio.gather(*(extract(sid) for sid in source_ids))
    ready = [sid for sid, count in zip(source_ids, counts, strict=True) if count]
    if not ready:
        return 0

    with Session(get_engine()) as db:
        try:
            count = await enrich_politician(db, politician_id)
        except Exception:
            db.rollback()
            logger.exception("Editor failed for politician %s", politician_id)
            count = 0

        # A failed edit doesn't invalidate archived sources or their passages.
        # Emit DONE only once any new actions will also be visible to SSE clients.
        sources = db.scalars(
            select(Source)
            .where(Source.id.in_(ready))
            .options(selectinload(Source.politicians))
        )
        for source in sources:
            source.status = SourceStatus.DONE
        db.commit()
        return count


async def process_enrichment(scheduled: ScheduledEnrichment) -> None:
    await process_sources(scheduled.source_ids, scheduled.politician_id)


def _schedule_unless_serveable(
    user_id: str, languages: list[str], countries: list[str] | None
) -> ScheduledEnrichment | None:
    with Session(get_engine()) as db:
        candidates = review_candidates_query(user_id, languages, countries)
        if db.scalar(select(candidates.exists())):
            return None
        return schedule_enrichment(db, languages, countries)


async def enrich_until_serveable(
    user_id: str,
    languages: list[str],
    countries: list[str] | None = None,
) -> None:
    """Top up the shared queue until this reviewer can claim a politician."""
    while True:
        scheduled = await run_in_threadpool(
            _schedule_unless_serveable, user_id, languages, countries
        )
        if scheduled is None:
            return
        await process_enrichment(scheduled)
