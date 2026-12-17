"""Source passages shared by actions about the same politician."""

from sqlalchemy import Column, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base


class Passage(Base):
    __tablename__ = "passages"

    id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    politician_id = Column(
        UUID(as_uuid=True),
        ForeignKey("politicians.id", ondelete="CASCADE"),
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
            politician_id,
            source_id,
            func.md5(quotation),
            unique=True,
        ),
    )
    politician = relationship("Politician")
    source = relationship("Source")
