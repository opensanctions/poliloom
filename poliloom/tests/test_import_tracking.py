"""Tests for import tracking functionality."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx2
import pytest
from click.testing import CliRunner
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from poliloom import USER_AGENT, cli
from poliloom.models import (
    Action,
    CurrentImportEntity,
    CurrentImportStatement,
    DownloadAlreadyCompleteError,
    DownloadInProgressError,
    Politician,
    RelationType,
    Statement,
    WikidataDump,
    WikidataEntity,
    WikidataRelation,
)
from poliloom.proposals import statement_fact

from .conftest import create_with_entity, make_terms


def _statement_document(statement_id):
    """Minimal REST statement document for a time-valued statement."""
    return {
        "id": statement_id,
        "rank": "normal",
        "property": {"id": "P569", "data_type": "time"},
        "value": {
            "type": "value",
            "content": {
                "time": "+1990-01-01T00:00:00Z",
                "precision": 11,
                "calendarmodel": "http://www.wikidata.org/entity/Q1985727",
            },
        },
        "qualifiers": [],
    }


def _add_statement(session, politician_id, statement_id, *, timestamp=None):
    """Set historical timestamps on INSERT; UPDATE would refresh updated_at."""
    statement = Statement(
        politician_id=politician_id,
        document=_statement_document(statement_id),
        created_at=timestamp,
        updated_at=timestamp,
    )
    session.add(statement)
    return statement


class TestEntityTracking:
    """Test entity tracking triggers."""

    def test_multiple_entities_tracked_on_insert(self, db_session: Session):
        qids = {"Q111", "Q222", "Q333"}
        db_session.add_all(WikidataEntity(wikidata_id=qid) for qid in qids)
        db_session.flush()

        assert set(db_session.scalars(select(CurrentImportEntity.entity_id))) == qids

    def test_entity_tracking_on_update(self, db_session: Session):
        """Updating an existing entity tracks it once, even on repeated updates."""
        entity = WikidataEntity(wikidata_id="Q67890")
        db_session.add(entity)
        db_session.flush()
        CurrentImportEntity.clear_tracking_table(db_session)

        tracking = db_session.query(CurrentImportEntity).filter_by(entity_id="Q67890")
        assert tracking.count() == 0

        entity.labels = {"en": "Updated Once"}
        db_session.flush()
        assert tracking.count() == 1

        entity.labels = {"en": "Updated Twice"}
        db_session.flush()
        assert tracking.count() == 1


class TestStatementTracking:
    """Test statement and relation tracking triggers."""

    def test_multiple_statements_and_relations_tracked_on_insert(
        self, db_session: Session
    ):
        politician = create_with_entity(
            Politician, db_session, "Q777", make_terms("Test Politician")
        )
        db_session.add(WikidataEntity(wikidata_id="Q888"))
        db_session.flush()

        statement_ids = {"Q777$statement-1", "Q777$statement-2"}
        db_session.add_all(
            Statement(
                politician_id=politician.id, document=_statement_document(statement_id)
            )
            for statement_id in statement_ids
        )
        db_session.add_all(
            WikidataRelation(
                parent_entity_id="Q777",
                child_entity_id="Q888",
                relation_type=relation_type,
                statement_id=statement_id,
            )
            for relation_type, statement_id in (
                (RelationType.INSTANCE_OF, "Q888$instance"),
                (RelationType.SUBCLASS_OF, "Q888$subclass"),
            )
        )
        db_session.flush()

        assert set(db_session.scalars(select(CurrentImportStatement.statement_id))) == (
            statement_ids | {"Q888$instance", "Q888$subclass"}
        )

    def test_statement_tracking_on_update(self, db_session: Session):
        politician = create_with_entity(
            Politician, db_session, "Q998", make_terms("Test Politician")
        )
        db_session.flush()
        statement_id = "Q998$update-test-statement-id"
        statement = _add_statement(db_session, politician.id, statement_id)
        db_session.flush()
        CurrentImportStatement.clear_tracking_table(db_session)

        statement.document = {**statement.document, "rank": "preferred"}
        db_session.flush()

        assert db_session.get(CurrentImportStatement, statement_id) is not None

    def test_statement_tracking_via_upsert_batch(self, db_session: Session):
        """Test that the importer's upsert path tracks statements once."""
        politician = create_with_entity(
            Politician, db_session, "Q997", make_terms("Test Politician")
        )
        db_session.flush()

        statement_id = "Q997$upsert-test"
        row = {
            "politician_id": politician.id,
            "document": _statement_document(statement_id),
        }
        Statement.upsert_batch(db_session, [row])
        assert db_session.get(CurrentImportStatement, statement_id) is not None

        Statement.upsert_batch(db_session, [row])
        assert db_session.query(CurrentImportStatement).count() == 1

    def test_relation_tracking_on_update(self, db_session: Session):
        db_session.add_all(
            [WikidataEntity(wikidata_id="Q333"), WikidataEntity(wikidata_id="Q444")]
        )
        db_session.flush()

        relation = WikidataRelation(
            parent_entity_id="Q333",
            child_entity_id="Q444",
            relation_type=RelationType.SUBCLASS_OF,
            statement_id="Q444$update-test-statement-id",
        )
        db_session.add(relation)
        db_session.flush()
        CurrentImportStatement.clear_tracking_table(db_session)

        relation.relation_type = RelationType.INSTANCE_OF
        db_session.flush()

        assert db_session.get(CurrentImportStatement, relation.statement_id) is not None


