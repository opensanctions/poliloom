"""Selection of contiguous evidence from numbered page segments."""

import pytest
from click.testing import CliRunner
from pravda import segment_html
from pydantic_ai import ModelResponse, TextPart, UnexpectedModelBehavior
from pydantic_ai.models.function import FunctionModel

from poliloom import cli
from poliloom.evidence import evidence_agent, extract_evidence
from poliloom.models import Action, Source

from .conftest import make_passage, structured_responses

ENTITIES = {"Q123456": {"labels": ["Test Politician"]}}


@pytest.mark.parametrize(("first", "last"), [(-1, 0), (1, 0), (0, 2)])
async def test_rejects_invalid_ranges(first, last):
    segments = segment_html(b"<p>First.</p><p>Last.</p>")
    with (
        evidence_agent.override(
            model=structured_responses({"passages": [{"first": first, "last": last}]})
        ),
        pytest.raises(UnexpectedModelBehavior),
    ):
        await extract_evidence(segments, "Q123456", ENTITIES)


async def test_retry_uses_only_corrected_passages():
    segments = segment_html(b"<p>First.</p><p>Second. Third.</p>")
    responses = iter(
        [
            '{"passages":[{"first":0,"last":0},{"first":3,"last":3}]}',
            '{"passages":[{"first":1,"last":2}]}',
        ]
    )

    async def respond(messages, info):
        return ModelResponse(parts=[TextPart(next(responses))])

    with evidence_agent.override(model=FunctionModel(respond)):
        passages = await extract_evidence(segments, "Q123456", ENTITIES)

    assert passages == [segments[1:]]


@pytest.mark.parametrize("last", [0, 1])
async def test_transcript_failure_preserves_extraction_outcome(
    last, tmp_path, monkeypatch, caplog
):
    blocked = tmp_path / "sessions"
    blocked.touch()
    monkeypatch.setenv("POLILOOM_SESSIONS_ROOT", str(blocked))
    segments = segment_html(b"Born 1956")
    with evidence_agent.override(
        model=structured_responses({"passages": [{"first": 0, "last": last}]})
    ):
        if last == 1:
            with pytest.raises(UnexpectedModelBehavior):
                await extract_evidence(segments, "Q123456", ENTITIES)
        else:
            assert await extract_evidence(segments, "Q123456", ENTITIES) == [segments]
    assert "Failed to save agent transcript" in caplog.text


def test_clean_actions_keeps_sources_with_passages(
    db_session, sample_politician, sample_wikipedia_project, monkeypatch
):
    kept, unused = [
        Source(
            url=f"https://example.org/{page}",
            wikipedia_project=sample_wikipedia_project,
        )
        for page in ("kept", "unused")
    ]
    sample_politician.wikidata_entity.sources.extend([kept, unused])
    db_session.add(
        make_passage(
            subject=sample_politician.wikidata_entity,
            source=kept,
            quotation="Born 1962",
        )
    )
    db_session.add(
        Action(subject_id=sample_politician.wikidata_id, action_key="pending", after={})
    )
    db_session.flush()
    monkeypatch.setattr(cli, "get_engine", db_session.connection)
    result = CliRunner().invoke(cli.main, ["clean-actions"], input="y\n")

    assert result.exit_code == 0, result.output
    assert db_session.query(Action).all() == []
    assert db_session.query(Source).all() == [kept]
