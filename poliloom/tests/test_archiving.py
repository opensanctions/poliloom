"""Tests for the archiving module: page fetching, MHTML conversion, and source processing."""

from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from pydantic_ai import ModelAPIError

from poliloom import __version__
from poliloom.archiving import (
    FetchedPage,
    PageFetchError,
    convert_mhtml_to_html,
    extract_permanent_url,
    fetch_page,
    process_source,
)
from poliloom.enrichment import extraction_agent, mapping_agent
from poliloom.evidence import evidence_agent
from poliloom.models import (
    Action,
    Extraction,
    Source,
    SourceError,
    SourceStatus,
)

from .conftest import structured_responses


@pytest.fixture
def playwright_goto():
    """Mock Playwright and let fetch tests configure the navigation outcome."""
    goto = AsyncMock(return_value=Mock(ok=True, status=200))
    cdp_session = Mock(send=AsyncMock(return_value={"data": "<mhtml>content</mhtml>"}))
    context = Mock(
        new_page=AsyncMock(return_value=Mock(goto=goto)),
        new_cdp_session=AsyncMock(return_value=cdp_session),
    )
    browser = Mock(new_context=AsyncMock(return_value=context), close=AsyncMock())
    playwright = Mock(chromium=Mock(connect=AsyncMock(return_value=browser)))
    manager = MagicMock()
    manager.__aenter__.return_value = playwright

    with patch("poliloom.archiving.async_playwright", return_value=manager):
        yield goto


class TestFetchPage:
    @pytest.mark.asyncio
    async def test_fetch_page_success(self, playwright_goto):
        with patch(
            "poliloom.archiving.convert_mhtml_to_html",
            return_value="<html>converted</html>",
        ):
            result = await fetch_page("https://example.com/page")

        assert result == FetchedPage(
            mhtml="<mhtml>content</mhtml>", html="<html>converted</html>"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("outcome", "message", "error_type", "http_status_code"),
        [
            pytest.param(
                Mock(ok=False, status=404),
                "HTTP 404",
                "FETCH_ERROR",
                404,
                id="http_error",
            ),
            pytest.param(None, "No response", "NO_RESPONSE", None, id="no_response"),
            pytest.param(
                PlaywrightTimeoutError("Timed out"),
                "Timeout",
                "TIMEOUT",
                None,
                id="timeout",
            ),
            pytest.param(
                PlaywrightError("Browser crashed"),
                "Browser error",
                "BROWSER_ERROR",
                None,
                id="browser_error",
            ),
        ],
    )
    async def test_fetch_page_error(
        self, playwright_goto, outcome, message, error_type, http_status_code
    ):
        if isinstance(outcome, PlaywrightError):
            playwright_goto.side_effect = outcome
        else:
            playwright_goto.return_value = outcome

        with pytest.raises(PageFetchError, match=message) as exc:
            await fetch_page("https://example.com/page")

        assert exc.value.error_type == error_type
        assert exc.value.http_status_code == http_status_code


