"""Tests for the WikidataEntityProcessor class."""

import pytest

from poliloom.models.base import RelationType
from poliloom.wikidata.entity_processor import WikidataEntityProcessor


class TestWikidataEntityProcessor:
    """Core tests for WikidataEntityProcessor functionality."""

    def test_basic_entity_creation(self):
        """Test creating a basic WikidataEntityProcessor."""
        entity_data = {
            "id": "Q123",
            "labels": {"en": {"value": "Test Entity"}},
            "claims": {},
        }
        entity = WikidataEntityProcessor(entity_data)

        assert entity.get_wikidata_id() == "Q123"
        assert entity.get_terms() == {
            "labels": {"en": "Test Entity"},
            "descriptions": {},
            "aliases": {},
        }

    def test_truthy_claims_filtering(self):
        """Test truthy claims filtering with rank precedence."""
        entity_data = {
            "id": "Q135",
            "claims": {
                "P31": [
                    {
                        "rank": "deprecated",
                        "mainsnak": {"datavalue": {"value": {"id": "Q1"}}},
                    },
                    {
                        "rank": "normal",
                        "mainsnak": {"datavalue": {"value": {"id": "Q2"}}},
                    },
                    {
                        "rank": "preferred",
                        "mainsnak": {"datavalue": {"value": {"id": "Q3"}}},
                    },
                    {
                        "rank": "normal",
                        "mainsnak": {"datavalue": {"value": {"id": "Q4"}}},
                    },
                ]
            },
        }
        entity = WikidataEntityProcessor(entity_data)

        # Should only return preferred claims when they exist
        truthy_claims = entity.get_truthy_claims("P31")
        assert len(truthy_claims) == 1
        assert truthy_claims[0]["mainsnak"]["datavalue"]["value"]["id"] == "Q3"

        # When no preferred claims exist, should return all normal claims
        entity_data["claims"]["P31"] = [
            {
                "rank": "deprecated",
                "mainsnak": {"datavalue": {"value": {"id": "Q1"}}},
            },
            {
                "rank": "normal",
                "mainsnak": {"datavalue": {"value": {"id": "Q2"}}},
            },
            {
                "rank": "normal",
                "mainsnak": {"datavalue": {"value": {"id": "Q4"}}},
            },
        ]
        entity = WikidataEntityProcessor(entity_data)
        truthy_claims = entity.get_truthy_claims("P31")
        assert len(truthy_claims) == 2

    @pytest.mark.parametrize(
        ("time_string", "precision", "is_bce"),
        [
            pytest.param("+1970-06-15T00:00:00Z", 11, False, id="ce-day"),
            pytest.param("+1970-00-00T00:00:00Z", 9, False, id="ce-year"),
            pytest.param("-0347-00-00T00:00:00Z", 9, True, id="bce-year"),
            pytest.param("-0322-10-07T00:00:00Z", 11, True, id="bce-day"),
            pytest.param("-0348-00-00T00:00:00Z", 8, True, id="bce-decade"),
            pytest.param("-0400-00-00T00:00:00Z", 7, True, id="bce-century"),
            pytest.param("-1000-00-00T00:00:00Z", 6, True, id="bce-millennium"),
        ],
    )
    def test_date_extraction(self, time_string, precision, is_bce):
        claim = {
            "mainsnak": {
                "datavalue": {
                    "type": "time",
                    "value": {"time": time_string, "precision": precision},
                }
            }
        }
        date = WikidataEntityProcessor({}).extract_date_from_claim(claim)

        assert date is not None
        assert date.time_string == time_string
        assert date.precision == precision
        assert date.is_bce is is_bce

    def test_collect_parent_ids(self):
        """Test collecting parent IDs across all relation types."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q100",
                "claims": {
                    "P279": [
                        {
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q1"}}},
                        }
                    ],
                    "P31": [
                        {
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q2"}}},
                        }
                    ],
                    "P999": [
                        {
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q99"}}},
                        }
                    ],
                },
            }
        )

        parent_ids = entity.collect_parent_ids()
        assert "Q1" in parent_ids  # P279 = SUBCLASS_OF
        assert "Q2" in parent_ids  # P31 = INSTANCE_OF
        assert "Q99" not in parent_ids  # P999 is not a tracked relation

    def test_collect_parent_ids_empty(self):
        """Test collecting parent IDs from entity with no relations."""
        entity = WikidataEntityProcessor({"id": "Q100", "claims": {}})
        assert entity.collect_parent_ids() == set()

    def test_extract_all_relations(self):
        """Test extracting all tracked relations from an entity."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q100",
                "claims": {
                    "P279": [
                        {
                            "id": "Q100$stmt-1",
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q1"}}},
                        }
                    ],
                    "P131": [
                        {
                            "id": "Q100$stmt-2",
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q50"}}},
                        }
                    ],
                },
            }
        )

        relations = entity.extract_all_relations()
        assert len(relations) == 2

        by_stmt = {r["statement_id"]: r for r in relations}
        assert by_stmt["Q100$stmt-1"]["parent_entity_id"] == "Q1"
        assert by_stmt["Q100$stmt-1"]["child_entity_id"] == "Q100"
        assert by_stmt["Q100$stmt-1"]["relation_type"] == RelationType.SUBCLASS_OF
        assert by_stmt["Q100$stmt-2"]["relation_type"] == RelationType.LOCATED_IN

    def test_extract_all_relations_skips_malformed_claims(self):
        """Test that malformed claims are skipped without error."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q100",
                "claims": {
                    "P279": [
                        {
                            "id": "Q100$stmt-1",
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q1"}}},
                        },
                        {"rank": "normal", "mainsnak": {}},  # missing datavalue
                    ],
                },
            }
        )

        relations = entity.extract_all_relations()
        assert len(relations) == 1

    def test_extract_all_relations_empty_entity_id(self):
        """Test that extract_all_relations returns empty for entity with no ID."""
        entity = WikidataEntityProcessor({"claims": {"P279": []}})
        assert entity.extract_all_relations() == []

    def test_get_instance_of_ids(self):
        """Test getting instance-of (P31) IDs."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q100",
                "claims": {
                    "P31": [
                        {
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q5"}}},
                        },
                        {
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q515"}}},
                        },
                    ]
                },
            }
        )

        assert entity.get_instance_of_ids() == {"Q5", "Q515"}

    def test_get_terms_labels_and_descriptions_multiple_languages(self):
        """Test get_terms simplifies labels and descriptions across languages."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q42",
                "labels": {
                    "en": {"language": "en", "value": "Douglas Adams"},
                    "fr": {"language": "fr", "value": "Douglas Adams"},
                    "de": {"language": "de", "value": "Douglas Adams"},
                },
                "descriptions": {
                    "en": {
                        "language": "en",
                        "value": "English writer and humorist",
                    },
                    "fr": {
                        "language": "fr",
                        "value": "écrivain anglais de science-fiction",
                    },
                },
            }
        )

        terms = entity.get_terms()

        assert terms["labels"] == {
            "en": "Douglas Adams",
            "fr": "Douglas Adams",
            "de": "Douglas Adams",
        }
        assert terms["descriptions"] == {
            "en": "English writer and humorist",
            "fr": "écrivain anglais de science-fiction",
        }
        assert terms["aliases"] == {}

    def test_get_terms_aliases_grouped_per_language(self):
        """Test get_terms groups alias values per language."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q42",
                "aliases": {
                    "en": [
                        {"language": "en", "value": "Douglas Noel Adams"},
                        {"language": "en", "value": "Douglas N. Adams"},
                    ],
                    "fr": [{"language": "fr", "value": "Douglas Noël Adams"}],
                },
            }
        )

        terms = entity.get_terms()

        assert terms["labels"] == {}
        assert terms["descriptions"] == {}
        assert terms["aliases"] == {
            "en": ["Douglas Noel Adams", "Douglas N. Adams"],
            "fr": ["Douglas Noël Adams"],
        }

    def test_get_terms_missing_sections(self):
        """Test get_terms returns empty dicts for absent term sections."""
        entity = WikidataEntityProcessor({"id": "Q123", "claims": {}})

        assert entity.get_terms() == {
            "labels": {},
            "descriptions": {},
            "aliases": {},
        }

    def test_get_subclass_of_ids(self):
        """Test getting subclass-of (P279) IDs."""
        entity = WikidataEntityProcessor(
            {
                "id": "Q100",
                "claims": {
                    "P279": [
                        {
                            "rank": "normal",
                            "mainsnak": {"datavalue": {"value": {"id": "Q4164871"}}},
                        },
                    ]
                },
            }
        )

        assert entity.get_subclass_of_ids() == {"Q4164871"}
