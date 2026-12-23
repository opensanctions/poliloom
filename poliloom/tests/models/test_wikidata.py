"""Tests for WikidataEntity model."""

import pytest
from sqlalchemy.dialects.postgresql import insert

from poliloom.models import RelationType, WikidataEntity, WikidataRelation


class TestQueryHierarchyDescendants:
    def test_query_hierarchy_descendants(self, db_session):
        """Test querying all descendants in a hierarchy."""
        # Set up test hierarchy in database: Q1 -> Q2 -> Q3, Q1 -> Q4
        test_classes = [
            {"wikidata_id": "Q1"},
            {"wikidata_id": "Q2"},
            {"wikidata_id": "Q3"},
            {"wikidata_id": "Q4"},
        ]

        test_relations = [
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q2",
                "statement_id": "Q2$test-statement-1",
            },
            {
                "parent_entity_id": "Q2",
                "child_entity_id": "Q3",
                "statement_id": "Q3$test-statement-1",
            },
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q4",
                "statement_id": "Q4$test-statement-1",
            },
        ]

        # Insert test data
        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(WikidataRelation).values(test_relations)
        stmt = stmt.on_conflict_do_nothing(index_elements=["statement_id"])
        db_session.execute(stmt)
        db_session.flush()

        # Test querying descendants
        descendants = WikidataRelation.query_descendants(db_session, ["Q1"])

        # Should include Q1 itself and all its descendants
        assert descendants == {"Q1", "Q2", "Q3", "Q4"}

    def test_query_hierarchy_descendants_single_node(self, db_session):
        """Test querying descendants for a single node with no children."""
        # Set up single node
        test_classes = [{"wikidata_id": "Q1"}]

        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

        # Roots absent from the stored hierarchy are not included.
        assert WikidataRelation.query_descendants(db_session, ["Q1", "Q2"]) == {"Q1"}

    def test_query_hierarchy_descendants_partial_tree(self, db_session):
        """Test querying descendants for a subtree in a larger hierarchy."""
        # Create larger hierarchy: Q1 -> {Q2, Q3}, Q2 -> {Q4, Q5}
        test_classes = [
            {"wikidata_id": "Q1"},
            {"wikidata_id": "Q2"},
            {"wikidata_id": "Q3"},
            {"wikidata_id": "Q4"},
            {"wikidata_id": "Q5"},
        ]

        test_relations = [
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q2",
                "statement_id": "Q2$test-statement-2",
            },
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q3",
                "statement_id": "Q3$test-statement-2",
            },
            {
                "parent_entity_id": "Q2",
                "child_entity_id": "Q4",
                "statement_id": "Q4$test-statement-2",
            },
            {
                "parent_entity_id": "Q2",
                "child_entity_id": "Q5",
                "statement_id": "Q5$test-statement-2",
            },
        ]

        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(WikidataRelation).values(test_relations)
        stmt = stmt.on_conflict_do_nothing(index_elements=["statement_id"])
        db_session.execute(stmt)
        db_session.flush()

        # Test querying descendants of Q2 (should include Q2, Q4, Q5)
        descendants = WikidataRelation.query_descendants(db_session, ["Q2"])
        assert descendants == {"Q2", "Q4", "Q5"}

        # Test querying descendants of Q3 (should only include Q3)
        descendants_q3 = WikidataRelation.query_descendants(db_session, ["Q3"])
        assert descendants_q3 == {"Q3"}

    def test_query_hierarchy_descendants_with_relation_type(self, db_session):
        """Test querying descendants with a specific relation type."""
        # Set up test hierarchy with different relation types
        test_classes = [
            {"wikidata_id": "Q1"},
            {"wikidata_id": "Q2"},
            {"wikidata_id": "Q3"},
        ]

        test_relations = [
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q2",
                "relation_type": RelationType.SUBCLASS_OF,
                "statement_id": "Q2$test-statement-3",
            },
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q3",
                "relation_type": RelationType.INSTANCE_OF,
                "statement_id": "Q3$test-statement-3",
            },
        ]

        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(WikidataRelation).values(test_relations)
        stmt = stmt.on_conflict_do_nothing(index_elements=["statement_id"])
        db_session.execute(stmt)
        db_session.flush()

        # Test querying with SUBCLASS_OF relation type (default)
        descendants_subclass = WikidataRelation.query_descendants(db_session, ["Q1"])
        assert descendants_subclass == {"Q1", "Q2"}

        # Test querying with INSTANCE_OF relation type
        descendants_instance = WikidataRelation.query_descendants(
            db_session, ["Q1"], relation_type=RelationType.INSTANCE_OF
        )
        assert descendants_instance == {"Q1", "Q3"}

    @pytest.mark.parametrize("roots", [[], None])
    def test_query_hierarchy_descendants_no_roots(self, db_session, roots):
        assert not WikidataRelation.query_descendants(db_session, roots)

    def test_query_hierarchy_descendants_multiple_roots(self, db_session):
        """Test querying descendants from multiple root nodes."""
        # Create two separate hierarchies: Q1 -> Q2, Q10 -> Q11 -> Q12
        test_classes = [
            {"wikidata_id": "Q1"},
            {"wikidata_id": "Q2"},
            {"wikidata_id": "Q10"},
            {"wikidata_id": "Q11"},
            {"wikidata_id": "Q12"},
        ]

        test_relations = [
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q2",
                "statement_id": "Q2$multi-root-1",
            },
            {
                "parent_entity_id": "Q10",
                "child_entity_id": "Q11",
                "statement_id": "Q11$multi-root-1",
            },
            {
                "parent_entity_id": "Q11",
                "child_entity_id": "Q12",
                "statement_id": "Q12$multi-root-1",
            },
        ]

        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(WikidataRelation).values(test_relations)
        stmt = stmt.on_conflict_do_nothing(index_elements=["statement_id"])
        db_session.execute(stmt)
        db_session.flush()

        # Test with multiple roots
        descendants = WikidataRelation.query_descendants(db_session, ["Q1", "Q10"])

        # Should include both roots and all their descendants
        assert descendants == {"Q1", "Q2", "Q10", "Q11", "Q12"}

    def test_query_hierarchy_descendants_diamond_inheritance(self, db_session):
        """Test that diamond inheritance returns each entity only once."""
        # Diamond: Q1 -> Q2, Q1 -> Q3, Q2 -> Q4, Q3 -> Q4
        # Q4 is reachable via two paths
        test_classes = [
            {"wikidata_id": "Q1"},
            {"wikidata_id": "Q2"},
            {"wikidata_id": "Q3"},
            {"wikidata_id": "Q4"},
        ]

        test_relations = [
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q2",
                "statement_id": "Q2$diamond-1",
            },
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q3",
                "statement_id": "Q3$diamond-1",
            },
            {
                "parent_entity_id": "Q2",
                "child_entity_id": "Q4",
                "statement_id": "Q4$diamond-left",
            },
            {
                "parent_entity_id": "Q3",
                "child_entity_id": "Q4",
                "statement_id": "Q4$diamond-right",
            },
        ]

        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(WikidataRelation).values(test_relations)
        stmt = stmt.on_conflict_do_nothing(index_elements=["statement_id"])
        db_session.execute(stmt)
        db_session.flush()

        descendants = WikidataRelation.query_descendants(db_session, ["Q1"])

        # Q4 should appear only once despite two paths
        assert descendants == {"Q1", "Q2", "Q3", "Q4"}

    def test_query_ignored_hierarchy_descendants(self, db_session):
        """Test querying ignored hierarchy descendants."""
        # Set up hierarchy: Q1 -> Q2 -> Q3, with Q10 -> Q11 as ignored branch
        test_classes = [
            {"wikidata_id": "Q1"},
            {"wikidata_id": "Q2"},
            {"wikidata_id": "Q3"},
            {"wikidata_id": "Q10"},
            {"wikidata_id": "Q11"},
        ]

        test_relations = [
            {
                "parent_entity_id": "Q1",
                "child_entity_id": "Q2",
                "statement_id": "Q2$ignored-test-1",
            },
            {
                "parent_entity_id": "Q2",
                "child_entity_id": "Q3",
                "statement_id": "Q3$ignored-test-1",
            },
            {
                "parent_entity_id": "Q10",
                "child_entity_id": "Q11",
                "statement_id": "Q11$ignored-test-1",
            },
        ]

        stmt = insert(WikidataEntity).values(test_classes)
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(WikidataRelation).values(test_relations)
        stmt = stmt.on_conflict_do_nothing(index_elements=["statement_id"])
        db_session.execute(stmt)
        db_session.flush()

        # The same traversal can start at the ignored roots.
        ignored = WikidataRelation.query_descendants(db_session, ["Q10"])
        assert ignored == {"Q10", "Q11"}


