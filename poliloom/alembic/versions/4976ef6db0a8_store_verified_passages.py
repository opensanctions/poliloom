"""Store verified passages.

Revision ID: 4976ef6db0a8
Revises: 71aa5fe291db
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "4976ef6db0a8"
down_revision: str | None = "71aa5fe291db"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extractions",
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
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("usage", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_extractions_politician_id", "extractions", ["politician_id"])
    op.create_index("ix_extractions_source_id", "extractions", ["source_id"])
    op.create_table(
        "passages",
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "extraction_id",
            sa.UUID(),
            sa.ForeignKey("extractions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("quotation", sa.Text(), nullable=False),
        sa.UniqueConstraint(
            "extraction_id", "ordinal", name="uq_passages_extraction_ordinal"
        ),
    )


def downgrade() -> None:
    op.drop_table("passages")
    op.drop_table("extractions")
