"""Drop the old archive key after the v0.3.2 backfill.

Revision ID: f5d21fb45f54
Revises: 3cdb9051f6b8
"""

from alembic import op

revision = "f5d21fb45f54"
down_revision = "3cdb9051f6b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("sources", "url_hash")


def downgrade() -> None:
    raise NotImplementedError("New captures have no date-keyed MHTML archive")
