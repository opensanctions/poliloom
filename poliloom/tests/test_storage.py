"""Tests for dump storage and decompression."""

import bz2

from poliloom.storage import LocalStorage


def test_extract_bz2_to_local_storage(tmp_path):
    content = b'[\n{"id":"Q1"}\n]\n'
    source = tmp_path / "dump.json.bz2"
    source.write_bytes(bz2.compress(content))
    destination = tmp_path / "extracted" / "dump.json"
    storage = LocalStorage()

    storage.extract_bz2_to(str(source), storage, str(destination))

    assert destination.read_bytes() == content
