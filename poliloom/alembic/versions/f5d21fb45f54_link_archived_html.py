"""Keep archived HTML available while the v0.3.2 backfill runs.

Revision ID: f5d21fb45f54
Revises: 3cdb9051f6b8
"""

from alembic import op

revision = "f5d21fb45f54"
down_revision = "3cdb9051f6b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The backfill still needs url_hash. It replaces this path when it records
    # the snapshot. Linking an existing document shouldn't change updated_at.
    op.execute(
        "ALTER TABLE sources DISABLE TRIGGER trigger_update_archived_pages_updated_at"
    )
    op.execute("""
        UPDATE sources
        SET standalone_html = to_char(fetch_timestamp AT TIME ZONE 'UTC', 'YYYY/MM/DD/')
                              || url_hash || '.html'
        WHERE standalone_html IS NULL
          AND snapshot_id IS NULL
          AND status NOT IN ('FETCH_ERROR', 'BROWSER_ERROR')
    """)
    op.execute(
        "ALTER TABLE sources ENABLE TRIGGER trigger_update_archived_pages_updated_at"
    )


def downgrade() -> None:
    raise NotImplementedError("New captures have no date-keyed MHTML archive")
