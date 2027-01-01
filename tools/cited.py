"""Write the plain text of the sheets that the questions and the official answers cite."""

import argparse
import json
import sys
import zipfile
from dataclasses import asdict
from pathlib import Path

from pipeline.parse import parse_archive
from tools.questions import file_hash
from tools.scores import QUESTIONS, REVIEW, ROOT, Review, named_passage, read_review

CITED = "data/cited"
MANIFEST = "data/manifest.json"


def cited_sheets(review: Review) -> set[str]:
    """The expected sheets, those of the official passages, and those of shown statements."""
    sheets = set()
    for question in review.questions:
        sheets.add(question.sheet)
        sheets.update(passage.sheet for passage in question.passages)
    for _, run in review.runs.values():
        for result in run.results:
            for statement in result.statements:
                if passage := named_passage(statement.passage, result):
                    sheets.add(passage.sheet_id)
    sheets.discard(None)
    return sheets


def write(archive: Path, wanted: set[str], manifest: Path, out: Path) -> int:
    """One file per sheet. Files of sheets no longer cited are removed."""
    if file_hash(archive) != json.loads(manifest.read_text(encoding="utf-8"))["sha256"]:
        raise ValueError(f"{archive.name} is not the ZIP of the manifest")
    sheets = {sheet.id: sheet for sheet in parse_archive(archive).sheets}
    if missing := sorted(wanted - sheets.keys()):
        raise ValueError(f"not read from the ZIP: {', '.join(missing)}")
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("F*.json"):
        if old.stem not in wanted:
            old.unlink()
    for identifier in sorted(wanted):
        sheet = asdict(sheets[identifier])
        data = {name: sheet[name] for name in ("id", "title", "url")}
        data["updated"] = sheet["updated"].isoformat()
        data["notice"] = sheet["notice"]
        data["sections"] = sheet["sections"]
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        (out / f"{identifier}.json").write_text(text, encoding="utf-8", newline="\n")
    return len(wanted)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.cited", description=__doc__)
    parser.add_argument("zip", type=Path, help="path to the sheets ZIP of the manifest")
    args = parser.parse_args(argv)
    try:
        review = read_review(ROOT / REVIEW, ROOT / "runs", ROOT / QUESTIONS)
        count = write(args.zip, cited_sheets(review), ROOT / MANIFEST, ROOT / CITED)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"{count} sheets written to {CITED}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
