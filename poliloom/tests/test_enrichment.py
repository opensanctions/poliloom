"""One politician-level edit pass per batch and immutable action evidence."""

import json
from unittest.mock import patch

import pytest
from pydantic_ai import ModelAPIError, ModelMessagesTypeAdapter, ModelResponse, TextPart
from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import select

from poliloom.editor import editor_agent
from poliloom.enrichment import enrich_politician, store_actions
from poliloom.evidence import evidence_agent
from poliloom.models import Action, Passage, Source, SourceStatus, Statement
from poliloom.proposals import action_group_key, action_key
from poliloom.scheduling import process_sources

from .conftest import captured_page, make_passage, structured_responses
from .test_actions import date_fact


@pytest.mark.parametrize("decision", [None, True, False])
def test_exact_duplicate_ignored_but_new_evidence_is_reviewable(
    db_session, sample_politician, sample_source, decision
):
    first, second, third = [
        make_passage(
            source=sample_source,
            subject=sample_politician.wikidata_entity,
            quotation=q,
            node=i,
        )
        for i, q in enumerate(("London", "Born 1962", "1962 birth"))
    ]
    db_session.add_all([first, second, third])
    db_session.flush()

    def candidate(*passages):
        return Action(
            subject_id=sample_politician.wikidata_id,
            after=date_fact("1962"),
            references_to_add=[],
            passages=list(passages),
        )

    store_actions(db_session, sample_politician, [candidate(first, second)])
    original = db_session.query(Action).one()
    original.is_accepted = decision
    db_session.commit()
    store_actions(
        db_session,
        sample_politician,
        [
            candidate(second, first, second),
            candidate(first, second, third),
            candidate(first, second, third),
        ],
    )
    db_session.commit()
    new = db_session.query(Action).filter(Action.id != original.id).one()
    assert original.is_accepted is decision
    assert new.is_accepted is None
    assert set(original.passages) == {first, second}
    assert set(new.passages) == {first, second, third}
    assert new.action_key == action_key(new, [first.id, second.id, third.id])
    assert action_group_key(original) == action_group_key(new)


@pytest.mark.parametrize(
    ("year", "decision"), [("1963", False), ("1962", True), ("1962", None)]
)
def test_only_rejections_of_the_same_change_count_toward_seen_passages(
    db_session, sample_politician, sample_source, year, decision
):
    qid = sample_politician.wikidata_id
    a, b, c, d, e = [
        make_passage(source=sample_source, subject_id=qid, quotation=q, node=i)
        for i, q in enumerate("ABCDE")
    ]
    db_session.add_all([a, b, c, d, e])
    db_session.flush()

    def candidate(*passages, year="1962"):
        return Action(
            subject_id=qid,
            after=date_fact(year),
            references_to_add=[],
            passages=list(passages),
        )

    history = [candidate(a, b), candidate(c, d), candidate(e, year=year)]
    for action in history:
        action.action_key = action_key(action, [p.id for p in action.passages])
        action.is_accepted = False
    history[-1].is_accepted = decision
    db_session.add_all(history)
    db_session.flush()

    store_actions(
        db_session,
        sample_politician,
        [candidate(a), candidate(a, c), candidate(a, e)],
    )
    (new,) = set(db_session.scalars(select(Action))) - set(history)
    assert set(new.passages) == {a, e}


def test_new_action_requires_evidence(db_session, sample_politician):
    action = Action(subject_id=sample_politician.wikidata_id, after=date_fact("1962"))
    with pytest.raises(ValueError, match="at least one stored passage"):
        store_actions(db_session, sample_politician, [action])


