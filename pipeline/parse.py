"""Turn an official sheet into readable sections that keep their conditions."""

import re
from dataclasses import dataclass
from datetime import date
from xml.etree import ElementTree

DUBLIN_CORE = "{http://purl.org/dc/elements/1.1/}"
SKIPPED_TYPES = {"Recherche guidée"}


class SheetSkipped(Exception):
    """The sheet is deliberately not kept; the message says why."""


class ParseError(Exception):
    """The sheet cannot be read."""


@dataclass(frozen=True)
class Section:
    path: tuple[str, ...]
    conditions: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class Sheet:
    id: str
    title: str
    theme: str | None
    updated: date
    url: str
    kind: str
    status: str | None
    sections: tuple[Section, ...]


def parse_sheet(data: bytes) -> Sheet:
    """Parse one sheet. Raise SheetSkipped or ParseError."""
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, LookupError, ValueError) as error:
        raise ParseError(f"invalid XML: {error}") from error
    if root.tag != "Publication":
        raise ParseError(f"not a sheet: root is {root.tag}")
    kind = _required(root.get("type"), "type")
    if kind in SKIPPED_TYPES:
        raise SheetSkipped(f"sheet type: {kind}")
    return Sheet(
        id=_required(root.get("ID"), "ID"),
        title=_required(_metadata(root, "title"), "title"),
        theme=_metadata(root, "subject"),
        updated=_updated(_metadata(root, "date")),
        url=_required(root.get("spUrl"), "spUrl"),
        kind=kind,
        status=root.get("statut"),
        sections=(),
    )


def _required(value: str | None, name: str) -> str:
    if not value:
        raise ParseError(f"missing {name}")
    return value


def _metadata(root: ElementTree.Element, name: str) -> str | None:
    return _clean(root.findtext(DUBLIN_CORE + name, "")) or None


def _updated(value: str | None) -> date:
    try:
        return date.fromisoformat(_required(value, "date").removeprefix("modified "))
    except ValueError as error:
        raise ParseError(f"unreadable date: {value}") from error


def _clean(text: str) -> str:
    """Collapse every run of white space, including non-breaking spaces, to one space."""
    return re.sub(r"\s+", " ", text).strip()
