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
    cast,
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

from poliloom import search

from .base import (
    Base,
    RelationType,
    TimestampMixin,
    UpsertMixin,
)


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

    @classmethod
    def hierarchy_rules(cls):
        """Yield rules in priority order, including roots that match directly."""
        for rule in HierarchyRule:
            if roots := cls._hierarchy.get(rule):
                # Weak inclusion names categories (e.g. position), not items to import.
                direct = [] if rule is HierarchyRule.WEAK_INCLUDE else roots
                yield rule.includes, roots, direct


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
    def search_index_query(cls):
        """Return types and distinct search terms per classified QID with terms."""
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
    def query_descendants(
        cls,
        session: Session,
        root_ids: list[str] | None,
        relation_type: RelationType = RelationType.SUBCLASS_OF,
        *,
        since: datetime | None = None,
    ) -> frozenset[str]:
        """Follow refreshed edges from existing roots, including the roots."""
        if not root_ids:
            return frozenset()
        descendants = (
            select(WikidataEntity.wikidata_id)
            .where(WikidataEntity.wikidata_id.in_(root_ids))
            .cte(recursive=True)
        )
        children = select(cls.child_entity_id).where(
            cls.parent_entity_id == descendants.c.wikidata_id,
            cls.relation_type == relation_type,
        )
        if since is not None:
            children = children.where(cls.updated_at >= since)
        # UNION deduplicates paths and terminates traversal even in cycles.
        descendants = descendants.union(children)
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
    # The next pass reads only rows refreshed since its prerequisite began.
    hierarchy_started_at = Column(DateTime(timezone=True))
    entities_started_at = Column(DateTime(timezone=True))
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
