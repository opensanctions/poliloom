"""Source passages shared by actions about the same subject."""

from sqlalchemy import Column, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base


class Passage(Base):
    __tablename__ = "passages"

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    subject_id = Column(
        String,
        ForeignKey("wikidata_entities.wikidata_id", ondelete="CASCADE"),
        nullable=False,
    )
    source_id = Column(
        UUID(as_uuid=True), ForeignKey("sources.id"), nullable=False, index=True
    )
    quotation = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )

    # Quotations can exceed PostgreSQL's btree entry size limit.
    __table_args__ = (
        Index(
            "uq_passages_quotation",
            subject_id,
            source_id,
            func.md5(quotation),
            unique=True,
        ),
    )
    subject = relationship("WikidataEntity", back_populates="passages")
    source = relationship("Source")
