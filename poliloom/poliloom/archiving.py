"""Archiving: page fetching, storage, and source processing pipeline."""

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime

from bs4 import BeautifulSoup
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright
from pydantic_ai import AgentRunError
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from unmhtml import load_mhtml, to_standalone_html

from . import USER_AGENT
from .evidence import extract_evidence
from .models import (
    Language,
    Passage,
    Politician,
    Source,
    SourceLanguage,
    SourceStatus,
)
from .storage import StorageFactory

logger = logging.getLogger(__name__)

# Page fetch timeout in milliseconds (60 seconds)
PAGE_FETCH_TIMEOUT_MS = 60000


class PageFetchError(Exception):
    """Error fetching a web page."""

    def __init__(self, message: str, http_status_code: int | None = None):
        super().__init__(message)
        self.http_status_code = http_status_code


@dataclass
class FetchedPage:
    """Result of fetching a web page."""

    mhtml: str
    html: str | None


def convert_mhtml_to_html(mhtml_content: str | None) -> str | None:
    """Convert MHTML content to HTML, returning None on failure."""
    if not mhtml_content:
        return None

    try:
        return to_standalone_html(load_mhtml(mhtml_content))
    except (ValueError, LookupError) as e:
        logger.warning(f"Failed to convert MHTML to HTML: {e}")
        return None


async def fetch_page(url: str) -> FetchedPage:
    """Keep navigation failures distinct from faults in the browser service."""
    async with (
        async_playwright() as p,
        await p.chromium.connect(os.environ["PLAYWRIGHT_WS_ENDPOINT"]) as browser,
    ):
        context = await browser.new_context(user_agent=USER_AGENT)
        page = await context.new_page()
        try:
            response = await page.goto(
                url, wait_until="load", timeout=PAGE_FETCH_TIMEOUT_MS
            )
        except PlaywrightError as exc:
            if not browser.is_connected():
                raise
            raise PageFetchError(str(exc)) from exc

        if response is None:
            raise PageFetchError(f"No response received: {url}")
        if not response.ok:
            raise PageFetchError(f"HTTP {response.status}: {url}", response.status)

        cdp_session = await context.new_cdp_session(page)
        snapshot = await cdp_session.send("Page.captureSnapshot", {"format": "mhtml"})
        mhtml = snapshot["data"]
        return FetchedPage(mhtml=mhtml, html=convert_mhtml_to_html(mhtml))


# --- Archived content storage ---


def read_archived_content(path_root: str, extension: str) -> str:
    """Read content for a source.

    Args:
        path_root: The path root (timestamp/url_hash) from Source.path_root
        extension: File extension (e.g., 'md', 'html', 'mhtml')

    Returns:
        The file content as a string

    Raises:
        FileNotFoundError: If the file doesn't exist
    """
    archive_root = os.getenv("POLILOOM_ARCHIVE_ROOT", "./archives")

    file_path = os.path.join(archive_root, f"{path_root}.{extension}")

    backend = StorageFactory.get_backend(file_path)
    if not backend.exists(file_path):
        raise FileNotFoundError(f"Archived file not found: {file_path}")

    with backend.open(file_path, "r") as f:
        return f.read()


def save_archived_content(
    path_root: str,
    extension: str,
    content: str,
) -> str:
    """Save content for a source.

    Args:
        path_root: The path root (timestamp/url_hash) from Source.path_root
        extension: File extension (e.g., 'md', 'html', 'mhtml')
        content: The content to save

    Returns:
        The path where the file was saved
    """
    archive_root = os.getenv("POLILOOM_ARCHIVE_ROOT", "./archives")

    file_path = os.path.join(archive_root, f"{path_root}.{extension}")

    backend = StorageFactory.get_backend(file_path)
    with backend.open(file_path, "w") as f:
        f.write(content)

    return file_path


# --- Source processing ---


