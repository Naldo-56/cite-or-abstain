"""Say which sheets behind the answers changed since the measured snapshot."""

import argparse
import hashlib
import json
import sys
import zipfile
import zlib
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

from pipeline.download import FILE_NAME, DownloadError, check_zip
from pipeline.parse import ParseError, SheetSkipped, parse_sheet
from tools.cited import CITED, MANIFEST
from tools.publish import RESULTS
from tools.questions import file_hash, load_questions
from tools.scores import ROOT

CHANGES = "web/data/changes.json"
LATEST = "data/latest.json"
QUESTION_FILES = ("questions/dev.json", "questions/test.json")
# Sheets come and go, but not this many at once: such a download is broken.
MAX_LOST = 0.10


def sheets_behind(root: Path) -> dict[str, list[str]]:
    """Each sheet expected by a question or shown on the page, with those questions."""
    found: dict[str, set[str]] = {}

    def add(sheet: str | None, question: str) -> None:
        if sheet:
            found.setdefault(sheet, set()).add(question)

    for name in QUESTION_FILES:
        for question in load_questions(root / name).questions:
            for sheet in (question.sheet, *question.other_sheets):
                add(sheet, question.id)
            for passage in question.passages:
                add(passage.sheet, question.id)
    results = json.loads((root / RESULTS).read_text(encoding="utf-8"))
    for question in results["questions"]:
        for answer in question["answers"].values():
            for sheet in (*(p["sheet"] for p in answer["passages"]), *answer["closest"]):
                add(sheet, question["id"])
    for sheet in results["sheets"]:
        found.setdefault(sheet, set())
    return {sheet: sorted(found[sheet]) for sheet in sorted(found)}


def compare(archive: Path, wanted: set[str], root: Path) -> tuple[list, list, dict]:
    """The wanted sheets that changed, those that disappeared, and the hashes of the others."""
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    known = {sheet["id"]: sheet for sheet in manifest["sheets"]}
    if unknown := sorted(wanted - known.keys()):
        raise ValueError(f"not in the manifest: {', '.join(unknown)}")
    check_zip(archive)
    changed, missing, unreadable, hashes = [], [], [], {}
    with zipfile.ZipFile(archive) as file:
        names = set(file.namelist())
        lost = [identifier for identifier in known if f"{identifier}.xml" not in names]
        if len(lost) > MAX_LOST * len(known):
            raise ValueError(
                f"{len(lost)} of the {len(known)} sheets of the manifest are not in the "
                "download, which looks broken: nothing was written"
            )
        for identifier in sorted(wanted):
            if identifier in lost:
                missing.append(identifier)
                continue
            data = file.read(f"{identifier}.xml")
            hashes[identifier] = hashlib.sha256(data).hexdigest()
            if hashes[identifier] == known[identifier]["sha256"]:
                continue
            try:
                sheet = parse_sheet(data)
            except ParseError:
                unreadable.append(identifier)
                changed.append(identifier)
            except SheetSkipped:
                changed.append(identifier)
            else:
                cited = root / CITED / f"{identifier}.json"
                if cited.exists():
                    same = _same_text(sheet, json.loads(cited.read_text(encoding="utf-8")))
                else:
                    same = _only_date(data, sheet.updated, known[identifier])
                if not same:
                    changed.append(identifier)
    if len(unreadable) > MAX_LOST * len(wanted):
        raise ValueError(
            f"{len(unreadable)} of the {len(wanted)} sheets cannot be read, so the download "
            "looks broken: nothing was written"
        )
    return changed, missing, hashes


def _same_text(sheet, cited: dict) -> bool:
    new = json.loads(json.dumps(asdict(sheet), default=str))
    return all(new[key] == cited[key] for key in ("title", "notice", "sections"))


def _only_date(data: bytes, updated: date, known: dict) -> bool:
    """Whether putting the old date back gives the very file of the manifest.

    The manifest hashes the whole XML file, and holds no text to compare.
    """
    new, old = (f">modified {day}<".encode() for day in (updated, known["updated"]))
    return hashlib.sha256(data.replace(new, old)).hexdigest() == known["sha256"]


def write(archive: Path, changed: list, missing: list, hashes: dict, root: Path) -> bool:
    """Write both files if the lists differ from the published ones. Return whether it did."""
    target = root / CHANGES
    before = {"changed": [], "missing": []}
    if target.exists():
        before = json.loads(target.read_text(encoding="utf-8"))
    after = {"changed": changed, "missing": missing}
    if all(before.get(key) == value for key, value in after.items()):
        return False
    today = datetime.now(UTC).date().isoformat()
    record = archive.parent / "snapshot.json"
    snapshot = today
    if record.exists():
        snapshot = json.loads(record.read_text(encoding="utf-8"))["last_modified"][:10]
    latest = {"date": snapshot, "sha256": file_hash(archive), "sheets": hashes}
    for path, data in ((root / LATEST, latest), (target, {"checked_at": today, **after})):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    return True


def find_zip(path: Path) -> Path:
    """The ZIP itself, or the newest one in a folder written by the download."""
    if not path.is_dir():
        return path
    found = sorted(path.glob(FILE_NAME)) or sorted(path.glob(f"*/{FILE_NAME}"))
    if not found:
        raise ValueError(f"no {FILE_NAME} in {path}")
    return found[-1]


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.changes", description=__doc__)
    parser.add_argument("snapshot", type=Path, help="the downloaded ZIP, or its folder")
    args = parser.parse_args(argv)
    try:
        archive = find_zip(args.snapshot)
        behind = sheets_behind(root)
        changed, missing, hashes = compare(archive, set(behind), root)
        written = write(archive, changed, missing, hashes, root)
    except (OSError, ValueError, KeyError, DownloadError, zipfile.BadZipFile, zlib.error) as error:
        print(f"error: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    print(
        f"{len(behind)} sheets compared: {len(changed)} changed, {len(missing)} missing since "
        "the measured snapshot"
    )
    for label, sheets in (("changed", changed), ("missing", missing)):
        for sheet in sheets:
            print(f"{sheet} {label}: {', '.join(behind[sheet]) or 'no question'}")
    print(f"written: {CHANGES}, {LATEST}" if written else "nothing to write")
    return 0


if __name__ == "__main__":
    sys.exit(main())
