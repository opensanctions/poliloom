"""Store confirmed reading languages in user settings.

Revision ID: db94dc50937e
Revises: 3e4f8ec802b9
"""

import sqlalchemy as sa

from alembic import op

revision = "db94dc50937e"
down_revision = "3e4f8ec802b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_settings", sa.Column("reading_language_qids", sa.ARRAY(sa.String))
    )


def downgrade() -> None:
    op.drop_column("user_settings", "reading_language_qids")
