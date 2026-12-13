"""Leave vector extension management to the database administrator.

Revision ID: 3f9a1c2b7d84
Revises: bce118d9a29f

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "3f9a1c2b7d84"
down_revision: str | None = "bce118d9a29f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No-op: existing installations may have a separate extension owner."""


def downgrade() -> None:
    """No-op: PoliLoom no longer requires pgvector."""
