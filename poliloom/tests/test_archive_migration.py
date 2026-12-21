"""Review documents during the transition from date-keyed archives to Pravda."""

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory


def test_link_archived_html_during_partial_backfill(db_session):
    conn = db_session.connection()
    conn.exec_driver_sql("CREATE SCHEMA legacy_archives")
    conn.exec_driver_sql("SET LOCAL search_path = legacy_archives")
    conn.exec_driver_sql("SET LOCAL TIME ZONE 'America/New_York'")
    scripts = ScriptDirectory("alembic")
    migration = scripts.get_revision("f5d21fb45f54")
    with Operations.context(MigrationContext.configure(conn)):
        for step in reversed(
            list(scripts.walk_revisions(head=migration.down_revision))
        ):
            step.module.upgrade()
        conn.exec_driver_sql("""
            INSERT INTO sources (url, url_hash, status, snapshot_id, standalone_html,
                                 fetch_timestamp, updated_at)
            SELECT 'https://example.org/' || key, key, status::sourcestatus, snapshot, path,
                   '2026-01-01 00:01+00', '2026-01-01 00:02+00'
            FROM (VALUES
                ('pending', 'DONE', NULL, NULL),
                ('archived', 'INTERNAL_ERROR', NULL, NULL),
                ('migrated', 'DONE', gen_random_uuid(), 'example.org/page.html'),
                ('linked', 'DONE', NULL, 'existing.html'),
                ('no_html', 'INVALID_CONTENT', gen_random_uuid(), NULL),
                ('fetch', 'FETCH_ERROR', NULL, NULL),
                ('browser', 'BROWSER_ERROR', NULL, NULL)
            ) AS old(key, status, snapshot, path)
        """)
        migration.module.upgrade()

    assert dict(
        conn.exec_driver_sql("SELECT url_hash, standalone_html FROM sources").all()
    ) == {
        "pending": "2026/01/01/pending.html",
        "archived": "2026/01/01/archived.html",
        "migrated": "example.org/page.html",
        "linked": "existing.html",
        "no_html": None,
        "fetch": None,
        "browser": None,
    }
    assert conn.exec_driver_sql("""
        SELECT bool_and(updated_at = '2026-01-01 00:02+00' AND
                        fetch_timestamp = '2026-01-01 00:01+00' AND snapshot_id IS NULL)
        FROM sources WHERE url_hash IN ('pending', 'archived')
    """).scalar_one()