class TestCleanupFunctionality:
    """Test hard-deletion of missing entities, statements, and relations."""

    def test_cleanup_missing_entities_two_dump_validation(self, db_session: Session):
        """Only old, untracked entities are deleted, along with referencing rows."""
        cutoff = datetime.now(UTC) - timedelta(hours=2)
        old = cutoff - timedelta(hours=1)
        db_session.add_all(
            WikidataEntity(wikidata_id=qid, created_at=old, updated_at=old)
            for qid in ("Q100", "Q200")
        )
        db_session.flush()

        # A politician lives on doomed Q200; a recent politician holds a
        # position statement pointing at Q200 as its value entity.
        db_session.add(Politician(wikidata_id="Q200"))
        recent_politician = create_with_entity(
            Politician, db_session, "Q400", make_terms("Keep Politician")
        )
        db_session.flush()
        statement_id = "Q400$p39-doomed"
        document = {
            "id": statement_id,
            "rank": "normal",
            "property": {"id": "P39", "data_type": "wikibase-item"},
            "value": {"type": "value", "content": "Q200"},
            "qualifiers": [],
        }
        db_session.add(Statement(politician_id=recent_politician.id, document=document))

        before = statement_fact(document)
        pending_edit = Action(
            action_key=uuid4().hex,
            politician_id=recent_politician.id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
        )
        decided_edit = Action(
            action_key=uuid4().hex,
            politician_id=recent_politician.id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
            applied_wikidata_statement_id=statement_id,
            is_accepted=True,
        )
        db_session.add_all([pending_edit, decided_edit])
        db_session.flush()

        CurrentImportEntity.clear_tracking_table(db_session)
        # Seed old Q100 as seen without refreshing its updated_at via upsert.
        db_session.add(CurrentImportEntity(entity_id="Q100"))
        db_session.flush()

        deleted_count = CurrentImportEntity.cleanup_missing(db_session, cutoff)

        assert deleted_count == 1
        assert set(db_session.scalars(select(WikidataEntity.wikidata_id))) == {
            "Q100",
            "Q400",
        }
        assert db_session.scalars(select(Politician.wikidata_id)).all() == ["Q400"]
        assert db_session.scalars(select(Statement.wikidata_statement_id)).all() == []

        # The pending edit died with its target; the decided edit keeps
        # its target and result.
        db_session.expire_all()
        action = db_session.scalars(select(Action)).one()
        assert action.id == decided_edit.id
        assert action.target_wikidata_statement_id == statement_id
        assert action.applied_wikidata_statement_id == statement_id

    def test_cleanup_missing_statements_two_dump_validation(self, db_session: Session):
        """Tracked or recent statements and relations survive cleanup."""
        cutoff = datetime.now(UTC) - timedelta(hours=2)
        old = cutoff - timedelta(hours=1)
        recent = cutoff + timedelta(hours=1)
        politician = create_with_entity(
            Politician, db_session, "Q600", make_terms("Test Politician")
        )
        db_session.add_all(
            [WikidataEntity(wikidata_id="Q601"), WikidataEntity(wikidata_id="Q602")]
        )
        db_session.flush()

        for suffix, timestamp in (
            ("missing", old),
            ("tracked", old),
            ("recent", recent),
        ):
            _add_statement(
                db_session, politician.id, f"Q600${suffix}", timestamp=timestamp
            )
            db_session.add(
                WikidataRelation(
                    parent_entity_id="Q601",
                    child_entity_id="Q602",
                    relation_type=RelationType.SUBCLASS_OF,
                    statement_id=f"Q602${suffix}",
                    created_at=timestamp,
                    updated_at=timestamp,
                )
            )
        db_session.flush()

        CurrentImportStatement.clear_tracking_table(db_session)
        # Track the old survivors directly: upserts would make them recent.
        db_session.add_all(
            [
                CurrentImportStatement(statement_id="Q600$tracked"),
                CurrentImportStatement(statement_id="Q602$tracked"),
            ]
        )
        db_session.flush()

        result = CurrentImportStatement.cleanup_missing(db_session, cutoff)

        assert result == {"statements_deleted": 1, "relations_deleted": 1}
        assert set(db_session.scalars(select(Statement.wikidata_statement_id))) == {
            "Q600$tracked",
            "Q600$recent",
        }
        assert set(db_session.scalars(select(WikidataRelation.statement_id))) == {
            "Q602$tracked",
            "Q602$recent",
        }

    def test_cleanup_deletes_pending_edit_actions_with_doomed_statements(
        self, db_session: Session
    ):
        """Pending edit actions die with their target; decided edits keep
        their target and result."""
        politician = create_with_entity(
            Politician, db_session, "Q610", make_terms("Test Politician")
        )
        db_session.flush()

        old = datetime.now(UTC) - timedelta(hours=3)
        statement_id = "Q610$delete-me"
        doomed = _add_statement(db_session, politician.id, statement_id, timestamp=old)
        before = statement_fact(doomed.document)
        pending_edit = Action(
            action_key=uuid4().hex,
            politician_id=politician.id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
        )
        decided_edit = Action(
            action_key=uuid4().hex,
            politician_id=politician.id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
            applied_wikidata_statement_id=statement_id,
            is_accepted=True,
        )
        db_session.add_all([pending_edit, decided_edit])
        db_session.flush()
        CurrentImportStatement.clear_tracking_table(db_session)

        result = CurrentImportStatement.cleanup_missing(db_session, datetime.now(UTC))
        assert result["statements_deleted"] == 1

        db_session.expire_all()
        action = db_session.scalars(select(Action)).one()
        assert action.id == decided_edit.id
        assert action.target_wikidata_statement_id == statement_id
        assert action.applied_wikidata_statement_id == statement_id

    def test_reimport_after_cleanup_reinserts_statement(self, db_session: Session):
        """Regression: a statement deleted by cleanup is re-inserted when it
        reappears in a later dump (a tombstoned row used to stay deleted forever
        because the upsert only updated the document)."""
        politician = create_with_entity(
            Politician, db_session, "Q620", make_terms("Test Politician")
        )
        db_session.flush()

        old = datetime.now(UTC) - timedelta(hours=3)
        _add_statement(db_session, politician.id, "Q620$resurrect", timestamp=old)
        db_session.flush()

        # Statement is missing from the current dump and older than the cutoff
        CurrentImportStatement.clear_tracking_table(db_session)
        result = CurrentImportStatement.cleanup_missing(db_session, datetime.now(UTC))
        assert result["statements_deleted"] == 1
        assert (
            db_session.query(Statement)
            .filter_by(wikidata_statement_id="Q620$resurrect")
            .first()
            is None
        )

        # The statement reappears in the next dump
        Statement.upsert_batch(
            db_session,
            [
                {
                    "politician_id": politician.id,
                    "document": _statement_document("Q620$resurrect"),
                }
            ],
        )
        db_session.flush()

        fresh = (
            db_session.query(Statement)
            .filter_by(wikidata_statement_id="Q620$resurrect")
            .one()
        )
        assert fresh.politician_id == politician.id


