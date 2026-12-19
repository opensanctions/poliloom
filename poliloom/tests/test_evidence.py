"""Verification of evidence against the supplied source, not the prompt."""

import pytest
from click.testing import CliRunner
from pydantic_ai import ModelResponse, TextPart, UnexpectedModelBehavior
from pydantic_ai.models.function import FunctionModel

from poliloom import cli
from poliloom.evidence import evidence_agent, extract_evidence
from poliloom.models import Action, Passage, Source

from .conftest import structured_responses

ENTITIES = {"Q123456": {"labels": ["Test Politician"]}}


@pytest.mark.parametrize(
    "quote",
    [
        "Test Politician",  # Only present in the prompt
        "served 2001–2004",  # Changed punctuation
        "served again",  # Noncontiguous
        "2001-2004  and 2005",  # Whitespace repair inside a token
        "again  again",  # Two overlapping matches
        "   ",
    ],
)
async def test_rejects_unverifiable_passages(quote):
    content = "He served 2001-2004 and 2005-2006 again again again"
    with (
        evidence_agent.override(model=structured_responses({"quotations": [quote]})),
        pytest.raises(UnexpectedModelBehavior),
    ):
        await extract_evidence(content, "Q123456", ENTITIES)


async def test_retry_uses_only_corrected_passages():
    responses = iter(['{"quotations":["Born 1955"]}', '{"quotations":["Born 1956"]}'])

    async def respond(messages, info):
        return ModelResponse(parts=[TextPart(next(responses))])

    with evidence_agent.override(model=FunctionModel(respond)):
        quotations = await extract_evidence("Born 1956", "Q123456", ENTITIES)

    assert quotations == ["Born 1956"]


@pytest.mark.parametrize("quote", ["Born 1956", "invented"])
async def test_transcript_failure_preserves_extraction_outcome(
    quote, tmp_path, monkeypatch, caplog
):
    blocked = tmp_path / "sessions"
    blocked.touch()
    monkeypatch.setenv("POLILOOM_SESSIONS_ROOT", str(blocked))
    with evidence_agent.override(model=structured_responses({"quotations": [quote]})):
        if quote == "invented":
            with pytest.raises(UnexpectedModelBehavior):
                await extract_evidence("Born 1956", "Q123456", ENTITIES)
        else:
            assert await extract_evidence("Born 1956", "Q123456", ENTITIES) == [quote]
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
        Passage(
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
