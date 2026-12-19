"""Make politician membership independent of Wikidata subject data.

Revision ID: 872f0b5acdb1
Revises: 418feedda7b1
"""

import sqlalchemy as sa

from alembic import op
from poliloom.proposals import action_key

revision = "872f0b5acdb1"
down_revision = "418feedda7b1"
branch_labels = None
depends_on = None


def _migrate_subjects() -> None:
    # The old unique index allowed multiple NULLs, even for politicians with
    # no dependents. Do not invent identities or discard their data.
    invalid = (
        op.get_bind()
        .exec_driver_sql("""
        SELECT p.id, p.wikidata_id FROM politicians p
        LEFT JOIN wikidata_entities e USING (wikidata_id)
        WHERE e.wikidata_id IS NULL OR p.wikidata_id !~ '^Q[1-9][0-9]*$'
        LIMIT 10
    """)
        .all()
    )
    if invalid:
        raise ValueError(
            f"Resolve unmappable politician UUIDs before migrating: {invalid}"
        )

    # TYPE ... USING rewrites each table and its indexes in one pass without
    # firing UPDATE triggers (in particular, statements.updated_at is GC data).
    # A missing lookup fails the existing NOT NULL constraint.
    op.execute("""
        CREATE FUNCTION pg_temp.subject_qid(uuid) RETURNS varchar
        LANGUAGE sql STABLE STRICT AS $$
            SELECT wikidata_id FROM politicians WHERE id = $1
        $$
    """)
    op.rename_table("politician_sources", "entity_sources")
    op.execute("""
        ALTER TABLE entity_sources RENAME CONSTRAINT politician_archived_pages_pkey
        TO entity_sources_pkey
    """)
    op.execute("""
        ALTER TABLE entity_sources RENAME CONSTRAINT politician_archived_pages_archived_page_id_fkey
        TO entity_sources_source_id_fkey
    """)
    for table in (
        "statements",
        "wikipedia_links",
        "entity_sources",
        "passages",
        "actions",
    ):
        old = "politician_archived_pages" if table == "entity_sources" else table
        op.drop_constraint(f"{old}_politician_id_fkey", table)
        op.alter_column(
            table,
            "politician_id",
            new_column_name="subject_id",
            type_=sa.String(),
            postgresql_using="pg_temp.subject_qid(politician_id)",
        )
        op.create_foreign_key(
            None,
            table,
            "wikidata_entities",
            ["subject_id"],
            ["wikidata_id"],
            ondelete="CASCADE",
        )
    op.execute("DROP FUNCTION pg_temp.subject_qid(uuid)")
    for index in (
        "idx_statements_politician_property",
        "idx_statements_politician_property_entity",
        "ix_statements_politician_id",
        "idx_wikipedia_links_politician_project",
        "idx_actions_politician_pending",
        "ix_actions_politician_id",
    ):
        op.execute(
            f"ALTER INDEX {index} RENAME TO {index.replace('politician', 'subject')}"
        )

    op.drop_column("politicians", "id")
    op.drop_column("politicians", "wikidata_id_numeric")
    op.execute(
        "ALTER TABLE politicians ADD CONSTRAINT politicians_pkey PRIMARY KEY USING INDEX ix_politicians_wikidata_id"
    )
    op.execute(
        "CREATE INDEX idx_politicians_qid_order ON politicians (length(wikidata_id), wikidata_id)"
    )
    op.execute("""
        CREATE INDEX idx_politicians_enrichment ON politicians
        (completeness_score, length(wikidata_id) DESC, wikidata_id DESC)
    """)


def _rekey_actions() -> None:
    # Recompute even decided actions: re-extracting the same change and set
    # of passages must not put a previously reviewed action back in the queue.
    conn = op.get_bind()
    op.execute("ALTER TABLE actions DISABLE TRIGGER trigger_update_actions_updated_at")
    rows = conn.execute(
        sa.text("""
        SELECT a.id, a.subject_id, a.target_wikidata_statement_id, a.before, a.after,
               ARRAY(SELECT passage_id FROM action_evidence WHERE action_id = a.id) AS ids
        FROM actions a
    """).execution_options(yield_per=1000)
    )
    for batch in rows.partitions(1000):
        conn.execute(
            sa.text("UPDATE actions SET action_key = :key WHERE id = :id"),
            [{"id": row.id, "key": action_key(row, row.ids)} for row in batch],
        )
    op.execute("ALTER TABLE actions ENABLE TRIGGER trigger_update_actions_updated_at")


def _update_scoring() -> None:
    # Keep the existing statement transition triggers. A returning member
    # may already have statements, even if none change during this import.
    op.execute("""
        CREATE OR REPLACE FUNCTION refresh_politician_completeness()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            affected varchar[];
        BEGIN
            IF TG_TABLE_NAME = 'politicians' THEN
                affected := ARRAY(SELECT wikidata_id FROM changed);
            ELSIF TG_OP = 'UPDATE' THEN
                affected := ARRAY(
                    SELECT DISTINCT unnest(ARRAY[before.subject_id, after.subject_id])
                    FROM previous AS before FULL JOIN changed AS after USING (id)
                    WHERE (before.subject_id, before.document)
                        IS DISTINCT FROM (after.subject_id, after.document)
                );
            ELSE
                affected := ARRAY(SELECT DISTINCT subject_id FROM changed);
            END IF;

            IF cardinality(affected) = 0 THEN
                RETURN NULL;
            END IF;

            -- Serialize writers before reading the other statements.
            PERFORM wikidata_id FROM politicians WHERE wikidata_id = ANY(affected)
            ORDER BY wikidata_id FOR NO KEY UPDATE;

            UPDATE politicians p SET completeness_score = scores.score
            FROM (
                SELECT qid,
                    CASE WHEN bool_or(property_id = 'P39') THEN 4 ELSE 0 END
                  + CASE WHEN bool_or(property_id = 'P569') THEN 3 ELSE 0 END
                  + CASE WHEN bool_or(property_id = 'P27') THEN 2 ELSE 0 END
                  + CASE WHEN bool_or(property_id = 'P19') THEN 1 ELSE 0 END
                  + CASE WHEN bool_or(document @? '$.qualifiers[*] ? (
                        (@.property.id == "P580" || @.property.id == "P582")
                        && exists(@.value.content.time))') FILTER (WHERE property_id = 'P39')
                    THEN 2 ELSE 0 END AS score
                FROM unnest(affected) AS ids(qid)
                LEFT JOIN statements ON subject_id = qid
                GROUP BY qid
            ) scores
            WHERE p.wikidata_id = scores.qid AND p.completeness_score <> scores.score;
            RETURN NULL;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER score_politicians_insert AFTER INSERT ON politicians
        REFERENCING NEW TABLE AS changed FOR EACH STATEMENT
        EXECUTE FUNCTION refresh_politician_completeness()
    """)


def upgrade() -> None:
    _migrate_subjects()
    op.drop_constraint("action_evidence_passage_id_fkey", "action_evidence")
    op.create_foreign_key(
        None, "action_evidence", "passages", ["passage_id"], ["id"], ondelete="CASCADE"
    )
    _rekey_actions()
    _update_scoring()


def downgrade() -> None:
    raise NotImplementedError(
        "The old schema cannot represent subjects without politician membership"
    )
