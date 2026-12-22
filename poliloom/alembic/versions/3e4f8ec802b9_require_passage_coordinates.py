"""Remove unlocated passages after the v0.5.0 backfill, retaining decisions.

Revision ID: 3e4f8ec802b9
Revises: 065150cea0eb
"""

import sqlalchemy as sa

from alembic import op
from poliloom.proposals import action_key

revision = "3e4f8ec802b9"
down_revision = "065150cea0eb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    affected = conn.execute(
        sa.text("""
        SELECT a.id, a.subject_id, a.target_wikidata_statement_id, a.before, a.after,
               array_agg(p.id) FILTER (WHERE p.start_node IS NOT NULL) AS kept
        FROM actions a
        JOIN action_evidence e ON e.action_id = a.id
        JOIN passages p ON p.id = e.passage_id
        GROUP BY a.id HAVING bool_or(p.start_node IS NULL)
    """)
    ).all()

    # Only the links in action_evidence cascade, not the actions or decisions.
    op.execute("DELETE FROM passages WHERE start_node IS NULL")
    if affected:
        # Recompute identity without changing review timestamps.
        op.execute(
            "ALTER TABLE actions DISABLE TRIGGER trigger_update_actions_updated_at"
        )
        conn.execute(
            sa.text("UPDATE actions SET action_key = :key WHERE id = :id"),
            [
                {"id": row.id, "key": action_key(row, row.kept or [])}
                for row in affected
            ],
        )
        op.execute(
            "ALTER TABLE actions ENABLE TRIGGER trigger_update_actions_updated_at"
        )

    for name in ("start_node", "start_offset", "end_node", "end_offset"):
        op.alter_column("passages", name, nullable=False)


def downgrade() -> None:
    raise NotImplementedError("Restoring unlocated passages requires a backup")
