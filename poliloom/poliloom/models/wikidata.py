"""Wikidata entity models for hierarchy and relationship tracking."""

from datetime import UTC, datetime
from enum import Enum, auto
from typing import ClassVar

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    and_,
    cast,
    delete,
    except_,
    false,
    func,
    literal,
    select,
    text,
    true,
    union_all,
)
from sqlalchemy import (
    Enum as SQLEnum,
)
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH, UUID, aggregate_order_by
from sqlalchemy.orm import Session, declared_attr, relationship
from sqlalchemy.sql import ColumnElement
from sqlalchemy.sql.selectable import CTE

from poliloom import search

from .action import Action
from .base import (
    Base,
    RelationType,
    TimestampMixin,
    UpsertMixin,
)
from .statement import Statement


class HierarchyRule(Enum):
    """First matching rule wins, in declaration order."""

    STRONG_EXCLUDE = auto()
    STRONG_INCLUDE = auto()
    WEAK_EXCLUDE = auto()
    WEAK_INCLUDE = auto()

    @property
    def includes(self) -> bool:
        return self in (HierarchyRule.STRONG_INCLUDE, HierarchyRule.WEAK_INCLUDE)


class WikidataEntityMixin:
    """Mixin for entities that have a wikidata_id and wikidata_entity relationship."""

    _search_indexed = False

    @declared_attr
    def wikidata_id(cls):
        return Column(
            String,
            ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
            primary_key=True,
        )

    @declared_attr
    def wikidata_entity(cls):
        return relationship("WikidataEntity")

    @classmethod
    def find_similar(
        cls,
        query: str,
        limit: int = 100,
    ) -> list[str]:
        """Find similar entities by searching the search index.

        Args:
            query: Search query text
            limit: Maximum number of results

        Returns:
            List of wikidata_ids ordered by relevance
        """
        return search.search(
            query,
            entity_type=cls.__name__,
            limit=limit,
        )

    # Default hierarchy configuration - override in subclasses
    _hierarchy: ClassVar[dict[HierarchyRule, list[str]]] = {}
    _cleanup_property_type = None

    @classmethod
    def hierarchy_rules(cls):
        """Yield the same priority order and root matches for import and cleanup."""
        for rule in HierarchyRule:
            if roots := cls._hierarchy.get(rule):
                # Weak inclusion names categories (e.g. position), not items to import.
                direct = [] if rule is HierarchyRule.WEAK_INCLUDE else roots
                yield rule.includes, roots, direct

    @classmethod
    def _outside_hierarchy(cls):
        # Apply the lowest priority first so higher rules can add or remove
        # entire sets of QIDs without scanning each closure for every entity.
        included = select(WikidataEntity.wikidata_id.label("qid")).where(false())
        for include, roots, direct in reversed(list(cls.hierarchy_rules())):
            descendants = WikidataRelation.descendants_cte(roots)
            matches = select(WikidataRelation.child_entity_id.label("qid")).where(
                WikidataRelation.parent_entity_id == descendants.c.wikidata_id,
                WikidataRelation.relation_type.in_(
                    (RelationType.INSTANCE_OF, RelationType.SUBCLASS_OF)
                ),
            )
            if direct:
                matches = union_all(
                    matches,
                    select(WikidataEntity.wikidata_id).where(
                        WikidataEntity.wikidata_id.in_(direct)
                    ),
                )
            included = (
                union_all(included, matches) if include else except_(included, matches)
            )

        eligible = included.subquery()
        return ~select(1).where(eligible.c.qid == cls.wikidata_id).exists()

    @classmethod
    def _statements_referencing_outside_hierarchy(cls, outside: ColumnElement[bool]):
        return and_(
            Statement.property_id == cls._cleanup_property_type,
            Statement.entity_id.in_(select(cls.wikidata_id).where(outside)),
        )

    @classmethod
    def preview_outside_hierarchy(
        cls,
        session: Session,
    ) -> dict[str, int]:
        """Preview what cleanup_outside_hierarchy would do without making changes.

        Returns:
            Dict with preview statistics:
            - 'entities_removed': Number of entity records that would be deleted
            - 'statements_deleted': Number of statements that would be deleted
            - 'statements_total': Total statements of this property type
            - 'total_entities': Total entities before cleanup
        """
        stats = {
            "entities_removed": 0,
            "statements_deleted": 0,
            "statements_total": 0,
            "total_entities": session.scalar(select(func.count()).select_from(cls)),
        }

        if not cls._hierarchy:
            return stats

        outside = cls._outside_hierarchy()
        stats["entities_removed"] = session.scalar(
            select(func.count()).select_from(cls).where(outside)
        )

        if cls._cleanup_property_type and stats["entities_removed"]:
            stats["statements_deleted"] = session.scalar(
                select(func.count())
                .select_from(Statement)
                .where(cls._statements_referencing_outside_hierarchy(outside))
            )
            stats["statements_total"] = session.scalar(
                select(func.count())
                .select_from(Statement)
                .where(Statement.property_id == cls._cleanup_property_type)
            )

        return stats

    @classmethod
    def cleanup_outside_hierarchy(
        cls,
        session: Session,
    ) -> dict[str, int]:
        """Remove entities outside the configured hierarchy.

        Retires pending proposals targeting removed statements. Decided
        proposals retain their Wikidata target and result IDs.

        Returns:
            Dict with cleanup statistics:
            - 'entities_removed': Number of entity records deleted
            - 'statements_deleted': Number of statements deleted
            - 'total_entities': Total entities before cleanup
        """
        stats = {
            "entities_removed": 0,
            "statements_deleted": 0,
            "total_entities": session.scalar(select(func.count()).select_from(cls)),
        }

        if not cls._hierarchy:
            return stats

        outside = cls._outside_hierarchy()
        if cls._cleanup_property_type:
            doomed_statements = cls._statements_referencing_outside_hierarchy(outside)
            session.execute(
                delete(Action).where(
                    Action.is_accepted.is_(None),
                    Action.target_wikidata_statement_id.in_(
                        select(Statement.wikidata_statement_id).where(doomed_statements)
                    ),
                )
            )
            stats["statements_deleted"] = session.execute(
                delete(Statement).where(doomed_statements)
            ).rowcount

        stats["entities_removed"] = session.execute(delete(cls).where(outside)).rowcount

        return stats


