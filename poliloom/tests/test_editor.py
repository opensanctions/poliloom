"""Exercise the editor with scripted searches and native output, not a live model."""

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
    Position,
    RelationType,
    Source,
    SourceLanguage,
    Statement,
    WikidataRelation,
)
from poliloom.wikidata.date import WikidataDate

from .conftest import make_passage


def _script(*steps):
    responses = iter(steps)

    async def respond(messages, info):
        step = next(responses)
        if callable(step):
            step = step(messages[-1].parts)
        return ModelResponse(parts=step)

    return editor_agent.override(model=FunctionModel(respond))


def _output(*actions):
    return [TextPart(json.dumps({"actions": actions}))]


def _expect_retry(message, next_response=None):
    def respond(parts):
        assert any(
            isinstance(part, UserPromptPart) and message in str(part.content)
            for part in parts
        ), parts
        return next_response or _output()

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
    statement = Statement(subject_id=politician.wikidata_id, document=document)
    db.add(statement)
    db.flush()
    return statement


def _passage(db, politician, quotation, *, source=None):
    if source is None:
        source = Source(url="https://parliament.example/bio")
    passage = make_passage(
        subject_id=politician.wikidata_id, quotation=quotation, source=source
    )
    db.add(passage)
    db.flush()
    return passage


async def test_only_searches_are_tools_and_no_edits_is_valid(
    db_session, sample_politician
):
    passage = _passage(db_session, sample_politician, "She addressed the assembly.")

    async def respond(messages, info):
        assert {tool.name for tool in info.function_tools} == {
            "search_positions",
            "search_locations",
            "search_countries",
        }
        params = info.model_request_parameters
        assert params.output_mode == "native"
        assert params.output_object.strict
        assert set(params.output_object.json_schema["properties"]) == {"actions"}
        return ModelResponse(parts=_output())

    with editor_agent.override(model=FunctionModel(respond)):
        assert await edit(db_session, sample_politician, [passage]) == []


@pytest.mark.parametrize(
    ("kind", "prop"), [("set_birth_date", "P569"), ("set_death_date", "P570")]
)
async def test_date_refinement_keeps_target_and_precision(
    db_session, sample_politician, kind, prop
):
    passage = _passage(db_session, sample_politician, "March 1950")
    target = _statement(db_session, sample_politician, _date(prop, "1950"))
    with _script(
        _output({"type": kind, "statement": "S1", "date": "1950-03", "evidence": [1]})
    ):
        (action,) = await edit(db_session, sample_politician, [passage])
    assert action.target_wikidata_statement_id == target.wikidata_statement_id
    assert action.before == {**_date(prop, "1950"), "qualifiers": []}
    assert action.after == {**_date(prop, "1950-03"), "qualifiers": []}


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
    db_session.add(Statement(subject_id=politician.wikidata_id, document=other))
    db_session.flush()
    original = deepcopy(target.document)

    def first(parts):
        prompt = json.loads(
            next(p.content for p in parts if isinstance(p, UserPromptPart))
        )
        assert prompt["politician"] == politician.wikidata_id
        assert prompt["entities"][politician.wikidata_id] == {
            "labels": ["Test Politician"],
            "aliases": ["John Doe", "Test Person"],
        }
        assert list(prompt["statements"]) == ["S1"]
        snapshot = prompt["statements"]["S1"]
        assert snapshot["value"] == sample_position.wikidata_id
        assert prompt["entities"][sample_position.wikidata_id]["labels"] == [
            "Test Position"
        ]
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
        return _output(
            {
                "type": "set_position_start",
                "statement": "S1",
                "date": "2004-05-12",
                "evidence": [1, 3, 4, 4],
            },
            {
                "type": "set_position_end",
                "statement": "S1",
                "date": "2008-09",
                "evidence": [4],
            },
        )

    with _script(first):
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


