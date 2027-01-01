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
    out: list[str] = []
    pending_space = False
    for char in unicodedata.normalize("NFC", text):
        if char.isspace():
            pending_space = True
            continue
        if pending_space and out:
            after_opening = out[-1] == _OPENING_GUILLEMET
            if not after_opening and char != _CLOSING_GUILLEMET:
                out.append(" ")
        pending_space = False
        out.append(char)
    return "".join(_unify(char) for char in out)


def _unify(char: str) -> str:
    if char in _APOSTROPHES:
        return "'"
    if char in _QUOTES:
        return '"'
    return char
