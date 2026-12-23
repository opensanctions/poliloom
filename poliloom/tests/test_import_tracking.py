"""Dump processing, completion checks and timestamp-based garbage collection."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx2
import pytest
from click.testing import CliRunner
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from poliloom import USER_AGENT, cli
from poliloom.importer import entity, hierarchy, politician
from poliloom.importer.cleanup import delete_stale_records
from poliloom.models import (
    Action,
    Country,
    DownloadAlreadyCompleteError,
    DownloadInProgressError,
    Language,
    Location,
    Passage,
    Politician,
    Position,
    RelationType,
    Source,
    Statement,
    WikidataDump,
    WikidataEntity,
    WikidataRelation,
    WikipediaLink,
    WikipediaProject,
)
from poliloom.proposals import statement_fact
from poliloom.wikidata.date import WikidataDate
from poliloom.wikidata.entity_processor import WikidataEntityProcessor

from .conftest import create_with_entity, make_passage, make_terms
from .test_politician_importer import _item_claim, _time_claim


def _snak(prop, content):
    return {"property": {"id": prop}, "value": {"type": "value", "content": content}}


def _date(prop, date):
    return _snak(prop, WikidataDate.from_date_string(date).to_rest_time_content())


def _statement_document(statement_id):
    return {
        "id": statement_id,
        "rank": "normal",
        **_date("P569", "1990-01-01"),
        "qualifiers": [],
        "references": [],
    }


def _add_statement(session, subject_id, statement_id, *, timestamp=None):
    """Set historical timestamps on INSERT; UPDATE would refresh updated_at."""
    statement = Statement(
        subject_id=subject_id,
        document=_statement_document(statement_id),
        created_at=timestamp,
        updated_at=timestamp,
    )
    session.add(statement)
    return statement


class TestCleanupFunctionality:
    def test_removed_sitelink_preserves_other_project_and_review_history(
        self,
        db_session,
        sample_politician,
        sample_wikipedia_project,
        sample_german_wikipedia_project,
        sample_source,
    ):
        cutoff = datetime.now(UTC) - timedelta(days=1)
        subject = sample_politician.wikidata_entity
        english = {
            "subject_id": subject.wikidata_id,
            "wikipedia_project_id": sample_wikipedia_project.wikidata_id,
            "url": sample_source.url,
        }
        german = {
            "subject_id": subject.wikidata_id,
            "wikipedia_project_id": sample_german_wikipedia_project.wikidata_id,
            "url": "https://de.wikipedia.org/wiki/Test",
        }
        for link in (english, german):
            db_session.add(WikipediaLink(**link, updated_at=cutoff))
        sample_source.wikipedia_project = sample_wikipedia_project
        subject.sources.append(sample_source)
        passage = make_passage(
            subject=subject, source=sample_source, quotation="Born in 1990."
        )
        review = Action(
            subject=subject,
            action_key="reviewed",
            after=statement_fact(_statement_document(f"{subject.wikidata_id}$birth")),
            is_accepted=True,
            passages=[passage],
        )
        db_session.add(review)
        db_session.flush()

        # Only the unchanged German sitelink was present in the new dump.
        WikipediaLink.upsert_batch(db_session, [german])
        counts = delete_stale_records(db_session, cutoff)
        assert counts["Wikipedia links"] == 1
        assert db_session.scalars(select(WikipediaLink.url)).all() == [german["url"]]
        db_session.expire_all()
        assert subject.sources == [sample_source]
        assert subject.actions == [review] and review.passages == [passage]

        renamed = {**german, "url": "https://de.wikipedia.org/wiki/Neu"}
        WikipediaLink.upsert_batch(db_session, [english, renamed])
        assert set(db_session.scalars(select(WikipediaLink.url))) == {
            english["url"],
            renamed["url"],
        }

    def test_cleanup_deletes_entity_and_pending_edits_on_cascaded_statements(
        self, db_session: Session
    ):
        cutoff = datetime.now(UTC) - timedelta(hours=2)
        db_session.add(WikidataEntity(wikidata_id="Q200", updated_at=cutoff))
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
        db_session.add(
            Statement(subject_id=recent_politician.wikidata_id, document=document)
        )

        before = statement_fact(document)
        pending_edit = Action(
            action_key=uuid4().hex,
            subject_id=recent_politician.wikidata_id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
        )
        decided_edit = Action(
            action_key=uuid4().hex,
            subject_id=recent_politician.wikidata_id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
            applied_wikidata_statement_id=statement_id,
            is_accepted=True,
        )
        db_session.add_all([pending_edit, decided_edit])
        db_session.flush()

        counts = delete_stale_records(db_session, cutoff)

        assert counts["entities"] == 1
        assert db_session.scalars(select(WikidataEntity.wikidata_id)).all() == ["Q400"]
        assert db_session.scalars(select(Politician.wikidata_id)).all() == ["Q400"]
        assert db_session.scalars(select(Statement.wikidata_statement_id)).all() == []

        # The pending edit died with its target; the decided edit keeps
        # its target and result.
        db_session.expire_all()
        action = db_session.scalars(select(Action)).one()
        assert action.id == decided_edit.id
        assert action.target_wikidata_statement_id == statement_id
        assert action.applied_wikidata_statement_id == statement_id

    def test_imported_birth_date_retires_only_pending_creation(
        self, db_session, sample_politician, sample_source
    ):
        qid = sample_politician.wikidata_id
        cutoff = datetime.now(UTC) - timedelta(days=1)
        passage = make_passage(
            subject_id=qid, source_id=sample_source.id, quotation="Born in 1990."
        )
        fact = {**_date("P569", "1990"), "qualifiers": []}
        for decision in (None, True, False):
            db_session.add(
                Action(
                    subject_id=qid,
                    action_key=uuid4().hex,
                    after=fact,
                    is_accepted=decision,
                    passages=[passage] if decision is None else [],
                )
            )
        # The dump now supplies the full date for this year-only proposal.
        _add_statement(db_session, qid, f"{qid}$birth")
        db_session.flush()

        assert delete_stale_records(db_session, cutoff)["pending actions"] == 1
        assert delete_stale_records(db_session, cutoff)["pending actions"] == 0
        assert set(db_session.scalars(select(Action.is_accepted))) == {True, False}
        assert db_session.scalar(select(Passage.id)) == passage.id
        assert db_session.scalar(select(Source.id)) == sample_source.id

    def test_partial_term_blocks_creation_but_not_another_term_or_an_end_date_edit(
        self, db_session, sample_politician, sample_position
    ):
        qid = sample_politician.wikidata_id

        start = _date("P580", "2019")
        end = _date("P582", "2023")
        current = {**_snak("P39", sample_position.wikidata_id), "qualifiers": [start]}
        target = f"{qid}$mayor"
        db_session.add(
            Statement(
                subject_id=qid,
                document={**current, "id": target, "rank": "normal", "references": []},
            )
        )
        full = {**current, "qualifiers": [start, end]}
        other = {**current, "qualifiers": [_date("P580", "2024")]}
        merged = {**current, **_snak("P39", "Q999")}
        for key, before, after in [
            ("duplicate", None, full),
            ("distinct", None, other),
            ("add-end", current, full),
            ("changed-office", merged, {**merged, "qualifiers": [start, end]}),
        ]:
            db_session.add(
                Action(
                    subject_id=qid,
                    action_key=key,
                    before=before,
                    after=after,
                    target_wikidata_statement_id=target if before else None,
                )
            )
        db_session.flush()

        delete_stale_records(db_session, datetime.now(UTC) - timedelta(days=1))

        assert set(db_session.scalars(select(Action.action_key))) == {
            "distinct",
            "add-end",
        }

    def test_reference_proposal_needs_a_missing_eligible_source(
        self, db_session, sample_politician, sample_source
    ):
        qid = sample_politician.wikidata_id
        target = f"{qid}$birth"
        existing = {"parts": sample_source.create_references_json()}
        new = {"parts": [_snak("P854", "https://example.org/bio")]}
        wiki = {"parts": [_snak("P143", "Q328")]}
        document = {**_statement_document(target), "references": [existing]}
        db_session.add(Statement(subject_id=qid, document=document))
        fact = statement_fact(document)
        for key, refs in [
            ("satisfied", [existing, wiki]),
            ("missing", [existing, new]),
        ]:
            db_session.add(
                Action(
                    subject_id=qid,
                    action_key=key,
                    before=fact,
                    after=fact,
                    target_wikidata_statement_id=target,
                    references_to_add=refs,
                )
            )
        db_session.flush()

        delete_stale_records(db_session, datetime.now(UTC) - timedelta(days=1))

        assert db_session.scalars(select(Action.action_key)).all() == ["missing"]

    def test_identical_reimports_refresh_all_gc_timestamps(self, db_session: Session):
        """An unchanged row is just as current as one with new data."""
        cutoff = datetime.now(UTC) - timedelta(days=1)
        old = cutoff - timedelta(days=1)
        politician = create_with_entity(
            Politician, db_session, "Q600", make_terms("Test Politician")
        )
        entity = {"wikidata_id": "Q601", **make_terms("Human")}
        db_session.add(WikidataEntity(**entity, updated_at=old))
        db_session.flush()
        statement = {
            "subject_id": politician.wikidata_id,
            "document": _statement_document("Q600$birth"),
        }
        relation = {
            "parent_entity_id": "Q601",
            "child_entity_id": "Q600",
            "relation_type": RelationType.INSTANCE_OF,
            "statement_id": "Q600$instance",
        }
        db_session.add(Statement(**statement, updated_at=old))
        db_session.add(WikidataRelation(**relation, updated_at=old))
        db_session.flush()

        WikidataEntity.upsert_batch(db_session, [entity])
        Statement.upsert_batch(db_session, [statement])
        WikidataRelation.upsert_batch(db_session, [relation])

        for model in (WikidataEntity, Statement, WikidataRelation):
            assert min(db_session.scalars(select(model.updated_at))) > cutoff

    @pytest.mark.parametrize(
        "model,fields",
        [
            (Position, {}),
            (Location, {}),
            (Country, {"iso_code": "NL"}),
            (Language, {"iso_639_1": "nl"}),
            (WikipediaProject, {"official_website": "https://nl.wikipedia.org"}),
            (Politician, {}),
        ],
    )
    def test_membership_refresh_retirement_and_return(self, db_session, model, fields):
        cutoff = datetime.now(UTC) - timedelta(days=2)
        renewed = {"wikidata_id": "Q1", **fields}
        stale = {"wikidata_id": "Q2", **fields}
        db_session.add_all(WikidataEntity(wikidata_id=q) for q in ("Q1", "Q2", "Q3"))
        db_session.flush()
        db_session.add_all(
            [
                model(**renewed, updated_at=cutoff),
                model(**stale, updated_at=cutoff),
                model(
                    wikidata_id="Q3", **fields, updated_at=cutoff + timedelta(days=1)
                ),
            ]
        )
        db_session.flush()

        model.upsert_batch(db_session, [renewed])
        delete_stale_records(db_session, cutoff)
        assert set(db_session.scalars(select(model.wikidata_id))) == {"Q1", "Q3"}
        assert db_session.get(WikidataEntity, "Q2") is not None

        model.upsert_batch(db_session, [stale])
        assert db_session.get(model, "Q2") is not None

    def test_stale_entity_loses_reviews_and_shared_passage_not_source(
        self, db_session: Session, sample_source
    ):
        cutoff = datetime.now(UTC) - timedelta(days=1)
        db_session.add(WikidataEntity(wikidata_id="Q1", updated_at=cutoff))
        politician = Politician(wikidata_id="Q1")
        db_session.add(politician)
        db_session.flush()
        passage = make_passage(
            subject_id=politician.wikidata_id,
            source_id=sample_source.id,
            quotation="Born in 1990.",
        )
        db_session.add_all(
            Action(
                subject_id=politician.wikidata_id,
                action_key=uuid4().hex,
                after=statement_fact(_statement_document("Q1$birth")),
                is_accepted=accepted,
                passages=[passage],
            )
            for accepted in (True, False)
        )
        db_session.flush()

        delete_stale_records(db_session, cutoff)

        assert db_session.scalar(select(Action.id)) is None
        assert db_session.scalar(select(Passage.id)) is None
        assert db_session.scalar(select(Source.id)) == sample_source.id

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
        doomed = _add_statement(
            db_session, politician.wikidata_id, statement_id, timestamp=old
        )
        before = statement_fact(doomed.document)
        pending_edit = Action(
            action_key=uuid4().hex,
            subject_id=politician.wikidata_id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
        )
        decided_edit = Action(
            action_key=uuid4().hex,
            subject_id=politician.wikidata_id,
            target_wikidata_statement_id=statement_id,
            before=before,
            after=before,
            applied_wikidata_statement_id=statement_id,
            is_accepted=True,
        )
        db_session.add_all([pending_edit, decided_edit])
        db_session.flush()

        result = delete_stale_records(
            db_session, datetime.now(UTC) - timedelta(hours=1)
        )
        assert result["statements"] == 1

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
        _add_statement(
            db_session, politician.wikidata_id, "Q620$resurrect", timestamp=old
        )
        db_session.flush()

        # Statement is missing from the current dump and older than the cutoff
        result = delete_stale_records(
            db_session, datetime.now(UTC) - timedelta(hours=1)
        )
        assert result["statements"] == 1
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
                    "subject_id": politician.wikidata_id,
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
        assert fresh.subject_id == politician.wikidata_id


def _completed_dump(timestamp):
    return WikidataDump(
        url="https://dumps.wikimedia.org/wikidatawiki/entities/latest-all.json.bz2",
        last_modified=timestamp,
        created_at=timestamp,
        downloaded_at=timestamp,
        extracted_at=timestamp,
        hierarchy_started_at=timestamp,
        entities_started_at=timestamp,
        imported_hierarchy_at=timestamp,
        imported_entities_at=timestamp,
        imported_politicians_at=timestamp,
    )


class TestIntegrationWorkflow:
    """Test full import workflow integration."""

    @pytest.mark.parametrize(
        "missing_stage",
        ["imported_hierarchy_at", "imported_entities_at", "imported_politicians_at"],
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

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        result = CliRunner().invoke(cli.main, ["garbage-collect"])

        assert result.exit_code == 1, result.output
        assert "import not completed" in result.output
        assert db_session.get(WikidataEntity, "Q1") is not None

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

    def test_classification_follows_current_dump_not_retained_data(
        self, db_session, monkeypatch, tmp_path
    ):
        previous = datetime.now(UTC) - timedelta(days=7)
        latest = _completed_dump(previous + timedelta(days=5))
        # An import from before membership refresh was introduced is not safe for GC.
        latest.hierarchy_started_at = latest.entities_started_at = None
        db_session.add_all([_completed_dump(previous), latest])
        db_session.add_all(
            WikidataEntity(wikidata_id=q)
            for q in ("Q4164871", "Q10", "Q11", "Q12", "Q20", "Q21", "Q22", "Q23")
        )
        db_session.flush()
        referee_fact = {**_snak("P39", "Q12"), "qualifiers": []}
        db_session.add_all(
            [
                # This relationship is recent enough to survive GC but no longer true.
                WikidataRelation(
                    parent_entity_id="Q4164871",
                    child_entity_id="Q10",
                    statement_id="Q10$old",
                    updated_at=previous + timedelta(days=1),
                ),
                Position(wikidata_id="Q11", updated_at=previous),
                # A referee used to qualify, but is no longer a political position.
                Position(wikidata_id="Q12", updated_at=previous),
                # The holder and P39 were refreshed after the previous publication.
                # They survive one more cleanup, but must not be renewed again.
                Politician(wikidata_id="Q23", updated_at=previous + timedelta(days=1)),
                Statement(
                    subject_id="Q23",
                    document={"id": "Q23$P39", "rank": "normal", **referee_fact},
                    updated_at=previous + timedelta(days=1),
                ),
                Action(
                    subject_id="Q23",
                    action_key="reviewed-referee",
                    after=referee_fact,
                    is_accepted=False,
                ),
                *(
                    Politician(wikidata_id=q, updated_at=previous)
                    for q in ("Q20", "Q21", "Q22")
                ),
            ]
        )
        db_session.flush()
        # A score change does not renew membership. The recent statement survives.
        _add_statement(db_session, "Q20", "Q20$birth")
        db_session.flush()
        assert db_session.get_one(Politician, "Q20").completeness_score == 3

        def item(qid, **claims):
            return WikidataEntityProcessor(
                {
                    "id": qid,
                    "labels": {"en": {"value": qid}},
                    "claims": {
                        prop: [
                            _item_claim(prop, f"{qid}${prop}", value)
                            if isinstance(value, str)
                            else value
                        ]
                        for prop, value in claims.items()
                    },
                }
            )

        items = [
            item("Q10"),
            item("Q11", P31="Q10", P279="Q486972"),  # now only a location
            item("Q15986539", P279="Q50995749"),  # sports official → sportsperson
            item("Q12", P31="Q4164871", P279="Q15986539"),
            item("Q23", P31="Q5", P39="Q12"),
            # A former parliament's office still qualifies its holder.
            item("Q15628644", P31="Q114962596", P279="Q486839"),
            item("Q24", P31="Q5", P39="Q15628644"),
            item("Q20", P31="Q5", P39="Q11"),
            item(
                "Q21",
                P31="Q5",
                P106="Q82955",
                P570=_time_claim("P570", "Q21$death", "+1990-01-01T00:00:00Z"),
            ),
            # Still a politician by occupation. Only the birthplace is relevant.
            item("Q22", P31="Q5", P106="Q82955", P39="Q11", P19="Q11"),
        ]
        for module in (hierarchy, entity, politician):
            monkeypatch.setattr(module, "get_engine", db_session.connection)
            monkeypatch.setattr(module, "worker_engine", db_session.connection)
            monkeypatch.setattr(
                module, "parallel_scan", lambda _, process: [process(iter(items))]
            )
        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        runner = CliRunner()
        dump = tmp_path / "dump.json"
        dump.touch()
        result = runner.invoke(cli.main, ["garbage-collect"])
        assert result.exit_code == 1 and "after upgrading" in result.output
        for stage in ("import-hierarchy", "import-entities", "import-politicians"):
            result = runner.invoke(cli.main, [stage, "--file", str(dump)])
            assert result.exit_code == 0, result.output

        result = runner.invoke(cli.main, ["garbage-collect"])
        assert result.exit_code == 0, result.output
        assert db_session.scalars(select(Position.wikidata_id)).all() == ["Q15628644"]
        assert db_session.get(Politician, "Q23") is not None
        referee = select(Statement.entity_id).where(Statement.subject_id == "Q23")
        assert db_session.scalar(referee) == "Q12"
        assert db_session.get(WikidataRelation, "Q10$old") is not None

        # Advance the cutoff to the next publication without changing the graph.
        delete_stale_records(db_session, latest.last_modified)
        assert set(db_session.scalars(select(Politician.wikidata_id))) == {"Q22", "Q24"}
        assert db_session.get(WikidataEntity, "Q12") is not None
        assert db_session.get(WikidataEntity, "Q23") is not None
        assert db_session.scalar(select(Action.action_key)) == "reviewed-referee"
        assert db_session.scalar(select(Location.wikidata_id)) == "Q11"
        assert set(db_session.scalars(select(Statement.wikidata_statement_id))) == {
            "Q20$birth",
            "Q22$P19",
            "Q24$P39",
        }

    def test_full_import_cleanup_workflow(self, db_session: Session, monkeypatch):
        """Use the previous completed publication, including on repeated runs."""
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
        for name, timestamp in (("old", old), ("live", between_dumps)):
            statement = _add_statement(
                db_session, politician.wikidata_id, f"Q703${name}", timestamp=timestamp
            )
            if name == "old":
                # The only match for this proposal disappears during cleanup.
                statement.document.update(_date("P569", "1960"))
                db_session.add(
                    Action(
                        subject_id=politician.wikidata_id,
                        action_key="still-needed",
                        after=statement_fact(statement.document),
                    )
                )
            db_session.add(
                WikidataRelation(
                    parent_entity_id="Q704",
                    child_entity_id="Q703",
                    relation_type=RelationType.INSTANCE_OF,
                    statement_id=f"Q703$relation-{name}",
                    updated_at=timestamp,
                )
            )
        db_session.flush()
        WikidataEntity.upsert_batch(
            db_session, [{"wikidata_id": "Q702", **make_terms("Updated Entity")}]
        )

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        for _ in range(2):
            result = CliRunner().invoke(cli.main, ["garbage-collect"])
            assert result.exit_code == 0, result.output
            assert set(db_session.scalars(select(WikidataEntity.wikidata_id))) == {
                "Q702",
                "Q703",
                "Q704",
            }
            assert db_session.scalars(
                select(Statement.wikidata_statement_id)
            ).all() == ["Q703$live"]
            assert db_session.scalars(select(Action.action_key)).all() == [
                "still-needed"
            ]
            assert db_session.scalars(select(WikidataRelation.statement_id)).all() == [
                "Q703$relation-live"
            ]

    def test_failed_cleanup_rolls_back_deletions(self, db_session, monkeypatch):
        now = datetime.now(UTC)
        db_session.add_all(
            [
                _completed_dump(now - timedelta(days=1)),
                _completed_dump(now),
                WikidataEntity(wikidata_id="Q1", updated_at=now - timedelta(days=2)),
            ]
        )
        db_session.flush()

        def fail_after_deletion(session, cutoff):
            delete_stale_records(session, cutoff)
            assert session.get(WikidataEntity, "Q1") is None
            raise SQLAlchemyError("cleanup failed")

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        monkeypatch.setattr(cli, "delete_stale_records", fail_after_deletion)
        result = CliRunner().invoke(cli.main, ["garbage-collect"])

        assert result.exit_code == 1
        assert "cleanup failed" in result.output
        assert db_session.get(WikidataEntity, "Q1") is not None

    def test_first_import_skips_deletion(self, db_session, monkeypatch):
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
        _add_statement(db_session, politician.wikidata_id, "Q1$old", timestamp=old)
        db_session.flush()

        monkeypatch.setattr(cli, "get_engine", db_session.connection)
        result = CliRunner().invoke(cli.main, ["garbage-collect"])

        assert result.exit_code == 0, result.output
        assert db_session.get(WikidataEntity, "Q1") is not None
        assert db_session.scalars(select(Statement.wikidata_statement_id)).all() == [
            "Q1$old"
        ]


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
