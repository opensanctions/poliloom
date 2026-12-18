"""Import the Wikidata hierarchy before classifying supporting entities."""

import logging
from collections.abc import Iterator
from functools import partial
from itertools import batched

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_engine
from ..dump_reader import parallel_scan
from ..models import WikidataEntity, WikidataRelation
from ..wikidata.entity_processor import WikidataEntityProcessor
from . import worker_engine

logger = logging.getLogger(__name__)


def _collect_parents(entities: Iterator[WikidataEntityProcessor]) -> set[str]:
    parents = set()
    for entity in entities:
        if entity.get_wikidata_id():
            parents.update(entity.collect_parent_ids())
    return parents


def _prepare_targets(dump_file_path: str) -> frozenset[str]:
    """Create missing parents before any worker inserts relations to them."""
    parents = set()
    for ids in parallel_scan(dump_file_path, _collect_parents):
        parents.update(ids)
    logger.info("Found %d unique parent IDs", len(parents))

    with Session(get_engine()) as session:
        existing = frozenset(session.scalars(select(WikidataEntity.wikidata_id)))
        parents.difference_update(existing)
        logger.info("Inserting %d new parent entities", len(parents))
        for batch in batched(parents, 10_000):
            WikidataEntity.upsert_batch(
                session, [{"wikidata_id": qid} for qid in batch]
            )
            session.commit()

    # Refresh existing entities even if they are no longer parents.
    return existing | parents


def _update_hierarchy(
    entities: Iterator[WikidataEntityProcessor],
    *,
    targets: frozenset[str],
    batch_size: int,
) -> int:
    terms = []
    relations = []
    processed = 0

    def flush(model, rows):
        if rows:
            with Session(worker_engine()) as session, session.begin():
                model.upsert_batch(session, rows)
            rows.clear()

    for entity in entities:
        qid = entity.get_wikidata_id()
        if not qid or qid not in targets:
            continue
        processed += 1
        terms.append({"wikidata_id": qid, **entity.get_terms()})
        relations.extend(entity.extract_all_relations())
        if len(terms) >= batch_size:
            flush(WikidataEntity, terms)
        if len(relations) >= batch_size:
            flush(WikidataRelation, relations)

    flush(WikidataEntity, terms)
    flush(WikidataRelation, relations)
    return processed


def import_hierarchy_trees(dump_file_path: str, batch_size: int = 1000) -> None:
    logger.info("First pass: collecting parent IDs")
    targets = _prepare_targets(dump_file_path)
    logger.info(
        "Second pass: updating terms and relations for %d targets", len(targets)
    )
    process = partial(_update_hierarchy, targets=targets, batch_size=batch_size)
    processed = sum(parallel_scan(dump_file_path, process))
    logger.info("Updated %d target entities", processed)
