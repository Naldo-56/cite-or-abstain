"""Check that every figure of a statement is written in the quote that supports it.

Figures are read from French text. Two figures match when they have the same value
and the same kind and unit, however each one is written. A writing that could be
read in two ways is only matched by the same writing, so that doubt refuses.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from assistant.normalise import normalise_with_spans


@dataclass(frozen=True)
class FigureResult:
    ok: bool
    missing: list[str]


@dataclass(frozen=True)
class Figure:
    kind: str
    value: object
    unit: str = ""


@dataclass
class _Mention:
    """A figure and where it stands in the normalised text."""

    start: int
    end: int
    figure: Figure


_NUMBER = re.compile(
    r"[0-9]{1,3}(?: [0-9]{3}(?![0-9]))+(?:[.,][0-9]+)*(?![0-9])|[0-9]+(?:[.,][0-9]+)*"
)
_SIGN = re.compile(r"(?<![^ (\[\"'])[-\u2212](?=[0-9])")

_MULTIPLIERS = (
    (re.compile(r" ?[kK](?= ?€)"), 10**3),
    (re.compile(r" ?M(?= ?€)"), 10**6),
    (re.compile(r" ?(?:Mds?|Mrd)(?= ?€)"), 10**9),
    (re.compile(r" (?i:milliers?|mille)\b"), 10**3),
    (re.compile(r" (?i:millions?)\b"), 10**6),
    (re.compile(r" (?i:milliards?)\b"), 10**9),
)
_CURRENCY = re.compile(
    r"(?: (?:de |d'))? ?(?:(?P<sign>[€$£])|(?P<word>(?i:euros?|eur|dollars?|centimes?))\b)"
    r"(?: d'euros?\b)?"
)
_CURRENCY_BEFORE = re.compile(r"(?<![0-9kKM])(?<![0-9kKM] )([€$£]) ?$")
_CURRENCIES = {"€": "EUR", "$": "USD", "£": "GBP", "dol": "USD"}
_PERCENT = re.compile(r" ?%| (?i:pour ?cent)\b")
_PER_MILLE = re.compile(r" ?\u2030| (?i:pour ?mille)\b")


def check_figures(statement: str, quote: str) -> FigureResult:
    """List the figures of the statement that the quote does not contain."""
    proofs = {mention.figure for mention in _read(normalise_with_spans(quote)[0])}
    text, spans = normalise_with_spans(statement)
    missing: dict[Figure, str] = {}
    for mention in _read(text):
        if not _is_proved(mention.figure, proofs):
            original = statement[spans[mention.start][0] : spans[mention.end - 1][1]]
            missing.setdefault(mention.figure, original)
    return FigureResult(not missing, list(missing.values()))


def _is_proved(figure: Figure, proofs: set[Figure]) -> bool:
    return figure in proofs


def _read(text: str) -> list[_Mention]:
    """Return the figures of a normalised text, in reading order."""
    mentions: list[_Mention] = []
    position = 0
    while match := _NUMBER.search(text, position):
        mention = _read_quantity(text, match)
        mentions.append(mention)
        position = mention.end
    mentions.extend(_other_numerals(text))
    return sorted(mentions, key=lambda mention: mention.start)


def _other_numerals(text: str) -> list[_Mention]:
    """Return the numerals not written with 0-9, such as "½": none may go unchecked."""
    return [
        _Mention(at, at + 1, Figure("code", char))
        for at, char in enumerate(text)
        if char.isnumeric()
        and not char.isascii()
        and not char.isalpha()
        # The exponent of "m²" or "km³" is part of the unit.
        and not (char in "²³" and text[:at].endswith("m"))
    ]


def _read_quantity(text: str, match: re.Match) -> _Mention:
    """Read a number together with its sign, multiplier and unit."""
    start, end = match.span()
    value = _value_of(match[0])
    if value is None:
        return _Mention(start, end, Figure("code", match[0]))
    if start and _SIGN.match(text, start - 1):
        start, value = start - 1, -value

    multiplier = 1
    for pattern, factor in _MULTIPLIERS:
        if found := pattern.match(text, end):
            multiplier, end = factor, found.end()
            break
    value *= multiplier

    if found := _CURRENCY.match(text, end):
        currency, value = _currency_of(found, value)
        return _Mention(start, found.end(), Figure("money", value, currency))
    if found := _CURRENCY_BEFORE.search(text, max(0, start - 3), start):
        return _Mention(found.start(), end, Figure("money", value, _CURRENCIES[found[1]]))
    if found := _PERCENT.match(text, end):
        return _Mention(start, found.end(), Figure("percent", value))
    if found := _PER_MILLE.match(text, end):
        return _Mention(start, found.end(), Figure("permille", value))

    if _is_glued(text, match):
        return _code(text, match)
    return _Mention(start, end, Figure("number", value))


def _currency_of(found: re.Match, value: Decimal) -> tuple[str, Decimal]:
    if found["sign"]:
        return _CURRENCIES[found["sign"]], value
    word = found["word"].lower()
    if word.startswith("centime"):
        return "EUR", value / 100
    return _CURRENCIES.get(word[:3], "EUR"), value


def _is_glued(text: str, match: re.Match) -> bool:
    """Tell whether letters are stuck to the number, as in "P0" or "10k"."""
    start, end = match.span()
    return (start > 0 and text[start - 1].isalpha()) or (end < len(text) and text[end].isalpha())


def _code(text: str, match: re.Match) -> _Mention:
    """Keep the whole word around the number: only the same writing matches it."""
    start, end = match.span()
    while start and text[start - 1].isalnum():
        start -= 1
    while end < len(text) and text[end].isalnum():
        end += 1
    return _Mention(start, end, Figure("code", text[start:end]))


def _value_of(written: str) -> Decimal | None:
    """Return the value of a number written with digits, or None when it can be read two ways."""
    grouped = re.fullmatch(r"([0-9]{1,3}(?: [0-9]{3})+)(?:,([0-9]+))?", written) or re.fullmatch(
        r"([1-9][0-9]{0,2}(?:\.[0-9]{3})+)(?:,([0-9]+))?", written
    )
    if grouped:
        whole, decimals = grouped[1].replace(" ", "").replace(".", ""), grouped[2]
    else:
        plain = re.fullmatch(r"([0-9]+)(?:,([0-9]+))?", written)
        if not plain:
            return None
        whole, decimals = plain[1], plain[2]
        # "1,500" is 1.5 in French and 1500 in English.
        if decimals and len(decimals) == 3 and whole != "0":
            return None
    if len(whole) > 1 and whole.startswith("0"):
        return None
    return Decimal(f"{whole}.{decimals}" if decimals else whole)
