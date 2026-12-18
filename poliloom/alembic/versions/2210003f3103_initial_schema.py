"""Initial schema at v0.2.7.

Keep the released revision ID, enum labels and constraint names so fresh and
upgraded databases share the same starting point for future migrations.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "2210003f3103"
down_revision = None
branch_labels = None
depends_on = None


def _timestamps():
    return (
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def upgrade() -> None:
    op.create_table(
        "current_import_statements",
        sa.Column("statement_id", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("statement_id"),
    )
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column(
            "tutorial_completed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        *_timestamps(),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "wikidata_dumps",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("last_modified", sa.DateTime(timezone=True), nullable=False),
        sa.Column("downloaded_at", sa.DateTime(timezone=True)),
        sa.Column("extracted_at", sa.DateTime(timezone=True)),
        sa.Column("imported_hierarchy_at", sa.DateTime(timezone=True)),
        sa.Column("imported_entities_at", sa.DateTime(timezone=True)),
        sa.Column("imported_politicians_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "wikidata_entities",
        sa.Column("wikidata_id", sa.String(), nullable=False),
        *_timestamps(),
        sa.Column(
            "labels",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "descriptions",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "aliases",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("wikidata_id"),
    )
    op.create_index(
        "idx_wikidata_entities_updated_at", "wikidata_entities", ["updated_at"]
    )
    op.create_table(
        "countries",
        sa.Column("wikidata_id", sa.String(), nullable=False),
        sa.Column("iso_code", sa.String()),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["wikidata_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("wikidata_id"),
    )
    op.create_index("ix_countries_iso_code", "countries", ["iso_code"])
    op.create_table(
        "current_import_entities",
        sa.Column("entity_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("entity_id"),
    )
    op.create_table(
        "languages",
        sa.Column("wikidata_id", sa.String(), nullable=False),
        *_timestamps(),
        sa.Column("iso_639_1", sa.String()),
        sa.Column("iso_639_2", sa.String()),
        sa.Column("wikimedia_code", sa.String()),
        sa.Column("iso_639_3", sa.String()),
        sa.ForeignKeyConstraint(
            ["wikidata_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("wikidata_id"),
    )
    op.create_index("ix_languages_iso_639_1", "languages", ["iso_639_1"])
    op.create_index("ix_languages_iso_639_2", "languages", ["iso_639_2"])
    op.create_index("ix_languages_iso_639_3", "languages", ["iso_639_3"])
    op.create_index("ix_languages_wikimedia_code", "languages", ["wikimedia_code"])
    op.create_table(
        "locations",
        sa.Column("wikidata_id", sa.String(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["wikidata_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("wikidata_id"),
    )
    op.create_table(
        "politicians",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("wikidata_id", sa.String()),
        *_timestamps(),
        sa.Column("wikidata_id_numeric", sa.Integer()),
        sa.ForeignKeyConstraint(
            ["wikidata_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_politicians_wikidata_id", "politicians", ["wikidata_id"], unique=True
    )
    op.create_index(
        "ix_politicians_wikidata_id_numeric", "politicians", ["wikidata_id_numeric"]
    )
    op.create_table(
        "positions",
        sa.Column("wikidata_id", sa.String(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["wikidata_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("wikidata_id"),
    )
    op.create_table(
        "wikidata_relations",
        sa.Column("parent_entity_id", sa.String(), nullable=False),
        sa.Column("child_entity_id", sa.String(), nullable=False),
        sa.Column(
            "relation_type",
            sa.Enum(
                "SUBCLASS_OF",
                "INSTANCE_OF",
                "PART_OF",
                "LOCATED_IN",
                "COUNTRY",
                "APPLIES_TO_JURISDICTION",
                "OFFICIAL_LANGUAGE",
                "LANGUAGE_OF_WORK",
                name="relationtype",
            ),
            server_default="SUBCLASS_OF",
            nullable=False,
        ),
        *_timestamps(),
        sa.Column("statement_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["child_entity_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["parent_entity_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("statement_id"),
    )
    op.create_index(
        "idx_wikidata_relations_child_relation",
        "wikidata_relations",
        ["child_entity_id", "relation_type"],
    )
    op.create_index(
        "idx_wikidata_relations_updated_at", "wikidata_relations", ["updated_at"]
    )
    op.create_index(
        "ix_wikidata_relations_child_entity_id",
        "wikidata_relations",
        ["child_entity_id"],
    )
    op.create_index(
        "ix_wikidata_relations_parent_entity_id",
        "wikidata_relations",
        ["parent_entity_id"],
    )
    op.create_table(
        "wikipedia_projects",
        *_timestamps(),
        sa.Column("wikidata_id", sa.String(), nullable=False),
        sa.Column("official_website", sa.String()),
        sa.ForeignKeyConstraint(
            ["wikidata_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("wikidata_id"),
    )
    op.create_table(
        "actions",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("politician_id", sa.UUID(), nullable=False),
        sa.Column("target_wikidata_statement_id", sa.String()),
        sa.Column("before", postgresql.JSONB()),
        sa.Column("after", postgresql.JSONB(), nullable=False),
        sa.Column(
            "references_to_add",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("applied_wikidata_statement_id", sa.String()),
        sa.Column(
            "entity_id",
            sa.String(),
            sa.Computed(
                "CASE WHEN target_wikidata_statement_id IS NULL AND \"after\" #>> '{property,id}' IN ('P19','P27','P39') THEN \"after\" #>> '{value,content}' END",
                persisted=True,
            ),
        ),
        sa.Column("is_accepted", sa.Boolean()),
        sa.Column("decided_by_user_id", sa.String()),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("applied_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.Column("action_key", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "(target_wikidata_statement_id IS NULL) = (before IS NULL) AND (before IS NULL OR jsonb_typeof(before) = 'object')",
            name="ck_actions_target_before",
        ),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["politician_id"], ["politicians.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("action_key", name="uq_actions_action_key"),
    )
    op.create_index(
        "idx_actions_politician_pending",
        "actions",
        ["politician_id"],
        postgresql_where=sa.text("is_accepted IS NULL"),
    )
    op.create_index(
        "idx_actions_target_pending",
        "actions",
        ["target_wikidata_statement_id"],
        postgresql_where=sa.text(
            "is_accepted IS NULL AND target_wikidata_statement_id IS NOT NULL"
        ),
    )
    op.create_index("ix_actions_entity_id", "actions", ["entity_id"])
    op.create_index("ix_actions_politician_id", "actions", ["politician_id"])
    op.create_table(
        "sources",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("url_hash", sa.String()),
        sa.Column("fetch_timestamp", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.Column("wikipedia_project_id", sa.String()),
        sa.Column("permanent_url", sa.String()),
        sa.Column("user_id", sa.String()),
        sa.Column(
            "status",
            sa.Enum("PENDING", "PROCESSING", "DONE", name="sourcestatus"),
            server_default="PROCESSING",
            nullable=False,
        ),
        sa.Column(
            "error",
            sa.Enum(
                "FETCH_ERROR",
                "TIMEOUT",
                "INVALID_CONTENT",
                "PIPELINE_ERROR",
                "NO_RESPONSE",
                "BROWSER_ERROR",
                name="sourceerror",
            ),
        ),
        sa.Column("http_status_code", sa.Integer()),
        sa.CheckConstraint(
            "(error = 'FETCH_ERROR') = (http_status_code IS NOT NULL)",
            name="ck_sources_http_status_code_requires_fetch_error",
        ),
        sa.ForeignKeyConstraint(
            ["wikipedia_project_id"],
            ["wikipedia_projects.wikidata_id"],
            ondelete="SET NULL",
            name="archived_pages_wikipedia_project_id_fkey",
        ),
        sa.PrimaryKeyConstraint("id", name="archived_pages_pkey"),
    )
    op.create_index("ix_sources_url_hash", "sources", ["url_hash"])
    op.create_index("ix_sources_user_id", "sources", ["user_id"])
    op.create_index(
        "ix_sources_wikipedia_project_id", "sources", ["wikipedia_project_id"]
    )
    op.create_table(
        "statements",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("politician_id", sa.UUID(), nullable=False),
        sa.Column("document", postgresql.JSONB(), nullable=False),
        sa.Column(
            "wikidata_statement_id",
            sa.String(),
            sa.Computed("document ->> 'id'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "property_id",
            sa.String(),
            sa.Computed("document #>> '{property,id}'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "entity_id",
            sa.String(),
            sa.Computed(
                "CASE WHEN document #>> '{property,id}' IN ('P19','P27','P39') THEN document #>> '{value,content}' END",
                persisted=True,
            ),
        ),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["wikidata_entities.wikidata_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["politician_id"], ["politicians.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "wikidata_statement_id", name="uq_statements_wikidata_statement_id"
        ),
    )
    op.create_index(
        "idx_statements_politician_property",
        "statements",
        ["politician_id", "property_id"],
    )
    op.create_index(
        "idx_statements_politician_property_entity",
        "statements",
        ["politician_id", "property_id", "entity_id"],
    )
    op.create_index("idx_statements_updated_at", "statements", ["updated_at"])
    op.create_index("ix_statements_entity_id", "statements", ["entity_id"])
    op.create_index("ix_statements_politician_id", "statements", ["politician_id"])
    op.create_table(
        "wikipedia_links",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("politician_id", sa.UUID(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        *_timestamps(),
        sa.Column("wikipedia_project_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["politician_id"], ["politicians.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["wikipedia_project_id"],
            ["wikipedia_projects.wikidata_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_wikipedia_links_politician_project",
        "wikipedia_links",
        ["politician_id", "wikipedia_project_id"],
        unique=True,
    )
    op.create_index(
        "ix_wikipedia_links_wikipedia_project_id",
        "wikipedia_links",
        ["wikipedia_project_id"],
    )
    op.create_table(
        "action_claims",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("action_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column(
            "claimed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        *_timestamps(),
        sa.Column("released_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["action_id"], ["actions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_action_claims_action_id", "action_claims", ["action_id"])
    op.create_index("ix_action_claims_claimed_at", "action_claims", ["claimed_at"])
    op.create_index("ix_action_claims_user_id", "action_claims", ["user_id"])
    op.create_index(
        "uq_action_claims_unreleased_action",
        "action_claims",
        ["action_id"],
        unique=True,
        postgresql_where=sa.text("released_at IS NULL"),
    )
    op.create_table(
        "action_skips",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("action_id", sa.UUID(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["action_id"], ["actions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "action_id"),
    )
    op.create_index("ix_action_skips_user_id", "action_skips", ["user_id"])
    op.create_table(
        "passages",
        sa.Column(
            "id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("politician_id", sa.UUID(), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("quotation", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["politician_id"], ["politicians.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_passages_source_id", "passages", ["source_id"])
    op.create_index(
        "uq_passages_quotation",
        "passages",
        ["politician_id", "source_id", sa.literal_column("md5(quotation)")],
        unique=True,
    )
    op.create_table(
        "politician_sources",
        sa.Column("politician_id", sa.UUID(), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["politician_id"],
            ["politicians.id"],
            ondelete="CASCADE",
            name="politician_archived_pages_politician_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            ondelete="CASCADE",
            name="politician_archived_pages_archived_page_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "politician_id", "source_id", name="politician_archived_pages_pkey"
        ),
    )
    op.create_table(
        "source_languages",
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("language_id", sa.String(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["language_id"],
            ["wikidata_entities.wikidata_id"],
            ondelete="CASCADE",
            name="archived_page_languages_language_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            ondelete="CASCADE",
            name="archived_page_languages_archived_page_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "source_id", "language_id", name="archived_page_languages_pkey"
        ),
    )
    op.create_index(
        "ix_source_languages_language_id", "source_languages", ["language_id"]
    )
    op.create_table(
        "action_evidence",
        sa.Column("action_id", sa.UUID(), nullable=False),
        sa.Column("passage_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["action_id"], ["actions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["passage_id"], ["passages.id"]),
        sa.PrimaryKeyConstraint("action_id", "passage_id"),
    )
    op.create_index("ix_action_evidence_passage_id", "action_evidence", ["passage_id"])

    op.execute("""
        CREATE FUNCTION update_updated_at_column() RETURNS trigger AS $$
        BEGIN
            NEW.updated_at = CURRENT_TIMESTAMP;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    for table in (
        "action_claims",
        "action_skips",
        "actions",
        "countries",
        "locations",
        "politicians",
        "positions",
        "sources",
        "statements",
        "wikidata_dumps",
        "wikidata_entities",
        "wikidata_relations",
        "wikipedia_links",
    ):
        name = "archived_pages" if table == "sources" else table
        op.execute(f"""
            CREATE TRIGGER trigger_update_{name}_updated_at BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION update_updated_at_column()
        """)

    # Record entities and statements seen during a dump import.
    op.execute("""
        CREATE FUNCTION track_entity_access() RETURNS trigger AS $$
        BEGIN
            INSERT INTO current_import_entities (entity_id)
            VALUES (NEW.wikidata_id)
            ON CONFLICT (entity_id) DO NOTHING;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER track_wikidata_entity_access AFTER INSERT OR UPDATE ON wikidata_entities
        FOR EACH ROW EXECUTE FUNCTION track_entity_access()
    """)
    op.execute("""
        CREATE FUNCTION track_statement_access() RETURNS trigger AS $$
        BEGIN
            IF NEW.statement_id IS NOT NULL THEN
                INSERT INTO current_import_statements (statement_id)
                VALUES (NEW.statement_id)
                ON CONFLICT (statement_id) DO NOTHING;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER track_relation_access AFTER INSERT OR UPDATE ON wikidata_relations
        FOR EACH ROW EXECUTE FUNCTION track_statement_access()
    """)
    op.execute("""
        CREATE FUNCTION track_statement_document_access() RETURNS trigger AS $$
        BEGIN
            INSERT INTO current_import_statements (statement_id)
            VALUES (NEW.wikidata_statement_id)
            ON CONFLICT (statement_id) DO NOTHING;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER track_statement_access AFTER INSERT OR UPDATE ON statements
        FOR EACH ROW EXECUTE FUNCTION track_statement_document_access()
    """)


def downgrade() -> None:
    raise NotImplementedError("Cannot downgrade past the v0.2.7 baseline")
