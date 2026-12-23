"""Scheduling: orchestration of the enrichment pipeline."""

import asyncio
import logging
from dataclasses import dataclass
from uuid import UUID

from fastapi.concurrency import run_in_threadpool
from pydantic_ai import AgentRunError
from sqlalchemy import exists, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from .archiving import extract_source
from .database import get_engine
from .enrichment import enrich_politician
from .enrichment_queue import (
    create_enrichment_sources,
    create_reference_sources,
    enrichment_candidates_query,
)
from .models import Politician, Source, SourceStatus, WikidataEntity
from .review_queue import review_candidates_query

logger = logging.getLogger(__name__)

REVIEW_BATCH_SIZE = 3


@dataclass
class ScheduledEnrichment:
    """Result of scheduling a politician for enrichment."""

    wikidata_id: str
    source_ids: list[UUID]


def schedule_enrichments(
    db: Session,
    languages: list[str],
    countries: list[str] | None = None,
    *,
    limit: int = 1,
    exclude_qid: str | None = None,
) -> list[ScheduledEnrichment]:
    """Lock distinct politicians and create their Wikipedia sources in one batch."""
    # Load subjects only for the rows that survive ranking and SKIP LOCKED.
    query = enrichment_candidates_query(languages, countries).options(
        selectinload(Politician.wikidata_entity).load_only(WikidataEntity.wikidata_id)
    )
    if exclude_qid:
        query = query.where(Politician.wikidata_id != exclude_qid)
    query = query.limit(limit).with_for_update(of=Politician, skip_locked=True)

    scheduled = []
    try:
        for politician in db.scalars(query):
            sources = create_enrichment_sources(
                politician.wikidata_entity, db, languages
            )
            if not sources:
                continue
            qid = politician.wikidata_id
            logger.info(
                "Processing %d Wikipedia sources for %s: %s",
                len(sources),
                qid,
                [f"{s.wikipedia_project_id} ({s.url})" for s in sources],
            )
            scheduled.append(ScheduledEnrichment(qid, [s.id for s in sources]))
        db.commit()
        return scheduled
    except SQLAlchemyError:
        logger.exception("Error scheduling enrichment")
        db.rollback()
        return []


async def process_sources(source_ids: list[UUID], subject_id: str) -> None:
    """Extract starting pages and their direct references, then edit once."""

    async def extract(source_id: UUID) -> set[str]:
        with Session(get_engine()) as db:
            source, is_politician = db.execute(
                select(
                    Source, exists().where(Politician.wikidata_id == subject_id)
                ).where(Source.id == source_id)
            ).one()
            if not is_politician:
                # Membership disappeared after scheduling. Finish the attempt
                # without fetching, leaving it retryable if membership returns.
                source.status = SourceStatus.INTERNAL_ERROR
                db.commit()
                return set()
            return await extract_source(db, source, subject_id)

    results = await asyncio.gather(*(extract(sid) for sid in source_ids))
    references = set().union(*results)
    if references:
        with Session(get_engine()) as db, db.begin():
            sources = create_reference_sources(db, subject_id, references, source_ids)
            reference_ids = [s.id for s in sources]
        await asyncio.gather(*(extract(sid) for sid in reference_ids))
        source_ids = source_ids + reference_ids

    with Session(get_engine()) as db:
        # Only sources with new passages are still processing.
        ready = db.scalars(
            select(Source)
            .where(Source.id.in_(source_ids), Source.status == SourceStatus.PROCESSING)
            .options(
                selectinload(Source.subjects).load_only(WikidataEntity.wikidata_id)
            )
        ).all()
        if not ready:
            return

        try:
            await enrich_politician(db, subject_id)
            status = SourceStatus.DONE
        except Exception as exc:
            db.rollback()
            logger.exception("Editor failed for politician %s", subject_id)
            status = (
                SourceStatus.ENRICHMENT_ERROR
                if isinstance(exc, AgentRunError)
                else SourceStatus.INTERNAL_ERROR
            )

        # Publish terminal states in the same commit as any new actions.
        for source in ready:
            source.status = status
        db.commit()


async def top_up_review_queue(
    user_id: str,
    languages: list[str],
    countries: list[str] | None,
    current_qid: str,
) -> None:
    """Start one full batch if fewer than three politicians are claimable."""

    def schedule_batch() -> list[ScheduledEnrichment]:
        with Session(get_engine()) as db:
            candidates = review_candidates_query(user_id, languages, countries).where(
                Politician.wikidata_id != current_qid
            )
            ready = db.scalars(candidates.limit(REVIEW_BATCH_SIZE)).all()
            if len(ready) == REVIEW_BATCH_SIZE:
                return []
            return schedule_enrichments(
                db,
                languages,
                countries,
                limit=REVIEW_BATCH_SIZE,
                exclude_qid=current_qid,
            )

    batch = await run_in_threadpool(schedule_batch)
    await asyncio.gather(
        *(process_sources(job.source_ids, job.wikidata_id) for job in batch)
    )
