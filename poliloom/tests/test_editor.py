"""Exercise the editor with scripted Pydantic AI tool interactions, not a live model."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from pydantic_ai import ModelResponse, TextPart, ToolCallPart, UnexpectedModelBehavior
from pydantic_ai.messages import ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import inspect, select

from poliloom.editor import edit, editor_agent
from poliloom.models import (
    Action,
    Country,
    Location,
    Passage,
    Position,
    Source,
    Statement,
)
from poliloom.wikidata.date import WikidataDate


def _script(*steps):
    responses = iter(steps)

    async def respond(messages, info):
        step = next(responses)
        if callable(step):
            step = step(messages[-1].parts)
        return ModelResponse(parts=step)

    return editor_agent.override(model=FunctionModel(respond))


def _call(tool, **args):
    return [ToolCallPart(tool, args)]


def _finish(parts):
    return [TextPart("Done.")]


def _expect_retry(message, next_response=_finish):
    def respond(parts):
        assert any(
            isinstance(part, ToolReturnPart)
            and part.outcome == "retried"
            and message in str(part.content)
            for part in parts
        ), parts
        return next_response(parts) if callable(next_response) else next_response

    return respond


def _snak(prop, value, data_type=None):
    return {
        "property": {"id": prop, **({"data_type": data_type} if data_type else {})},
        "value": {"type": "value", "content": value},
    }


def _date(prop, date):
    return _snak(
        prop, WikidataDate.from_date_string(date).to_rest_time_content(), "time"
    )


def _statement(
    db, politician, snak, *, qualifiers=(), references=(), rank="normal", owner=None
):
    document = {
        **snak,
        "id": f"{owner or politician.wikidata_id}$statement",
        "rank": rank,
        "qualifiers": list(qualifiers),
        "references": list(references),
    }
    statement = Statement(politician_id=politician.id, document=document)
    db.add(statement)
    db.flush()
    return statement


def _passage(db, politician, quotation, *, source=None):
    if source is None:
        source = Source(url="https://parliament.example/bio")
    passage = Passage(politician_id=politician.id, quotation=quotation, source=source)
    db.add(passage)
    db.flush()
    return passage


async def test_cross_source_refinements_preserve_the_fact_and_skip_existing_references(
    db_session, sample_politician, sample_position, sample_wikipedia_project
):
    politician = sample_politician
    agency = _passage(db_session, politician, "She took office on 12 May 2004.")
    wiki = _passage(
        db_session,
        politician,
        "She left the post in 2008.",
        source=Source(
            url="https://en.wikipedia.org/wiki/Politician",
            permanent_url="https://en.wikipedia.org/w/index.php?oldid=123",
            wikipedia_project_id=sample_wikipedia_project.wikidata_id,
        ),
    )
    context = _passage(
        db_session, politician, "She was the second officeholder.", source=agency.source
    )
    state = _passage(
        db_session,
        politician,
        "She served 12 May 2004 – September 2008.",
        source=Source(url="https://government.example/bio"),
    )
    ordinal = _snak("P1545", "2", "string")
    existing_ref = {"parts": [_snak("P854", agency.source.url)]}
    target = _statement(
        db_session,
        politician,
        _snak("P39", sample_position.wikidata_id, "wikibase-item"),
        qualifiers=[_date("P580", "2004"), ordinal],
        references=[existing_ref],
    )
    # Irrelevant properties must not take up statement slots.
    other = deepcopy(target.document)
    other.update(id=f"{politician.wikidata_id}$another", property={"id": "P106"})
    db_session.add(Statement(politician_id=politician.id, document=other))
    db_session.flush()
    original = deepcopy(target.document)

    def first(parts):
        prompt = json.loads(
            next(p.content for p in parts if isinstance(p, UserPromptPart))
        )
        assert prompt["politician"]["name"] == "Test Politician"
        assert list(prompt["statements"]) == ["S1"]
        snapshot = prompt["statements"]["S1"]
        assert snapshot["value"] == f"Test Position ({sample_position.wikidata_id})"
        assert [q["value"] for q in snapshot["qualifiers"]] == ["2004", "2"]
        assert snapshot["references"][0][0]["value"] == agency.source.url
        assert [group["passages"] for group in prompt["evidence"]] == [
            [
                {"id": 1, "quotation": agency.quotation},
                {"id": 2, "quotation": context.quotation},
            ],
            [{"id": 3, "quotation": wiki.quotation}],
            [{"id": 4, "quotation": state.quotation}],
        ]
        assert target.wikidata_statement_id not in json.dumps(prompt)
        return _call(
            "set_position_start",
            statement="S1",
            date="2004-05-12",
            evidence=[1, 3, 4, 4],
        )

    with _script(
        first,
        _call("set_position_end", statement="S1", date="2008-09", evidence=[4]),
        _finish,
    ):
        start, end = await edit(db_session, politician, [agency, wiki, context, state])

    assert start.passages == [agency, wiki, state]
    assert end.passages == [state]
    for action in (start, end):
        assert inspect(action).transient
        assert action.action_key is None
        assert action.target_wikidata_statement_id == target.wikidata_statement_id
        assert action.before["qualifiers"] == original["qualifiers"]
        assert action.references_to_add == [
            {"parts": state.source.create_references_json()}
        ]
    assert start.after["qualifiers"] == [_date("P580", "2004-05-12"), ordinal]
    assert end.after["qualifiers"] == [
        *original["qualifiers"],
        _date("P582", "2008-09"),
    ]
    assert target.document == original
    assert db_session.scalars(select(Action)).all() == []


@pytest.mark.parametrize(
    (
        "entity_type",
        "fixture",
        "search_tool",
        "create_tool",
        "arg",
        "prop",
        "other_tool",
        "other_arg",
    ),
    [
        (
            Location,
            "sample_location",
            "search_locations",
            "add_birthplace",
            "location",
            "P19",
            "add_citizenship",
            "country",
        ),
        (
            Country,
            "sample_country",
            "search_countries",
            "add_citizenship",
            "country",
            "P27",
            "add_birthplace",
            "location",
        ),
        (
            Position,
            "sample_position",
            "search_positions",
            "add_position",
            "position",
            "P39",
            "add_birthplace",
            "location",
        ),
    ],
)
async def test_only_candidates_seen_for_the_right_type_can_be_used(
    db_session,
    sample_politician,
    monkeypatch,
    request,
    entity_type,
    fixture,
    search_tool,
    create_tool,
    arg,
    prop,
    other_tool,
    other_arg,
):
    entity = request.getfixturevalue(fixture)
    terms = entity.wikidata_entity
    terms.descriptions = {"en": "Distinguishing description"}
    label = terms.resolved_label
    passage = _passage(db_session, sample_politician, f"Biography: {label}.")
    qid = entity.wikidata_id

    def search(query, *, limit):
        assert query == label
        assert 0 < limit <= 20
        return ["Q9999999", qid]  # Stale hit must not be shown or usable.

    monkeypatch.setattr(entity_type, "find_similar", staticmethod(search))
    search_call = _call(search_tool, query=label)
    create_kwargs = {arg: qid, "evidence": [1]}
    if entity_type is Position:
        create_kwargs.update(start_date="2004", end_date=None)
    create_call = _call(create_tool, **create_kwargs)

    def searched(parts):
        (result,) = [p for p in parts if isinstance(p, ToolReturnPart)]
        assert result.content == [
            {
                "id": qid,
                "type": entity_type.__name__,
                "label": label,
                "description": "Distinguishing description",
            }
        ]
        return _call(other_tool, **{other_arg: qid}, evidence=[1])

    with _script(
        create_call,
        _expect_retry("returned by its search tool", search_call),
        searched,
        _expect_retry("returned by its search tool", create_call),
        _finish,
    ):
        (action,) = await edit(db_session, sample_politician, [passage])

    assert action.before is None
    assert action.after["property"]["id"] == prop
    assert action.after["value"]["content"] == qid
    assert action.passages == [passage]


@pytest.mark.parametrize(
    "date", ["0000", "2020-00", "1900-02-29", "2000-02-30", "2020-04-00"]
)
async def test_impossible_dates_retry_and_accept_valid_partial_dates(
    db_session, sample_politician, date
):
    passage = _passage(db_session, sample_politician, "She died in February 2000.")
    with _script(
        _call("add_death_date", date=date, evidence=[1]),
        _expect_retry(
            "valid Gregorian date",
            _call("add_death_date", date="2000-02", evidence=[1]),
        ),
        _finish,
    ):
        (action,) = await edit(db_session, sample_politician, [passage])
    assert action.after == {**_date("P570", "2000-02"), "qualifiers": []}


@pytest.mark.parametrize(
    ("tool", "date", "evidence", "rank", "owner", "error"),
    [
        ("add_birth_date", "1900", [1], "normal", None, "already represented"),
        ("add_death_date", "1990", [2], "normal", None, "known passage IDs"),
        ("add_death_date", "1990", [], "normal", None, "known passage IDs"),
        ("set_death_date", "1900-03-04", [1], "normal", None, "type required"),
        (
            "set_birth_date",
            "1900-03-04",
            [1],
            "deprecated",
            None,
            "non-deprecated statement",
        ),
        ("set_birth_date", "1900-03-04", [1], "normal", "Q42", "of this politician"),
        ("set_birth_date", "1900-04-04", [1], "normal", None, "without contradicting"),
        ("set_birth_date", "1900", [1], "normal", None, "refinement is allowed"),
    ],
)
async def test_invalid_calls_do_not_record_actions(
    db_session, sample_politician, tool, date, evidence, rank, owner, error
):
    passage = _passage(db_session, sample_politician, "She was born on 4 March 1900.")
    _statement(
        db_session, sample_politician, _date("P569", "1900-03"), rank=rank, owner=owner
    )
    args = {"date": date, "evidence": evidence}
    if tool.startswith("set_"):
        args["statement"] = "S1"
    with _script(_call(tool, **args), _expect_retry(error)):
        assert await edit(db_session, sample_politician, [passage]) == []


async def test_existing_position_is_not_duplicated_but_can_have_a_distinct_term(
    db_session, sample_politician, sample_position
):
    passage = _passage(
        db_session, sample_politician, "She returned to the position in 2024."
    )
    qid = sample_position.wikidata_id
    _statement(
        db_session,
        sample_politician,
        _snak("P39", qid),
        qualifiers=[_date("P580", "2019"), _date("P582", "2020")],
    )
    with _script(
        _call("set_position_end", statement="S1", date="2018", evidence=[1]),
        _expect_retry(
            "without contradicting",
            _call(
                "add_position",
                position=qid,
                start_date="2019-01",
                end_date="2020",
                evidence=[1],
            ),
        ),
        _expect_retry(
            "already represented",
            _call(
                "add_position",
                position=qid,
                start_date="2024",
                end_date="2023",
                evidence=[1],
            ),
        ),
        _expect_retry(
            "cannot be after its end",
            _call(
                "add_position",
                position=qid,
                start_date="2024",
                end_date=None,
                evidence=[1],
            ),
        ),
        _finish,
    ):
        (action,) = await edit(db_session, sample_politician, [passage])
    assert action.target_wikidata_statement_id is None
    assert action.after["qualifiers"] == [_date("P580", "2024")]


async def test_reference_only_requires_a_new_non_wikipedia_reference(
    db_session, sample_politician, sample_wikipedia_project
):
    already = _passage(db_session, sample_politician, "She was born in 1950.")
    wiki = _passage(
        db_session,
        sample_politician,
        "She was born in 1950.",
        source=Source(
            url="https://en.wikipedia.org/wiki/Politician",
            wikipedia_project_id=sample_wikipedia_project.wikidata_id,
        ),
    )
    new = _passage(
        db_session,
        sample_politician,
        "She was born in 1950.",
        source=Source(url="https://example.org/obituary"),
    )
    target = _statement(
        db_session,
        sample_politician,
        _date("P569", "1950"),
        references=[{"parts": [_snak("P854", already.source.url)]}],
    )

    def add_new(parts):
        (result,) = [p for p in parts if isinstance(p, ToolReturnPart)]
        assert "No new non-Wikipedia reference" in result.content
        return _call("add_reference", statement="S1", evidence=[3])

    with _script(
        _call("add_reference", statement="S1", evidence=[1, 2]), add_new, _finish
    ):
        (action,) = await edit(db_session, sample_politician, [already, wiki, new])
    assert action.target_wikidata_statement_id == target.wikidata_statement_id
    assert action.before == action.after
    assert action.references_to_add == [{"parts": new.source.create_references_json()}]
    assert action.passages == [new]


async def test_wrong_politician_passages_are_rejected_before_a_model_run(
    db_session, sample_politician
):
    passage = Passage(id=uuid4(), politician_id=uuid4(), quotation="Wrong person.")
    with pytest.raises(ValueError, match="belongs to another politician"):
        await edit(db_session, sample_politician, [passage])


async def test_failed_run_does_not_write_successful_intermediate_edits(
    db_session, sample_politician
):
    passage = _passage(db_session, sample_politician, "She was born in 1950.")

    def fail(parts):
        assert any(isinstance(p, ToolReturnPart) for p in parts)
        raise UnexpectedModelBehavior("scripted model failure")

    with (
        _script(_call("add_birth_date", date="1950", evidence=[1]), fail),
        pytest.raises(UnexpectedModelBehavior, match="scripted model failure"),
    ):
        await edit(db_session, sample_politician, [passage])
    assert db_session.scalars(select(Action)).all() == []
    assert not db_session.new
