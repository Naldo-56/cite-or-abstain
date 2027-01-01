"""Cut the sections of a sheet into passages that never lose their condition."""

import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from llama_index.core.node_parser import SentenceSplitter

from pipeline.parse import Section, Sheet, parse_archive
from pipeline.passages import Passage

MAX_CHARS = 1200

# The end of a sentence: punctuation, maybe a closing mark (French puts a space before "»"),
# then white space and a capital. A number or a lower-case word never starts a sentence here.
SENTENCE_END = re.compile(r'[.!?…](?:\s?[»")\]])*\s+(?=[A-ZÀ-ÖØ-Þ«"])')
# A dot that does not end a sentence: an initial or a usual French abbreviation.
ABBREVIATION = re.compile(r"(?:\b[A-Z]|\b(?:MM|Mme|Mmes|art|cf|ex|ch|St|Ste))\.$")


def split_sentences(text: str) -> list[str]:
    """The sentences of a line, each with its trailing space, so that they add up to the line."""
    sentences: list[str] = []
    start = 0
    for match in SENTENCE_END.finditer(text):
        before = text[: match.start() + 1]
        inside_brackets = before.count("(") > before.count(")")
        if inside_brackets or ABBREVIATION.search(before):
            continue
        sentences.append(text[start : match.end()])
        start = match.end()
    return [*sentences, text[start:]]


def split_line(line: str, budget: int) -> list[str]:
    """Cut a long line into runs of whole sentences of at most `budget` characters.

    A table row is never cut: its first columns say when the others apply. A sentence longer
    than the budget stays whole.
    """
    if len(line) <= budget or " | " in line:
        return [line]
    # Length in characters, and our own sentences: nothing has to be downloaded.
    splitter = SentenceSplitter(
        chunk_size=max(budget, 1),
        chunk_overlap=0,
        tokenizer=list,
        chunking_tokenizer_fn=split_sentences,
    )
    pieces: list[str] = []
    run = ""
    for sentence in split_sentences(line):
        # The splitter would cut inside a sentence that is too long, so it never sees one.
        if len(sentence.strip()) <= budget and len(sentence) <= budget:
            run += sentence
            continue
        if run:
            pieces.extend(splitter.split_text(run))
        pieces.append(sentence.strip())
        run = ""
    if run:
        pieces.extend(splitter.split_text(run))
    return pieces


@dataclass
class _Line:
    """A line of a section, with the lines that mean nothing without it."""

    number: int
    text: str
    children: list["_Line"] = field(default_factory=list)

    @property
    def is_item(self) -> bool:
        return self.text.startswith((" ", "- "))

    @property
    def is_row(self) -> bool:
        return " | " in self.text


@dataclass(frozen=True)
class _Atom:
    """Lines that go into one passage, and the introducing lines a cut before them repeats."""

    introducers: tuple[_Line, ...]
    pieces: tuple[tuple[int, str], ...]  # (line number, whole line or some of its sentences)


def chunk_sheets(sheets: Iterable[Sheet], max_chars: int = MAX_CHARS) -> list[Passage]:
    return [passage for sheet in sheets for passage in chunk_sheet(sheet, max_chars)]


def chunk_sheet(sheet: Sheet, max_chars: int = MAX_CHARS) -> list[Passage]:
    """The passages of a sheet, in reading order. No passage spans two sections."""
    texts = [
        (section, text) for section in sheet.sections for text in _section_texts(section, max_chars)
    ]
    return [
        Passage(
            id=f"{sheet.id}:{number:04d}",
            sheet_id=sheet.id,
            sheet_title=sheet.title,
            theme=sheet.theme,
            updated=sheet.updated,
            url=sheet.url,
            path=section.path,
            conditions=section.conditions,
            text=text,
            notice=sheet.notice,
        )
        for number, (section, text) in enumerate(texts, 1)
    ]


def _section_texts(section: Section, max_chars: int) -> list[str]:
    """Fill each passage in turn, cutting only between atoms."""
    texts: list[str] = []
    current: list[tuple[int, str]] = []
    for line in _introductions(_indented(section.text)):
        for atom in _atoms(line, (), max_chars):
            if current and len(_join([*current, *atom.pieces])) > max_chars:
                texts.append(_join(current))
                current = []
            if not current:
                current = [(above.number, above.text) for above in atom.introducers]
            current.extend(atom.pieces)
    if current:
        texts.append(_join(current))
    return texts


