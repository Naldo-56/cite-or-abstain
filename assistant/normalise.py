"""Even out the typographic differences that do not change what a text says."""

import unicodedata

_APOSTROPHES = "'\u2019\u02bc\u2018"
_OPENING_GUILLEMET = "\u00ab"
_CLOSING_GUILLEMET = "\u00bb"
_QUOTES = _OPENING_GUILLEMET + _CLOSING_GUILLEMET + '\u201c\u201d\u201e"'


def normalise(text: str) -> str:
    """Return the text with spaces, apostrophes and quotation marks written one way.

    Letter case, accents, hyphens, punctuation and digits are left as they are.
    """
    return normalise_with_spans(text)[0]


def normalise_with_spans(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Normalise, and say which part of the original text each character comes from."""
    out: list[str] = []
    spans: list[tuple[int, int]] = []
    space_at: int | None = None
    for start, end, composed in _composed_pieces(text):
        for char in composed:
            if char.isspace():
                space_at = start if space_at is None else space_at
                continue
            if space_at is not None and out:
                after_opening = out[-1] == _OPENING_GUILLEMET
                if not after_opening and char != _CLOSING_GUILLEMET:
                    out.append(" ")
                    spans.append((space_at, start))
            space_at = None
            out.append(char)
            spans.append((start, end))
    return "".join(_unify(char) for char in out), spans


def _composed_pieces(text: str) -> list[tuple[int, int, str]]:
    """Cut the text into the smallest pieces that can be composed (NFC) on their own."""
    pieces: list[tuple[int, int, str]] = []
    for index, char in enumerate(text):
        alone = unicodedata.normalize("NFC", char)
        if pieces:
            start, _, composed = pieces[-1]
            joined = unicodedata.normalize("NFC", text[start : index + 1])
            if unicodedata.combining(char) or joined != composed + alone:
                pieces[-1] = (start, index + 1, joined)
                continue
        pieces.append((index, index + 1, alone))
    return pieces


def _unify(char: str) -> str:
    if char in _APOSTROPHES:
        return "'"
    if char in _QUOTES:
        return '"'
    return char
