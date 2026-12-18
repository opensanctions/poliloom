"""Politician domain models: Politician, WikipediaLink."""

from typing import ClassVar

from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UpsertMixin
from .wikidata import WikidataEntityMixin


class Politician(
    Base,
    TimestampMixin,
    UpsertMixin,
    WikidataEntityMixin,
):
    """Politician entity."""

    __tablename__ = "politicians"

    _search_indexed = True
    # UpsertMixin configuration: terms live on wikidata_entities
    _upsert_update_columns: ClassVar[list[str]] = []
    _upsert_conflict_columns: ClassVar[list[str]] = ["wikidata_id"]

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Override wikidata_id from WikidataEntityMixin to not be primary key
    wikidata_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
        unique=True,
        index=True,
    )
    wikidata_id_numeric = Column(Integer, nullable=True, index=True)

    # Maintained by PostgreSQL when statements change.
    completeness_score = Column(SmallInteger, nullable=False, server_default="0")
    __table_args__ = (
        Index(
            "idx_politicians_enrichment", completeness_score, wikidata_id_numeric.desc()
        ),
    )

    @classmethod
    def query_base(cls):
        """
        Build base query for politicians.

        Returns:
            SQLAlchemy select statement for Politician entities
        """
        return select(cls)

    # Relationships
    wikidata_entity = relationship("WikidataEntity", back_populates="politician")
    statements = relationship(
        "Statement", back_populates="politician", cascade="all, delete-orphan"
    )
    actions = relationship(
        "Action", back_populates="politician", cascade="all, delete-orphan"
    )
    wikipedia_links = relationship(
        "WikipediaLink", back_populates="politician", cascade="all, delete-orphan"
    )
    sources = relationship(
        "Source",
        secondary="politician_sources",
        back_populates="politicians",
    )


class WikipediaLink(Base, TimestampMixin, UpsertMixin):
    """Wikipedia link entity for storing politician Wikipedia article URLs."""

    __tablename__ = "wikipedia_links"
    __table_args__ = (
        Index(
            "idx_wikipedia_links_politician_project",
            "politician_id",
            "wikipedia_project_id",
            unique=True,
        ),
    )

    # UpsertMixin configuration
    _upsert_conflict_columns: ClassVar[list[str]] = [
        "politician_id",
        "wikipedia_project_id",
    ]
    _upsert_update_columns: ClassVar[list[str]] = ["url"]

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    politician_id = Column(
        UUID(as_uuid=True),
        ForeignKey("politicians.id", ondelete="CASCADE"),
        nullable=False,
    )
    url = Column(String, nullable=False)
    wikipedia_project_id = Column(
        String,
        ForeignKey("wikipedia_projects.wikidata_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Relationships
    politician = relationship("Politician", back_populates="wikipedia_links")
    wikipedia_project = relationship("WikipediaProject")
