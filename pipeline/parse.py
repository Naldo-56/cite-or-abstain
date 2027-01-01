"""Turn an official sheet into readable sections that keep their conditions."""

import argparse
import re
import sys
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from itertools import groupby
from pathlib import Path
from xml.etree import ElementTree

DUBLIN_CORE = "{http://purl.org/dc/elements/1.1/}"
SHEET_NAME = re.compile(r"(F\d+)\.xml")
SKIPPED_TYPES = {"Recherche guidée"}
MAIN_TEXT = ("Introduction", "Texte", "ListeSituations")

# Left out on purpose: addresses, references, cross links, glossary entries and media.
EXCLUDED = {
    "Abreviation",
    "Definition",
    "Image",
    "ImageIllustration",
    "Infographie",
    "OuSAdresser",
    "PourEnSavoirPlus",
    "QuiPeutMAider",
    "Reference",
    "TitreAlternatif",
    "Video",
    "VoirAussi",
}
# Elements that only group other content.
CONTAINERS = {
    "Aide",
    "BlocCas",
    "Contenu",
    "ContenuIllustre",
    "Introduction",
    "ListeSituations",
    "SousTitre",
    "Texte",
}
# Boxes whose title says how to read them: "À noter", "Attention", "Exemple"...
NOTES = {"ANoter", "ASavoir", "Attention", "Complement", "Evolution", "Exemple", "Rappel"}
# Elements whose title says who the content applies to.
CASES = {"Cas", "Situation"}
# A chapter title is usually a subject, not a condition, so a chapter whose variable cannot
# be put into words is left out. These were read one by one: the title says who it applies to.
TITLE_STATES_CONDITION = {
    ("F31479", "T12283"),  # move within the jurisdiction of the same court
    ("F31479", "T12284"),  # move to the jurisdiction of another court
    ("F36040", "T16837"),  # testing an activity while employed
    ("F36040", "T16838"),  # testing an activity as a self-employed worker
}
HEADED = {"Avertissement", "Chapitre", "SousChapitre"}
INLINE = {
    "Date",
    "Exposant",
    "Expression",
    "Indice",
    "LienExterne",
    "LienInterne",
    "LienIntra",
    "MiseEnEvidence",
    "Montant",
    "TermeEtranger",
    "Valeur",
}
SERVICE_LABELS = {
    "Formulaire": "Formulaire",
    "formulaireNG": "Formulaire",
    "Modèle de document": "Modèle de document",
    "lettreTypeNG": "Modèle de document",
    "Simulateur": "Simulateur",
    "simulateurNG": "Simulateur",
    "Outil de recherche": "Outil de recherche",
    "outilRechercheNG": "Outil de recherche",
}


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
    # What the site warns about the whole sheet, for instance that its rules have changed.
    notice: str | None = None


@dataclass(frozen=True)
class ParseReport:
    sheets: tuple[Sheet, ...]
    skipped: dict[str, str]
    failed: dict[str, str]
    warnings: dict[str, list[str]]


def parse_archive(path: str | Path) -> ParseReport:
    """Parse every F<digits>.xml sheet of the ZIP at `path`."""
    sheets: list[Sheet] = []
    skipped: dict[str, str] = {}
    failed: dict[str, str] = {}
    warnings: dict[str, list[str]] = {}
    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            match = SHEET_NAME.fullmatch(name)
            if not match:
                continue
            try:
                sheet, found = _parse(archive.read(name))
            except SheetSkipped as reason:
                skipped[match[1]] = str(reason)
            except (ParseError, zipfile.BadZipFile, zlib.error) as error:
                failed[match[1]] = str(error)
            else:
                sheets.append(sheet)
                if not sheet.sections:
                    found = [*found, "no text kept"]
                if found:
                    warnings[sheet.id] = found
    sheets.sort(key=lambda sheet: sheet.id)
    return ParseReport(tuple(sheets), skipped, failed, warnings)


