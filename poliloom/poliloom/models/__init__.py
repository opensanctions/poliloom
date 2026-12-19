"""PoliLoom models package - organized by domain."""

# Action domain
from .action import Action, ActionClaim, ActionEvidence, ActionSkip

# Base classes and utilities
from .base import (
    Base,
    LanguageCodeMixin,
    PropertyType,
    RelationType,
    TimestampMixin,
    UpsertMixin,
)

# Supporting entities
from .entities import Country, Language, Location, Position, WikipediaProject

# Evidence
from .evidence import Passage

# Politician domain
from .politician import (
    Politician,
    WikipediaLink,
)

# Sources
from .source import (
    EntitySource,
    Source,
    SourceLanguage,
    SourceStatus,
)

# Statement domain
from .statement import Statement

# User interaction
from .user import UserSettings

# Wikidata infrastructure
from .wikidata import (
    DownloadAlreadyCompleteError,
    DownloadInProgressError,
    WikidataDump,
    WikidataEntity,
    WikidataEntityMixin,
    WikidataRelation,
)

__all__ = [
    # Actions
    "Action",
    "ActionClaim",
    "ActionEvidence",
    "ActionSkip",
    # Base
    "Base",
    # Entities
    "Country",
    # Wikidata
    "DownloadAlreadyCompleteError",
    "DownloadInProgressError",
    "EntitySource",
    # User
    "Language",
    "LanguageCodeMixin",
    "Location",
    "Passage",
    # Politician
    "Politician",
    "Position",
    "PropertyType",
    "RelationType",
    # Sources
    "Source",
    "SourceLanguage",
    "SourceStatus",
    "Statement",
    "TimestampMixin",
    "UpsertMixin",
    "UserSettings",
    "WikidataDump",
    "WikidataEntity",
    "WikidataEntityMixin",
    "WikidataRelation",
    "WikipediaLink",
    "WikipediaProject",
]