def extract_permanent_url(html_content: str) -> str | None:
    """Extract Wikipedia permanent URL with oldid from HTML content.

    Uses the Wikipedia sidebar's permanent link element (id="t-permalink") to extract
    the canonical permanent URL. This handles redirects correctly since the permanent
    link always points to the actual page revision being viewed.

    Args:
        html_content: The HTML content to search

    Returns:
        The permanent URL with oldid (e.g., "https://en.wikipedia.org/w/index.php?title=Page&oldid=123456789"),
        or None if not found
    """
    try:
        soup = BeautifulSoup(html_content, "html.parser")
        permalink_element = soup.find(id="t-permalink")

        if not permalink_element:
            logger.debug("No t-permalink element found in HTML")
            return None

        anchor = permalink_element.find("a")
        if not anchor or not anchor.get("href"):
            logger.debug("No anchor with href found in t-permalink element")
            return None

        permanent_url = anchor["href"]
        logger.debug(f"Found permanent URL via t-permalink: {permanent_url}")
        return permanent_url

    except (KeyError, TypeError, ValueError) as e:
        logger.warning(f"Error extracting permanent URL: {e}")
        return None


def _detect_source_language(source: Source, html: str, db: Session) -> None:
    """Link a non-Wikipedia source to the language declared by its HTML."""
    soup = BeautifulSoup(html, "html.parser")
    html_element = soup.find("html")
    lang = html_element.get("lang") if html_element else None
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


async def extract_source(db: Session, source: Source, politician: Politician) -> None:
    """Archive and store passages. Sources with new evidence await the editor."""
    try:
        # Fetch & archive
        fetched = await fetch_page(source.url)
        now = datetime.now(UTC)

        if source.wikipedia_project_id and fetched.html:
            permanent_url = extract_permanent_url(fetched.html)
            if permanent_url:
                logger.info(f"Extracted permanent URL: {permanent_url}")
                source.permanent_url = permanent_url

        source.url_hash = Source._generate_url_hash(source.url)
        source.fetch_timestamp = now
        db.flush()

        if source.wikipedia_project_id:
            source.link_languages_from_project(db)
        elif fetched.html:
            _detect_source_language(source, fetched.html, db)
        db.flush()

        if fetched.mhtml:
            path = save_archived_content(source.path_root, "mhtml", fetched.mhtml)
            logger.info(f"Saved MHTML archive: {path}")
        if fetched.html:
            path = save_archived_content(source.path_root, "html", fetched.html)
            logger.info(f"Saved HTML: {path}")
        # Release the database connection while waiting for the extractor.
        source_id, politician_id = source.id, politician.id
        path_root = source.path_root
        name = politician.wikidata_entity.resolved_label or politician.wikidata_id
        db.commit()

        html = read_archived_content(path_root, "html") if fetched.html else None
        content = (
            " ".join(BeautifulSoup(html, "html.parser").get_text(" ").split())
            if html
            else ""
        )
        if not content:
            source.status = SourceStatus.INVALID_CONTENT
        elif quotations := await extract_evidence(content, name):
            db.execute(
                insert(Passage).on_conflict_do_nothing(),
                [
                    {
                        "politician_id": politician_id,
                        "source_id": source_id,
                        "quotation": q,
                    }
                    for q in quotations
                ],
            )
        else:
            source.status = SourceStatus.DONE
    except PageFetchError as exc:
        logger.warning("Fetch error for source %s: %s", source.id, exc)
        source.status = SourceStatus.FETCH_ERROR
        source.http_status_code = exc.http_status_code
    except Exception as exc:
        db.rollback()
        logger.exception("Processing failed for source %s", source.id)
        if isinstance(exc, PlaywrightError):
            source.status = SourceStatus.BROWSER_ERROR
        elif isinstance(exc, AgentRunError):
            source.status = SourceStatus.ENRICHMENT_ERROR
        else:
            source.status = SourceStatus.INTERNAL_ERROR
    db.commit()
