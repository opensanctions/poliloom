"""Line ownership and failures when reading Wikidata dump ranges."""

from itertools import pairwise

import pytest

from poliloom.dump_reader import DumpChunk


def test_chunks_own_whole_lines_by_start_byte(tmp_path):
    prefix = b'[\n{"id":"Q1"},\n'
    long_line = ('{"id":"Q2","text":"' + "界" * 3000 + '"},\n').encode()
    suffix = b'{"id":"Q3"}\n]\n'
    path = tmp_path / "dump.json"
    path.write_bytes(prefix + long_line + suffix)

    # Split exactly on a line start, inside a UTF-8 character, again well
    # before the next newline, and on the newline itself.
    start = len(prefix)
    end = start + len(long_line)
    cuts = [
        0,
        start,
        start + long_line.index("界".encode()) + 1,
        start + 4096,
        end - 1,
        end + len(suffix),
    ]
    chunks = [DumpChunk(str(path), a, b) for a, b in pairwise(cuts)]

    assert [[entity.get_wikidata_id() for entity in chunk] for chunk in chunks] == [
        ["Q1"],
        ["Q2"],
        [],
        [],
        ["Q3"],
    ]


def test_final_entity_without_trailing_newline(tmp_path):
    path = tmp_path / "dump.json"
    content = b'{"id":"Q1"}\n{"id":"Q2"}'
    path.write_bytes(content)

    chunk = DumpChunk(str(path), 0, len(content))
    assert [entity.get_wikidata_id() for entity in chunk] == ["Q1", "Q2"]


def test_malformed_entity_fails_with_location(tmp_path):
    prefix = b'[\n{"id":"Q1"},\n'
    content = prefix + b'MALFORMED_JSON_LINE,\n{"id":"Q2"}\n]\n'
    path = tmp_path / "dump.json"
    path.write_bytes(content)

    with pytest.raises(ValueError, match=f"dump.json at byte {len(prefix)}"):
        list(DumpChunk(str(path), 0, len(content)))


def test_unexpected_eof_fails_even_at_a_line_boundary(tmp_path):
    path = tmp_path / "dump.json"
    content = b'{"id":"Q1"}\n'
    path.write_bytes(content)

    with pytest.raises(OSError, match="Unexpected EOF"):
        list(DumpChunk(str(path), 0, len(content) + 1))
