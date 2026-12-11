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

    id: str
    types: list[str]  # Entity types (e.g., ['Location', 'Country'])
    labels: list[str]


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
    task = client.create_index(index_name, {"primaryKey": "id"})
    wait_for_task(task.task_uid)

    task = client.index(index_name).update_settings(
        {
            "searchableAttributes": ["labels"],
            "filterableAttributes": ["types"],
            "displayedAttributes": ["id", "types", "labels"],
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


def index_documents(
    documents: list[SearchDocument], *, index_name: str = INDEX_NAME
) -> int | None:
    """Index documents to Meilisearch.

    Returns immediately without waiting, allowing Meilisearch's
    auto-batching to combine consecutive requests for faster indexing.

    Args:
        documents: List of SearchDocument dicts with 'id', 'types', and 'labels'
        index_name: Destination index, either live or a rebuild in progress

    Returns:
        Task UID for tracking, or None if no documents
    """
    if not documents:
        return None

    index = get_client().index(index_name)
    task = index.add_documents(documents)
    return task.task_uid


def delete_documents(document_ids: list[str], batch_size: int = 10000) -> int:
    """Delete documents from Meilisearch by ID.

    Sends deletes in batches without waiting, matching the fire-and-forget
    pattern used by index_documents and letting Meilisearch auto-batch.

    Args:
        document_ids: List of document IDs (wikidata_ids) to delete
        batch_size: Number of IDs per batch (default 10000)

    Returns:
        Number of documents requested for deletion
    """
    if not document_ids:
        return 0

    index = get_client().index(INDEX_NAME)
    for i in range(0, len(document_ids), batch_size):
        batch = document_ids[i : i + batch_size]
        index.delete_documents(batch)

    return len(document_ids)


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
        List of document IDs (wikidata_ids) ordered by relevance
    """
    index = get_client().index(INDEX_NAME)
    search_params: dict = {"limit": limit}
    if entity_type:
        search_params["filter"] = f"types = '{entity_type}'"

    results = index.search(query, search_params)
    return [hit["id"] for hit in results["hits"]]
