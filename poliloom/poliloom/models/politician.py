"""Politician domain models: Politician, WikipediaLink."""

from typing import ClassVar

from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    func,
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
    """Membership and ranking for the politician queues."""

    __tablename__ = "politicians"

    _search_indexed = True

    # Maintained by PostgreSQL on membership insertion and statement changes.
    completeness_score = Column(SmallInteger, nullable=False, server_default="0")


# Ordering canonical QIDs by length then text gives numeric order without
# storing a second representation of the identifier.
Index(
    "idx_politicians_qid_order",
    func.length(Politician.wikidata_id),
    Politician.wikidata_id,
)
Index(
    "idx_politicians_enrichment",
    Politician.completeness_score,
    func.length(Politician.wikidata_id).desc(),
    Politician.wikidata_id.desc(),
)


class WikipediaLink(Base, TimestampMixin, UpsertMixin):
    """Wikipedia link entity for storing Wikidata sitelinks."""

    __tablename__ = "wikipedia_links"
    __table_args__ = (
        Index(
            "idx_wikipedia_links_subject_project",
            "subject_id",
            "wikipedia_project_id",
            unique=True,
        ),
    )

    # UpsertMixin configuration
    _upsert_conflict_columns: ClassVar[list[str]] = [
        "subject_id",
        "wikipedia_project_id",
    ]
    _upsert_update_columns: ClassVar[list[str]] = ["url"]

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    subject_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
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
    subject = relationship("WikidataEntity", back_populates="wikipedia_links")
    wikipedia_project = relationship("WikipediaProject")
