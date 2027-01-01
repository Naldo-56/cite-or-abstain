"""Report what the official sheets ZIP contains, without extracting it."""

import argparse
import re
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

PREFIXES = re.compile(r"([FNR])\d+\.xml")
DUBLIN_CORE = "{http://purl.org/dc/elements/1.1/}"


def inspect(path: Path) -> dict:
    """Describe the ZIP at `path`. Sheets are the F<digits>.xml files."""
    prefixes = Counter()
    unparsable = []
    sheet_types = Counter()
    top_tags = Counter()
    case_child_tags = Counter()
    sheets_with_cases = 0
    max_nesting = 0

    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            if name.endswith("/"):
                continue
            match = PREFIXES.fullmatch(name)
            prefix = match[1] if match else "other"
            prefixes[prefix] += 1
            if not name.endswith(".xml"):
                continue
            try:
                root = ElementTree.fromstring(archive.read(name))
            except (
                ElementTree.ParseError,
                zipfile.BadZipFile,
                zlib.error,
                LookupError,
                ValueError,
            ):
                unparsable.append(name)
                continue
            if prefix != "F":
                continue

            sheet_types[root.get("type", "(none)")] += 1
            # Counted once per sheet, so the figure reads as "sheets that have this tag".
            top_tags.update({_short(child.tag) for child in root})
            if any(element.tag in ("BlocCas", "ListeSituations") for element in root.iter()):
                sheets_with_cases += 1
            for case in root.iter("Cas"):
                case_child_tags.update(_short(child.tag) for child in case)
            max_nesting = max(max_nesting, _case_depth(root))

    return {
        "files_by_prefix": _sorted(prefixes),
        "unparsable_files": unparsable,
        "sheet_types": _sorted(sheet_types),
        "sheets_with_cases": sheets_with_cases,
        "max_case_nesting": max_nesting,
        "sheet_top_level_tags": _sorted(top_tags),
        "case_child_tags": _sorted(case_child_tags),
    }


def _case_depth(root: ElementTree.Element) -> int:
    deepest = 0
    pending = [(root, 0)]
    while pending:
        element, depth = pending.pop()
        if element.tag == "Cas":
            depth += 1
            deepest = max(deepest, depth)
        pending.extend((child, depth) for child in element)
    return deepest


def _short(tag: str) -> str:
    return tag.replace(DUBLIN_CORE, "dc:")


def _sorted(counts: Counter) -> dict:
    return dict(sorted(counts.items()))


def report(data: dict) -> str:
    lines = []

    def section(title: str, counts: dict) -> None:
        lines.append(f"{title}:")
        lines.extend(f"  {key}: {value}" for key, value in counts.items())

    section("Files by prefix", data["files_by_prefix"])
    lines.append(f"Unparsable files: {len(data['unparsable_files'])}")
    lines.extend(f"  {name}" for name in data["unparsable_files"])
    section("Sheet types", data["sheet_types"])
    lines.append(f"Sheets with cases: {data['sheets_with_cases']}")
    lines.append(f"Maximum case nesting: {data['max_case_nesting']}")
    section("Top-level tags of sheets (number of sheets)", data["sheet_top_level_tags"])
    section("Child tags of Cas (number of elements)", data["case_child_tags"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="path to the sheets ZIP")
    args = parser.parse_args(argv)
    try:
        data = inspect(args.zip)
    except (OSError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(report(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