class TestExtractPermanentUrl:
    """Test extract_permanent_url function using t-permalink element."""

    def test_extract_permanent_url_basic(self):
        """Test extracting permanent URL from t-permalink element."""
        html_snippet = """
        <li id="t-permalink" class="mw-list-item">
            <a href="https://en.wikipedia.org/w/index.php?title=Mirjam_Blaak&oldid=1314222018"
               title="Permanent link to this revision of this page">
                <span>Permanent link</span>
            </a>
        </li>
        """

        permanent_url = extract_permanent_url(html_snippet)
        assert (
            permanent_url
            == "https://en.wikipedia.org/w/index.php?title=Mirjam_Blaak&oldid=1314222018"
        )

    def test_extract_permanent_url_uses_t_permalink_not_other_links(self):
        """Test that only the t-permalink element is used, not other oldid links."""
        html_snippet = """
        <a href="https://en.wikipedia.org/w/index.php?title=Other_Page&oldid=9999999">Other</a>
        <li id="t-permalink" class="mw-list-item">
            <a href="https://en.wikipedia.org/w/index.php?title=Petra_Butler&oldid=1292404970">Correct</a>
        </li>
        <a href="https://en.wikipedia.org/w/index.php?title=Another_Page&oldid=8888888">Another</a>
        """

        permanent_url = extract_permanent_url(html_snippet)
        assert (
            permanent_url
            == "https://en.wikipedia.org/w/index.php?title=Petra_Butler&oldid=1292404970"
        )

    def test_extract_permanent_url_no_t_permalink_returns_none(self):
        """Test that None is returned when no t-permalink element exists."""
        html_snippet = """
        <a href="https://en.wikipedia.org/w/index.php?title=Mirjam_Blaak&oldid=1234567890">Link</a>
        """

        permanent_url = extract_permanent_url(html_snippet)
        assert permanent_url is None

    def test_extract_permanent_url_no_anchor_in_t_permalink(self):
        """Test when t-permalink exists but has no anchor tag."""
        html_snippet = """
        <li id="t-permalink" class="mw-list-item">
            <span>Permanent link</span>
        </li>
        """

        permanent_url = extract_permanent_url(html_snippet)
        assert permanent_url is None

    def test_extract_permanent_url_with_fragment(self):
        """Test that URL fragments are preserved in permanent URL."""
        html_snippet = """
        <li id="t-permalink" class="mw-list-item">
            <a href="https://en.wikipedia.org/w/index.php?title=2025_shootings&oldid=1321768448#Accused">Link</a>
        </li>
        """

        permanent_url = extract_permanent_url(html_snippet)
        assert (
            permanent_url
            == "https://en.wikipedia.org/w/index.php?title=2025_shootings&oldid=1321768448#Accused"
        )


class TestConvertMhtmlToHtml:
    """Test convert_mhtml_to_html function."""

    def test_convert_mhtml_to_html_success(self):
        mhtml_content = (
            'MIME-Version: 1.0\nContent-Type: multipart/related; boundary="page"\n\n'
            '--page\nContent-Type: text/html; charset="utf-8"\n'
            "Content-Location: https://en.wikipedia.org/wiki/Test_Page\n\n"
            '<html><body><p>Archived text</p><li id="t-permalink">'
            '<a href="/w/index.php?oldid=123">Permanent link</a>'
            "</li></body></html>\n--page--\n"
        )

        html = convert_mhtml_to_html(mhtml_content)

        assert html is not None
        assert "Archived text" in html
        assert (
            extract_permanent_url(html)
            == "https://en.wikipedia.org/w/index.php?oldid=123"
        )

    @pytest.mark.parametrize(
        "mhtml_content",
        [
            None,
            "MHTML without an HTML part",
            'Content-Type: text/html; charset="unknown-encoding"\n\n<html></html>',
        ],
    )
    def test_convert_mhtml_to_html_unusable_input(self, mhtml_content):
        assert convert_mhtml_to_html(mhtml_content) is None


@pytest.fixture
def source(db_session, sample_politician):
    """Create a source linked to sample_politician."""
    page = Source(
        url="https://en.wikipedia.org/wiki/Test_Politician",
        status=SourceStatus.PROCESSING,
    )
    db_session.add(page)
    db_session.flush()
    sample_politician.sources.append(page)
    db_session.commit()
    return page


FETCHED_PAGE = FetchedPage(mhtml="<mhtml>", html="<html><body>text</body></html>")
VALID_HTML = "<html><body>Some real text content</body></html>"