class TestSearchIndexQuery:
    """Test WikidataEntity.search_index_query functionality."""

    # Languages used to spread term values across per-language keys,
    # mirroring the shape the dump importer writes
    LANGUAGES = ("en", "de", "zh", "fr", "es", "ru")

    def _create_entity_with_terms(self, db_session, wikidata_id, labels=(), aliases=()):
        """Create a WikidataEntity with label/alias values in its term maps."""
        stmt = insert(WikidataEntity).values(
            [
                {
                    "wikidata_id": wikidata_id,
                    "labels": dict(zip(self.LANGUAGES, labels)),
                    "aliases": {
                        lang: [alias] for lang, alias in zip(self.LANGUAGES, aliases)
                    },
                }
            ]
        )
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

    def _create_location(self, db_session, wikidata_id, labels=(), aliases=()):
        """Create a Location entity with term maps."""
        from poliloom.models import Location

        self._create_entity_with_terms(db_session, wikidata_id, labels, aliases)

        stmt = insert(Location.__table__).values([{"wikidata_id": wikidata_id}])
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

    def _create_country(self, db_session, wikidata_id, labels=(), aliases=()):
        """Create a Country entity with term maps."""
        from poliloom.models import Country

        self._create_entity_with_terms(db_session, wikidata_id, labels, aliases)

        stmt = insert(Country.__table__).values([{"wikidata_id": wikidata_id}])
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

    def _create_position(self, db_session, wikidata_id, labels=(), aliases=()):
        """Create a Position entity with term maps."""
        from poliloom.models import Position

        self._create_entity_with_terms(db_session, wikidata_id, labels, aliases)

        stmt = insert(Position.__table__).values([{"wikidata_id": wikidata_id}])
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

    def test_returns_entity_with_single_type(self, db_session):
        """Test query returns entity with single type."""
        self._create_location(db_session, "Q60", labels=["New York", "New York City"])

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        assert len(results) == 1
        row = results[0]
        assert row.wikidata_id == "Q60"
        assert "Location" in row.types
        assert set(row.labels) == {"New York", "New York City"}

    def test_includes_alias_values_from_term_maps(self, db_session):
        """Test alias values feed the index alongside label values."""
        self._create_location(
            db_session, "Q60", labels=["New York"], aliases=["NYC", "Big Apple"]
        )

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        assert len(results) == 1
        assert set(results[0].labels) == {"New York", "NYC", "Big Apple"}

    def test_returns_entity_with_only_aliases(self, db_session):
        """Test entity without labels but with aliases is indexed."""
        self._create_location(db_session, "Q84", aliases=["London", "The Smoke"])

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        assert len(results) == 1
        assert results[0].wikidata_id == "Q84"
        assert set(results[0].labels) == {"London", "The Smoke"}

    def test_deduplicates_values_across_labels_and_aliases(self, db_session):
        """Test a value appearing as both label and alias is indexed once."""
        from poliloom.models import Location

        db_session.add(
            Location(
                wikidata_entity=WikidataEntity(
                    wikidata_id="Q60",
                    labels={"en": "New York", "de": "New York"},
                    aliases={"en": ["New York", "NYC", "Big Apple"], "de": []},
                )
            )
        )
        row = db_session.execute(WikidataEntity.search_index_query()).one()
        assert sorted(row.labels) == ["Big Apple", "NYC", "New York"]

    def test_returns_entity_with_multiple_types(self, db_session):
        """Test query aggregates multiple types for same entity."""
        from poliloom.models import Country, Location

        # Germany is both a Location and a Country
        self._create_entity_with_terms(
            db_session, "Q183", labels=["Germany", "Deutschland"]
        )

        # Add to both tables
        stmt = insert(Location.__table__).values([{"wikidata_id": "Q183"}])
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)

        stmt = insert(Country.__table__).values([{"wikidata_id": "Q183"}])
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        assert len(results) == 1
        row = results[0]
        assert row.wikidata_id == "Q183"
        assert row.types == ["Country", "Location"]
        assert sorted(row.labels) == ["Deutschland", "Germany"]

    def test_returns_multiple_entities(self, db_session):
        """Test query returns multiple entities."""
        self._create_location(db_session, "Q60", labels=["NYC"])
        self._create_position(db_session, "Q30185", labels=["Mayor", "Bürgermeister"])

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        assert len(results) == 2
        results_by_id = {r.wikidata_id: r for r in results}

        assert "Location" in results_by_id["Q60"].types
        assert set(results_by_id["Q60"].labels) == {"NYC"}

        assert "Position" in results_by_id["Q30185"].types
        assert set(results_by_id["Q30185"].labels) == {"Mayor", "Bürgermeister"}

    def test_excludes_entities_not_in_model_tables(self, db_session):
        """Test query only returns entities that exist in model tables."""
        # Create entity with terms but NOT in any model table
        self._create_entity_with_terms(db_session, "Q999", labels=["Orphan"])

        # Create proper location
        self._create_location(db_session, "Q60", labels=["NYC"])

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        # Only the location should be returned
        assert len(results) == 1
        assert results[0].wikidata_id == "Q60"

    def test_excludes_entities_without_terms(self, db_session):
        """Test query only returns entities that have labels or aliases."""
        self._create_location(db_session, "Q60", labels=["NYC"])
        self._create_location(db_session, "Q100")

        query = WikidataEntity.search_index_query()
        results = db_session.execute(query).fetchall()

        assert len(results) == 1
        assert results[0].wikidata_id == "Q60"


