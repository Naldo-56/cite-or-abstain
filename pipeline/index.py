"""Build the search index from the sheets ZIP."""

import argparse
import hashlib
import sys
import time
import zipfile
from pathlib import Path

import psycopg

from assistant.settings import SettingsError, load_database_url
from pipeline.chunk import chunk_sheets, fingerprint
from pipeline.embed import PREFIXES, Embedder, LocalEmbedder
from pipeline.parse import parse_archive
from pipeline.passages import Passage
from pipeline.store import IndexInfo, create_schema, read_info, replace_all

DEFAULT_MODEL = "intfloat/multilingual-e5-small"
CONNECT_TIMEOUT_SECONDS = 10
PROGRESS_STEP = 2000


class IndexingError(Exception):
    """The index cannot be built. The message is shown to the user: no secret in it."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="path to the sheets ZIP")
    parser.add_argument("--model", default=DEFAULT_MODEL, choices=sorted(PREFIXES))
    parser.add_argument("--revision", help="commit of the model (default: the latest)")
    parser.add_argument("--device", choices=("cpu", "cuda"), help="default: cuda if available")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--force", action="store_true", help="rebuild an up-to-date index")
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (IndexingError, SettingsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        # Its message can quote the connection string or name the server
        print(f"error: the database failed ({type(error).__name__})", file=sys.stderr)
        return 1
    return 0


def _run(args: argparse.Namespace) -> None:
    started = time.monotonic()
    database_url = load_database_url(env_file=".env")
    # Connect first: a wrong URL should not cost the time of parsing and loading a model
    with _connect(database_url) as conn:
        old = _current_info(conn)

        print("Reading and cutting the sheets...", flush=True)
        snapshot, sheets, passages = _read_passages(args.zip)

        print(f"Loading {args.model}...", flush=True)
        try:
            embedder = LocalEmbedder(args.model, args.revision, args.device, args.batch_size)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            raise IndexingError(f"cannot load the model: {error}") from error

        info = IndexInfo(
            snapshot_sha256=snapshot,
            model_name=embedder.name,
            model_revision=getattr(embedder, "revision", None),
            dimension=embedder.dimension,
            passages_sha256=fingerprint(passages),
        )
        if info == old and not args.force:
            print("The index is already up to date: nothing done (--force rebuilds it).")
        else:
            vectors = _embed(embedder, passages)
            print("Writing the index...", flush=True)
            create_schema(conn, info.dimension)
            replace_all(conn, passages, vectors, info)
            print("Index built.")

    print(f"Sheets: {sheets}")
    print(f"Passages: {len(passages)}")
    print(f"Model: {info.model_name}")
    print(f"Revision: {info.model_revision}")
    print(f"Duration: {time.monotonic() - started:.1f} s")


def _connect(database_url: str) -> psycopg.Connection:
    try:
        return psycopg.connect(
            database_url, autocommit=True, connect_timeout=CONNECT_TIMEOUT_SECONDS
        )
    except psycopg.Error:
        # Without the cause, which can hold the connection string
        raise IndexingError(
            "cannot connect to the database: check DATABASE_URL and that the server runs"
        ) from None


def _current_info(conn: psycopg.Connection) -> IndexInfo | None:
    try:
        return read_info(conn)
    except psycopg.errors.UndefinedTable:
        return None
    except psycopg.errors.UndefinedColumn:
        raise IndexingError(
            "the index tables come from an older version: "
            "drop the tables passages and index_info, then index again"
        ) from None


def _read_passages(path: Path) -> tuple[str, int, list[Passage]]:
    """The SHA-256 of the ZIP, the number of sheets read and their passages."""
    try:
        with path.open("rb") as file:
            snapshot = hashlib.file_digest(file, "sha256").hexdigest()
        result = parse_archive(path)
    except (OSError, zipfile.BadZipFile) as error:
        raise IndexingError(f"cannot read the ZIP: {error}") from error
    if result.failed:
        print(f"Warning: {len(result.failed)} sheets could not be read and are left out")
    passages = chunk_sheets(result.sheets)
    if not passages:
        # An empty or wrong ZIP must not wipe the index
        raise IndexingError("no passage found in the ZIP: the index was not changed")
    return snapshot, len(result.sheets), passages


def _embed(embedder: Embedder, passages: list[Passage]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(passages), PROGRESS_STEP):
        batch = [passage.context for passage in passages[start : start + PROGRESS_STEP]]
        try:
            vectors.extend(embedder.embed_passages(batch))
        except (RuntimeError, MemoryError) as error:
            # Typically no memory left on the graphics card
            raise IndexingError(f"embedding failed: {error}") from error
        print(f"Embedded {len(vectors)}/{len(passages)} passages", flush=True)
    return vectors


if __name__ == "__main__":
    sys.exit(main())