class TestProcessSource:
    """Test process_source pipeline."""

    @pytest.fixture(autouse=True)
    def empty_evidence(self):
        with evidence_agent.override(model=structured_responses({"quotations": []})):
            yield

    async def _process_html(self, html, db_session, source, sample_politician) -> None:
        fetched = FetchedPage(mhtml="<mhtml>", html=html)
        with (
            patch("poliloom.archiving.fetch_page", AsyncMock(return_value=fetched)),
            patch("poliloom.archiving.save_archived_content"),
            patch("poliloom.archiving.read_archived_content", return_value=html),
            patch(
                "poliloom.archiving.extract_and_store",
                AsyncMock(return_value=0),
            ),
        ):
            await process_source(db_session, source, sample_politician)

    async def test_stores_verified_passages_without_actions(
        self, db_session, source, sample_politician, monkeypatch
    ):
        monkeypatch.setenv("EXTRACTION_MODEL", "test:extractor")
        html = "<p>Born in <b>Liège</b></p><p>In office&nbsp;2010–2015</p>"
        model = structured_responses(
            {"quotations": ["Born in Liège", "In office\n2010–2015"]}
        )
        with evidence_agent.override(model=model):
            await self._process_html(html, db_session, source, sample_politician)

        extraction = db_session.query(Extraction).one()
        assert extraction.politician == sample_politician
        assert extraction.source == source
        assert extraction.model == "test:extractor"
        assert extraction.version == __version__
        assert extraction.usage["requests"] == 1
        assert [p.quotation for p in extraction.passages] == [
            "Born in Liège",
            "In office 2010–2015",
        ]
        assert db_session.query(Action).all() == []

    @pytest.mark.parametrize(
        "quotations",
        [
            ["Born 1970", "invented"],
            ModelAPIError("test", "Provider unavailable"),
        ],
    )
    async def test_evidence_failure_keeps_review_actions(
        self, db_session, source, sample_politician, quotations, caplog
    ):
        html = "<p>Born 1970</p>"
        model = structured_responses(
            {
                "properties": [
                    {
                        "type": "P569",
                        "value": "1970",
                        "supporting_quotes": ["Born 1970"],
                    }
                ],
                "positions": [],
                "birthplaces": [],
                "citizenships": [],
            }
        )
        with (
            patch("poliloom.archiving.fetch_page", return_value=FetchedPage("", html)),
            patch("poliloom.archiving.save_archived_content"),
            patch("poliloom.archiving.read_archived_content", return_value=html),
            extraction_agent.override(model=model),
            evidence_agent.override(
                model=structured_responses({"quotations": quotations})
            ),
        ):
            count = await process_source(db_session, source, sample_politician)

        assert count == 1
        assert db_session.query(Action).one().evidence[0].supporting_quotes == [
            "Born 1970"
        ]
        assert source.status == SourceStatus.DONE
        assert source.error is None
        assert db_session.query(Extraction).all() == []
        assert "Evidence extraction failed" in caplog.text

    @pytest.mark.asyncio
    async def test_non_wikipedia_source_links_detected_language(
        self, db_session, sample_politician, source, sample_language
    ):
        await self._process_html(
            '<html lang="en"><body>Text</body></html>',
            db_session,
            source,
            sample_politician,
        )

        assert [link.language_id for link in source.source_languages] == [
            sample_language.wikidata_id
        ]

    @pytest.mark.asyncio
    async def test_non_wikipedia_source_normalizes_regional_language(
        self, db_session, sample_politician, source, sample_german_language
    ):
        await self._process_html(
            '<html lang="de-DE"><body>Text</body></html>',
            db_session,
            source,
            sample_politician,
        )

        assert [link.language_id for link in source.source_languages] == [
            sample_german_language.wikidata_id
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "html",
        [
            '<html lang="not-a-language"><body>Text</body></html>',
            "<html><body>Text</body></html>",
        ],
    )
    async def test_unknown_source_language_does_not_stop_processing(
        self, html, db_session, sample_politician, source
    ):
        await self._process_html(
            html,
            db_session,
            source,
            sample_politician,
        )

        assert source.status == SourceStatus.DONE
        assert source.source_languages == []

    @pytest.mark.asyncio
    async def test_wikipedia_source_uses_only_project_language(
        self,
        db_session,
        sample_politician,
        source,
        sample_wikipedia_project,
        sample_language,
        sample_german_language,
    ):
        source.wikipedia_project_id = sample_wikipedia_project.wikidata_id
        db_session.flush()

        await self._process_html(
            '<html lang="de"><body>Text</body></html>',
            db_session,
            source,
            sample_politician,
        )

        assert [link.language_id for link in source.source_languages] == [
            sample_language.wikidata_id
        ]
        assert sample_german_language.wikidata_id not in {
            link.language_id for link in source.source_languages
        }

    @pytest.mark.asyncio
    @patch(
        "poliloom.archiving.extract_and_store", new_callable=AsyncMock, return_value=3
    )
    @patch("poliloom.archiving.read_archived_content", return_value=VALID_HTML)
    @patch("poliloom.archiving.save_archived_content")
    @patch("poliloom.archiving.fetch_page", new_callable=AsyncMock)
    async def test_happy_path_sets_done(
        self,
        mock_fetch,
        mock_save,
        mock_read,
        mock_extract,
        db_session,
        sample_politician,
        source,
    ):
        async def fetch_while_processing(url):
            assert source.status == SourceStatus.PROCESSING
            return FETCHED_PAGE

        mock_fetch.side_effect = fetch_while_processing
        await process_source(db_session, source, sample_politician)

        mock_fetch.assert_awaited_once_with(source.url)
        assert source.status == SourceStatus.DONE
        assert source.error is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "expected_error", "expected_http_status_code"),
        [
            (
                PageFetchError(
                    "HTTP 404", http_status_code=404, error_type="FETCH_ERROR"
                ),
                SourceError.FETCH_ERROR,
                404,
            ),
            (
                PageFetchError("Timeout", error_type="TIMEOUT"),
                SourceError.TIMEOUT,
                None,
            ),
            (
                PageFetchError("No response", error_type="NO_RESPONSE"),
                SourceError.NO_RESPONSE,
                None,
            ),
            (RuntimeError("unexpected crash"), SourceError.PIPELINE_ERROR, None),
        ],
        ids=["fetch_error", "timeout", "no_response", "pipeline_error"],
    )
    async def test_processing_error_is_persisted(
        self,
        db_session,
        sample_politician,
        source,
        error,
        expected_error,
        expected_http_status_code,
    ):
        with patch("poliloom.archiving.fetch_page", AsyncMock(side_effect=error)):
            count = await process_source(db_session, source, sample_politician)

        assert count == 0
        db_session.refresh(source)
        assert source.status == SourceStatus.DONE
        assert source.error == expected_error
        assert source.http_status_code == expected_http_status_code

    @pytest.mark.usefixtures("mock_find_similar", "sample_position")
    @pytest.mark.parametrize("failure", [None, "extraction", "mapping"])
    async def test_model_failure_is_not_an_empty_extraction(
        self, db_session, sample_politician, source, failure
    ):
        fields = {
            "properties": [],
            "positions": [],
            "birthplaces": [],
            "citizenships": [],
        }
        error = ModelAPIError("test", "Provider unavailable")
        if failure:
            fields["properties"] = [
                {"type": "P569", "value": "1970", "supporting_quotes": ["born 1970"]}
            ]
            fields["positions"] = (
                error
                if failure == "extraction"
                else [
                    {
                        "name": "Test Position",
                        "supporting_quotes": ["held Test Position"],
                    }
                ]
            )
        model = structured_responses(fields)
        mapping = structured_responses({"wikidata_position_qid": error})
        with (
            patch(
                "poliloom.archiving.fetch_page", AsyncMock(return_value=FETCHED_PAGE)
            ),
            patch("poliloom.archiving.save_archived_content"),
            patch("poliloom.archiving.read_archived_content", return_value=VALID_HTML),
            extraction_agent.override(model=model),
            mapping_agent.override(model=mapping),
        ):
            count = await process_source(db_session, source, sample_politician)

        assert count == 0
        db_session.refresh(source)
        assert source.status == SourceStatus.DONE
        assert source.error == (SourceError.PIPELINE_ERROR if failure else None)
        assert db_session.query(Extraction).one().passages == []
        assert db_session.query(Action).all() == []

    @pytest.mark.asyncio
    async def test_action_batch_commit_error_rolls_back_and_records_source_error(
        self, db_session, sample_politician, source
    ):
        async def store_invalid_action(db, _content, politician, _source):
            db.add(
                Action(
                    politician_id=politician.id,
                    target_wikidata_statement_id="Q123456$missing-before",
                    after={
                        "property": {"id": "P569"},
                        "value": {
                            "type": "value",
                            "content": {
                                "time": "+1970-01-15T00:00:00Z",
                                "precision": 11,
                                "calendarmodel": (
                                    "http://www.wikidata.org/entity/Q1985727"
                                ),
                            },
                        },
                        "qualifiers": [],
                    },
                    references_to_add=[],
                )
            )
            return 1

        with (
            patch(
                "poliloom.archiving.fetch_page",
                AsyncMock(return_value=FETCHED_PAGE),
            ),
            patch("poliloom.archiving.save_archived_content"),
            patch(
                "poliloom.archiving.read_archived_content",
                return_value=VALID_HTML,
            ),
            patch(
                "poliloom.archiving.extract_and_store",
                side_effect=store_invalid_action,
            ),
            evidence_agent.override(
                model=structured_responses({"quotations": ["Some real text content"]})
            ),
        ):
            count = await process_source(db_session, source, sample_politician)

        assert count == 0
        assert db_session.query(Action).all() == []
        db_session.refresh(source)
        assert source.status == SourceStatus.DONE
        assert source.error == SourceError.PIPELINE_ERROR
        assert (
            db_session.query(Extraction).one().passages[0].quotation
            == "Some real text content"
        )

    @pytest.mark.asyncio
    @patch(
        "poliloom.archiving.extract_and_store", new_callable=AsyncMock, return_value=0
    )
    @patch("poliloom.archiving.read_archived_content", return_value=None)
    @patch("poliloom.archiving.save_archived_content")
    @patch(
        "poliloom.archiving.fetch_page",
        new_callable=AsyncMock,
        return_value=FETCHED_PAGE,
    )
    async def test_no_html_content_sets_invalid_content(
        self,
        mock_fetch,
        mock_save,
        mock_read,
        mock_extract,
        db_session,
        sample_politician,
        source,
    ):
        await process_source(db_session, source, sample_politician)

        assert source.status == SourceStatus.DONE
        assert source.error == SourceError.INVALID_CONTENT

    @pytest.mark.asyncio
    @patch(
        "poliloom.archiving.extract_and_store", new_callable=AsyncMock, return_value=0
    )
    @patch(
        "poliloom.archiving.read_archived_content",
        return_value="<html><body>   </body></html>",
    )
    @patch("poliloom.archiving.save_archived_content")
    @patch(
        "poliloom.archiving.fetch_page",
        new_callable=AsyncMock,
        return_value=FETCHED_PAGE,
    )
    async def test_empty_text_sets_invalid_content(
        self,
        mock_fetch,
        mock_save,
        mock_read,
        mock_extract,
        db_session,
        sample_politician,
        source,
    ):
        await process_source(db_session, source, sample_politician)

        assert source.status == SourceStatus.DONE
        assert source.error == SourceError.INVALID_CONTENT

    @pytest.mark.asyncio
    @patch(
        "poliloom.archiving.extract_and_store", new_callable=AsyncMock, return_value=3
    )
    @patch("poliloom.archiving.read_archived_content", return_value=VALID_HTML)
    @patch("poliloom.archiving.save_archived_content")
    @patch(
        "poliloom.archiving.extract_permanent_url",
        return_value="https://en.wikipedia.org/w/index.php?title=Test&oldid=123",
    )
    @patch(
        "poliloom.archiving.fetch_page",
        new_callable=AsyncMock,
        return_value=FETCHED_PAGE,
    )
    async def test_permanent_url_extracted_for_wikipedia(
        self,
        mock_fetch,
        mock_perm,
        mock_save,
        mock_read,
        mock_extract,
        db_session,
        sample_politician,
        source,
        sample_wikipedia_project,
    ):
        source.wikipedia_project_id = sample_wikipedia_project.wikidata_id
        db_session.flush()

        await process_source(db_session, source, sample_politician)

        assert (
            source.permanent_url
            == "https://en.wikipedia.org/w/index.php?title=Test&oldid=123"
        )
        assert source.status == SourceStatus.DONE
