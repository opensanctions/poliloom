"""Identify passages by DOM location, allowing unlocated historical quotations.

Revision ID: 065150cea0eb
Revises: baf82c87a5d3
"""

import sqlalchemy as sa

from alembic import op

revision = "065150cea0eb"
down_revision = "baf82c87a5d3"
branch_labels = None
depends_on = None


_columns = ("start_node", "start_offset", "end_node", "end_offset")


def upgrade() -> None:
    for name in _columns:
        op.add_column("passages", sa.Column(name, sa.Integer(), nullable=True))
    op.drop_index("uq_passages_quotation", table_name="passages")
    op.create_index(
        "uq_passages_location",
        "passages",
        ["subject_id", "source_id", *_columns],
        unique=True,
    )


def downgrade() -> None:
    # Fail rather than discard distinct occurrences of identical quotations.
    op.create_index(
        "uq_passages_quotation",
        "passages",
        ["subject_id", "source_id", sa.literal_column("md5(quotation)")],
        unique=True,
    )
    op.drop_index("uq_passages_location", table_name="passages")
    for name in _columns:
        op.drop_column("passages", name)
