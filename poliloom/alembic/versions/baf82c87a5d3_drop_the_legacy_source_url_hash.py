"""Drop the legacy source URL hash after the Pravda backfill.

Revision ID: baf82c87a5d3
Revises: f5d21fb45f54
"""

from alembic import op

revision = "baf82c87a5d3"
down_revision = "f5d21fb45f54"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("sources", "url_hash")


def downgrade() -> None:
    raise NotImplementedError("Restoring legacy archive keys requires a backup")
