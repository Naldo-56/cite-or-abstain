"""Prepare the local assistant once: the embedding model, the sheets and the index.

An index that is there is never replaced. An interrupted run resumes: the model, the ZIP
and each batch of vectors are kept as they come.
"""

import hashlib
import os
import shutil
import sys
import time
import zipfile
from array import array
from http.client import HTTPException
from pathlib import Path

import psycopg

from api.index import usable
from assistant import final
from assistant.settings import SettingsError, load_database_url
from pipeline.chunk import chunk_sheets, fingerprint
from pipeline.download import FILE_NAME, SOURCE_URL, DownloadError, download
from pipeline.embed import Embedder, LocalEmbedder
from pipeline.parse import parse_archive
from pipeline.store import IndexInfo, create_schema, read_info, replace_all

ROOT = Path(__file__).resolve().parents[1]
# Vectors saved together: what an interruption can lose
BATCH = 128
CONNECT_TIMEOUT_SECONDS = 10


class SetupError(Exception):
    """The message is shown to the user: no secret in it."""


def prepare(database_url: str, data: Path, embedder: Embedder) -> None:
    with psycopg.connect(
        database_url, autocommit=True, connect_timeout=CONNECT_TIMEOUT_SECONDS
    ) as conn:
        try:
            old = read_info(conn)
        except psycopg.errors.UndefinedTable:
            old = None
        if old:
            if not usable(old):
                raise SetupError(
                    f"the database holds an index built with {old.model_name}: left as it is"
                )
            print("The index is already built: nothing to do.", flush=True)
            return

        path = _zip(data)
        print("Reading and cutting the sheets...", flush=True)
        with path.open("rb") as file:
            snapshot = hashlib.file_digest(file, "sha256").hexdigest()
        passages = chunk_sheets(parse_archive(path).sheets)
        if not passages:
            raise SetupError("no passage found in the ZIP")
        info = IndexInfo(
            snapshot_sha256=snapshot,
            model_name=embedder.name,
            model_revision=getattr(embedder, "revision", None),
            dimension=embedder.dimension,
            passages_sha256=fingerprint(passages),
        )
        cache = data / "vectors"
        vectors = _vectors(embedder, [passage.context for passage in passages], cache, info)
        print("Writing the index...", flush=True)
        create_schema(conn, info.dimension)
        replace_all(conn, passages, vectors, info)
        shutil.rmtree(cache)
        print(f"Index built: {len(passages)} passages.", flush=True)


def _zip(data: Path) -> Path:
    """The sheets already downloaded, or today's ones."""
    # Left by a run that was killed
    for part in [*data.glob("*.part"), *data.glob("*/*.part")]:
        part.unlink()
    # The record is written last: a ZIP without it may come from an interrupted run
    found = sorted(record.parent / FILE_NAME for record in data.glob("*/snapshot.json"))
    if found and found[-1].exists():
        return found[-1]
    print("Downloading the sheets...", flush=True)
    return download(SOURCE_URL, data)[0]


def _vectors(
    embedder: Embedder, texts: list[str], cache: Path, info: IndexInfo
) -> list[list[float]]:
    # Another snapshot, cutting or model gives another folder: nothing stale is reused
    folder = cache / f"{info.passages_sha256[:16]}-{str(info.model_revision)[:16]}"
    folder.mkdir(parents=True, exist_ok=True)
    vectors: list[list[float]] = []
    started, computed = time.monotonic(), 0
    for start in range(0, len(texts), BATCH):
        batch = texts[start : start + BATCH]
        saved = folder / f"{start}.f32"
        values = array("f")
        if saved.exists():
            values.frombytes(saved.read_bytes())
        if len(values) != len(batch) * info.dimension:
            values = array("f", (v for vector in embedder.embed_passages(batch) for v in vector))
            temporary = saved.with_suffix(".part")
            temporary.write_bytes(values.tobytes())
            os.replace(temporary, saved)
            computed += len(batch)
        size = info.dimension
        vectors.extend(values[i : i + size].tolist() for i in range(0, len(values), size))
        left = ""
        if computed:
            minutes = (time.monotonic() - started) / computed * (len(texts) - len(vectors)) / 60
            left = f", about {minutes:.0f} min left"
        print(f"Embedded {len(vectors)}/{len(texts)} passages{left}", flush=True)
    return vectors


def main() -> int:
    data = Path(os.environ.get("APP_DATA_DIR", ROOT / "data" / "raw"))
    try:
        database_url = load_database_url(env_file=ROOT / ".env")
        data.mkdir(parents=True, exist_ok=True)
        print("Loading the embedding model (downloaded the first time)...", flush=True)
        try:
            embedder = LocalEmbedder(final.EMBEDDING_MODEL, final.EMBEDDING_REVISION, "cpu")
        except Exception as error:  # noqa: BLE001 - its text may hold a path or an address
            raise SetupError(f"cannot load the embedding model ({type(error).__name__})") from None
        prepare(database_url, data, embedder)
    except (SetupError, SettingsError, DownloadError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        # Its message can quote the connection string or name the server
        print(f"error: the database failed ({type(error).__name__})", file=sys.stderr)
        return 1
    except (HTTPException, OSError, zipfile.BadZipFile, RuntimeError) as error:
        print(f"error: the setup failed ({type(error).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