def report(result: ParseReport) -> str:
    lines = [
        f"Sheets read: {len(result.sheets)}",
        f"Sheets skipped: {len(result.skipped)}",
    ]
    lines.extend(f"  {identifier}: {reason}" for identifier, reason in result.skipped.items())
    lines.append(f"Sheets failed: {len(result.failed)}")
    lines.extend(f"  {identifier}: {reason}" for identifier, reason in result.failed.items())
    found = [warning for sheet in result.warnings.values() for warning in sheet]
    lines.append(f"Warnings: {len(found)} in {len(result.warnings)} sheets")
    kinds = Counter(warning.split(": ")[0] for warning in found)
    lines.extend(f"  {kind}: {count}" for kind, count in sorted(kinds.items()))
    for identifier, sheet in sorted(result.warnings.items()):
        lines.extend(f"  {identifier}: {warning}" for warning in sheet)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="path to the sheets ZIP")
    args = parser.parse_args(argv)
    try:
        result = parse_archive(args.zip)
    except (OSError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(report(result))
    return 0


def parse_sheet(data: bytes) -> Sheet:
    """Parse one sheet. Raise SheetSkipped or ParseError."""
    return _parse(data)[0]


def _parse(data: bytes) -> tuple[Sheet, list[str]]:
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, LookupError, ValueError) as error:
        raise ParseError(f"invalid XML: {error}") from error
    if root.tag != "Publication":
        raise ParseError(f"not a sheet: root is {root.tag}")
    kind = _required(root.get("type"), "type")
    if kind in SKIPPED_TYPES:
        raise SheetSkipped(f"sheet type: {kind}")
    walker = _Walker(root.get("ID"), _vocabulary(root))
    notice = walker.notice(root.findall("Avertissement"))
    for child in root:
        if child.tag in MAIN_TEXT:
            walker.element(child, ("Introduction",) if child.tag == "Introduction" else ())
    sheet = Sheet(
        id=_required(root.get("ID"), "ID"),
        title=_required(_metadata(root, "title"), "title"),
        theme=_metadata(root, "subject"),
        updated=_updated(_metadata(root, "date")),
        url=_required(root.get("spUrl"), "spUrl"),
        kind=kind,
        status=root.get("statut"),
        sections=walker.sections(),
        notice=notice,
    )
    return sheet, walker.warnings


def _vocabulary(root: ElementTree.Element) -> dict[str, str]:
    """The words the sheet's questionnaire gives to each variable it can set to true."""
    phrases: dict[str, dict[str, None]] = {}

    def words(element: ElementTree.Element, tag: str) -> str:
        child = element.find(tag)
        return "" if child is None else _clean(" ".join(child.itertext()))

    def record(answer: ElementTree.Element, phrase: str) -> None:
        for assignment in answer.findall("SiSelectionne/affecteVrai"):
            if phrase:
                phrases.setdefault(assignment.get("var"), {})[phrase] = None

    def follow(branch: ElementTree.Element, trail: tuple[str, ...]) -> None:
        trail = (*trail, words(branch, "Titre"))
        record(branch, " > ".join(filter(None, trail)))
        for child in branch.findall("Branche"):
            follow(child, trail)

    for questionnaire in root.findall("Questionnaire"):
        for branch in questionnaire.findall("Branche"):
            follow(branch, ())
        for question in questionnaire.findall("Question"):
            for choice in question.findall("Choix"):
                answer = (words(question, "Titre"), words(choice, "Titre"))
                record(
                    choice,
                    words(choice, "IntituleSiSelectionne") or " > ".join(filter(None, answer)),
                )
    return {variable: " ou ".join(found) for variable, found in phrases.items()}


@dataclass(frozen=True)
class _Block:
    path: tuple[str, ...]
    conditions: tuple[str, ...]
    text: str
    prose: bool  # False for list and table lines, which cannot follow a label


