"""Stream independent byte ranges of a Wikidata dump in parallel."""

import logging
import multiprocessing as mp
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass, field
from io import BufferedReader
from itertools import islice
from time import monotonic

import fsspec
import orjson

from .wikidata.entity_processor import WikidataEntityProcessor

logger = logging.getLogger(__name__)

CHUNK_SIZE = 8 * 1024**3


@dataclass
class DumpChunk:
    """Own exactly the lines whose first byte lies in [start, end)."""

    path: str
    start: int
    end: int
    count: int = field(init=False, default=0)

    def __iter__(self) -> Iterator[WikidataEntityProcessor]:
        with (
            fsspec.open(self.path, "rb") as raw,
            BufferedReader(raw, 256 * 1024) as stream,
        ):
            if self.start:
                # At an exact line boundary this consumes just the preceding LF.
                stream.seek(self.start - 1)
                stream.readline()

            offset = stream.tell()
            while offset < self.end:
                start = offset
                line = stream.readline()
                if not line:
                    raise OSError(f"Unexpected EOF in {self.path} at byte {start}")
                offset += len(line)
                line = line.strip()
                if not line or line in (b"[", b"]"):
                    continue

                try:
                    entity = orjson.loads(line.removesuffix(b","))
                except orjson.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid JSON in {self.path} at byte {start}: {exc}"
                    ) from exc
                self.count += 1
                yield WikidataEntityProcessor.from_raw(entity)


type ChunkProcessor[T] = Callable[[Iterator[WikidataEntityProcessor]], T]

# Install the pass (including its lookup sets) once, not in every queued task.
_process: ChunkProcessor


def _init_worker(process: ChunkProcessor) -> None:
    global _process
    _process = process


def _run_chunk(chunk: DumpChunk):
    result = _process(iter(chunk))
    return chunk.end - chunk.start, chunk.count, result


def parallel_scan[T](path: str, process: ChunkProcessor[T]) -> Iterator[T]:
    """Yield results as workers finish, without retaining previous chunks' QID sets."""
    fs, file_path = fsspec.core.url_to_fs(path)
    size = fs.size(file_path)
    if not size:
        raise ValueError(f"Empty Wikidata dump: {path}")

    starts = range(0, size, CHUNK_SIZE)
    chunks = (DumpChunk(path, start, min(start + CHUNK_SIZE, size)) for start in starts)
    workers = min(mp.cpu_count(), len(starts))
    logger.info("Scanning %s in %d chunks with %d workers", path, len(starts), workers)

    # Share large, read-only QID sets by copy-on-write in the Linux CLI. Don't
    # fork a remote filesystem's background I/O threads, or fork on macOS.
    fork = sys.platform == "linux" and fsspec.utils.can_be_local(path)
    pool = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=mp.get_context("fork" if fork else "spawn"),
        initializer=_init_worker,
        initargs=(process,),
    )
    started = monotonic()
    completed = scanned = entities = 0
    try:
        pending = {pool.submit(_run_chunk, chunk) for chunk in islice(chunks, workers)}
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                length, count, result = future.result()
                if chunk := next(chunks, None):
                    pending.add(pool.submit(_run_chunk, chunk))
                completed += 1
                scanned += length
                entities += count
                elapsed = monotonic() - started
                logger.info(
                    "%d/%d chunks, %.1f GiB (%.1f%%), %d entities in %.1fs (%.1f MiB/s)",
                    completed,
                    len(starts),
                    scanned / 1024**3,
                    100 * scanned / size,
                    entities,
                    elapsed,
                    scanned / 1024**2 / elapsed,
                )
                yield result
    finally:
        pool.shutdown(cancel_futures=True)

    if not entities:
        raise ValueError(f"No entities in Wikidata dump: {path}")