def _completed_dump(timestamp):
    return WikidataDump(
        url="https://dumps.wikimedia.org/wikidatawiki/entities/latest-all.json.bz2",
        last_modified=timestamp,
        created_at=timestamp,
        downloaded_at=timestamp,
        extracted_at=timestamp,
        imported_hierarchy_at=timestamp,
        imported_entities_at=timestamp,
        imported_politicians_at=timestamp,
    )


class TestIntegrationWorkflow:
    """Test full import workflow integration."""

    @pytest.mark.parametrize(
        "missing_stage", ["imported_hierarchy_at", "imported_politicians_at"]
    )
    def test_incomplete_latest_import_blocks_cleanup(
        self, db_session, monkeypatch, missing_stage
    ):
        now = datetime.now(UTC)
        latest = _completed_dump(now)
        setattr(latest, missing_stage, None)
        db_session.add_all(
            [
                _completed_dump(now - timedelta(days=2)),
                _completed_dump(now - timedelta(days=1)),
                latest,
                WikidataEntity(wikidata_id="Q1", updated_at=now - timedelta(days=3)),
            ]
        )
        db_session.flush()
        CurrentImportEntity.clear_tracking_table(db_session)
        db_session.add(WikidataEntity(wikidata_id="Q2"))
        db_session.add(CurrentImportStatement(statement_id="Q2$tracked"))
        db_session.flush()

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        result = CliRunner().invoke(cli.main, ["garbage-collect"])

        assert result.exit_code == 1, result.output
        assert "import not completed" in result.output
        assert db_session.get(WikidataEntity, "Q1") is not None
        assert db_session.get(CurrentImportEntity, "Q2") is not None
        assert db_session.get(CurrentImportStatement, "Q2$tracked") is not None

    def test_reimport_invalidates_old_completion_before_work_starts(
        self, db_session, monkeypatch, tmp_path
    ):
        db_session.add(_completed_dump(datetime.now(UTC)))
        db_session.flush()
        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        dump_file = tmp_path / "dump.json"
        dump_file.touch()
        runner = CliRunner()
        args = ["import-entities", "--file", str(dump_file)]

        def fail_import(*args, **kwargs):
            raise RuntimeError("import interrupted")

        monkeypatch.setattr(cli, "import_entities", fail_import)
        result = runner.invoke(cli.main, args)
        assert result.exit_code == 1 and "import interrupted" in result.output
        result = runner.invoke(cli.main, ["garbage-collect"])
        assert result.exit_code == 1 and "Entity import not completed" in result.output

        monkeypatch.setattr(cli, "import_entities", lambda *a, **kw: None)
        assert runner.invoke(cli.main, args).exit_code == 0
        result = runner.invoke(cli.main, ["garbage-collect"])
        assert (
            result.exit_code == 1 and "Politician import not completed" in result.output
        )

    def test_full_import_cleanup_workflow(self, db_session: Session, monkeypatch):
        """Clean up against the previous dump and clear both tracking tables."""
        current = datetime.now(UTC) - timedelta(hours=1)
        previous = current - timedelta(hours=1)
        old = previous - timedelta(hours=1)
        # Q704 is absent from the current dump but newer than the previous one.
        between_dumps = previous + timedelta(minutes=30)
        db_session.add_all(
            [
                _completed_dump(previous),
                # A failed run must not advance the cutoff past Q704.
                WikidataDump(
                    url="failed",
                    last_modified=current - timedelta(minutes=5),
                    created_at=current - timedelta(minutes=5),
                ),
                _completed_dump(current),
                WikidataEntity(wikidata_id="Q701", created_at=old, updated_at=old),
                WikidataEntity(wikidata_id="Q702", created_at=old, updated_at=old),
                WikidataEntity(
                    wikidata_id="Q704",
                    created_at=between_dumps,
                    updated_at=between_dumps,
                ),
            ]
        )
        politician = create_with_entity(
            Politician, db_session, "Q703", make_terms("Test Politician")
        )
        db_session.flush()
        _add_statement(db_session, politician.id, "Q703$old", timestamp=old)
        _add_statement(db_session, politician.id, "Q703$keep", timestamp=old)
        db_session.flush()

        # Fresh import: some existing rows are seen again and a new statement appears.
        CurrentImportEntity.clear_tracking_table(db_session)
        CurrentImportStatement.clear_tracking_table(db_session)
        WikidataEntity.upsert_batch(
            db_session,
            [
                {"wikidata_id": "Q702", **make_terms("Keep Entity (updated)")},
                {"wikidata_id": "Q703", **make_terms("Test Politician (updated)")},
            ],
        )
        Statement.upsert_batch(
            db_session,
            [
                {
                    "politician_id": politician.id,
                    "document": _statement_document(statement_id),
                }
                for statement_id in ("Q703$keep", "Q703$new")
            ],
        )

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        result = CliRunner().invoke(cli.main, ["garbage-collect"])
        assert result.exit_code == 0, result.output

        assert set(db_session.scalars(select(WikidataEntity.wikidata_id))) == {
            "Q702",
            "Q703",
            "Q704",
        }
        assert set(db_session.scalars(select(Statement.wikidata_statement_id))) == {
            "Q703$keep",
            "Q703$new",
        }
        assert db_session.query(CurrentImportEntity).count() == 0
        assert db_session.query(CurrentImportStatement).count() == 0

    def test_failed_cleanup_preserves_data_and_tracking(self, db_session, monkeypatch):
        now = datetime.now(UTC)
        db_session.add_all(
            [
                _completed_dump(now - timedelta(days=1)),
                _completed_dump(now),
                WikidataEntity(wikidata_id="Q1", updated_at=now - timedelta(days=2)),
            ]
        )
        db_session.flush()
        CurrentImportEntity.clear_tracking_table(db_session)
        db_session.add(WikidataEntity(wikidata_id="Q2"))
        db_session.add(CurrentImportStatement(statement_id="Q2$tracked"))
        db_session.flush()

        def fail_statement_cleanup(session, cutoff):
            assert session.get(WikidataEntity, "Q1") is None
            raise SQLAlchemyError("statement cleanup failed")

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        monkeypatch.setattr(
            CurrentImportStatement, "cleanup_missing", fail_statement_cleanup
        )
        result = CliRunner().invoke(cli.main, ["garbage-collect"])

        assert result.exit_code == 1
        assert "statement cleanup failed" in result.output
        assert db_session.get(WikidataEntity, "Q1") is not None
        assert db_session.get(CurrentImportEntity, "Q2") is not None
        assert db_session.get(CurrentImportStatement, "Q2$tracked") is not None

    def test_first_import_only_clears_tracking(self, db_session, monkeypatch):
        now = datetime.now(UTC)
        old = now - timedelta(days=1)
        politician = Politician(wikidata_id="Q1")
        db_session.add_all(
            [
                _completed_dump(now),
                WikidataEntity(wikidata_id="Q1", created_at=old, updated_at=old),
                politician,
            ]
        )
        db_session.flush()
        _add_statement(db_session, politician.id, "Q1$old", timestamp=old)
        db_session.flush()
        CurrentImportEntity.clear_tracking_table(db_session)
        CurrentImportStatement.clear_tracking_table(db_session)

        db_session.add(WikidataEntity(wikidata_id="Q2"))
        _add_statement(db_session, politician.id, "Q1$tracked")
        db_session.flush()

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        result = CliRunner().invoke(cli.main, ["garbage-collect"])

        assert result.exit_code == 0, result.output
        assert set(db_session.scalars(select(WikidataEntity.wikidata_id))) == {
            "Q1",
            "Q2",
        }
        assert set(db_session.scalars(select(Statement.wikidata_statement_id))) == {
            "Q1$old",
            "Q1$tracked",
        }
        assert db_session.query(CurrentImportEntity).count() == 0
        assert db_session.query(CurrentImportStatement).count() == 0


