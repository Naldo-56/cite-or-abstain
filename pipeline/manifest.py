"""Record which sheets of a snapshot are used, with their credit and fingerprints."""

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from pipeline.parse import parse_archive

SOURCE = "Entreprendre.Service-Public.gouv.fr / DILA"
LICENCE = "Licence Ouverte 2.0"
DEFAULT_OUT = Path("data/manifest.json")


class ManifestError(Exception):
    """The ZIP cannot be tied to its download record."""


def build_manifest(path: Path) -> dict:
    """Describe the ZIP at `path`, using the snapshot.json written beside it."""
    record_path = path.parent / "snapshot.json"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        address = record["resolved_url"]
        file_name = record["file_name"]
        snapshot_date = datetime.fromisoformat(record["last_modified"]).date()
        expected = record["sha256"]
    except (KeyError, TypeError, ValueError) as error:
        raise ManifestError(f"unreadable {record_path.name}: {error!r}") from error
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise ManifestError(f"SHA-256 of the ZIP differs from the one in {record_path.name}")

    result = parse_archive(path)
    if result.failed:
        raise ManifestError(f"sheets failed to parse: {', '.join(sorted(result.failed))}")
    with zipfile.ZipFile(path) as archive:
        sheets = [
            {
                "id": sheet.id,
                "title": sheet.title,
                "url": sheet.url,
                "updated": sheet.updated.isoformat(),
                "sha256": hashlib.sha256(archive.read(f"{sheet.id}.xml")).hexdigest(),
                "status": sheet.status,
                "has_notice": sheet.notice is not None,
            }
            for sheet in result.sheets
        ]
    return {
        "source": SOURCE,
        "licence": LICENCE,
        "download_url": address,
        "file_name": file_name,
        "snapshot_date": snapshot_date.isoformat(),
        "sha256": actual,
        "sheets": sheets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="path to the sheets ZIP")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="manifest to write")
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(args.zip)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(manifest, ensure_ascii=False, indent=2)
        args.out.write_text(text + "\n", encoding="utf-8")
    except (OSError, zipfile.BadZipFile, ManifestError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"{args.out}: {len(manifest['sheets'])} sheets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
