"""Download and extract Wikidata dumps on local or remote filesystems."""

import os
import shutil
from contextlib import ExitStack
from tempfile import TemporaryDirectory

import fsspec
import httpx2
import indexed_bzip2 as ibz2

from . import USER_AGENT


def download_from_url(url: str, destination: str) -> None:
    with httpx2.stream(
        "GET", url, headers={"User-Agent": USER_AGENT}, follow_redirects=True
    ) as response:
        response.raise_for_status()
        with fsspec.open(destination, "wb") as output:
            for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                output.write(chunk)


def extract_bz2(source: str, destination: str) -> None:
    # indexed_bzip2 needs a local file for parallel decompression. Stage only
    # remote inputs, not the much larger extracted JSON.
    fs, path = fsspec.core.url_to_fs(source)
    with ExitStack() as stack:
        if not fsspec.utils.can_be_local(source):
            directory = stack.enter_context(TemporaryDirectory())
            local_path = os.path.join(directory, "dump.json.bz2")
            fs.get_file(path, local_path)
            path = local_path

        with (
            ibz2.open(path, parallelization=os.cpu_count()) as compressed,
            fsspec.open(destination, "wb") as output,
        ):
            shutil.copyfileobj(compressed, output, length=256 * 1024 * 1024)
