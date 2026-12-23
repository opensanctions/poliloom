"""Track dump pass boundaries and separate politician freshness from scoring.

Revision ID: a211cb55874e
Revises: db94dc50937e
"""

import sqlalchemy as sa

from alembic import op

revision = "a211cb55874e"
down_revision = "db94dc50937e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("hierarchy_started_at", "entities_started_at"):
        op.add_column("wikidata_dumps", sa.Column(name, sa.DateTime(timezone=True)))

    # Import upserts set updated_at explicitly. Recalculating completeness
    # after a statement change must not renew politician membership.
    op.execute("DROP TRIGGER trigger_update_politicians_updated_at ON politicians")


def downgrade() -> None:
    op.execute("""
        CREATE TRIGGER trigger_update_politicians_updated_at BEFORE UPDATE ON politicians
        FOR EACH ROW EXECUTE FUNCTION update_updated_at_column()
    """)
    op.drop_column("wikidata_dumps", "entities_started_at")
    op.drop_column("wikidata_dumps", "hierarchy_started_at")
