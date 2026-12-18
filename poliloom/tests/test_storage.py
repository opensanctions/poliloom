"""Tests for dump storage and decompression."""

import bz2

from poliloom.storage import extract_bz2


def test_extract_bz2_to_local_storage(tmp_path):
    content = b'[\n{"id":"Q1"}\n]\n'
    source = tmp_path / "dump.json.bz2"
    source.write_bytes(bz2.compress(content))
    destination = tmp_path / "extracted" / "dump.json"

    extract_bz2(str(source), str(destination))

    assert destination.read_bytes() == content
