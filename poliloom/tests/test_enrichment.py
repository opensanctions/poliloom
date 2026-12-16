"""Tests for enrichment module functionality."""

from copy import deepcopy
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from pydantic_ai import UnexpectedModelBehavior
from sqlalchemy.exc import SQLAlchemyError

from poliloom.enrichment import (
    POSITIONS_CONFIG,
    ExtractedCitizenship,
    ExtractedPosition,
    ExtractedProperty,
    PropertyType,
    extract_and_store,
    extract_two_stage_generic,
    extraction_agent,
    mapping_agent,
    store_extracted_data,
)
from poliloom.models import Action, Source, Statement
from poliloom.proposals import statement_fact
from poliloom.wikidata.date import WikidataDate

from .conftest import structured_responses


@pytest.mark.usefixtures("mock_find_similar")
async def test_extract_and_store(
    db_session,
    sample_source,
    sample_politician,
    sample_position,
    sample_location,
    sample_country,
):
    quote = "Born in Test Location in 1970, the US citizen held Test Position from 2020 to 2024."
    evidence = {"supporting_quotes": [quote]}
    extraction = structured_responses(
        {
            "properties": [{"type": "P569", "value": "1970", **evidence}],
            "positions": [
                {
                    "name": "Test Position",
                    "start_date": "2020",
                    "end_date": "2024",
                    **evidence,
                }
            ],
            "birthplaces": [{"name": "Test Location", **evidence}],
            "citizenships": [{"name": "United States", **evidence}],
        }
    )
    mapping = structured_responses(
        {
            "wikidata_position_qid": sample_position.wikidata_id,
            "wikidata_location_qid": sample_location.wikidata_id,
            "wikidata_country_qid": sample_country.wikidata_id,
        }
    )
    with (
        extraction_agent.override(model=extraction),
        mapping_agent.override(model=mapping),
    ):
        count = await extract_and_store(
            db_session, quote, sample_politician, sample_source
        )

    assert count == 4
    actions = {a.after["property"]["id"]: a for a in db_session.query(Action)}
    assert actions["P569"].after["value"]["content"] == time_content("1970")
    assert actions["P19"].after["value"]["content"] == sample_location.wikidata_id
    assert actions["P27"].after["value"]["content"] == sample_country.wikidata_id
    assert actions["P39"].after["value"]["content"] == sample_position.wikidata_id
    assert [q["value"]["content"] for q in actions["P39"].after["qualifiers"]] == [
        time_content("2020"),
        time_content("2024"),
    ]
    for action in actions.values():
        assert action.evidence[0].supporting_quotes == [quote]


@pytest.mark.usefixtures("mock_find_similar", "sample_position")
@pytest.mark.parametrize("qid", [None, "Q999999"])
async def test_mapping_requires_candidate_or_explicit_abstention(
    db_session, sample_politician, qid
):
    extraction = structured_responses(
        {
            "positions": [
                {"name": "Test Position", "supporting_quotes": ["held Test Position"]}
            ]
        }
    )
    mapping = structured_responses({"wikidata_position_qid": qid})
    with (
        extraction_agent.override(model=extraction),
        mapping_agent.override(model=mapping),
    ):
        task = extract_two_stage_generic(
            db_session, "held Test Position", sample_politician, POSITIONS_CONFIG
        )
        if qid is None:
            assert await task == []
        else:
            with pytest.raises(UnexpectedModelBehavior):
                await task


def time_content(date_string: str) -> dict:
    """REST time content for a YYYY[-MM[-DD]] string."""
    return WikidataDate.from_date_string(date_string).to_rest_time_content()


def rest_statement(
    statement_id: str,
    property_id: str,
    content,
    data_type: str = "time",
    qualifiers: list[dict] | None = None,
    references: list[dict] | None = None,
) -> dict:
    """Build a cached REST statement document."""
    return {
        "id": statement_id,
        "rank": "normal",
        "property": {"id": property_id, "data_type": data_type},
        "value": {"type": "value", "content": content},
        "qualifiers": qualifiers or [],
        "references": references or [],
    }


