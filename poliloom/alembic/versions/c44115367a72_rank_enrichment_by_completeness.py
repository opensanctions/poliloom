"""Rank enrichment by politician completeness.

Revision ID: c44115367a72
Revises: 2210003f3103
"""

import sqlalchemy as sa

from alembic import op

revision = "c44115367a72"
down_revision = "2210003f3103"
branch_labels = None
depends_on = None

# Each signal counts once per politician, including dates on any position.
_SCORE = """
    CASE WHEN bool_or(property_id = 'P39') THEN 4 ELSE 0 END
  + CASE WHEN bool_or(property_id = 'P569') THEN 3 ELSE 0 END
  + CASE WHEN bool_or(property_id = 'P27') THEN 2 ELSE 0 END
  + CASE WHEN bool_or(property_id = 'P19') THEN 1 ELSE 0 END
  + CASE WHEN bool_or(document @? '$.qualifiers[*] ? (
        (@.property.id == "P580" || @.property.id == "P582")
        && exists(@.value.content.time))') FILTER (WHERE property_id = 'P39')
    THEN 2 ELSE 0 END
"""

_TRANSITIONS = {
    "INSERT": "NEW TABLE AS changed",
    "DELETE": "OLD TABLE AS changed",
    "UPDATE": "OLD TABLE AS previous NEW TABLE AS changed",
}


def create_score_triggers() -> None:
    # Transition tables let a bulk import rescore each affected politician once.
    op.execute(f"""
        CREATE OR REPLACE FUNCTION refresh_politician_completeness()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            affected uuid[];
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                -- Dump upserts also update unchanged statements for import tracking.
                affected := ARRAY(
                    SELECT DISTINCT unnest(ARRAY[before.politician_id, after.politician_id])
                    FROM previous AS before FULL JOIN changed AS after USING (id)
                    WHERE (before.politician_id, before.document)
                        IS DISTINCT FROM (after.politician_id, after.document)
                );
            ELSE
                affected := ARRAY(SELECT DISTINCT politician_id FROM changed);
            END IF;

            IF cardinality(affected) = 0 THEN
                RETURN NULL;
            END IF;

            -- Serialize writers before reading the other statements. A concurrent
            -- commit must be visible to the score query after the lock wait.
            PERFORM id FROM politicians WHERE id = ANY(affected)
            ORDER BY id FOR NO KEY UPDATE;

            UPDATE politicians p SET completeness_score = scores.score
            FROM (
                SELECT id_to_score, {_SCORE} AS score
                FROM unnest(affected) AS ids(id_to_score)
                LEFT JOIN statements ON politician_id = id_to_score
                GROUP BY id_to_score
            ) scores
            WHERE p.id = scores.id_to_score AND p.completeness_score <> scores.score;
            RETURN NULL;
        END;
        $$
    """)
    for event, tables in _TRANSITIONS.items():
        op.execute(f"""
            CREATE TRIGGER score_statements_{event} AFTER {event} ON statements
            REFERENCING {tables} FOR EACH STATEMENT
            EXECUTE FUNCTION refresh_politician_completeness()
        """)


def upgrade() -> None:
    op.add_column(
        "politicians",
        sa.Column(
            "completeness_score", sa.SmallInteger(), nullable=False, server_default="0"
        ),
    )
    create_score_triggers()
    op.execute(f"""
        UPDATE politicians p SET completeness_score = scores.score
        FROM (
            SELECT politician_id, {_SCORE} AS score
            FROM statements GROUP BY politician_id
        ) scores
        WHERE p.id = scores.politician_id AND scores.score <> 0
    """)
    op.create_index(
        "idx_politicians_enrichment",
        "politicians",
        ["completeness_score", sa.text("wikidata_id_numeric DESC")],
    )


def downgrade() -> None:
    for event in _TRANSITIONS:
        op.execute(f"DROP TRIGGER score_statements_{event} ON statements")
    op.execute("DROP FUNCTION refresh_politician_completeness()")
    op.drop_index("idx_politicians_enrichment", table_name="politicians")
    op.drop_column("politicians", "completeness_score")
