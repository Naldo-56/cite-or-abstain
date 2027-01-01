"""Turn an official sheet into readable sections that keep their conditions."""

import re
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from xml.etree import ElementTree

DUBLIN_CORE = "{http://purl.org/dc/elements/1.1/}"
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
    "Texte",
}
# Elements whose title says who the content applies to.
CASES = {"Cas", "Situation"}
HEADED = {"Chapitre", "SousChapitre"}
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
    walker = _Walker()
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
    )
    return sheet, walker.warnings


@dataclass(frozen=True)
class _Block:
    path: tuple[str, ...]
    conditions: tuple[str, ...]
    text: str


class _Walker:
    """Collect the blocks of text of a sheet, each with its headings and conditions."""

    def __init__(self):
        self.blocks: list[_Block] = []
        self.warnings: list[str] = []

    def sections(self) -> tuple[Section, ...]:
        """Group each run of blocks that share the same headings and conditions."""
        runs = groupby(self.blocks, key=lambda block: (block.path, block.conditions))
        return tuple(
            Section(path, conditions, "\n".join(block.text for block in blocks))
            for (path, conditions), blocks in runs
        )

    def emit(self, text: str, path: tuple[str, ...], conditions: tuple[str, ...]) -> None:
        if text:
            self.blocks.append(_Block(path, conditions, text))

    def element(
        self, element: ElementTree.Element, path: tuple[str, ...], conditions: tuple[str, ...] = ()
    ) -> None:
        tag = element.tag
        if tag in EXCLUDED:
            return
        if tag == "Paragraphe":
            self.emit(self.inline(element), path, conditions)
        elif tag == "ServiceEnLigne":
            label = SERVICE_LABELS.get(element.get("type"), "Service en ligne")
            self.emit(f"{label} : {self.title(element)}", path, conditions)
        elif tag in HEADED:
            heading = self.title(element)
            self.children(element, (*path, heading) if heading else path, conditions)
        elif tag in CASES:
            title = self.title(element)
            self.children(element, path, (*conditions, title) if title else conditions)
        elif tag in CONTAINERS:
            self.children(element, path, conditions)
        else:
            self.unknown(element, path, conditions)

    def children(
        self, element: ElementTree.Element, path: tuple[str, ...], conditions: tuple[str, ...]
    ) -> None:
        current = path
        for child in element:
            if child.tag in ("Titre", "TitreRiche"):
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
