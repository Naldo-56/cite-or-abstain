"""Mark the answers of the three systems without knowing which system wrote them."""

import argparse
import sys
from pathlib import Path

from tools.review.build import make


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.review", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    making = commands.add_parser("make", help="make the marking page and its key")
    making.add_argument(
        "runs", type=Path, nargs=3, metavar="RUN_FOLDER", help="one run of each system"
    )
    making.add_argument("--questions", type=Path, required=True, help="their question file")
    making.add_argument("--out", type=Path, required=True, help="folder for the two files")
    args = parser.parse_args(argv)
    try:
        answers, quotes = make(args.runs, args.questions, args.out)
    except (OSError, ValueError) as error:
        print(f"error: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    print(f"{answers} answers and {quotes} quotes to mark in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
