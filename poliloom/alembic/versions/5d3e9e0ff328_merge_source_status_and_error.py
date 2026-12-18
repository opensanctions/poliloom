"""Merge source status and error.

Revision ID: 5d3e9e0ff328
Revises: c44115367a72
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "5d3e9e0ff328"
down_revision = "c44115367a72"
branch_labels = None
depends_on = None

_CHECK = "ck_sources_http_status_code_requires_fetch_error"


def upgrade() -> None:
    op.drop_constraint(_CHECK, "sources", type_="check")
    op.alter_column("sources", "status", server_default=None)
    op.execute("ALTER TYPE sourcestatus RENAME TO sourcestatus_old")
    status = postgresql.ENUM(
        "PROCESSING",
        "DONE",
        "FETCH_ERROR",
        "INVALID_CONTENT",
        "BROWSER_ERROR",
        "ENRICHMENT_ERROR",
        "INTERNAL_ERROR",
        name="sourcestatus",
    )
    status.create(op.get_bind(), checkfirst=False)
    op.alter_column(
        "sources",
        "status",
        type_=status,
        postgresql_using="""
            (CASE COALESCE(error::text, status::text)
                WHEN 'PENDING' THEN 'PROCESSING'
                WHEN 'TIMEOUT' THEN 'FETCH_ERROR'
                WHEN 'NO_RESPONSE' THEN 'FETCH_ERROR'
                WHEN 'PIPELINE_ERROR' THEN 'INTERNAL_ERROR'
                ELSE COALESCE(error::text, status::text)
            END)::sourcestatus
        """,
    )
    op.alter_column("sources", "status", server_default="PROCESSING")
    op.drop_column("sources", "error")
    op.execute("DROP TYPE sourceerror")
    op.execute("DROP TYPE sourcestatus_old")
    # The old check admitted HTTP codes when error was NULL.
    op.execute("""
        UPDATE sources SET http_status_code = NULL
        WHERE http_status_code IS NOT NULL AND status <> 'FETCH_ERROR'
    """)
    op.create_check_constraint(
        _CHECK, "sources", "http_status_code IS NULL OR status = 'FETCH_ERROR'"
    )


def downgrade() -> None:
    op.drop_constraint(_CHECK, "sources", type_="check")
    error = postgresql.ENUM(
        "FETCH_ERROR",
        "TIMEOUT",
        "INVALID_CONTENT",
        "PIPELINE_ERROR",
        "NO_RESPONSE",
        "BROWSER_ERROR",
        name="sourceerror",
    )
    error.create(op.get_bind(), checkfirst=False)
    op.add_column("sources", sa.Column("error", error))
    op.execute("""
        UPDATE sources SET error = (
            CASE
                WHEN status = 'FETCH_ERROR' AND http_status_code IS NULL
                    THEN 'NO_RESPONSE'
                WHEN status IN ('ENRICHMENT_ERROR', 'INTERNAL_ERROR')
                    THEN 'PIPELINE_ERROR'
                ELSE status::text
            END
        )::sourceerror
        WHERE status NOT IN ('PROCESSING', 'DONE')
    """)

    op.alter_column("sources", "status", server_default=None)
    op.execute("ALTER TYPE sourcestatus RENAME TO sourcestatus_old")
    status = postgresql.ENUM("PENDING", "PROCESSING", "DONE", name="sourcestatus")
    status.create(op.get_bind(), checkfirst=False)
    op.alter_column(
        "sources",
        "status",
        type_=status,
        postgresql_using="""
            (CASE WHEN status = 'PROCESSING' THEN 'PROCESSING' ELSE 'DONE' END)
            ::sourcestatus
        """,
    )
    op.alter_column("sources", "status", server_default="PROCESSING")
    op.execute("DROP TYPE sourcestatus_old")
    op.create_check_constraint(
        _CHECK, "sources", "(error = 'FETCH_ERROR') = (http_status_code IS NOT NULL)"
    )