def _join(pieces: list[tuple[int, str]]) -> str:
    """One line per line of the section; sentences of the same line stay on it."""
    text = ""
    previous = None
    for number, piece in pieces:
        if text:
            text += " " if number == previous else "\n"
        text += piece
        previous = number
    return text


def _indented(text: str) -> list[_Line]:
    """Put each line under the nearest line above it that is less indented."""
    top: list[_Line] = []
    open_lines: list[tuple[int, _Line]] = []
    for number, content in enumerate(text.split("\n")):
        indent = len(content) - len(content.lstrip(" "))
        while open_lines and open_lines[-1][0] >= indent:
            open_lines.pop()
        line = _Line(number, content)
        (open_lines[-1][1].children if open_lines else top).append(line)
        open_lines.append((indent, line))
    return top


def _introductions(lines: list[_Line]) -> list[_Line]:
    """Put under a line ending in ":" or under a table title what it introduces."""
    for line in lines:
        line.children = _introductions(line.children)
    result: list[_Line] = []
    position = 0

    def take() -> _Line:
        nonlocal position
        line = lines[position]
        position += 1
        if line.is_row or position == len(lines):
            return line
        if lines[position].is_row:
            while position < len(lines) and lines[position].is_row:
                line.children.append(lines[position])
                position += 1
        elif line.text.endswith(":"):
            if not lines[position].is_item:
                line.children.append(take())
            elif not line.is_item:
                while position < len(lines) and lines[position].is_item:
                    line.children.append(lines[position])
                    position += 1
        return line

    while position < len(lines):
        result.append(take())
    return result


def _atoms(line: _Line, introducers: tuple[_Line, ...], max_chars: int) -> list[_Atom]:
    """Keep a line and all it introduces together if they fit, else cut as little as needed."""
    whole = tuple((each.number, each.text) for each in _flatten(line))
    above = [(each.number, each.text) for each in introducers]
    if len(_join([*above, *whole])) <= max_chars:
        return [_Atom(introducers, whole)]
    if not line.children:
        budget = max_chars - (len(_join(above)) + 1 if above else 0)
        return [
            _Atom(introducers, ((line.number, piece),)) for piece in split_line(line.text, budget)
        ]
    # An introducing line is repeated as it is, so it is never cut. It never ends a passage
    # either: it goes with the first thing it introduces, which brings the lines between them.
    inside = (*introducers, line)
    below = [atom for child in line.children for atom in _atoms(child, inside, max_chars)]
    first = _Atom(introducers, ((line.number, line.text), *below[0].pieces))
    return [first, *below[1:]]


def _flatten(line: _Line) -> list[_Line]:
    return [line, *(below for child in line.children for below in _flatten(child))]


def fingerprint(passages: Iterable[Passage]) -> str:
    """A SHA-256 over every field of every passage, in order."""
    digest = hashlib.sha256()
    for passage in passages:
        line = json.dumps(asdict(passage), ensure_ascii=False, default=str)
        digest.update(line.encode() + b"\n")
    return digest.hexdigest()


def over_limit_reason(text: str, max_chars: int) -> str:
    """Why a passage could not be cut down to the limit."""
    longest = max(text.split("\n"), key=len)
    if len(longest) <= max_chars:
        return "introducing lines kept with what they introduce"
    if " | " in longest:
        return "table row longer than the limit"
    if len(split_sentences(longest)) == 1:
        return "sentence longer than the limit"
    return "introducing line longer than the limit"


def report(sheets: int, passages: list[Passage], max_chars: int = MAX_CHARS) -> str:
    lines = [f"Sheets: {sheets}", f"Passages: {len(passages)}"]
    if passages:
        lengths = sorted(len(passage.text) for passage in passages)

        def percentile(share: float) -> int:
            return lengths[max(math.ceil(share * len(lengths)) - 1, 0)]

        lines.append(
            f"Characters: min {lengths[0]}, median {percentile(0.5)}, "
            f"95th percentile {percentile(0.95)}, max {lengths[-1]}"
        )
    over = [passage for passage in passages if len(passage.text) > max_chars]
    lines.append(f"Over {max_chars} characters: {len(over)}")
    lines.extend(
        f"  {passage.id}: {len(passage.text)}, {over_limit_reason(passage.text, max_chars)}"
        for passage in over
    )
    lines.append(f"SHA-256: {fingerprint(passages)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="path to the sheets ZIP")
    args = parser.parse_args(argv)
    try:
        sheets = parse_archive(args.zip).sheets
    except (OSError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(report(len(sheets), chunk_sheets(sheets)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
