"""The passage: the unit that is stored, searched and quoted."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Passage:
    """A piece of an official sheet, with everything needed to cite it."""

    id: str  # stable, e.g. "F36189:0004"
    sheet_id: str
    sheet_title: str
    theme: str | None
    updated: date
    url: str
    path: tuple[str, ...]  # section headings
    conditions: tuple[str, ...]  # cases, outermost first
    text: str  # the exact text that can be quoted
    notice: str | None = None  # the sheet's warning, for instance that its rules were abolished

    @property
    def context(self) -> str:
        """The text with its surroundings, for embeddings and keyword search."""
        lines = [f"Fiche : {self.sheet_title}"]
        # The parser files the notice's own text under this heading: no need to announce it there.
        if self.notice and self.path[:1] != ("Avertissement",):
            lines.append(f"Avertissement de la fiche : {self.notice.splitlines()[0]}")
        if self.path:
            lines.append(f"Section : {' > '.join(self.path)}")
        if self.conditions:
            lines.append(f"Cas : {' > '.join(self.conditions)}")
        lines.append(self.text)
        return "\n".join(lines)
