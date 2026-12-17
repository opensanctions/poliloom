"""Replace transitional extractions with passages from existing review evidence.

Revision ID: 2210003f3103
Revises: 4976ef6db0a8
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from poliloom.proposals import action_key

revision: str = "2210003f3103"
down_revision: str | None = "4976ef6db0a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _migrate_evidence() -> None:
    # The parallel extractor's excerpts aren't necessarily the quotes that were
    # reviewed. Keep the original text, scoped to its politician and snapshot.
    op.drop_table("passages")
    op.drop_table("extractions")
    op.create_table(
        "passages",
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "politician_id",
            sa.UUID(),
            sa.ForeignKey("politicians.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_id", sa.UUID(), sa.ForeignKey("sources.id"), nullable=False),
        sa.Column("quotation", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
    )
    op.create_index("ix_passages_source_id", "passages", ["source_id"])
    op.create_index(
        "uq_passages_quotation",
        "passages",
        ["politician_id", "source_id", sa.text("md5(quotation)")],
        unique=True,
    )
    op.execute("""
        CREATE TEMP TABLE old_quotes ON COMMIT DROP AS
        SELECT e.action_id, a.politician_id, e.source_id, e.created_at, q.quotation
        FROM action_evidence e JOIN actions a ON a.id = e.action_id
        CROSS JOIN LATERAL unnest(e.supporting_quotes) AS q(quotation)
        WHERE q.quotation IS NOT NULL
    """)
    if op.get_bind().scalar(
        sa.text("""
        SELECT EXISTS (SELECT action_id, source_id FROM action_evidence
                       EXCEPT SELECT action_id, source_id FROM old_quotes)
    """)
    ):
        raise ValueError("Cannot migrate source links without any quotation")
    op.execute("""
        INSERT INTO passages (politician_id, source_id, quotation, created_at)
        SELECT politician_id, source_id, quotation, min(created_at)
        FROM old_quotes GROUP BY politician_id, source_id, quotation
    """)
    op.drop_table("action_evidence")
    op.create_table(
        "action_evidence",
        sa.Column(
            "action_id",
            sa.UUID(),
            sa.ForeignKey("actions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "passage_id", sa.UUID(), sa.ForeignKey("passages.id"), primary_key=True
        ),
    )
    op.create_index("ix_action_evidence_passage_id", "action_evidence", ["passage_id"])
    op.execute("""
        INSERT INTO action_evidence (action_id, passage_id)
        SELECT DISTINCT q.action_id, p.id FROM old_quotes q
        JOIN passages p USING (politician_id, source_id, quotation)
    """)


def _backfill_keys() -> None:
    op.add_column("actions", sa.Column("action_key", sa.String(64)))
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("""
        SELECT a.id, a.politician_id, a.target_wikidata_statement_id, a.before, a.after,
               ARRAY(SELECT passage_id FROM action_evidence WHERE action_id = a.id) AS ids
        FROM actions a
    """).execution_options(yield_per=1000)
    )
    keys = sa.table(
        "action_keys", sa.column("id", sa.UUID()), sa.column("key", sa.String())
    )
    op.execute(
        "CREATE TEMP TABLE action_keys (id uuid PRIMARY KEY, key varchar(64)) ON COMMIT DROP"
    )
    for batch in rows.partitions(1000):
        conn.execute(
            keys.insert().values(
                [{"id": row.id, "key": action_key(row, row.ids)} for row in batch]
            )
        )
    op.execute(
        "UPDATE actions SET action_key = k.key FROM action_keys k WHERE actions.id = k.id"
    )
    op.alter_column("actions", "action_key", nullable=False)


def _collapse_pending_duplicates() -> None:
    # Keep the reviewed action if there is one. Never discard an evaluation or
    # merge different references. Conflicts abort the transaction for inspection.
    op.execute("""
        CREATE TEMP TABLE duplicate_actions ON COMMIT DROP AS
        SELECT id, keeper FROM (
            SELECT id, first_value(id) OVER (
                PARTITION BY action_key ORDER BY is_accepted IS NULL, created_at, id
            ) AS keeper FROM actions
        ) ranked WHERE id <> keeper
    """)
    if op.get_bind().scalar(
        sa.text("""
        SELECT EXISTS (
            SELECT FROM duplicate_actions d JOIN actions a ON a.id = d.id
            JOIN actions k ON k.id = d.keeper
            WHERE a.is_accepted IS NOT NULL OR a.applied_at IS NOT NULL
               OR a.decided_by_user_id IS NOT NULL OR a.decided_at IS NOT NULL
               OR a.applied_wikidata_statement_id IS NOT NULL
               OR a.references_to_add <> k.references_to_add
        )
    """)
    ):
        raise ValueError(
            "Duplicate actions have review history or conflicting references"
        )
    if op.get_bind().scalar(
        sa.text("""
        SELECT EXISTS (
            SELECT FROM action_claims c JOIN actions a ON a.id = c.action_id
            WHERE c.released_at IS NULL
            GROUP BY a.action_key HAVING count(*) > 1
        )
    """)
    ):
        raise ValueError("Duplicate actions have multiple unreleased claims")
    op.execute("""
        UPDATE action_claims SET action_id = d.keeper
        FROM duplicate_actions d WHERE action_id = d.id
    """)
    op.execute("""
        INSERT INTO action_skips (action_id, user_id, created_at, updated_at)
        SELECT d.keeper, s.user_id, s.created_at, s.updated_at
        FROM action_skips s JOIN duplicate_actions d ON d.id = s.action_id
        ON CONFLICT (user_id, action_id) DO NOTHING
    """)
    op.execute("DELETE FROM actions USING duplicate_actions d WHERE actions.id = d.id")
    op.create_unique_constraint("uq_actions_action_key", "actions", ["action_key"])


def upgrade() -> None:
    _migrate_evidence()
    _backfill_keys()
    _collapse_pending_duplicates()


def downgrade() -> None:
    raise NotImplementedError(
        "The discarded transitional extractions cannot be reconstructed"
    )