class WikidataEntity(Base, TimestampMixin, UpsertMixin):
    """Wikidata entity for hierarchy storage."""

    __tablename__ = "wikidata_entities"
    __table_args__ = (Index("idx_wikidata_entities_updated_at", "updated_at"),)

    # UpsertMixin configuration
    _upsert_update_columns: ClassVar[list[str]] = [
        "labels",
        "descriptions",
        "aliases",
    ]

    wikidata_id = Column(String, primary_key=True)  # Wikidata QID as primary key
    labels = Column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )  # {lang: label}
    descriptions = Column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )  # {lang: description}
    aliases = Column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )  # {lang: [alias]}

    # Relationships
    parent_relations = relationship(
        "WikidataRelation",
        foreign_keys="WikidataRelation.child_entity_id",
        back_populates="child_entity",
        cascade="all, delete-orphan",
    )
    child_relations = relationship(
        "WikidataRelation",
        foreign_keys="WikidataRelation.parent_entity_id",
        back_populates="parent_entity",
        cascade="all, delete-orphan",
    )
    statements = relationship(
        "Statement",
        foreign_keys="Statement.subject_id",
        back_populates="subject",
        passive_deletes="all",
    )
    actions = relationship(
        "Action",
        foreign_keys="Action.subject_id",
        back_populates="subject",
        passive_deletes="all",
    )
    passages = relationship("Passage", back_populates="subject", passive_deletes="all")
    wikipedia_links = relationship(
        "WikipediaLink", back_populates="subject", passive_deletes="all"
    )
    sources = relationship(
        "Source",
        secondary="entity_sources",
        back_populates="subjects",
        passive_deletes=True,
    )

    @classmethod
    def cleanup_orphaned(cls, session: Session) -> int:
        """Keep classifications, subject data, referenced values and their parents.

        Unlike dump GC, manual cleanup must not erase a subject's history
        just because its last classification disappeared.
        """
        session.execute(
            text("""
            CREATE TEMP TABLE entities_to_keep AS
            SELECT wikidata_id FROM politicians
            UNION SELECT wikidata_id FROM locations
            UNION SELECT wikidata_id FROM positions
            UNION SELECT wikidata_id FROM countries
            UNION SELECT wikidata_id FROM languages
            UNION SELECT wikidata_id FROM wikipedia_projects
            UNION SELECT language_id FROM source_languages
            UNION SELECT subject_id FROM statements
            UNION SELECT entity_id FROM statements WHERE entity_id IS NOT NULL
            UNION SELECT subject_id FROM actions
            UNION SELECT entity_id FROM actions WHERE entity_id IS NOT NULL
            UNION SELECT subject_id FROM passages
            UNION SELECT subject_id FROM wikipedia_links
            UNION SELECT subject_id FROM entity_sources
        """)
        )
        session.execute(
            text("""
            INSERT INTO entities_to_keep
            SELECT DISTINCT parent_entity_id FROM wikidata_relations
            WHERE child_entity_id IN (SELECT wikidata_id FROM entities_to_keep)
        """)
        )

        # Create index for efficient lookup
        session.execute(
            text(
                "CREATE INDEX idx_temp_entities_to_keep ON entities_to_keep(wikidata_id)"
            )
        )

        # Delete entities not in keep list
        result = session.execute(
            text("""
            DELETE FROM wikidata_entities
            WHERE NOT EXISTS (
                SELECT 1 FROM entities_to_keep
                WHERE entities_to_keep.wikidata_id = wikidata_entities.wikidata_id
            )
        """)
        )

        # Clean up temp table
        session.execute(text("DROP TABLE entities_to_keep"))

        return result.rowcount

    @classmethod
    def search_index_query(cls):
        """Return one document per classified QID with at least one search term."""
        memberships = union_all(
            *(
                select(model.wikidata_id, literal(model.__name__).label("type"))
                for model in WikidataEntityMixin.__subclasses__()
                if model._search_indexed
            )
        ).subquery()
        # Each type table has one row per QID. Group these narrow rows before
        # joining the term maps so multiple types never multiply the terms.
        kind = memberships.c.type
        types = (
            select(
                memberships.c.wikidata_id,
                func.array_agg(aggregate_order_by(kind, kind)).label("types"),
            )
            .group_by(memberships.c.wikidata_id)
            .subquery()
        )

        # Flatten the two maps independently: labels are strings per language,
        # aliases are lists. Deduplicate within this entity, not across the dump.
        labels = func.jsonb_path_query_array(
            cls.labels, cast("$.*", JSONPATH), type_=JSONB
        )
        aliases = func.jsonb_path_query_array(
            cls.aliases, cast("$.*[*]", JSONPATH), type_=JSONB
        )
        term = func.jsonb_array_elements_text(labels + aliases).column_valued("term")
        terms = (
            select(func.array_agg(term.distinct()).label("labels"))
            .having(func.count() > 0)
            .lateral()
        )
        return (
            select(cls.wikidata_id, types.c.types, terms.c.labels)
            .join(types, types.c.wikidata_id == cls.wikidata_id)
            .join(terms, true())
        )


