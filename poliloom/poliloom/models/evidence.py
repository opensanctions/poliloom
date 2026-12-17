"""Verified passages collected independently of review actions."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base


class Extraction(Base):
    """One successful evidence extraction, possibly with no passages."""

    __tablename__ = "extractions"

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    politician_id = Column(
        UUID(as_uuid=True),
        ForeignKey("politicians.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id = Column(
        UUID(as_uuid=True), ForeignKey("sources.id"), nullable=False, index=True
    )
    model = Column(String, nullable=False)
    version = Column(String, nullable=False)
    usage = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    politician = relationship("Politician")
    source = relationship("Source")
    passages = relationship(
        "Passage",
        back_populates="extraction",
        order_by="Passage.ordinal",
        cascade="all, delete-orphan",
    )


class Passage(Base):
    """A verbatim excerpt of the normalized text supplied to the extractor."""

    __tablename__ = "passages"
    __table_args__ = (
        UniqueConstraint(
            "extraction_id", "ordinal", name="uq_passages_extraction_ordinal"
        ),
    )

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    extraction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("extractions.id", ondelete="CASCADE"),
        nullable=False,
    )
    ordinal = Column(Integer, nullable=False)
    quotation = Column(Text, nullable=False)

    extraction = relationship("Extraction", back_populates="passages")
