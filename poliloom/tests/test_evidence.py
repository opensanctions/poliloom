"""Selection of contiguous evidence from numbered page segments."""

import pytest
from click.testing import CliRunner
from pravda import segment_html
from pydantic_ai import ModelResponse, TextPart, UnexpectedModelBehavior
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import select

from poliloom import cli
from poliloom.evidence import evidence_agent, extract_evidence
from poliloom.models import (
    Action,
    EntitySource,
    Passage,
    Source,
    SourceLanguage,
    WikidataEntity,
)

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


@pytest.mark.parametrize("dry_run", [False, True])
def test_clean_actions_scope(
    db_session,
    sample_politician,
    sample_wikipedia_project,
    sample_language,
    monkeypatch,
    dry_run,
):
    with_passage, unused, unrelated = [
        Source(
            url=f"https://example.org/{page}",
            wikipedia_project=sample_wikipedia_project,
        )
        for page in ("with-passage", "unused", "unrelated")
    ]
    non_wikipedia = Source(url="https://example.org/non-wikipedia")
    affected = sample_politician.wikidata_entity
    affected.sources.extend([with_passage, unused, non_wikipedia])
    unaffected = WikidataEntity(
        wikidata_id="Q42", sources=[with_passage, unused, unrelated]
    )
    unused.source_languages.append(
        SourceLanguage(language_id=sample_language.wikidata_id)
    )
    db_session.add(
        make_passage(subject=unaffected, source=with_passage, quotation="Born 1962")
    )
    for key, decision in (
        ("pending-1", None),
        ("pending-2", None),
        ("accepted", True),
        ("discarded", False),
    ):
        db_session.add(
            Action(
                subject_id=affected.wikidata_id,
                action_key=key,
                after={},
                is_accepted=decision,
            )
        )
    db_session.flush()
    unused_id = unused.id
    monkeypatch.setattr(cli, "get_engine", db_session.connection)
    args = ["clean-actions", "--dry-run"] if dry_run else ["clean-actions"]
    result = CliRunner().invoke(cli.main, args, input=None if dry_run else "y\n")

    assert result.exit_code == 0, result.output
    actions = set(db_session.scalars(select(Action.action_key)))
    sources = set(db_session.scalars(select(Source.url)))
    unused_subjects = set(
        db_session.scalars(
            select(EntitySource.subject_id).where(EntitySource.source_id == unused_id)
        )
    )
    language_links = db_session.scalars(select(SourceLanguage.source_id)).all()
    assert db_session.scalars(select(Passage.quotation)).all() == ["Born 1962"]
    if dry_run:
        assert "Would delete 2 pending actions" in result.output
        assert (
            "Would remove unreferenced Wikipedia sources for 1 subjects"
            in result.output
        )
        assert actions == {"pending-1", "pending-2", "accepted", "discarded"}
        assert sources == {
            s.url for s in (with_passage, unrelated, non_wikipedia, unused)
        }
        assert unused_subjects == {affected.wikidata_id, unaffected.wikidata_id}
        assert language_links == [unused_id]
    else:
        assert "Successfully deleted 2 pending actions" in result.output
        assert "Deleted 1 unreferenced Wikipedia sources" in result.output
        assert actions == {"accepted", "discarded"}
        assert sources == {s.url for s in (with_passage, unrelated, non_wikipedia)}
        assert unused_subjects == set()
        assert language_links == []
