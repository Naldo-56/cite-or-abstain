"""Check that every figure of a statement is written in the quote that supports it.

Figures are read from French text. Two figures match when they have the same value
and the same kind and unit, however each one is written. A writing that could be
read in two ways is only matched by the same writing, so that doubt refuses.
"""

import datetime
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

_MONTH_NAMES = (
    ("janvier",),
    ("février", "fevrier"),
    ("mars",),
    ("avril",),
    ("mai",),
    ("juin",),
    ("juillet",),
    ("août", "aout"),
    ("septembre",),
    ("octobre",),
    ("novembre",),
    ("décembre", "decembre"),
)
_MONTHS = {name: number for number, names in enumerate(_MONTH_NAMES, 1) for name in names}
_MONTH = rf"(?:{'|'.join(_MONTHS)})\b"
_DAY = r"(?<![0-9.,])(?:1er|premier|[0-9]{1,2}\b)"
# A number followed by a unit is not a year.
_YEAR = r"(?:19|20)[0-9]{2}(?![0-9]|[.,][0-9]| ?[%€$£]| (?:euros?|eur)\b)"
_WRITTEN_DATE = re.compile(
    rf"(?:(?P<first>{_DAY}) au )?(?:(?P<day>{_DAY}) )?\b(?P<month>{_MONTH})"
    rf"(?: (?P<year>{_YEAR}))?",
    re.IGNORECASE,
)
_NUMERIC_DATES = (
    re.compile(r"(?<![0-9])(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})(?![0-9])"),
    re.compile(
        r"(?<![0-9.,/])(?P<day>[0-9]{1,2})(?P<sep>[/.])(?P<month>[0-9]{1,2})(?P=sep)"
        r"(?P<year>[0-9]{4}|[0-9]{2})(?![0-9]|[/.][0-9])"
    ),
    re.compile(r"(?<![0-9.,/])(?P<day>[0-9]{2})/(?P<month>[0-9]{2})(?![0-9/])"),
)
_FRACTION = re.compile(r"(?<![0-9/])(?!(?:19|20)[0-9]{2}/)[0-9]+/[0-9]+(?![0-9/])")
_TIME = re.compile(
    r"(?<![0-9.,])(?P<hour>[0-9]{1,2})(?::| ?h ?| heures? )(?P<minute>[0-9]{2})(?![0-9]| [0-9]{3})"
)
# After these words, or before the end of a clause, a number from 1900 to 2099 is a year.
_YEAR_CUE = re.compile(
    r"(?:\b(?:en|année|depuis|avant|après|dès|fin|début|courant|millésime|exercice)|[0-9]{4} ?[-/]) ?$",
    re.IGNORECASE,
)
# The mark of a number that looks like a year without being read as one.
_YEAR_LIKE = "four digits"
_CLAUSE_END = re.compile(r"$|[.,;:!?)\]\"]| ?[-\u2013/] ?(?:19|20)[0-9]{2}\b| (?:et|ou) ")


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
    if figure in proofs:
        return True
    if figure.kind == "date":
        # A fuller date proves a vaguer one, never the reverse.
        day, month, year = figure.value
        if day is None and month is None and Figure("number", Decimal(year), _YEAR_LIKE) in proofs:
            return True
        return any(
            proof.kind == "date"
            and all(part is None or part == other for part, other in zip(figure.value, proof.value))
            for proof in proofs
        )
    if figure.kind != "number":
        return False
    # "2027" may be a year here and follow another word in the quote.
    if figure.unit == _YEAR_LIKE and Figure("date", (None, None, figure.value)) in proofs:
        return True
    return any(Figure("number", figure.value, unit) in proofs for unit in ("", _YEAR_LIKE))


def _read(text: str) -> list[_Mention]:
    """Return the figures of a normalised text, in reading order."""
    mentions: list[_Mention] = []
    # What is read as a date or a time is hidden from the later readings.
    for reader in (_read_dates, _read_times):
        found = reader(text)
        mentions.extend(found)
        for mention in found:
            hidden = "\0" * (mention.end - mention.start)
            text = text[: mention.start] + hidden + text[mention.end :]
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


def _read_dates(text: str) -> list[_Mention]:
    mentions: list[_Mention] = []
    for pattern in _NUMERIC_DATES:
        for match in pattern.finditer(text):
            parts = match.groupdict()
            year = parts.get("year")
            mention = _date(match, parts["day"], parts["month"], year, match.span())
            if not any(
                other.start < mention.end and mention.start < other.end for other in mentions
            ):
                mentions.append(mention)
    for match in _WRITTEN_DATE.finditer(text):
        month, year = _MONTHS[match["month"].lower()], match["year"]
        start = match.start()
        if first := match["first"]:
            # "du 1er au 31 janvier": the first day shares the month and the year.
            mentions.append(_date(match, first, month, year, match.span("first")))
            start = match.start("day") if match["day"] else match.start("month")
        mentions.append(_date(match, match["day"], month, year, (start, match.end())))
    return mentions


def _date(
    match: re.Match, day: str | None, month: str | int, year: str | None, span: tuple[int, int]
) -> _Mention:
    """Read a date. One that does not exist, or has a two-digit year, only matches itself."""
    if day is not None:
        day = 1 if day.lower() in ("1er", "premier") else int(day)
    month = int(month)
    if year is not None:
        year = int(year) if len(year) == 4 else -1
    try:
        # 2000 is a leap year: 29 February without a year is a date.
        datetime.date(2000 if year is None else year, month, 1 if day is None else day)
    except ValueError:
        return _Mention(*span, Figure("code", match[0]))
    return _Mention(*span, Figure("date", (day, month, year)))


def _read_times(text: str) -> list[_Mention]:
    mentions = [
        _Mention(*match.span(), Figure("code", match[0])) for match in _FRACTION.finditer(text)
    ]
    for match in _TIME.finditer(text):
        hour, minute = int(match["hour"]), int(match["minute"])
        if hour > 24 or minute > 59:
            figure = Figure("code", match[0])
        elif minute:
            figure = Figure("time", (hour, minute))
        else:
            # "14h00" says the same as "14 heures".
            figure = Figure("duration", Decimal(hour), "heure")
        mentions.append(_Mention(*match.span(), figure))
    return mentions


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
    if not re.fullmatch(r"(?:19|20)[0-9]{2}", match[0]) or start != match.start():
        return _Mention(start, end, Figure("number", value))
    if _is_year(text, match):
        return _Mention(start, end, Figure("date", (None, None, int(value))))
    return _Mention(start, end, Figure("number", value, _YEAR_LIKE))


def _currency_of(found: re.Match, value: Decimal) -> tuple[str, Decimal]:
    if found["sign"]:
        return _CURRENCIES[found["sign"]], value
    word = found["word"].lower()
    if word.startswith("centime"):
        return "EUR", value / 100
    return _CURRENCIES.get(word[:3], "EUR"), value


def _is_year(text: str, match: re.Match) -> bool:
    before = text[max(0, match.start() - 12) : match.start()]
    return bool(_YEAR_CUE.search(before) or _CLAUSE_END.match(text, match.end()))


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
