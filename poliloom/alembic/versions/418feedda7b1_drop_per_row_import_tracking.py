"""Use updated_at instead of per-row import tracking.

Revision ID: 418feedda7b1
Revises: 5d3e9e0ff328
"""

from alembic import op

revision = "418feedda7b1"
down_revision = "5d3e9e0ff328"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TRIGGER track_wikidata_entity_access ON wikidata_entities")
    op.execute("DROP TRIGGER track_relation_access ON wikidata_relations")
    op.execute("DROP TRIGGER track_statement_access ON statements")
    op.execute("DROP FUNCTION track_entity_access()")
    op.execute("DROP FUNCTION track_statement_access()")
    op.execute("DROP FUNCTION track_statement_document_access()")
    op.drop_table("current_import_entities")
    op.drop_table("current_import_statements")


def downgrade() -> None:
    # The next full import repopulates these transient sets.
    op.execute("""
        CREATE TABLE current_import_entities (
            entity_id varchar PRIMARY KEY REFERENCES wikidata_entities(wikidata_id) ON DELETE CASCADE
        )
    """)
    op.execute(
        "CREATE TABLE current_import_statements (statement_id varchar PRIMARY KEY)"
    )
    op.execute("""
        CREATE FUNCTION track_entity_access() RETURNS trigger AS $$
        BEGIN
            INSERT INTO current_import_entities VALUES (NEW.wikidata_id) ON CONFLICT DO NOTHING;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER track_wikidata_entity_access AFTER INSERT OR UPDATE ON wikidata_entities
        FOR EACH ROW EXECUTE FUNCTION track_entity_access()
    """)
    for table, column, trigger, function in (
        (
            "wikidata_relations",
            "statement_id",
            "track_relation_access",
            "track_statement_access",
        ),
        (
            "statements",
            "wikidata_statement_id",
            "track_statement_access",
            "track_statement_document_access",
        ),
    ):
        op.execute(f"""
            CREATE FUNCTION {function}() RETURNS trigger AS $$
            BEGIN
                INSERT INTO current_import_statements VALUES (NEW.{column}) ON CONFLICT DO NOTHING;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql
        """)
        op.execute(f"""
            CREATE TRIGGER {trigger} AFTER INSERT OR UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION {function}()
        """)
