"""Wikidata entity importing functions for supporting entities (positions, locations, countries)."""

import logging
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial

from sqlalchemy.orm import Session

from ..database import get_engine
from ..dump_reader import parallel_scan
from ..models import (
    Country,
    Language,
    Location,
    Position,
    WikidataEntity,
    WikidataRelation,
    WikipediaProject,
)
from ..wikidata.entity_processor import WikidataEntityProcessor
from . import worker_engine

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedRule:
    include: bool
    direct_ids: frozenset[str]
    parent_ids: frozenset[str]


@dataclass
class EntityCollection:
    """Collection for tracking entities, relations, and metadata for a specific entity type."""

    model_class: type
    rules: tuple[PreparedRule, ...] = ()
    entities: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)
    count: int = 0

    def matches(self, entity_id: str, parents: set[str]) -> bool:
        for rule in self.rules:
            if entity_id in rule.direct_ids or not parents.isdisjoint(rule.parent_ids):
                return rule.include
        return False

    def add_entity(self, entity_data: dict) -> None:
        """Add an entity to the collection."""
        self.entities.append(entity_data)
        self.count += 1

    def add_relations(self, relations: list[dict]) -> None:
        """Add relations for the last added entity."""
        self.relations.extend(relations)

    def has_entities(self) -> bool:
        """Check if collection has entities."""
        return len(self.entities) > 0

    def batch_size(self) -> int:
        """Get current batch size."""
        return len(self.entities)

    def insert(self, session: Session) -> None:
        """Insert entities and relations into database.

        Commits the transaction and clears the batch after completion.
        Search indexing is handled separately by the index-rebuild command.
        """
        if not self.has_entities():
            return

        # Insert WikidataEntity records first
        entity_data = [
            {
                "wikidata_id": entity["wikidata_id"],
                **entity["terms"],
            }
            for entity in self.entities
        ]

        WikidataEntity.upsert_batch(session, entity_data)

        # Insert entities referencing the WikidataEntity records
        # Remove keys stored on WikidataEntity since the model upserts reject them
        for entity in self.entities:
            entity.pop("terms", None)

        self.model_class.upsert_batch(session, self.entities)

        # Insert relations for these entities
        if self.relations:
            WikidataRelation.upsert_batch(session, self.relations)

        session.commit()

        logger.debug(
            f"Processed {len(self.entities)} {self.model_class.__name__.lower()}s "
            f"with {len(self.relations)} relations"
        )

        # Clear batch after successful insert
        self.entities = []
        self.relations = []


def _process_supporting_entities_chunk(
    entities: Iterator[WikidataEntityProcessor],
    *,
    rules: dict[type, tuple[PreparedRule, ...]],
    batch_size: int,
) -> dict[str, int]:
    entity_collections = [
        EntityCollection(model, model_rules) for model, model_rules in rules.items()
    ]
    with Session(worker_engine()) as session:
        for entity in entities:
            entity_id = entity.get_wikidata_id()
            if not entity_id:
                continue

            # Check entity type before extracting potentially large term maps
            instance_ids = entity.get_instance_of_ids()
            subclass_ids = entity.get_subclass_of_ids()
            all_class_ids = instance_ids.union(subclass_ids)

            matching_collections = [
                collection
                for collection in entity_collections
                if collection.matches(entity_id, all_class_ids)
            ]
            if not matching_collections:
                continue

            terms = entity.get_terms()
            if not terms["labels"]:
                continue  # Skip entities without labels - needed for search indexing

            entity_data = {
                "wikidata_id": entity_id,
                "terms": terms,
            }
            entity_relations = None

            # Process each matching entity type
            for collection in matching_collections:
                # Ask the model class if this entity should be imported
                additional_fields = collection.model_class.should_import(
                    entity, instance_ids, subclass_ids
                )

                if additional_fields is not None:
                    # Create entity data with additional fields
                    import_data = entity_data.copy()
                    import_data.update(additional_fields)
                    collection.add_entity(import_data)

                    if entity_relations is None:
                        entity_relations = entity.extract_all_relations()
                    collection.add_relations(entity_relations)

            # Process batches when they reach the batch size
            for collection in entity_collections:
                if collection.batch_size() >= batch_size:
                    collection.insert(session)

        for collection in entity_collections:
            collection.insert(session)

    return {
        collection.model_class.__name__.lower(): collection.count
        for collection in entity_collections
    }


def import_entities(
    dump_file_path: str, batch_size: int = 1000, *, since: datetime | None = None
) -> None:
    """Classify supporting entities using the current dump's hierarchy."""
    with Session(get_engine()) as session:
        rules = {
            model: tuple(
                PreparedRule(
                    include,
                    frozenset(direct),
                    WikidataRelation.query_descendants(session, roots, since=since),
                )
                for include, roots, direct in model.hierarchy_rules()
            )
            for model in (Position, Location, Country, Language)
        }
        # Wikipedia projects have a flat structure, not a hierarchy.
        rules[WikipediaProject] = (
            PreparedRule(True, frozenset(), frozenset({"Q10876391"})),
        )

    for model, model_rules in rules.items():
        for rule in model_rules:
            logger.info(
                "Prepared %d %s classes to %s",
                len(rule.parent_ids),
                model.__name__,
                "include" if rule.include else "exclude",
            )

    process = partial(
        _process_supporting_entities_chunk, rules=rules, batch_size=batch_size
    )
    total_counts = Counter()
    for counts in parallel_scan(dump_file_path, process):
        total_counts.update(counts)
    logger.info(
        f"Extracted: {total_counts['position']} positions, {total_counts['location']} locations, "
        f"{total_counts['country']} countries, {total_counts['language']} languages, "
        f"{total_counts['wikipediaproject']} wikipedia projects"
    )
