"""Meilisearch functions for entity search.

Thin wrappers around Meilisearch for indexing and searching entities.
Serves searches from the 'entities' index with type-based filtering.
"""

import logging
import os
from typing import TypedDict
from urllib import parse

import meilisearch
from dotenv import load_dotenv
from meilisearch.models.task import Batch
from pydantic import BaseModel

# Single index for all searchable entities
INDEX_NAME = "entities"


class SearchDocument(TypedDict):
    """Document format for Meilisearch indexing."""

    document_id: str
    id: str  # Wikidata QID shared by all names for this entity
    types: list[str]
    label: str


load_dotenv()

logger = logging.getLogger(__name__)

_client: meilisearch.Client | None = None


def get_client() -> meilisearch.Client:
    """Get the shared Meilisearch client, creating it on first use."""
    global _client
    if _client is None:
        url = os.getenv("MEILI_URL", "http://localhost:7700")
        _client = meilisearch.Client(url, os.getenv("MEILI_MASTER_KEY"))
    return _client


class BatchPage(BaseModel):
    """GET /batches response, typed from the API instead of the SDK's BatchResults.

    The API types `from` as nullable and returns null for an empty page; the
    SDK declares it as an int, so empty status pages raise on deserialization.
    """

    results: list[Batch]
    total: int


def get_batches(status: str, limit: int = 10) -> BatchPage:
    """Fetch one page of batches matching a status."""
    client = get_client()
    query = parse.urlencode({"statuses": status, "limit": limit})
    raw = client.http.get(f"{client.config.paths.batch}?{query}")
    return BatchPage(**raw)


def wait_for_task(task_uid: int, *, ignore_error_code: str | None = None) -> None:
    """Wait for a task and raise if Meilisearch did not complete it successfully."""
    task = get_client().wait_for_task(
        task_uid, timeout_in_ms=60 * 60 * 1000, interval_in_ms=1000
    )
    error = task.error or {}
    if task.status == "succeeded" or (
        ignore_error_code and error.get("code") == ignore_error_code
    ):
        return
    raise meilisearch.errors.MeilisearchError(
        f"Task {task_uid} {task.status}: {error.get('message') or task.type}"
    )


def create_index(index_name: str = INDEX_NAME) -> None:
    """Create an entity search index with the standard settings."""
    logger.info(f"Creating index '{index_name}'")
    client = get_client()
    task = client.create_index(index_name, {"primaryKey": "document_id"})
    wait_for_task(task.task_uid)

    task = client.index(index_name).update_settings(
        {
            "searchableAttributes": ["label"],
            "distinctAttribute": "id",
            "filterableAttributes": ["types"],
            "displayedAttributes": ["id", "types", "label"],
        }
    )
    wait_for_task(task.task_uid)


def swap_indexes(first: str, second: str) -> None:
    """Atomically exchange two indexes and confirm the swap succeeded."""
    task = get_client().swap_indexes([{"indexes": [first, second]}])
    wait_for_task(task.task_uid)


def delete_index(index_name: str = INDEX_NAME) -> None:
    """Delete an index if it exists."""
    try:
        logger.info(f"Deleting index '{index_name}'")
        task = get_client().delete_index(index_name)
        wait_for_task(task.task_uid, ignore_error_code="index_not_found")
    except meilisearch.errors.MeilisearchApiError as e:
        if e.code != "index_not_found":
            raise
        logger.debug(f"Index '{index_name}' does not exist, nothing to delete")


def index_exists() -> bool:
    """Check whether the live index exists."""
    try:
        get_client().get_index(INDEX_NAME)
    except meilisearch.errors.MeilisearchApiError as e:
        if e.code != "index_not_found":
            raise
        return False
    return True


def search(
    query: str,
    entity_type: str | None = None,
    limit: int = 100,
) -> list[str]:
    """Search Meilisearch for entities by label.

    Args:
        query: Search query text
        entity_type: Optional type filter (e.g., 'Location', 'Politician')
        limit: Maximum number of results

    Returns:
        Distinct Wikidata QIDs ordered by relevance
    """
    index = get_client().index(INDEX_NAME)
    search_params: dict = {"limit": limit, "attributesToRetrieve": ["id"]}
    if entity_type:
        search_params["filter"] = f"types = '{entity_type}'"

    results = index.search(query, search_params)
    return [hit["id"] for hit in results["hits"]]
