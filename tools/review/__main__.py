"""Mark the answers of the three systems without knowing which system wrote them."""

import argparse
import sys
from collections import Counter
from pathlib import Path

from tools.review.build import make
from tools.review.marks import Progress, progress, read_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.review", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    making = commands.add_parser("make", help="make the marking page and its key")
    making.add_argument(
        "runs", type=Path, nargs=3, metavar="RUN_FOLDER", help="one run of each system"
    )
    making.add_argument("--questions", type=Path, required=True, help="their question file")
    making.add_argument("--out", type=Path, required=True, help="folder for the two files")
    checking = commands.add_parser("check", help="say what is still to mark")
    checking.add_argument("marks", type=Path, help="downloaded marks file")
    checking.add_argument("key", type=Path, help="key of the same review")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            found = progress(read_json(args.marks), read_json(args.key))
        else:
            answers, quotes = make(args.runs, args.questions, args.out)
    except (OSError, ValueError) as error:
        print(f"error: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    if args.command == "check":
        return _report(found)
    print(f"{answers} answers and {quotes} quotes to mark in {args.out}")
    return 0


def _report(found: Progress) -> int:
    """Print the progress, by question: nothing here may tell which system wrote an answer."""
    print(f"answers: {found.answers[0]} of {found.answers[1]} marked")
    print(f"quotes: {found.quotes[0]} of {found.quotes[1]} marked")
    for name, missing in (("answers", found.missing_answers), ("quotes", found.missing_quotes)):
        if missing:
            counts = ", ".join(f"{q} ({count})" for q, count in Counter(missing).items())
            print(f"{name} to mark: {counts}")
    if not found.locked:
        print("the answers are not locked yet")
    print("complete" if found.complete else "not complete")
    return 0 if found.complete else 1


if __name__ == "__main__":
    sys.exit(main())