class WikidataRelation(Base, TimestampMixin, UpsertMixin):
    """Wikidata relationship between entities."""

    __tablename__ = "wikidata_relations"
    __table_args__ = (
        Index("idx_wikidata_relations_updated_at", "updated_at"),
        Index(
            "idx_wikidata_relations_child_relation",
            "child_entity_id",
            "relation_type",
        ),
    )

    # UpsertMixin configuration
    _upsert_update_columns: ClassVar[list[str]] = [
        "parent_entity_id",
        "child_entity_id",
        "relation_type",
    ]

    parent_entity_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    child_entity_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relation_type = Column(
        SQLEnum(RelationType), nullable=False, default=RelationType.SUBCLASS_OF
    )
    statement_id = Column(String, primary_key=True)

    # Relationships
    parent_entity = relationship(
        "WikidataEntity",
        foreign_keys=[parent_entity_id],
        back_populates="child_relations",
    )
    child_entity = relationship(
        "WikidataEntity",
        foreign_keys=[child_entity_id],
        back_populates="parent_relations",
    )

    @classmethod
    def descendants_cte(
        cls,
        root_ids: list[str],
        relation_type: RelationType = RelationType.SUBCLASS_OF,
    ) -> CTE:
        """Follow one relation type from existing roots, including the roots."""
        descendants = (
            select(WikidataEntity.wikidata_id)
            .where(WikidataEntity.wikidata_id.in_(root_ids))
            .cte(recursive=True)
        )
        # UNION deduplicates paths and terminates traversal even in cycles.
        return descendants.union(
            select(cls.child_entity_id).where(
                cls.parent_entity_id == descendants.c.wikidata_id,
                cls.relation_type == relation_type,
            )
        )

    @classmethod
    def query_descendants(
        cls,
        session: Session,
        root_ids: list[str] | None,
        relation_type: RelationType = RelationType.SUBCLASS_OF,
    ) -> frozenset[str]:
        """Load a closure without applying any classification policy."""
        if not root_ids:
            return frozenset()
        descendants = cls.descendants_cte(root_ids, relation_type)
        return frozenset(session.scalars(select(descendants.c.wikidata_id)))


