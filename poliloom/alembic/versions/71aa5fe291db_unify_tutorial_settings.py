"""Keep existing tutorial completion and retire advanced mode.

Revision ID: 71aa5fe291db
Revises: f18a7be51b62
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "71aa5fe291db"
down_revision: str | None = "f18a7be51b62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "user_settings",
        "basic_tutorial_completed",
        new_column_name="tutorial_completed",
    )
    op.drop_column("user_settings", "advanced_mode")
    op.drop_column("user_settings", "advanced_tutorial_completed")


def downgrade() -> None:
    op.alter_column(
        "user_settings",
        "tutorial_completed",
        new_column_name="basic_tutorial_completed",
    )
    for name in ("advanced_mode", "advanced_tutorial_completed"):
        op.add_column(
            "user_settings",
            sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False),
        )
