"""Archive one Pydantic AI message history per enrichment agent run."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import fsspec
from pydantic_ai import ModelMessage, ModelMessagesTypeAdapter, capture_run_messages

logger = logging.getLogger(__name__)


def _write_session(agent: str, wikidata_id: str, messages: list[ModelMessage]) -> None:
    root = os.getenv("POLILOOM_SESSIONS_ROOT", "./sessions")
    path = os.path.join(root, wikidata_id, agent, f"{messages[0].run_id}.json")
    fs, key = fsspec.core.url_to_fs(path, auto_mkdir=True)
    fs.pipe_file(key, ModelMessagesTypeAdapter.dump_json(messages))


@asynccontextmanager
async def record_session(agent: str, wikidata_id: str) -> AsyncIterator[None]:
    """Keep partial transcripts on failure without changing the agent's outcome."""
    with capture_run_messages() as messages:
        try:
            yield
        finally:
            if messages:
                try:
                    await asyncio.to_thread(
                        _write_session, agent, wikidata_id, messages
                    )
                except Exception:
                    logger.exception(
                        "Failed to save agent transcript: %s/%s/%s",
                        wikidata_id,
                        agent,
                        messages[0].run_id,
                    )