class _Walker:
    """Collect the blocks of text of a sheet, each with its headings and conditions."""

    def __init__(self, sheet_id: str | None, vocabulary: dict[str, str]):
        self.sheet_id = sheet_id
        self.vocabulary = vocabulary
        self.blocks: list[_Block] = []
        self.warnings: list[str] = []

    def sections(self) -> tuple[Section, ...]:
        """Group each run of blocks that share the same headings and conditions."""
        runs = groupby(self.blocks, key=lambda block: (block.path, block.conditions))
        return tuple(
            Section(path, conditions, "\n".join(block.text for block in blocks))
            for (path, conditions), blocks in runs
        )

    def notice(self, warnings: list[ElementTree.Element]) -> str | None:
        """Collect the sheet's warnings as sections, and return them as one text."""
        lines: list[str] = []
        for warning in warnings:
            start = len(self.blocks)
            self.element(warning, ("Avertissement",))
            blocks = self.blocks[start:]
            if not blocks and warning.find("Condition") is not None:
                continue
            lines.append(self.title(warning))
            for block in blocks:
                labels = (*block.path[2:], *block.conditions)
                lines.append("".join(f"{label} : " for label in labels) + block.text)
        return "\n".join(filter(None, lines)) or None

    def emit(
        self,
        text: str,
        path: tuple[str, ...],
        conditions: tuple[str, ...],
        prose: bool = True,
    ) -> None:
        if text:
            self.blocks.append(_Block(path, conditions, text, prose))

    def element(
        self, element: ElementTree.Element, path: tuple[str, ...], conditions: tuple[str, ...] = ()
    ) -> None:
        tag = element.tag
        if tag in EXCLUDED:
            return
        title = self.title(element) if tag in CASES | HEADED | NOTES else ""
        if tag in CASES and title:
            conditions = (*conditions, title)
        condition = element.find("Condition")
        if condition is not None:
            words = self.in_words(condition)
            variables = sorted({e.get("var") for e in condition.iter() if e.get("var")})
            where = f"{', '.join(variables)} on {tag} {title or self.title(element)!r}"
            if words is None and self.stated_by_title(tag, title, condition):
                self.warnings.append(f"condition stated by its title only: {where}")
                words = [self.vocabulary[v] for v in variables if v in self.vocabulary]
                if tag not in CASES:
                    # Already in the path; a condition has to be carried as one too.
                    words = [title, *words]
            if words is None:
                # Text shown without its condition would be a wrong answer.
                self.warnings.append(f"condition not put into words, content left out: {where}")
                return
            conditions = (*conditions, *(word for word in words if word not in conditions))
        if tag == "Paragraphe":
            self.emit(self.inline(element), path, conditions)
        elif tag == "Liste":
            self.emit("\n".join(self.list_lines(element)), path, conditions, prose=False)
        elif tag == "Tableau":
            self.emit("\n".join(self.table_lines(element)), path, conditions, prose=False)
        elif tag == "ServiceEnLigne":
            label = SERVICE_LABELS.get(element.get("type"), "Service en ligne")
            self.emit(f"{label} : {self.title(element)}", path, conditions)
        elif tag in HEADED:
            self.children(element, (*path, title) if title else path, conditions)
        elif tag in NOTES:
            self.note(element, title, path, conditions)
        elif tag in CONTAINERS | CASES | {"FragmentConditionne"}:
            self.children(element, path, conditions)
        else:
            self.unknown(element, path, conditions)

    def note(
        self,
        element: ElementTree.Element,
        title: str,
        path: tuple[str, ...],
        conditions: tuple[str, ...],
    ) -> None:
        inner_parts = ("BlocCas", "TitreFlottant", "*/Condition")
        if title and any(element.find(f".//{part}") is not None for part in inner_parts):
            # The content splits into several sections: the title has to head them all.
            self.children(element, (*path, title), conditions)
            return
        start = len(self.blocks)
        self.children(element, path, conditions)
        if not title or len(self.blocks) == start:
            return
        first = self.blocks[start]
        if first.prose:
            self.blocks[start] = replace(first, text=f"{title} : {first.text}")
        else:
            label = _Block(first.path, first.conditions, f"{title} :", True)
            self.blocks.insert(start, label)

    def children(
        self, element: ElementTree.Element, path: tuple[str, ...], conditions: tuple[str, ...]
    ) -> None:
        current = path
        for child in element:
            if child.tag in ("Titre", "TitreRiche", "Condition"):
                continue
            if child.tag == "TitreFlottant":
                # A floating title heads what follows it, up to the next heading.
                current = (*path, self.inline(child))
                continue
            self.element(child, path if child.tag in HEADED else current, conditions)

    def unknown(
        self, element: ElementTree.Element, path: tuple[str, ...], conditions: tuple[str, ...]
    ) -> None:
        """Keep the text of a tag we do not know, and say so."""
        self.warnings.append(f"unknown tag: {element.tag}")
        self.emit(_clean("".join(element.itertext())), path, conditions)

    def stated_by_title(self, tag: str, title: str, condition: ElementTree.Element) -> bool:
        """Whether the title of an element says enough to stand for its condition.

        True of cases and of the reviewed chapters.

        Only for variables that no questionnaire of the sheet defines, all of them required:
        a negation or an alternative is not something a title can be trusted to say.
        """
        plain = all(test.tag in ("estVrai", "et") for test in condition.iter() if test != condition)
        unknown = {e.get("var") for e in condition.iter() if e.get("var")} - set(self.vocabulary)
        reviewed = tag == "Chapitre" and all(
            (self.sheet_id, variable) in TITLE_STATES_CONDITION for variable in unknown
        )
        return bool(title) and plain and (tag in CASES or reviewed)

    def in_words(self, group: ElementTree.Element) -> list[str] | None:
        """The conditions of a group, all required, or None if one cannot be said."""
        found: list[str] = []
        for test in group:
            if test.tag == "estVrai" and test.get("var") in self.vocabulary:
                found.append(self.vocabulary[test.get("var")])
            elif test.tag == "et" and (inner := self.in_words(test)) is not None:
                found.extend(inner)
            elif test.tag == "ou" and (inner := self.in_words(test)):
                found.append(" ou ".join(inner))
            else:
                return None
        return found

    def list_lines(self, liste: ElementTree.Element, indent: str = "") -> list[str]:
        """One "- " line per item; what else an item holds is indented under it."""
        lines: list[str] = []
        for item in liste:
            marker = "- "
            for child in item:
                if child.tag == "Liste":
                    lines.extend(self.list_lines(child, indent + "  "))
                    continue
                if child.tag != "Paragraphe":
                    self.warnings.append(f"unknown tag: {child.tag}")
                text = self.inline(child)
                if text:
                    lines.append(indent + marker + text)
                    marker = "  "
        return lines

    def table_lines(self, table: ElementTree.Element) -> list[str]:
        """The title, then one "Header: value | Header: value" line per data row."""
        columns = len(table.findall("Colonne"))
        title = self.title(table)
        lines = [title] if title else []
        headers: dict[int, dict[str, None]] = {}
        header_row_open = False  # a header row not yet followed by data
        spanning: dict[int, tuple[int, str]] = {}  # column: (rows left, value) of a tall cell
        for row in table.findall("Rangée"):
            is_header = row.get("type") == "header"
            if is_header and not header_row_open:
                headers = {}
            values = {column: value for column, (_, value) in spanning.items()}
            spanning = {c: (left - 1, v) for c, (left, v) in spanning.items() if left > 1}
            column = 0
            widest = 0
            for cell in row.findall("Cellule"):
                while column in values:
                    column += 1
                value = self.cell(cell)
                width = int(cell.get("fusionHorizontale", "1"))
                height = int(cell.get("fusionVerticale", "1"))
                widest = max(widest, width)
                for covered in range(column, column + width):
                    values[covered] = value
                    if height > 1:
                        spanning[covered] = (height - 1, value)
                column += width
            if is_header:
                for covered, value in values.items():
                    if value:
                        headers.setdefault(covered, {})[value] = None
                header_row_open = True
                continue
            header_row_open = False
            if columns > 1 and widest == columns:
                # A cell across the whole table is a remark, not a value of one column.
                lines.append(" ".join(dict.fromkeys(filter(None, values.values()))))
                continue
            parts = []
            for covered in sorted(values):
                header = " - ".join(headers.get(covered, {}))
                if values[covered]:
                    parts.append(f"{header}: {values[covered]}" if header else values[covered])
            lines.append(" | ".join(parts))
        if header_row_open:
            lines.append(" | ".join(" - ".join(headers[c]) for c in sorted(headers)))
        return [line for line in lines if line]

    def cell(self, cell: ElementTree.Element) -> str:
        value = ""
        after_item = False
        for child in cell:
            if child.tag == "Liste":
                items = [line.strip().removeprefix("- ") for line in self.list_lines(child)]
            else:
                if child.tag != "Paragraphe":
                    self.warnings.append(f"unknown tag: {child.tag}")
                items = [self.inline(child)]
            for item in filter(None, items):
                if value:
                    value += "; " if after_item and child.tag == "Liste" else " "
                value += item
                after_item = child.tag == "Liste"
        return value

    def title(self, element: ElementTree.Element) -> str:
        title = element.find("Titre")
        if title is None:
            title = element.find("TitreRiche")
        return "" if title is None else self.inline(title)

    def inline(self, element: ElementTree.Element) -> str:
        """The text of an element, keeping words exactly as they join in the XML."""
        paragraphs = element.findall("Paragraphe")
        if paragraphs:
            return " ".join(filter(None, (self.inline(child) for child in paragraphs)))
        for child in element.iter():
            if child is not element and child.tag not in INLINE:
                self.warnings.append(f"unknown tag: {child.tag}")
        return _clean("".join(element.itertext()))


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


if __name__ == "__main__":
    sys.exit(main())