class TestWikidataDumpDownloadManagement:
    """Test WikidataDump download preparation and cleanup."""

    def test_dump_download_identifies_poliloom_on_both_requests(
        self, db_session, monkeypatch, tmp_path
    ):
        requests = []

        def handle_request(transport, request):
            requests.append((request.method, request.headers["User-Agent"]))
            return httpx2.Response(
                200,
                headers={"Last-Modified": "Tue, 08 Dec 2026 07:39:52 GMT"},
                content=b"dump" if request.method == "GET" else b"",
            )

        monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", handle_request)
        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        output = tmp_path / "dump.json.bz2"
        result = CliRunner().invoke(
            cli.main, ["dump-download", "--output", str(output)]
        )

        assert result.exit_code == 0, result.output
        assert requests == [("HEAD", USER_AGENT), ("GET", USER_AGENT)]
        assert output.read_bytes() == b"dump"

    @pytest.mark.parametrize(
        ("status", "imported", "exit_code", "message"),
        [
            (200, True, 3, "No new dump"),
            (403, True, 1, "403"),
            (200, False, 1, "Politician import not completed"),
        ],
    )
    def test_dump_download_distinguishes_unchanged_from_failure(
        self, db_session, monkeypatch, tmp_path, status, imported, exit_code, message
    ):
        dump = _completed_dump(datetime(2026, 12, 8, 7, 39, 52, tzinfo=UTC))
        if not imported:
            dump.imported_politicians_at = None
        db_session.add(dump)
        db_session.flush()

        def handle_request(transport, request):
            assert request.method == "HEAD"
            return httpx2.Response(
                status, headers={"Last-Modified": "Tue, 08 Dec 2026 07:39:52 GMT"}
            )

        monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", handle_request)
        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        result = CliRunner().invoke(
            cli.main, ["dump-download", "--output", str(tmp_path / "dump.bz2")]
        )

        assert result.exit_code == exit_code, result.output
        assert message in result.output

    def test_prepare_for_download_creates_new_record(self, db_session: Session):
        """Test that prepare_for_download creates a new dump record."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        dump = WikidataDump.prepare_for_download(db_session, url, last_modified)
        db_session.flush()

        assert dump is not None
        assert dump.url == url
        assert dump.last_modified == last_modified
        assert dump.downloaded_at is None

    def test_prepare_for_download_raises_on_completed_download(
        self, db_session: Session
    ):
        """Test that prepare_for_download raises when dump already downloaded."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        # Create a completed dump record
        existing_dump = WikidataDump(
            url=url,
            last_modified=last_modified,
            downloaded_at=datetime.now(UTC),
        )
        db_session.add(existing_dump)
        db_session.flush()

        with pytest.raises(DownloadAlreadyCompleteError):
            WikidataDump.prepare_for_download(db_session, url, last_modified)

    def test_prepare_for_download_raises_on_in_progress_download(
        self, db_session: Session
    ):
        """Test that prepare_for_download raises when download in progress."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        # Create an in-progress dump record (recent, no downloaded_at)
        existing_dump = WikidataDump(url=url, last_modified=last_modified)
        db_session.add(existing_dump)
        db_session.flush()

        with pytest.raises(DownloadInProgressError) as exc_info:
            WikidataDump.prepare_for_download(db_session, url, last_modified)

        # Check that hours_elapsed is available
        assert exc_info.value.hours_elapsed >= 0

    def test_prepare_for_download_cleans_up_stale_download(self, db_session: Session):
        """Test that stale downloads (>24h) are cleaned up and retry allowed."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        # Create a stale dump record (older than 24 hours)
        stale_time = datetime.now(UTC) - timedelta(hours=25)
        db_session.execute(
            text("""
                INSERT INTO wikidata_dumps (id, url, last_modified, created_at, updated_at)
                VALUES (gen_random_uuid(), :url, :last_modified, :created_at, :created_at)
            """),
            {
                "url": url,
                "last_modified": last_modified,
                "created_at": stale_time,
            },
        )
        db_session.flush()

        # Should succeed and create a new record (stale one cleaned up)
        dump = WikidataDump.prepare_for_download(db_session, url, last_modified)
        db_session.flush()

        assert dump is not None
        assert dump.url == url
        assert dump.downloaded_at is None

        # Verify only one record exists
        count = db_session.query(WikidataDump).filter(WikidataDump.url == url).count()
        assert count == 1

    def test_prepare_for_download_force_mode_replaces_completed(
        self, db_session: Session
    ):
        """Test that force mode replaces a completed download."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        # Create a completed dump record
        existing_dump = WikidataDump(
            url=url,
            last_modified=last_modified,
            downloaded_at=datetime.now(UTC),
        )
        db_session.add(existing_dump)
        db_session.flush()
        old_id = existing_dump.id

        # Force mode should succeed
        dump = WikidataDump.prepare_for_download(
            db_session, url, last_modified, force=True
        )
        db_session.flush()

        assert dump is not None
        assert dump.id != old_id  # New record created
        assert dump.downloaded_at is None

    def test_prepare_for_download_force_mode_replaces_in_progress(
        self, db_session: Session
    ):
        """Test that force mode replaces an in-progress download."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        # Create an in-progress dump record
        existing_dump = WikidataDump(url=url, last_modified=last_modified)
        db_session.add(existing_dump)
        db_session.flush()
        old_id = existing_dump.id

        # Force mode should succeed
        dump = WikidataDump.prepare_for_download(
            db_session, url, last_modified, force=True
        )
        db_session.flush()

        assert dump is not None
        assert dump.id != old_id  # New record created

    def test_mark_downloaded_sets_timestamp(self, db_session: Session):
        """Test that mark_downloaded sets the downloaded_at timestamp."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        dump = WikidataDump(url=url, last_modified=last_modified)
        db_session.add(dump)
        db_session.flush()

        assert dump.downloaded_at is None

        dump.mark_downloaded(db_session)
        db_session.flush()

        assert dump.downloaded_at is not None

    def test_cleanup_failed_download_removes_record(self, db_session: Session):
        """Test that cleanup_failed_download removes the dump record."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        last_modified = datetime.now(UTC)

        dump = WikidataDump(url=url, last_modified=last_modified)
        db_session.add(dump)
        db_session.flush()

        dump_id = dump.id

        dump.cleanup_failed_download(db_session)
        db_session.flush()

        # Record should be gone
        found = (
            db_session.query(WikidataDump).filter(WikidataDump.id == dump_id).first()
        )
        assert found is None

    def test_different_last_modified_creates_new_record(self, db_session: Session):
        """Test that a different last_modified creates a new record."""
        url = "https://dumps.wikimedia.org/test.json.bz2"
        old_last_modified = datetime.now(UTC) - timedelta(days=7)
        new_last_modified = datetime.now(UTC)

        # Create an existing completed dump with old last_modified
        existing_dump = WikidataDump(
            url=url,
            last_modified=old_last_modified,
            downloaded_at=datetime.now(UTC),
        )
        db_session.add(existing_dump)
        db_session.flush()

        # Should succeed - different last_modified means different dump
        dump = WikidataDump.prepare_for_download(db_session, url, new_last_modified)
        db_session.flush()

        assert dump is not None
        assert dump.last_modified == new_last_modified

        # Both records should exist
        count = db_session.query(WikidataDump).filter(WikidataDump.url == url).count()
        assert count == 2
