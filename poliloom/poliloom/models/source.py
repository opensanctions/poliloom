"""Source domain models."""

import hashlib
import logging
from datetime import UTC, datetime
from enum import Enum

from pravda import Snapshot
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    event,
    select,
    text,
)
from sqlalchemy import (
    Enum as SQLEnum,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Session, relationship
from sqlalchemy.orm.attributes import get_history

from ..sse import SourceStatusEvent, event_bus
from ..wikidata.date import WikidataDate
from .base import Base, RelationType, TimestampMixin
from .wikidata import WikidataRelation

logger = logging.getLogger(__name__)


class EntitySource(Base, TimestampMixin):
    """Junction table for many-to-many relationship between subjects and sources."""

    __tablename__ = "entity_sources"

    subject_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
        primary_key=True,
    )
    source_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        primary_key=True,
    )


class SourceLanguage(Base, TimestampMixin):
    """Link table between sources and language entities."""

    __tablename__ = "source_languages"

    source_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        primary_key=True,
    )
    language_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    # Relationships
    source = relationship("Source", back_populates="source_languages")
    language_entity = relationship("WikidataEntity")


class SourceStatus(str, Enum):
    """One attempt: processing, success, or a terminal failure."""

    PROCESSING = "processing"
    DONE = "done"
    FETCH_ERROR = "fetch_error"
    INVALID_CONTENT = "invalid_content"
    BROWSER_ERROR = "browser_error"
    ENRICHMENT_ERROR = "enrichment_error"
    INTERNAL_ERROR = "internal_error"


class Source(Base, TimestampMixin):
    """Source entity for storing fetched web page metadata."""

    __tablename__ = "sources"

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    url = Column(String, nullable=False)
    permanent_url = Column(String, nullable=True)  # Wikipedia oldid URL for references
    url_hash = Column(
        String, nullable=True, index=True
    )  # SHA256 hash for deduplication, null while processing
    fetch_timestamp = Column(
        DateTime(timezone=True),
        nullable=True,
        default=lambda: datetime.now(UTC),
    )
    user_id = Column(
        String, nullable=True, index=True
    )  # MediaWiki user ID, null = system
    wikipedia_project_id = Column(
        String,
        ForeignKey("wikipedia_projects.wikidata_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(
        SQLEnum(SourceStatus, name="sourcestatus"),
        nullable=False,
        server_default="PROCESSING",
    )
    http_status_code = Column(Integer, nullable=True)
    snapshot_id = Column(UUID(as_uuid=True))
    final_url = Column(String)
    capture_error = Column(String)
    rendered_html = Column(String)
    http_archive = Column(String)
    standalone_html = Column(String)

    # Relationships
    subjects = relationship(
        "WikidataEntity",
        secondary="entity_sources",
        back_populates="sources",
    )
    source_languages = relationship(
        "SourceLanguage",
        back_populates="source",
        cascade="all, delete-orphan",
    )
    language_entities = relationship(
        "WikidataEntity", secondary="source_languages", viewonly=True
    )
    wikipedia_project = relationship("WikipediaProject")

    def record_snapshot(self, snapshot: Snapshot) -> None:
        """Record capture metadata independently of the enrichment outcome."""
        self.snapshot_id = snapshot.id
        self.final_url = snapshot.final_url
        self.fetch_timestamp = snapshot.captured_at
        self.http_status_code = snapshot.http_status
        self.capture_error = snapshot.error
        self.rendered_html = snapshot.rendered_html
        self.http_archive = snapshot.http_archive

    @staticmethod
    def _generate_url_hash(url: str) -> str:
        """Generate a hash of the URL for deduplication and storage paths."""
        return hashlib.sha256(url.encode()).hexdigest()[:16]

    @property
    def path_root(self) -> str:
        """Get the path root (timestamp/url_hash structure) for this source."""
        date_path = f"{self.fetch_timestamp.year:04d}/{self.fetch_timestamp.month:02d}/{self.fetch_timestamp.day:02d}"
        return f"{date_path}/{self.url_hash}"

    def link_languages_from_project(self, db) -> None:
        """Link languages from Wikipedia project's LANGUAGE_OF_WORK relations.

        Args:
            db: Database session for querying language relations
        """
        if not self.wikipedia_project_id:
            return

        language_query = select(WikidataRelation.parent_entity_id).where(
            WikidataRelation.child_entity_id == self.wikipedia_project_id,
            WikidataRelation.relation_type == RelationType.LANGUAGE_OF_WORK,
        )
        language_ids = db.execute(language_query).scalars().all()

        for language_id in language_ids:
            self.source_languages.append(SourceLanguage(language_id=language_id))

    def create_references_json(self) -> list:
        """Create references_json for this source.

        For Wikipedia sources (when wikipedia_project_id exists):
        - P4656 (Wikimedia import URL) if permanent_url exists
        - P143 (imported from): Wikipedia project (e.g., Q328 for English Wikipedia)
        - P813 (retrieved): Date when the page was fetched

        For non-Wikipedia sources:
        - P854 (reference URL): The page URL
        - P813 (retrieved): Date when the page was fetched
        """
        references = []

        if self.wikipedia_project_id:
            # Wikipedia source - use permanent_url with P4656 if available
            if self.permanent_url:
                references.append(
                    {
                        "property": {"id": "P4656"},  # Wikimedia import URL
                        "value": {"type": "value", "content": self.permanent_url},
                    }
                )

            # Always add P143 (imported from) for Wikipedia sources
            references.append(
                {
                    "property": {"id": "P143"},  # Imported from
                    "value": {"type": "value", "content": self.wikipedia_project_id},
                }
            )
        else:
            # Non-Wikipedia source - use P854 (reference URL)
            references.append(
                {
                    "property": {"id": "P854"},  # Reference URL
                    "value": {"type": "value", "content": self.url},
                }
            )

        fetch_date_str = self.fetch_timestamp.strftime("%Y-%m-%d")
        wikidata_date = WikidataDate.from_date_string(fetch_date_str)
        if wikidata_date:
            references.append(
                {
                    "property": {"id": "P813"},
                    "value": {
                        "type": "value",
                        "content": wikidata_date.to_rest_time_content(),
                    },
                }
            )

        return references


@event.listens_for(Source, "before_insert")
def generate_source_url_hash(mapper, connection, target):
    """Auto-generate url_hash before inserting Source."""
    if target.url and not target.url_hash:
        # Generate hash from URL
        target.url_hash = Source._generate_url_hash(target.url)


@event.listens_for(Session, "after_flush")
def _broadcast_source_status(session, flush_context):
    """Broadcast SSE events when Source status changes.

    The pg_notify runs in the same transaction, so the notification
    is only delivered if the transaction commits.
    """
    for obj in session.dirty | session.new:
        if not isinstance(obj, Source):
            continue
        history = get_history(obj, "status")
        if not history.has_changes():
            continue
        event_bus.notify(
            SourceStatusEvent(
                wikidata_ids=[subject.wikidata_id for subject in obj.subjects],
                source_id=str(obj.id),
                status=obj.status.value,
                http_status_code=obj.http_status_code,
            ),
            session,
        )
