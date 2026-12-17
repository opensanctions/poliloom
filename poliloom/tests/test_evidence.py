"""Verification of evidence against the supplied source, not the prompt."""

import pytest
from click.testing import CliRunner
from pydantic_ai import ModelResponse, TextPart, UnexpectedModelBehavior
from pydantic_ai.models.function import FunctionModel

from poliloom import cli
from poliloom.evidence import evidence_agent, extract_evidence
from poliloom.models import Action, Extraction, Source

from .conftest import structured_responses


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
        await extract_evidence(content, "Test Politician")


async def test_retry_uses_only_corrected_passages():
    responses = iter(['{"quotations":["Born 1955"]}', '{"quotations":["Born 1956"]}'])

    async def respond(messages, info):
        return ModelResponse(parts=[TextPart(next(responses))])

    with evidence_agent.override(model=FunctionModel(respond)):
        extraction = await extract_evidence("Born 1956", "Test Politician")

    assert [p.quotation for p in extraction.passages] == ["Born 1956"]


def test_clean_actions_keeps_sources_with_extractions(
    db_session, sample_politician, sample_wikipedia_project, monkeypatch
):
    kept, unused = [
        Source(
            url=f"https://example.org/{page}",
            wikipedia_project=sample_wikipedia_project,
        )
        for page in ("kept", "unused")
    ]
    sample_politician.sources.extend([kept, unused])
    db_session.add(
        Extraction(
            politician=sample_politician,
            source=kept,
            model="test",
            version="test",
            usage={},
        )
    )
    db_session.add(Action(politician_id=sample_politician.id, after={}))
    db_session.flush()
    monkeypatch.setattr(cli, "get_engine", db_session.connection)
    result = CliRunner().invoke(cli.main, ["clean-actions"], input="y\n")

    assert result.exit_code == 0, result.output
    assert db_session.query(Action).all() == []
    assert db_session.query(Source).all() == [kept]
