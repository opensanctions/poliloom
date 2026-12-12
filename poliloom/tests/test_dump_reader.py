"""Tests for Wikidata dump chunking and reading."""

from poliloom import dump_reader


def test_calculate_file_chunks_respects_newline_boundary(tmp_path):
    # One MiB on each side makes two workers viable; the midpoint is inside the entity.
    padding = (b" " * 1023 + b"\n") * 1024
    prefix = b"[\n" + padding
    entity = b'{"id":"Q1"}\n'
    content = prefix + entity + padding + b"]\n"
    path = tmp_path / "dump.json"
    path.write_bytes(content)
    boundary = len(prefix) + len(entity)

    assert len(prefix) < len(content) // 2 < boundary
    assert dump_reader.calculate_file_chunks(str(path), 2) == [
        (0, boundary),
        (boundary, len(content)),
    ]


def test_calculate_file_chunks_small_file(tmp_path):
    content = b'[\n{"id":"Q1"}\n]\n'
    path = tmp_path / "dump.json"
    path.write_bytes(content)

    assert dump_reader.calculate_file_chunks(str(path), 10) == [(0, len(content))]


def test_read_chunk_entities(tmp_path):
    prefix = b'[\n{"id":"Q1"},\n'
    chunk = b'{"id":"Q2"},\n{"id":"Q3"},\n'
    suffix = b'{"id":"Q4"}\n]\n'
    path = tmp_path / "dump.json"
    path.write_bytes(prefix + chunk + suffix)

    entities = dump_reader.read_chunk_entities(
        str(path), len(prefix), len(prefix) + len(chunk)
    )

    assert [entity.get_wikidata_id() for entity in entities] == ["Q2", "Q3"]


def test_read_chunk_entities_with_malformed_json(tmp_path):
    content = b'[\n{"id":"Q1"},\nMALFORMED_JSON_LINE,\n{"id":"Q2"}\n]\n'
    path = tmp_path / "dump.json"
    path.write_bytes(content)

    entities = dump_reader.read_chunk_entities(str(path), 0, len(content))

    assert [entity.get_wikidata_id() for entity in entities] == ["Q1", "Q2"]
