"""Add Pravda capture metadata before the offline archive backfill.

Revision ID: 3cdb9051f6b8
Revises: 6a8466e026b9
"""

import sqlalchemy as sa

from alembic import op

revision = "3cdb9051f6b8"
down_revision = "6a8466e026b9"
branch_labels = None
depends_on = None

_CHECK = "ck_sources_http_status_code_requires_fetch_error"


def upgrade() -> None:
    op.add_column("sources", sa.Column("snapshot_id", sa.UUID()))
    op.add_column("sources", sa.Column("final_url", sa.String()))
    op.add_column("sources", sa.Column("capture_error", sa.String()))
    op.add_column("sources", sa.Column("rendered_html", sa.String()))
    op.add_column("sources", sa.Column("http_archive", sa.String()))
    op.add_column("sources", sa.Column("standalone_html", sa.String()))
    op.drop_constraint(_CHECK, "sources", type_="check")


def downgrade() -> None:
    op.execute(
        "UPDATE sources SET http_status_code = NULL WHERE status <> 'FETCH_ERROR'"
    )
    op.create_check_constraint(
        _CHECK, "sources", "http_status_code IS NULL OR status = 'FETCH_ERROR'"
    )
    op.drop_column("sources", "standalone_html")
    op.drop_column("sources", "http_archive")
    op.drop_column("sources", "rendered_html")
    op.drop_column("sources", "capture_error")
    op.drop_column("sources", "final_url")
    op.drop_column("sources", "snapshot_id")