async def test_statement_and_search_share_multilingual_entities_one_level_deep(
    db_session,
    sample_politician,
    sample_position,
    sample_location,
    sample_germany_country,
    sample_german_language,
    sample_wikipedia_project,
    monkeypatch,
):
    place = sample_location.wikidata_id
    country = sample_germany_country.wikidata_id
    wiki = sample_wikipedia_project.wikidata_id
    location = sample_location.wikidata_entity
    location.labels = {"mul": "Cologne", "en": "Cologne", "de": "Köln", "it": "Colonia"}
    location.aliases = {"de": ["Köln", "Kölle"], "it": ["Colonia Agrippina"]}
    location.descriptions = {"de": "Stadt", "en": "city", "it": "città"}
    parent = sample_germany_country.wikidata_entity
    parent.labels = {"fr": "Allemagne", "es": "Alemania"}
    parent.aliases = {"de": ["BRD", "BRD"]}
    parent.descriptions = {"fr": "pays", "es": "país"}
    for child, target in [(place, country), (country, wiki)]:
        db_session.add(
            WikidataRelation(
                child_entity_id=child,
                parent_entity_id=target,
                relation_type=RelationType.PART_OF,
                statement_id=f"{child}$part",
            )
        )
    passage = _passage(db_session, sample_politician, "Geboren in Köln.")
    db_session.add(
        SourceLanguage(
            source_id=passage.source_id, language_id=sample_german_language.wikidata_id
        )
    )
    _statement(
        db_session,
        sample_politician,
        _snak("P39", sample_position.wikidata_id),
        qualifiers=[_snak("P768", place)],
        references=[{"parts": [_snak("P143", wiki)]}],
    )
    monkeypatch.setattr(Location, "find_similar", lambda query, limit: [place])
    expected = {
        place: {
            "labels": ["Cologne", "Köln"],
            "aliases": ["Kölle"],
            "descriptions": ["Stadt", "city"],
            "relations": {"part of": [country]},
        },
        country: {
            "labels": ["Alemania", "Allemagne"],
            "aliases": ["BRD"],
            "descriptions": ["pays", "país"],
        },
    }

    def first(parts):
        prompt = json.loads(
            next(p.content for p in parts if isinstance(p, UserPromptPart))
        )
        statement = prompt["statements"]["S1"]
        assert statement["qualifiers"][0]["value"] == place
        assert statement["references"][0][0]["value"] == wiki
        assert prompt["entities"][wiki]["labels"] == ["English Wikipedia"]
        for qid, item in expected.items():
            assert prompt["entities"][qid] == item
        return [ToolCallPart("search_locations", {"query": "Köln"})]

    def searched(parts):
        result = next(p.content for p in parts if isinstance(p, ToolReturnPart))
        assert result == {"results": [place], "entities": expected}
        return _output({"type": "add_birthplace", "location": country, "evidence": [1]})

    with _script(first, searched, _expect_retry("returned by its search tool")):
        assert await edit(db_session, sample_politician, [passage]) == []


