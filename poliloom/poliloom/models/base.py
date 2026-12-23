"""Base classes, mixins, and enums for PoliLoom models."""

from enum import Enum
from typing import ClassVar

from sqlalchemy import Column, DateTime, String, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, declarative_base

Base = declarative_base()


class PropertyType(str, Enum):
    """Enumeration of allowed property types for politician properties."""

    BIRTH_DATE = "P569"
    DEATH_DATE = "P570"
    BIRTHPLACE = "P19"
    POSITION = "P39"
    CITIZENSHIP = "P27"


class RelationType(str, Enum):
    """Enumeration of Wikidata relation types."""

    SUBCLASS_OF = "P279"  # Subclass of relation
    INSTANCE_OF = "P31"  # Instance of relation
    PART_OF = "P361"  # Part of relation
    LOCATED_IN = "P131"  # Located in administrative territorial entity
    COUNTRY = "P17"  # Country relation
    APPLIES_TO_JURISDICTION = "P1001"  # Applies to jurisdiction relation
    LANGUAGE_OF_WORK = "P407"  # Language of work or name relation


class TimestampMixin:
    """Mixin for adding timestamp fields."""

    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class UpsertMixin:
    """Mixin for adding batch upsert functionality."""

    # Override this in subclasses to specify which columns to update on conflict
    _upsert_update_columns: ClassVar[list[str]] = []
    # Override this in subclasses to specify the conflict columns (defaults to primary key)
    _upsert_conflict_columns = None

    @classmethod
    def upsert_batch(cls, session: Session, data: list[dict]) -> None:
        """Upsert a batch of records."""
        if not data:
            return

        stmt = insert(cls).values(data)

        # Use specified conflict columns or default to primary key
        conflict_columns = cls._upsert_conflict_columns
        if conflict_columns is None:
            conflict_columns = [col.name for col in cls.__table__.primary_key.columns]

        # Do not skip identical updates: dump GC relies on the updated_at trigger
        # to mark unchanged rows as seen.
        if cls._upsert_update_columns:
            update_dict = {
                col: getattr(stmt.excluded, col) for col in cls._upsert_update_columns
            }
            stmt = stmt.on_conflict_do_update(
                index_elements=conflict_columns, set_=update_dict
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=conflict_columns)

        session.execute(stmt)


class LanguageCodeMixin:
    """Mixin for adding language code fields."""

    iso_639_1 = Column(
        String, index=True
    )  # P218: ISO 639-1 language code (2 characters)
    iso_639_2 = Column(
        String, index=True
    )  # P219: ISO 639-2 language code (3 characters)
    iso_639_3 = Column(
        String, index=True
    )  # P220: ISO 639-3 language code (3 characters)
    wikimedia_code = Column(String, index=True)  # P424: Wikimedia language code
