"""Download the official sheets ZIP and record where and when it came from."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import zipfile
import zlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE_URL = "https://www.data.gouv.fr/api/1/datasets/r/93c81767-6ae6-4b31-8dd7-2158e560d181"
FILE_NAME = "vosdroits-latest.zip"
USER_AGENT = "cite-or-abstain"
TIMEOUT_SECONDS = 60
CHUNK_BYTES = 1 << 16


class DownloadError(Exception):
    """The download cannot be saved safely."""


def download(url: str, out: Path, timeout: float = TIMEOUT_SECONDS) -> tuple[Path, bool]:
    """Save the ZIP under `out/<snapshot date>/`.

    Return the ZIP path and whether it was newly written (False: already there).
    """
    out.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=timeout) as response:
            modified = _last_modified(response.headers.get("Last-Modified"))
            resolved_url = response.geturl()
            expected = response.headers.get("Content-Length")
            with tempfile.NamedTemporaryFile(dir=out, suffix=".part", delete=False) as file:
                temporary = Path(file.name)
                digest = hashlib.sha256()
                size = 0
                while chunk := response.read(CHUNK_BYTES):
                    file.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
        # A chunked read ends quietly when the connection drops, so compare sizes.
        if expected is not None and size != int(expected):
            raise DownloadError(f"incomplete download: got {size} of {expected} bytes")
        _check_zip(temporary)

        metadata = {
            "source_url": url,
            "resolved_url": resolved_url,
            "file_name": FILE_NAME,
            "last_modified": modified.isoformat(),
            "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "size_bytes": size,
            "sha256": digest.hexdigest(),
        }
        return _store(temporary, out / modified.date().isoformat(), metadata)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _last_modified(header: str | None) -> datetime:
    if header is None:
        raise DownloadError("the server sent no Last-Modified header, so the snapshot has no date")
    try:
        parsed = parsedate_to_datetime(header)
    except ValueError as error:
        raise DownloadError(f"unreadable Last-Modified header: {header!r}") from error
    # HTTP dates are in UTC; a date parsed without a zone is UTC too.
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _check_zip(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            damaged = archive.testzip()
    except (zipfile.BadZipFile, zlib.error, EOFError) as error:
        raise DownloadError(f"the downloaded file is not a valid ZIP: {error}") from error
    if damaged is not None:
        raise DownloadError(f"the downloaded file is not a valid ZIP: {damaged} is damaged")


def _store(temporary: Path, folder: Path, metadata: dict) -> tuple[Path, bool]:
    target = folder / FILE_NAME
    record = folder / "snapshot.json"
    known = set()
    if target.exists():
        known.add(_sha256(target))
    if record.exists():
        known.add(_recorded_sha256(record))
    if known - {metadata["sha256"]}:
        raise DownloadError(
            f"{folder} already holds a different snapshot for this date; nothing was overwritten"
        )

    folder.mkdir(exist_ok=True)
    is_new = not target.exists()
    if is_new:
        _publish(temporary, target)
    # Also repairs a folder left without its record by an interrupted run.
    if not record.exists():
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=folder, suffix=".part", delete=False
        ) as file:
            json.dump(metadata, file, indent=2)
            file.write("\n")
        _publish(Path(file.name), record)
    return target, is_new


def _publish(temporary: Path, target: Path) -> None:
    # Temporary files are created private; give the result ordinary permissions.
    temporary.chmod(0o644)
    os.replace(temporary, target)


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _recorded_sha256(record: Path) -> str:
    try:
        return str(json.loads(record.read_text(encoding="utf-8"))["sha256"])
    except (ValueError, KeyError, TypeError) as error:
        raise DownloadError(f"{record} is unreadable; nothing was overwritten") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/raw"), help="output folder")
    args = parser.parse_args(argv)
    try:
        path, is_new = download(SOURCE_URL, args.out)
    except (DownloadError, HTTPException, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"saved {path}" if is_new else f"already present, same content: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