class TestTermMaps:
    """Test language-keyed labels/descriptions/aliases columns on WikidataEntity."""

    def _insert_entity(self, db_session, values):
        stmt = insert(WikidataEntity).values([values])
        stmt = stmt.on_conflict_do_nothing(index_elements=["wikidata_id"])
        db_session.execute(stmt)
        db_session.flush()

    def test_persists_and_round_trips_term_maps(self, db_session):
        """Term maps persist as JSONB and round-trip through the database."""
        self._insert_entity(
            db_session,
            {
                "wikidata_id": "Q42",
                "labels": {"mul": "Douglas Adams", "de": "Douglas Adams"},
                "descriptions": {
                    "en": "English writer",
                    "de": "britischer Schriftsteller",
                },
                "aliases": {"en": ["Douglas Noel Adams"], "de": ["Adams", "DNA"]},
            },
        )

        entity = db_session.query(WikidataEntity).filter_by(wikidata_id="Q42").one()

        assert entity.labels == {"mul": "Douglas Adams", "de": "Douglas Adams"}
        assert entity.descriptions == {
            "en": "English writer",
            "de": "britischer Schriftsteller",
        }
        assert entity.aliases == {"en": ["Douglas Noel Adams"], "de": ["Adams", "DNA"]}

    def test_term_maps_default_to_empty(self, db_session):
        """Omitting the term maps on insert stores empty maps."""
        self._insert_entity(db_session, {"wikidata_id": "Q42"})

        entity = db_session.query(WikidataEntity).filter_by(wikidata_id="Q42").one()

        assert entity.labels == {}
        assert entity.descriptions == {}
        assert entity.aliases == {}
