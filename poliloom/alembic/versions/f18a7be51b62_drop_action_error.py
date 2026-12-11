"""Drop the unused Wikidata write error field from actions.

Revision ID: f18a7be51b62
Revises: 47bb98ef724e
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f18a7be51b62"
down_revision: str | None = "47bb98ef724e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("actions", "error")


def downgrade() -> None:
    op.add_column("actions", sa.Column("error", sa.Text(), nullable=True))
