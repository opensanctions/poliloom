"""Archiving: page fetching, storage, and source processing pipeline."""

import logging
import os

from bs4 import BeautifulSoup
from pravda import InfrastructureError, Pravda, Storage
from pydantic_ai import AgentRunError
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import USER_AGENT
from .agent_context import entity_context, prompt_languages
from .evidence import extract_evidence
from .models import (
    Language,
    Passage,
    Politician,
    Source,
    SourceLanguage,
    SourceStatus,
)

logger = logging.getLogger(__name__)


def archive_storage() -> Storage:
    return Storage.from_url(os.getenv("POLILOOM_ARCHIVE_ROOT", "./archives"))


def _detect_source_language(
    source: Source, document: BeautifulSoup, db: Session
) -> None:
    """Link a non-Wikipedia source to the language declared by its HTML."""
    lang = document.html.get("lang") if document.html else None
    if not isinstance(lang, str) or not lang.strip():
        logger.debug("No HTML language found for source %s", source.id)
        return

    primary_code = lang.strip().lower().split("-", 1)[0]
    languages = db.scalars(
        select(Language).where(
            or_(
                Language.iso_639_1 == primary_code,
                Language.iso_639_2 == primary_code,
                Language.iso_639_3 == primary_code,
            )
        )
    ).all()
    if not languages:
        logger.debug(
            "No language entity found for source %s HTML language %s",
            source.id,
            primary_code,
        )
        return

    language = min(
        languages,
        key=lambda item: (
            item.iso_639_1 != primary_code,
            item.iso_639_2 != primary_code,
            item.iso_639_3 != primary_code,
        ),
    )
    if any(
        link.language_id == language.wikidata_id for link in source.source_languages
    ):
        return

    source.source_languages.append(SourceLanguage(language_id=language.wikidata_id))
    logger.info(
        "Linked source %s to detected language %s", source.id, language.wikidata_id
    )


async def _extract_passages(
    db: Session, source: Source, politician: Politician, html: bytes
) -> None:
    document = BeautifulSoup(html.decode(), "html.parser")
    if source.wikipedia_project_id:
        # The revision link points at the actual article even after a redirect.
        link = document.select_one("#t-permalink a[href]")
        source.permanent_url = link["href"] if link else None
        source.link_languages_from_project(db)
    else:
        _detect_source_language(source, document, db)

    content = " ".join(document.get_text(" ").split())
    if not content:
        source.status = SourceStatus.INVALID_CONTENT
        return

    source_id = source.id
    wikidata_id = politician.wikidata_id
    languages = prompt_languages(db, {source_id})
    entities = entity_context(db, {wikidata_id}, languages)
    # Keep the review document even if the extractor fails.
    db.commit()
    quotations = await extract_evidence(content, wikidata_id, entities)
    if not quotations:
        source.status = SourceStatus.DONE
        return

    db.execute(
        insert(Passage).on_conflict_do_nothing(),
        [
            {"subject_id": wikidata_id, "source_id": source_id, "quotation": quote}
            for quote in quotations
        ],
    )


async def extract_source(db: Session, source: Source, politician: Politician) -> None:
    """Archive and store passages. Sources with new evidence await the editor."""
    try:
        storage = archive_storage()
        pravda = Pravda(
            os.environ["PLAYWRIGHT_WS_ENDPOINT"], storage, user_agent=USER_AGENT
        )
        url = source.url
        db.commit()  # Release the connection during capture.
        snapshot = await pravda.capture(url)
        source.record_snapshot(snapshot)
        if (
            snapshot.error
            or snapshot.http_status is None
            or not 200 <= snapshot.http_status < 300
        ):
            source.status = SourceStatus.FETCH_ERROR
        elif snapshot.rendered_html is None:
            source.status = SourceStatus.INVALID_CONTENT
        else:
            db.commit()  # Retain the snapshot independently of HTML derivation.
            path = await snapshot.derive_standalone_html(storage)
            html = await storage.read_artifact(path)
            source.standalone_html = path
            await _extract_passages(db, source, politician, html)
    except Exception as exc:
        db.rollback()
        logger.exception("Processing failed for source %s", source.id)
        if isinstance(exc, InfrastructureError):
            source.status = SourceStatus.BROWSER_ERROR
        elif isinstance(exc, AgentRunError):
            source.status = SourceStatus.ENRICHMENT_ERROR
        else:
            source.status = SourceStatus.INTERNAL_ERROR
    db.commit()