@pytest.mark.parametrize("existing", [False, True])
async def test_editor_results_rechecked_against_fresh_statements(
    db_session, sample_politician, sample_source, existing
):
    qid = sample_politician.wikidata_id
    passage = make_passage(
        subject_id=qid, source=sample_source, quotation="1962-01-15 – 2025"
    )
    db_session.add(passage)
    birth = {"id": f"{qid}$birth", "rank": "normal", "references": []}
    if existing:
        db_session.add(
            Statement(subject_id=qid, document={**birth, **date_fact("1962")})
        )
    db_session.flush()

    async def respond(messages, info):
        # Import the exact date after the editor has read its snapshot.
        Statement.upsert_batch(
            db_session,
            [
                {
                    "subject_id": qid,
                    "document": {**birth, **date_fact("1962-01-15")},
                }
            ],
        )
        actions = [
            {
                "type": "set_birth_date" if existing else "add_birth_date",
                **({"statement": "S1"} if existing else {}),
                "date": "1962-01-15",
                "evidence": [1],
            },
            {"type": "add_death_date", "date": "2025", "evidence": [1]},
        ]
        return ModelResponse(parts=[TextPart(json.dumps({"actions": actions}))])

    with editor_agent.override(model=FunctionModel(respond)):
        await enrich_politician(db_session, qid)

    (action,) = db_session.scalars(select(Action)).all()
    assert action.after["property"]["id"] == "P570"
    assert action.passages == [passage]


@pytest.mark.parametrize("fail", [False, True])
async def test_batch_uses_all_passages_and_commits_actions_only_after_editor_success(
    db_session, sample_politician, sample_source, monkeypatch, tmp_path, fail
):
    prior = make_passage(
        subject=sample_politician.wikidata_entity,
        source=sample_source,
        quotation="Her name was Jane.",
    )
    db_session.add(prior)
    sources = [Source(url=f"https://example.org/{n}") for n in range(2)]
    failed = Source(url="https://example.org/failed")
    sample_politician.wikidata_entity.sources.extend([*sources, failed])
    db_session.flush()
    subject_id = sample_politician.wikidata_id
    ids = [s.id for s in sources]
    failed_id = failed.id
    monkeypatch.setattr("poliloom.scheduling.get_engine", db_session.connection)
    monkeypatch.setenv("POLILOOM_SESSIONS_ROOT", str(tmp_path / "sessions"))
    prompts = []

    async def respond(messages, info):
        prompts.append(
            json.loads(
                next(
                    p.content
                    for p in messages[0].parts
                    if isinstance(p, UserPromptPart)
                )
            )
        )
        if fail:
            raise ModelAPIError("test", "provider unavailable")
        action = {"type": "add_birth_date", "date": "1962", "evidence": [1, 2, 3]}
        return ModelResponse(parts=[TextPart(json.dumps({"actions": [action]}))])

    async def fetch(url):
        if url.endswith("/failed"):
            raise RuntimeError("failed to capture")
        return await captured_page(url, "<p>Born 1962</p>")

    with (
        patch("poliloom.archiving.Pravda.capture", side_effect=fetch),
        evidence_agent.override(
            model=structured_responses({"passages": [{"first": 0, "last": 0}]})
        ),
        editor_agent.override(model=FunctionModel(respond)),
    ):
        await process_sources([failed_id, *ids], subject_id)
    db_session.expire_all()
    assert failed.status == SourceStatus.INTERNAL_ERROR
    assert len(prompts) == 1
    assert len(prompts[0]["evidence"]) == 3

    sessions = tmp_path / "sessions" / sample_politician.wikidata_id
    extracts = list((sessions / "extractor").glob("*.json"))
    assert len(extracts) == 2
    (edit,) = (sessions / "editor").glob("*.json")
    for path in [*extracts, edit]:
        messages = ModelMessagesTypeAdapter.validate_json(path.read_bytes())
        assert {message.run_id for message in messages} == {path.stem}

    assert db_session.query(Passage).count() == 3
    expected = SourceStatus.ENRICHMENT_ERROR if fail else SourceStatus.DONE
    assert all(s.status == expected for s in sources)
    actions = db_session.scalars(select(Action)).all()
    if fail:
        assert not actions
    else:
        assert len(actions) == 1
        assert {p.source_id for p in actions[0].passages} == {sample_source.id, *ids}
        assert len(actions[0].references_to_add) == 3