@pytest.mark.parametrize(
    (
        "entity_type",
        "fixture",
        "search_tool",
        "create_type",
        "arg",
        "prop",
        "other_type",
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
    create_type,
    arg,
    prop,
    other_type,
    other_arg,
):
    entity = request.getfixturevalue(fixture)
    terms = entity.wikidata_entity
    terms.descriptions = {"en": "Distinguishing description"}
    label = terms.labels["en"]
    passage = _passage(db_session, sample_politician, f"Biography: {label}.")
    qid = entity.wikidata_id

    def search(query, *, limit):
        assert query == label
        assert 0 < limit <= 20
        return ["Q9999999", qid]  # Stale hit must not be shown or usable.

    monkeypatch.setattr(entity_type, "find_similar", staticmethod(search))
    search_call = [ToolCallPart(search_tool, {"query": label})]
    create_kwargs = {arg: qid, "evidence": [1]}
    if entity_type is Position:
        create_kwargs.update(start_date="2004", end_date=None)
    create_output = _output({"type": create_type, **create_kwargs})

    def searched(parts):
        (result,) = [p for p in parts if isinstance(p, ToolReturnPart)]
        assert result.content["results"] == [qid]
        assert list(result.content["entities"]) == [qid]
        item = result.content["entities"][qid]
        assert item["labels"] == [label]
        assert item["descriptions"] == ["Distinguishing description"]
        return _output({"type": other_type, other_arg: qid, "evidence": [1]})

    with _script(
        create_output,
        _expect_retry("returned by its search tool", search_call),
        searched,
        _expect_retry("returned by its search tool", create_output),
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
        _output({"type": "add_death_date", "date": date, "evidence": [1]}),
        _expect_retry(
            "valid Gregorian date",
            _output({"type": "add_death_date", "date": "2000-02", "evidence": [1]}),
        ),
    ):
        (action,) = await edit(db_session, sample_politician, [passage])
    assert action.after == {**_date("P570", "2000-02"), "qualifiers": []}


@pytest.mark.parametrize(
    ("action_type", "date", "evidence", "rank", "owner", "error"),
    [
        ("add_birth_date", "1900", [1], "normal", None, "already represented"),
        ("add_death_date", "1990", [2], "normal", None, "known passage IDs"),
        ("add_death_date", "1990", [], "normal", None, "evidence"),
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
async def test_invalid_output_can_be_replaced_with_an_empty_batch(
    db_session, sample_politician, action_type, date, evidence, rank, owner, error
):
    passage = _passage(db_session, sample_politician, "She was born on 4 March 1900.")
    _statement(
        db_session, sample_politician, _date("P569", "1900-03"), rank=rank, owner=owner
    )
    args = {"date": date, "evidence": evidence}
    if action_type.startswith("set_"):
        args["statement"] = "S1"
    with _script(_output({"type": action_type, **args}), _expect_retry(error)):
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

    def term(start, end):
        return {
            "type": "add_position",
            "position": qid,
            "start_date": start,
            "end_date": end,
            "evidence": [1],
        }

    def correct(parts):
        (retry,) = [p for p in parts if isinstance(p, UserPromptPart)]
        assert "actions[0] (set_position_end)" in retry.content
        assert "without contradicting" in retry.content
        assert "actions[1] (add_position)" in retry.content
        assert "already represented" in retry.content
        assert "actions[2] (add_position)" in retry.content
        assert "cannot be after its end" in retry.content
        return _output(term("2024", None))

    with _script(
        _output(
            {
                "type": "set_position_end",
                "statement": "S1",
                "date": "2018",
                "evidence": [1],
            },
            term("2019-01", "2020"),
            term("2024", "2023"),
            term("2021", "2022"),  # Valid, but absent from the corrected response.
        ),
        correct,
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

    with _script(
        _output(
            {"type": "add_reference", "statement": "S1", "evidence": [1, 2]},
            {"type": "add_reference", "statement": "S1", "evidence": [3]},
        )
    ):
        (action,) = await edit(db_session, sample_politician, [already, wiki, new])
    assert action.target_wikidata_statement_id == target.wikidata_statement_id
    assert action.before == action.after
    assert action.references_to_add == [{"parts": new.source.create_references_json()}]
    assert action.passages == [new]


async def test_wrong_politician_passages_are_rejected_before_a_model_run(
    db_session, sample_politician
):
    passage = make_passage(id=uuid4(), subject_id="Q999", quotation="Wrong person.")
    with pytest.raises(ValueError, match="belongs to another politician"):
        await edit(db_session, sample_politician, [passage])


async def test_exhausted_retries_never_write_part_of_a_batch(
    db_session, sample_politician
):
    passage = _passage(db_session, sample_politician, "She was born in 1950.")
    invalid = _output(
        {"type": "add_birth_date", "date": "1950", "evidence": [1]},
        {"type": "add_death_date", "date": "2020", "evidence": [2]},
    )
    with _script(invalid, invalid, invalid), pytest.raises(UnexpectedModelBehavior):
        await edit(db_session, sample_politician, [passage])
    assert db_session.scalars(select(Action)).all() == []
    assert not db_session.new
