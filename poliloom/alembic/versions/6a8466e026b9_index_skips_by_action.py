"""Lead the unique skip index with action_id for deletion cascades.

Revision ID: 6a8466e026b9
Revises: a1e56c0b872d
"""

from alembic import op

revision = "6a8466e026b9"
down_revision = "a1e56c0b872d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "action_skips_user_id_action_id_key", "action_skips", type_="unique"
    )
    op.create_unique_constraint(None, "action_skips", ["action_id", "user_id"])


def downgrade() -> None:
    op.drop_constraint(
        "action_skips_action_id_user_id_key", "action_skips", type_="unique"
    )
    op.create_unique_constraint(None, "action_skips", ["user_id", "action_id"])
