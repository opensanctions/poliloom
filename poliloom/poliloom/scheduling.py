"""Scheduling: orchestration of the enrichment pipeline."""

import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from fastapi.concurrency import run_in_threadpool
from pydantic_ai import AgentRunError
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
    enrichment_interrupted,
)
from .models import Politician, Source, SourceStatus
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


async def process_sources(source_ids: list[UUID], politician_id: UUID) -> bool:
    """Finish the whole batch. Return whether it is safe to schedule more work."""
    slots = asyncio.Semaphore(MAX_ENRICHMENT_SOURCES)

    async def extract(source_id: UUID) -> None:
        async with slots:
            with Session(get_engine()) as db:
                source = db.get_one(Source, source_id)
                politician = db.get_one(Politician, politician_id)
                await extract_source(db, source, politician)

    await asyncio.gather(*(extract(sid) for sid in source_ids))

    with Session(get_engine()) as db:
        # Only sources with new passages are still processing. A failed sibling
        # stops the next batch, not the editor for successfully extracted pages.
        results = db.execute(
            select(Source, enrichment_interrupted())
            .where(Source.id.in_(source_ids))
            .options(selectinload(Source.politicians))
        ).all()
        ready = [
            source for source, _ in results if source.status == SourceStatus.PROCESSING
        ]
        uninterrupted = not any(interrupted for _, interrupted in results)
        if not ready:
            return uninterrupted

        try:
            await enrich_politician(db, politician_id)
            status = SourceStatus.DONE
        except Exception as exc:
            db.rollback()
            logger.exception("Editor failed for politician %s", politician_id)
            status = (
                SourceStatus.ENRICHMENT_ERROR
                if isinstance(exc, AgentRunError)
                else SourceStatus.INTERNAL_ERROR
            )
            uninterrupted = False

        # Publish terminal states in the same commit as any new actions.
        for source in ready:
            source.status = status
        db.commit()
        return uninterrupted


async def enrich_until_serveable(
    user_id: str,
    languages: list[str],
    countries: list[str] | None = None,
    initial: ScheduledEnrichment | None = None,
) -> None:
    """Finish any requested politician before topping up the shared queue."""

    def schedule_next() -> ScheduledEnrichment | None:
        with Session(get_engine()) as db:
            candidates = review_candidates_query(user_id, languages, countries)
            if initial:
                # The page may not have claimed the just-produced actions yet.
                candidates = candidates.where(Politician.id != initial.politician_id)
            if db.scalar(select(candidates.exists())):
                return None
            return schedule_enrichment(db, languages, countries)

    scheduled = initial or await run_in_threadpool(schedule_next)
    while scheduled:
        if not await process_sources(scheduled.source_ids, scheduled.politician_id):
            return
        scheduled = await run_in_threadpool(schedule_next)
