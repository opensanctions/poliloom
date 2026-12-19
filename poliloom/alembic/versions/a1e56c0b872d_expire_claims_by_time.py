"""Use claim timestamps alone for review queue eligibility.

Revision ID: a1e56c0b872d
Revises: 872f0b5acdb1
"""

from alembic import op

revision = "a1e56c0b872d"
down_revision = "872f0b5acdb1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL also drops the partial unique index that depends on this column.
    op.drop_column("action_claims", "released_at")


def downgrade() -> None:
    raise NotImplementedError("Historical claim release times cannot be reconstructed")
