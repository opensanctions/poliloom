"""Source processing from Pravda captures to evidence."""

import json
from unittest.mock import patch

import pytest
from pravda import InfrastructureError
from pydantic_ai import ModelAPIError, ModelResponse, TextPart
from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models.function import FunctionModel

from poliloom import USER_AGENT
from poliloom.archiving import extract_source
from poliloom.evidence import evidence_agent
from poliloom.models import (
    Action,
    Passage,
    Source,
    SourceStatus,
)

from .conftest import captured_page, structured_responses


@pytest.fixture
def source(db_session, sample_politician):
    """Create a source linked to sample_politician."""
    page = Source(
        url="https://en.wikipedia.org/wiki/Test_Politician",
        status=SourceStatus.PROCESSING,
    )
    db_session.add(page)
    db_session.flush()
    sample_politician.wikidata_entity.sources.append(page)
    db_session.commit()
    return page


class TestExtractSource:
    """Test extract_source pipeline."""

    @pytest.fixture(autouse=True)
    def empty_evidence(self):
        with evidence_agent.override(model=structured_responses({"passages": []})):
            yield

    async def _process_html(self, html, db_session, source, sample_politician) -> None:
        snapshot = await captured_page(source.url, html)
        with patch("poliloom.archiving.Pravda.capture", return_value=snapshot):
            await extract_source(db_session, source, sample_politician.wikidata_id)

    async def test_identifies_poliloom_to_wikimedia(
        self, db_session, source, sample_politician
    ):
        with patch("poliloom.archiving.Pravda", autospec=True) as client:
            client.return_value.capture.return_value = await captured_page(
                source.url, "<p>Biography</p>"
            )
            await extract_source(db_session, source, sample_politician.wikidata_id)

        assert client.call_args.kwargs["user_agent"] == USER_AGENT
        client.return_value.capture.assert_awaited_once_with(source.url)

    async def test_stores_ranges_by_occurrence_without_actions(
        self, db_session, source, sample_politician
    ):
        html = (
            "<p>Born in <b>Liège</b></p><p>Born in Liège</p>"
            "<p>She won. She resigned.</p><p>東京。大阪。</p>"
        )
        model = structured_responses(
            {
                "passages": [
                    {"first": 0, "last": 0},
                    {"first": 0, "last": 0},
                    {"first": 1, "last": 1},
                    {"first": 2, "last": 5},
                ]
            }
        )
        with evidence_agent.override(model=model):
            await self._process_html(html, db_session, source, sample_politician)

        passages = db_session.query(Passage).order_by(Passage.start_node).all()
        assert [
            (p.quotation, p.start_node, p.start_offset, p.end_node, p.end_offset)
            for p in passages
        ] == [
            ("Born in Liège", 0, 0, 1, 5),
            ("Born in Liège", 2, 0, 2, 13),
            ("She won. She resigned.\n東京。大阪。", 3, 0, 4, 6),
        ]
        assert all(
            p.source == source and p.subject == sample_politician.wikidata_entity
            for p in passages
        )
        assert source.status == SourceStatus.PROCESSING  # Awaiting the editor
        assert db_session.query(Action).all() == []

    @pytest.mark.parametrize(
        "passages",
        [
            [{"first": 0, "last": 0}, {"first": 0, "last": 1}],
            ModelAPIError("test", "Provider unavailable"),
        ],
    )
    async def test_invalid_extraction_leaves_no_partial_passages(
        self, db_session, source, sample_politician, passages
    ):
        with evidence_agent.override(
            model=structured_responses({"passages": passages})
        ):
            await self._process_html(
                "<p>Born 1970</p>", db_session, source, sample_politician
            )
        assert source.status == SourceStatus.ENRICHMENT_ERROR
        assert source.standalone_html is not None
        assert source.http_status_code == 200
        assert db_session.query(Passage).all() == []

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
    async def test_extractor_uses_normalized_source_language_for_politician_context(
        self, db_session, sample_politician, source, sample_german_language
    ):
        entity = sample_politician.wikidata_entity
        entity.labels = {"en": "Test Politician", "de": "Testpolitiker", "fr": "Élu"}
        entity.aliases = {"de": ["Testpolitiker", "Müller"]}
        entity.descriptions = {"de": "Abgeordneter", "fr": "député"}
        prompts = []

        async def respond(messages, info):
            prompts.extend(
                p.content for p in messages[0].parts if isinstance(p, UserPromptPart)
            )
            return ModelResponse(parts=[TextPart('{"passages": []}')])

        with evidence_agent.override(model=FunctionModel(respond)):
            await self._process_html(
                '<html lang="de-DE"><body><p>Text.</p><p>More.</p></body></html>',
                db_session,
                source,
                sample_politician,
            )

        (prompt,) = prompts
        target, page = prompt.split("\n\nWeb page:\n", 1)
        qid = sample_politician.wikidata_id
        assert json.loads(target) == {
            "politician": qid,
            "entities": {
                qid: {
                    "labels": ["Test Politician", "Testpolitiker"],
                    "aliases": ["Müller"],
                    "descriptions": ["Abgeordneter"],
                }
            },
        }
        assert page == "[0] Text.\n[1] More."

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

    async def test_records_capture_before_derivation_fails(
        self, db_session, source, sample_politician
    ):
        snapshot = await captured_page(source.url, "<p>Text</p>")
        with (
            patch("poliloom.archiving.Pravda.capture", return_value=snapshot),
            patch(
                "pravda.Snapshot.derive_standalone_html", side_effect=OSError("storage")
            ),
        ):
            await extract_source(db_session, source, sample_politician.wikidata_id)
        assert source.status == SourceStatus.INTERNAL_ERROR
        assert source.snapshot_id == snapshot.id
        assert source.rendered_html == snapshot.rendered_html
        assert source.http_archive == snapshot.http_archive
        assert source.standalone_html is None

    @pytest.mark.parametrize(("code", "error"), [(404, None), (None, "Timed out")])
    async def test_records_failed_capture_without_extracting(
        self, db_session, source, sample_politician, code, error
    ):
        snapshot = await captured_page(
            source.url, "Not found" if code else None, status=code, error=error
        )
        with patch("poliloom.archiving.Pravda.capture", return_value=snapshot):
            await extract_source(db_session, source, sample_politician.wikidata_id)
        assert source.status == SourceStatus.FETCH_ERROR
        assert source.http_status_code == code
        assert source.capture_error == error
        assert source.snapshot_id == snapshot.id
        assert source.standalone_html is None

    @pytest.mark.parametrize(
        ("error", "status"),
        [
            (InfrastructureError("Browser disconnected"), SourceStatus.BROWSER_ERROR),
            (OSError("storage"), SourceStatus.INTERNAL_ERROR),
        ],
    )
    async def test_capture_exception_is_persisted(
        self, db_session, sample_politician, source, error, status
    ):
        with patch("poliloom.archiving.Pravda.capture", side_effect=error):
            await extract_source(db_session, source, sample_politician.wikidata_id)
        assert source.status == status
        assert source.snapshot_id is None

    @pytest.mark.parametrize("html", [None, "<html><body>   </body></html>"])
    async def test_unreadable_page_is_invalid_content(
        self, db_session, sample_politician, source, html
    ):
        await self._process_html(html, db_session, source, sample_politician)
        assert source.status == SourceStatus.INVALID_CONTENT

    @pytest.mark.parametrize(
        ("sidebar", "expected"),
        [
            (
                '<li id="t-permalink"><a href="/w/index.php?oldid=123#Office">Revision</a></li>',
                "https://en.wikipedia.org/w/index.php?oldid=123#Office",
            ),
            ('<li id="t-permalink"><span>Revision</span></li>', None),
            ("", None),
        ],
    )
    async def test_only_wikipedia_sidebar_identifies_the_revision(
        self,
        db_session,
        sample_politician,
        source,
        sample_wikipedia_project,
        sidebar,
        expected,
    ):
        source.wikipedia_project_id = sample_wikipedia_project.wikidata_id
        await self._process_html(
            '<a href="/w/index.php?oldid=999">Another revision</a>' + sidebar,
            db_session,
            source,
            sample_politician,
        )
        assert source.permanent_url == expected
        assert source.status == SourceStatus.DONE
