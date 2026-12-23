"""Exercise the search rebuild CLI with PostgreSQL data and a mocked Meilisearch."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import ANY, Mock, call

import meilisearch
import pytest
from click.testing import CliRunner

from poliloom import cli, search


@pytest.fixture(autouse=True)
def mock_search(monkeypatch, db_session):
    client = Mock(spec=meilisearch.Client)
    client.create_index.return_value.task_uid = 1
    client.index.return_value.update_settings.return_value.task_uid = 2
    client.index.return_value.add_documents.side_effect = [
        SimpleNamespace(task_uid=3),
        SimpleNamespace(task_uid=4),
    ]
    client.swap_indexes.return_value.task_uid = 5
    client.delete_index.return_value.task_uid = 6
    client.wait_for_task.return_value = SimpleNamespace(status="succeeded", error=None)
    monkeypatch.setattr(search, "get_client", lambda: client)
    monkeypatch.setattr(cli, "Session", lambda _: nullcontext(db_session))
    return client


def test_rebuild_waits_for_all_batches_before_replacing_live_index(
    mock_search, sample_politician, sample_location
):
    result = CliRunner().invoke(cli.main, ["index-rebuild", "--batch-size=4"])

    assert result.exit_code == 0, result.output
    assert "with 5 documents" in result.output
    staging = mock_search.create_index.call_args.args[0]
    assert staging.startswith("entities_rebuild_")
    assert all(c.args == (staging,) for c in mock_search.index.call_args_list)
    index = mock_search.index.return_value
    settings = index.update_settings.call_args.args[0]
    assert settings["searchableAttributes"] == ["label"]
    assert settings["distinctAttribute"] == "id"
    batches = [c.args[0] for c in index.add_documents.call_args_list]
    assert [len(batch) for batch in batches] == [4, 1]
    documents = [doc for batch in batches for doc in batch]
    assert len({doc["document_id"] for doc in documents}) == 5
    assert {(doc["id"], doc["label"], tuple(doc["types"])) for doc in documents} == {
        (sample_politician.wikidata_id, "Test Politician", ("Politician",)),
        (sample_politician.wikidata_id, "John Doe", ("Politician",)),
        (sample_politician.wikidata_id, "Test Person", ("Politician",)),
        (sample_location.wikidata_id, "Test Location", ("Location",)),
        (sample_location.wikidata_id, "Test Loc", ("Location",)),
    }
    mock_search.assert_has_calls(
        [
            call.get_index("entities"),
            call.create_index(staging, {"primaryKey": "document_id"}),
        ]
    )
    mock_search.assert_has_calls(
        [
            call.wait_for_task(3, timeout_in_ms=ANY, interval_in_ms=ANY),
            call.wait_for_task(4, timeout_in_ms=ANY, interval_in_ms=ANY),
            call.swap_indexes([{"indexes": ["entities", staging]}]),
            call.wait_for_task(5, timeout_in_ms=ANY, interval_in_ms=ANY),
            call.delete_index(staging),
        ]
    )
    mock_search.delete_index.assert_called_once_with(staging)


def test_failed_index_task_does_not_swap(
    mock_search, sample_politician, sample_location
):
    def wait(uid, **kwargs):
        if uid == 3:
            return SimpleNamespace(status="failed", error={"message": "Disk full"})
        return SimpleNamespace(status="succeeded", error=None)

    mock_search.wait_for_task.side_effect = wait

    result = CliRunner().invoke(cli.main, ["index-rebuild", "--batch-size=4"])

    assert result.exit_code == 1
    assert "Disk full" in result.output
    mock_search.swap_indexes.assert_not_called()
    mock_search.delete_index.assert_not_called()


def test_unconfirmed_swap_leaves_both_indexes(mock_search, sample_politician):
    def wait(uid, **kwargs):
        if uid == 5:
            raise meilisearch.errors.MeilisearchTimeoutError(
                "Timed out waiting for swap"
            )
        return SimpleNamespace(status="succeeded", error=None)

    mock_search.wait_for_task.side_effect = wait

    result = CliRunner().invoke(cli.main, ["index-rebuild"])

    assert result.exit_code == 1
    assert "Timed out waiting for swap" in result.output
    mock_search.swap_indexes.assert_called_once()
    mock_search.delete_index.assert_not_called()


def test_rebuild_creates_live_index_directly_if_missing(mock_search, sample_politician):
    mock_search.get_index.side_effect = meilisearch.errors.MeilisearchApiError(
        "Index not found",
        SimpleNamespace(status_code=404, text='{"code": "index_not_found"}'),
    )

    result = CliRunner().invoke(cli.main, ["index-rebuild"])

    assert result.exit_code == 0, result.output
    assert "ready with 3 documents" in result.output
    mock_search.create_index.assert_called_once_with(
        "entities", {"primaryKey": "document_id"}
    )
    assert all(c.args == ("entities",) for c in mock_search.index.call_args_list)
    mock_search.index.return_value.add_documents.assert_called_once()
    mock_search.wait_for_task.assert_called_with(
        3, timeout_in_ms=ANY, interval_in_ms=ANY
    )
    mock_search.swap_indexes.assert_not_called()
    mock_search.delete_index.assert_not_called()


def test_failed_index_lookup_does_not_attempt_to_build(mock_search):
    mock_search.get_index.side_effect = (
        meilisearch.errors.MeilisearchCommunicationError("Search is unavailable")
    )

    result = CliRunner().invoke(cli.main, ["index-rebuild"])

    assert result.exit_code == 1
    assert "Search is unavailable" in result.output
    mock_search.create_index.assert_not_called()