def add_statement(db_session, politician, document) -> Statement:
    """Insert a cached statement for a politician."""
    statement = Statement(politician_id=politician.id, document=document)
    db_session.add(statement)
    db_session.flush()
    return statement


class TestStoreExtractedData:
    """store_extracted_data adds extracted statements as review Actions."""

    def test_create_persists_reference_and_supporting_evidence(
        self, db_session, sample_politician, sample_source
    ):
        properties = [
            ExtractedProperty(
                type=PropertyType.BIRTH_DATE,
                value="1970-01-15",
                supporting_quotes=["born January 15, 1970"],
            )
        ]

        store_extracted_data(
            db_session, sample_politician, sample_source, properties, None, None, None
        )

        actions = db_session.query(Action).all()
        assert len(actions) == 1
        action = actions[0]
        assert action.target_wikidata_statement_id is None
        assert action.before is None
        assert action.politician_id == sample_politician.id
        assert action.after == {
            "property": {"id": "P569"},
            "value": {
                "type": "value",
                "content": time_content("1970-01-15"),
            },
            "qualifiers": [],
        }
        assert action.references_to_add == [
            {"parts": sample_source.create_references_json()}
        ]

        assert len(action.evidence) == 1
        assert action.evidence[0].source_id == sample_source.id
        assert action.evidence[0].supporting_quotes == ["born January 15, 1970"]

    def test_position_create_carries_timeframe_qualifiers(
        self, db_session, sample_politician, sample_source, sample_position
    ):
        """A position extraction carries its P580/P582 timeframe as REST qualifiers."""
        positions = [
            ExtractedPosition(
                wikidata_id="Q30185",
                start_date="2020",
                end_date="2024",
                supporting_quotes=["served as Mayor"],
            )
        ]

        store_extracted_data(
            db_session, sample_politician, sample_source, None, positions, None, None
        )

        actions = db_session.query(Action).all()
        assert len(actions) == 1
        action = actions[0]
        assert action.target_wikidata_statement_id is None
        assert action.before is None
        assert action.after["property"] == {"id": "P39"}
        assert action.after["value"] == {"type": "value", "content": "Q30185"}
        assert action.after["qualifiers"] == [
            {
                "property": {"id": "P580"},
                "value": {"type": "value", "content": time_content("2020")},
            },
            {
                "property": {"id": "P582"},
                "value": {"type": "value", "content": time_content("2024")},
            },
        ]
        assert action.references_to_add == [
            {"parts": sample_source.create_references_json()}
        ]

    @pytest.mark.parametrize("already_cited", [False, True])
    @pytest.mark.parametrize("candidate_date", ["1950", "1950-05-15"])
    def test_edits_queue_only_if_the_data_or_references_can_change(
        self,
        db_session,
        sample_politician,
        sample_source,
        candidate_date,
        already_cited,
    ):
        reference = {"parts": sample_source.create_references_json()}
        existing_reference = {
            "hash": "1" * 40,
            "parts": [
                part for part in reference["parts"] if part["property"]["id"] != "P813"
            ],
        }
        statement = add_statement(
            db_session,
            sample_politician,
            rest_statement(
                "Q123456$birth-1",
                "P569",
                time_content("1950"),
                references=[existing_reference] if already_cited else [],
            ),
        )

        properties = [
            ExtractedProperty(
                type=PropertyType.BIRTH_DATE,
                value=candidate_date,
                supporting_quotes=[],
            )
        ]

        store_extracted_data(
            db_session, sample_politician, sample_source, properties, None, None, None
        )

        actions = db_session.query(Action).all()
        if candidate_date == "1950" and already_cited:
            assert actions == []
            return

        assert len(actions) == 1
        action = actions[0]
        assert action.target_wikidata_statement_id == statement.wikidata_statement_id
        assert action.before == statement_fact(statement.document)
        assert action.after == {
            **statement_fact(statement.document),
            "value": {"type": "value", "content": time_content(candidate_date)},
        }
        assert action.references_to_add == [reference]

        assert len(action.evidence) == 1
        assert action.evidence[0].source_id == sample_source.id

    @pytest.mark.parametrize("candidate_date", ["1950", "1950-05-15", "1951"])
    def test_wikipedia_source_only_adds_import_marker_on_create(
        self, db_session, sample_politician, sample_wikipedia_project, candidate_date
    ):
        add_statement(
            db_session,
            sample_politician,
            rest_statement("Q123456$birth-1", "P569", time_content("1950")),
        )
        source = Source(
            url="https://en.wikipedia.org/wiki/Test_Politician",
            permanent_url="https://en.wikipedia.org/w/index.php?oldid=12345",
            fetch_timestamp=datetime.now(UTC),
            wikipedia_project_id=sample_wikipedia_project.wikidata_id,
        )
        db_session.add(source)
        db_session.flush()

        properties = [
            ExtractedProperty(
                type=PropertyType.BIRTH_DATE,
                value=candidate_date,
                supporting_quotes=[],
            )
        ]

        store_extracted_data(
            db_session, sample_politician, source, properties, None, None, None
        )

        actions = db_session.query(Action).all()
        if candidate_date == "1950":
            assert actions == []
        elif candidate_date == "1950-05-15":
            (action,) = actions
            assert action.target_wikidata_statement_id == "Q123456$birth-1"
            assert action.after["value"] == {
                "type": "value",
                "content": time_content(candidate_date),
            }
            assert action.references_to_add == []
            assert action.evidence[0].source_id == source.id
        else:
            (action,) = actions
            assert action.target_wikidata_statement_id is None
            assert action.after["value"] == {
                "type": "value",
                "content": time_content(candidate_date),
            }
            assert action.references_to_add == [
                {"parts": source.create_references_json()}
            ]

    def test_duplicate_extractions_create_immutable_actions(
        self, db_session, sample_politician, sample_source, sample_country
    ):
        """Duplicate extractions retain their own action and evidence."""
        citizenships = [
            ExtractedCitizenship(
                wikidata_id=sample_country.wikidata_id,
                supporting_quotes=["is an American politician"],
            ),
            ExtractedCitizenship(
                wikidata_id=sample_country.wikidata_id,
                supporting_quotes=["a United States senator"],
            ),
        ]

        store_extracted_data(
            db_session,
            sample_politician,
            sample_source,
            None,
            None,
            None,
            citizenships,
        )

        actions = db_session.query(Action).all()
        assert len(actions) == 2
        assert all(len(action.evidence) == 1 for action in actions)
        assert {action.evidence[0].source_id for action in actions} == {
            sample_source.id
        }
        assert {
            quote
            for action in actions
            for quote in action.evidence[0].supporting_quotes
        } == {
            "is an American politician",
            "a United States senator",
        }

    def test_pending_create_across_sources_stays_immutable(
        self,
        db_session,
        sample_politician,
        sample_source,
        sample_position,
        create_source,
    ):
        """Equivalent new statements keep separate evidence."""
        positions = [
            ExtractedPosition(
                wikidata_id="Q30185",
                start_date="2020",
                supporting_quotes=["served as Mayor"],
            )
        ]
        second_source = create_source(url="https://example.com/other-article")

        store_extracted_data(
            db_session, sample_politician, sample_source, None, positions, None, None
        )
        first_action = db_session.query(Action).one()
        original = (
            deepcopy(first_action.after),
            deepcopy(first_action.references_to_add),
        )

        store_extracted_data(
            db_session, sample_politician, second_source, None, positions, None, None
        )

        actions = db_session.query(Action).all()
        assert len(actions) == 2
        assert all(action.target_wikidata_statement_id is None for action in actions)
        for action in actions:
            assert action.references_to_add == [
                {"parts": action.evidence[0].source.create_references_json()}
            ]
        assert all(len(action.evidence) == 1 for action in actions)
        assert {action.evidence[0].source_id for action in actions} == {
            sample_source.id,
            second_source.id,
        }
        db_session.refresh(first_action)
        assert (first_action.after, first_action.references_to_add) == original

    def test_pending_creates_with_different_qualifiers_stay_separate(
        self,
        db_session,
        sample_politician,
        sample_source,
        sample_position,
        create_source,
    ):
        """Different statement data remains in separate actions."""
        second_source = create_source(url="https://example.com/other-article")
        first = [
            ExtractedPosition(
                wikidata_id="Q30185", start_date="2020", supporting_quotes=[]
            )
        ]
        second = [
            ExtractedPosition(
                wikidata_id="Q30185", start_date="2021", supporting_quotes=[]
            )
        ]

        store_extracted_data(
            db_session, sample_politician, sample_source, None, first, None, None
        )
        store_extracted_data(
            db_session, sample_politician, second_source, None, second, None, None
        )

        assert db_session.query(Action).count() == 2

    def test_pending_edit_across_sources_stays_immutable(
        self, db_session, sample_politician, sample_source, create_source
    ):
        """Equivalent edits keep separate evidence."""
        statement = add_statement(
            db_session,
            sample_politician,
            rest_statement(
                "Q123456$birth-1", "P569", time_content("1950"), references=[]
            ),
        )
        second_source = create_source(url="https://example.com/other-article")
        properties = [
            ExtractedProperty(
                type=PropertyType.BIRTH_DATE,
                value="1950-05-15",
                supporting_quotes=["born May 15, 1950"],
            )
        ]

        store_extracted_data(
            db_session, sample_politician, sample_source, properties, None, None, None
        )
        first_action = db_session.query(Action).one()
        original = (
            deepcopy(first_action.after),
            deepcopy(first_action.references_to_add),
        )

        store_extracted_data(
            db_session,
            sample_politician,
            second_source,
            properties,
            None,
            None,
            None,
        )

        actions = db_session.query(Action).all()
        assert len(actions) == 2
        for action in actions:
            assert action.target_wikidata_statement_id == "Q123456$birth-1"
            assert action.after == {
                **statement_fact(statement.document),
                "value": {
                    "type": "value",
                    "content": time_content("1950-05-15"),
                },
            }
            assert action.references_to_add == [
                {"parts": action.evidence[0].source.create_references_json()}
            ]
        assert all(len(action.evidence) == 1 for action in actions)
        assert {action.evidence[0].source_id for action in actions} == {
            sample_source.id,
            second_source.id,
        }
        db_session.refresh(first_action)
        assert (first_action.after, first_action.references_to_add) == original

    def test_identical_extraction_after_decision_creates_new_action(
        self, db_session, sample_politician, sample_source, create_source
    ):
        """A new extraction never changes an existing decided action."""
        add_statement(
            db_session,
            sample_politician,
            rest_statement(
                "Q123456$birth-1", "P569", time_content("1950"), references=[]
            ),
        )
        properties = [
            ExtractedProperty(
                type=PropertyType.BIRTH_DATE,
                value="1950-05-15",
                supporting_quotes=["born May 15, 1950"],
            )
        ]

        store_extracted_data(
            db_session, sample_politician, sample_source, properties, None, None, None
        )
        decided = db_session.query(Action).one()
        decided.is_accepted = True
        db_session.flush()

        second_source = create_source(url="https://example.com/other-article")
        store_extracted_data(
            db_session,
            sample_politician,
            second_source,
            properties,
            None,
            None,
            None,
        )

        actions = db_session.query(Action).all()
        assert len(actions) == 2
        pending = [action for action in actions if action.is_accepted is None]
        assert len(pending) == 1
        assert pending[0].evidence[0].source_id == second_source.id

    def test_store_extracted_data_error_handling(
        self,
        db_session,
        sample_source,
        sample_politician,
    ):
        """Database errors during persistence propagate to the caller."""

        properties = [
            ExtractedProperty(
                type=PropertyType.BIRTH_DATE,
                value="1970-01-15",
                supporting_quotes=["born January 15, 1970"],
            )
        ]

        with (
            patch.object(
                db_session, "add", side_effect=SQLAlchemyError("Database error")
            ),
            pytest.raises(SQLAlchemyError, match="Database error"),
        ):
            store_extracted_data(
                db_session,
                sample_politician,
                sample_source,
                properties,
                None,
                None,
                None,
            )
