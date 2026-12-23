"""API endpoints for entities like languages and countries."""

from enum import Enum

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db_session
from ..models import (
    Country,
    Language,
    Location,
    Politician,
    Position,
    Statement,
    WikidataEntity,
    WikipediaLink,
    WikipediaProject,
)
from ..models.base import RelationType
from ..models.wikidata import WikidataRelation
from .auth import User, get_current_user
from .schemas import (
    CountryResponse,
    EntitySearchResponse,
    LanguageResponse,
    TermLabels,
    TermMaps,
)

router = APIRouter()


# =============================================================================
# List Endpoints - Fast, flat data for filter dropdowns
# =============================================================================


@router.get("/languages", response_model=list[LanguageResponse])
async def get_languages(
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Retrieve languages with source counts for filter dropdowns.

    Only languages with at least one linked source are returned. The counts are
    aggregated separately from the label maps: grouping over the label column
    would hash every language's label map once per link row.
    """
    counts = (
        select(
            WikidataRelation.parent_entity_id.label("language_id"),
            func.count().label("sources_count"),
        )
        .join(
            WikipediaProject,
            WikipediaProject.wikidata_id == WikidataRelation.child_entity_id,
        )
        .join(WikipediaProject.wikipedia_links)
        .join(Politician, Politician.wikidata_id == WikipediaLink.subject_id)
        .where(WikidataRelation.relation_type == RelationType.LANGUAGE_OF_WORK)
        .group_by(WikidataRelation.parent_entity_id)
        .subquery()
    )

    query = (
        select(
            Language.wikidata_id,
            WikidataEntity.labels,
            Language.wikimedia_code,
            Language.iso_639_1,
            Language.iso_639_3,
            counts.c.sources_count,
        )
        .join(Language.wikidata_entity)
        .join(counts, counts.c.language_id == Language.wikidata_id)
        .order_by(counts.c.sources_count.desc())
    )

    return [
        LanguageResponse(
            wikidata_id=row.wikidata_id,
            terms=TermLabels(labels=row.labels),
            wikimedia_code=row.wikimedia_code,
            iso_639_1=row.iso_639_1,
            iso_639_3=row.iso_639_3,
            sources_count=row.sources_count,
        )
        for row in db.execute(query)
    ]


@router.get("/countries", response_model=list[CountryResponse])
async def get_countries(
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Retrieve all countries with citizenship counts for filter dropdowns.

    The citizenship count is the number of live P27 citizenship statements
    pointing at the country. Returns a flat list ordered by citizenship count.
    For searching countries, use /entities/search with type=country.

    The counts are aggregated separately from the label maps: grouping over the
    label column would hash every country's label map once per statement.
    """
    counts = (
        select(
            Statement.entity_id.label("country_id"),
            func.count().label("citizenships_count"),
        )
        .join(Politician, Politician.wikidata_id == Statement.subject_id)
        .where(Statement.property_id == "P27")
        .group_by(Statement.entity_id)
        .subquery()
    )

    query = (
        select(
            Country.wikidata_id,
            WikidataEntity.labels,
            counts.c.citizenships_count,
        )
        .join(Country.wikidata_entity)
        .join(counts, counts.c.country_id == Country.wikidata_id)
        .order_by(counts.c.citizenships_count.desc())
    )

    return [
        CountryResponse(
            wikidata_id=row.wikidata_id,
            terms=TermLabels(labels=row.labels),
            citizenships_count=row.citizenships_count,
        )
        for row in db.execute(query)
    ]


# =============================================================================
# Search Endpoints - With hierarchy/descriptions for entity selection
# =============================================================================


class EntityType(str, Enum):
    politician = "politician"
    position = "position"
    location = "location"
    country = "country"


ENTITY_TYPE_MODELS: dict[EntityType, type] = {
    EntityType.politician: Politician,
    EntityType.position: Position,
    EntityType.location: Location,
    EntityType.country: Country,
}


@router.get("/entities/search", response_model=list[EntitySearchResponse])
async def search_entities(
    q: str = Query(..., min_length=1, description="Search query"),
    type: EntityType = Query(..., description="Entity type"),
    limit: int = Query(default=50, le=100, description="Maximum number of results"),
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Search entities by label or alias."""
    model_class = ENTITY_TYPE_MODELS[type]

    entity_ids = model_class.find_similar(q, limit=limit)
    if not entity_ids:
        return []

    query = (
        select(WikidataEntity)
        .join(model_class)
        .where(model_class.wikidata_id.in_(entity_ids))
    )
    entities = {e.wikidata_id: e for e in db.scalars(query)}
    return [
        EntitySearchResponse(wikidata_id=qid, terms=TermMaps.from_entity(entities[qid]))
        for qid in entity_ids
        if qid in entities
    ]
