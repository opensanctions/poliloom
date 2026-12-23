"""Pydantic schemas for API requests and responses."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
)

from ..models import SourceStatus, WikidataEntity


class UUIDBaseModel(BaseModel):
    """Base model with automatic UUID to string serialization."""

    @field_serializer("id", when_used="always", check_fields=False)
    def serialize_uuid(self, value: UUID) -> str:
        return str(value) if value else None

    model_config = ConfigDict(from_attributes=True)


class SourceResponse(UUIDBaseModel):
    """Schema for source data."""

    id: UUID
    url: str
    fetch_timestamp: datetime | None = None
    status: SourceStatus
    http_status_code: int | None = None
    language_qids: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("language_qids", "source_languages"),
    )

    @field_validator("language_qids", mode="before")
    @classmethod
    def extract_language_qids(cls, v):
        if v is None:
            return []
        if isinstance(v, list) and v and hasattr(v[0], "language_id"):
            return [link.language_id for link in v]
        return v


class TermMaps(BaseModel):
    """Language-keyed term maps of a Wikidata entity."""

    labels: dict[str, str]
    descriptions: dict[str, str]
    aliases: dict[str, list[str]]

    @classmethod
    def from_entity(cls, entity: WikidataEntity) -> "TermMaps":
        """Build from a WikidataEntity's language-keyed term columns."""
        return cls(
            labels=entity.labels,
            descriptions=entity.descriptions,
            aliases=entity.aliases,
        )


class TermLabels(BaseModel):
    """Labels-only term map, sent by list endpoints that render a single label."""

    labels: dict[str, str]


class StatementResponse(UUIDBaseModel):
    """Cached Wikidata statement document shown as review context."""

    id: UUID
    document: dict
    entity_terms: TermMaps | None = None  # Terms of the statement's value entity


class PassageResponse(UUIDBaseModel):
    """Half-open range of body text nodes with UTF-16 offsets in the archived HTML."""

    id: UUID
    quotation: str
    start_node: int
    start_offset: int
    end_node: int
    end_offset: int


class ActionEvidenceResponse(BaseModel):
    """Passages from a single source cited by an action."""

    source: SourceResponse
    passages: list[PassageResponse]


class ActionResponse(UUIDBaseModel):
    """Statement proposal pending or undergoing review."""

    id: UUID
    target_wikidata_statement_id: str | None
    before: dict | None
    after: dict
    references_to_add: list[dict]
    group_key: str
    change: Literal["add", "refine", "reference"]
    entity_terms: TermMaps | None = None  # Terms of the action's value entity
    evidence: list[ActionEvidenceResponse] = []


class PoliticianResponse(BaseModel):
    """Politician with context statements and reviewable actions."""

    wikidata_id: str
    terms: TermMaps
    sources: list[SourceResponse] = []
    statements: list[StatementResponse] = []
    actions: list[ActionResponse] = []


class ClaimPoliticianResponse(BaseModel):
    """Claimed politician QID, or null when no review work is available."""

    wikidata_id: str | None = None


class SubmittedAction(BaseModel):
    """Decision on an existing claimed action, without modifying the proposal."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    is_accepted: bool


class PatchActionsRequest(BaseModel):
    """Request body for PATCH /politicians/{qid}/actions."""

    model_config = ConfigDict(extra="forbid")

    actions: list[SubmittedAction]
    skips: list[UUID] = []  # Action IDs to skip for this user


class PatchActionsResponse(BaseModel):
    """Result of recording decisions and skips, not of applying them to Wikidata."""

    success: bool
    message: str
    errors: list[str] = []


class CreateSourceRequest(BaseModel):
    """Request body for POST /politicians/{qid}/sources."""

    url: str


class LanguageResponse(BaseModel):
    """Schema for language response."""

    wikidata_id: str
    terms: TermLabels
    wikimedia_code: str | None = None
    iso_639_1: str | None = None
    iso_639_3: str | None = None
    sources_count: int

    model_config = ConfigDict(from_attributes=True)


class CountryResponse(BaseModel):
    """Schema for country response."""

    wikidata_id: str
    terms: TermLabels
    citizenships_count: int

    model_config = ConfigDict(from_attributes=True)


class EntitySearchResponse(BaseModel):
    """Unified schema for entity search results."""

    wikidata_id: str
    terms: TermMaps

    model_config = ConfigDict(from_attributes=True)


class UserSettingsResponse(BaseModel):
    """Reading languages are null until the reviewer confirms them."""

    tutorial_completed: bool = False
    reading_language_qids: list[str] | None = None

    model_config = ConfigDict(from_attributes=True)


class UserSettingsPatch(BaseModel):
    """Partial settings update body for PATCH /settings."""

    tutorial_completed: bool = False
    reading_language_qids: list[str] = Field(default_factory=list, min_length=1)