class DownloadAlreadyCompleteError(Exception):
    """Raised when attempting to download a dump that's already been downloaded."""


class DownloadInProgressError(Exception):
    """Raised when another download is already in progress for this dump."""

    def __init__(self, message: str, hours_elapsed: float):
        super().__init__(message)
        self.hours_elapsed = hours_elapsed


class WikidataDump(Base, TimestampMixin):
    """WikidataDump entity for tracking dump download and processing stages."""

    __tablename__ = "wikidata_dumps"

    # Default stale threshold: downloads taking longer than 24 hours are considered failed
    # (typical download time is ~10 hours)
    STALE_THRESHOLD_HOURS = 24

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    url = Column(String, nullable=False)  # Full URL to the dump file
    last_modified = Column(
        DateTime(timezone=True), nullable=False
    )  # From HEAD request Last-Modified header

    # Processing timestamps
    downloaded_at = Column(
        DateTime(timezone=True), nullable=True
    )  # When download completed
    extracted_at = Column(
        DateTime(timezone=True), nullable=True
    )  # When extraction completed
    imported_hierarchy_at = Column(
        DateTime(timezone=True), nullable=True
    )  # When hierarchy import completed
    imported_entities_at = Column(
        DateTime(timezone=True), nullable=True
    )  # When entities import completed
    imported_politicians_at = Column(
        DateTime(timezone=True), nullable=True
    )  # When politicians import completed

    @classmethod
    def prepare_for_download(
        cls,
        session: Session,
        url: str,
        last_modified: datetime,
        force: bool = False,
    ) -> "WikidataDump":
        """Prepare a WikidataDump record for downloading.

        Handles checking for existing downloads (completed or in-progress),
        stale download detection, and record cleanup.

        Args:
            session: Database session
            url: URL of the dump file
            last_modified: Last-Modified timestamp from the server
            force: If True, bypass existing download checks

        Returns:
            WikidataDump record ready for download

        Raises:
            DownloadAlreadyCompleteError: If dump was already downloaded (and not force)
            DownloadInProgressError: If another download is in progress (and not force/stale)
        """
        from datetime import timedelta

        existing_dump = session.scalar(
            select(cls)
            .where(cls.url == url, cls.last_modified == last_modified)
            .limit(1)
        )

        if existing_dump and not force:
            if existing_dump.downloaded_at:
                raise DownloadAlreadyCompleteError(
                    f"Dump from {last_modified.strftime('%Y-%m-%d %H:%M:%S')} UTC "
                    "already downloaded"
                )
            else:
                # Check if the download is stale
                age = datetime.now(UTC) - existing_dump.created_at
                hours_elapsed = age.total_seconds() / 3600

                if age > timedelta(hours=cls.STALE_THRESHOLD_HOURS):
                    # Stale download - clean up and allow retry
                    session.delete(existing_dump)
                    session.flush()
                    existing_dump = None
                else:
                    raise DownloadInProgressError(
                        f"Download for dump from {last_modified.strftime('%Y-%m-%d %H:%M:%S')} UTC "
                        "already in progress",
                        hours_elapsed=hours_elapsed,
                    )
        elif existing_dump and force:
            # Force mode - delete existing record
            session.delete(existing_dump)
            session.flush()
            existing_dump = None

        # Create new dump record
        new_dump = cls(url=url, last_modified=last_modified)
        session.add(new_dump)
        session.flush()

        return new_dump

    def mark_downloaded(self, session: Session) -> None:
        """Mark this dump as successfully downloaded.

        Args:
            session: Database session
        """

        self.downloaded_at = datetime.now(UTC)
        session.merge(self)
        session.flush()

    def cleanup_failed_download(self, session: Session) -> None:
        """Clean up this dump record after a failed download.

        Removes the record to allow future retry attempts.

        Args:
            session: Database session
        """
        session.merge(self)
        session.delete(self)
        session.flush()
