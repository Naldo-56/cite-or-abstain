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

_DURATION = re.compile(
    r"(?: (?:seule?|pleine?|entière?|premiers?|premières?|derniers?|dernières?|prochaine?s?))?"
    r" ?(?P<unit>ans?|années?|mois|semaines?|jours?|heures?|h|minutes?|secondes?"
    r"|trimestres?|semestres?)\b(?: (?P<quality>ouvrés?|ouvrables?|francs?|calendaires?)\b)?",
    re.IGNORECASE,
)
_DURATION_NAMES = {"ans": "an", "année": "an", "années": "an", "h": "heure", "mois": "mois"}
_MEASURE = re.compile(
    r" ?(?P<unit>km/h|km²|km2|km|m²|m2|m³|m3|cm|mm|m|kg|g|kVA|kWh|kW|MW"
    r"|(?i:tonnes?|litres?|mètres? carrés?|mètres?|kilomètres?|hectares?|chevaux|points?))"
    r"(?![^\W_]|')"
)
_MEASURE_NAMES = {
    "km2": "km²",
    "m2": "m²",
    "m3": "m³",
    "mètre carré": "m²",
    "mètre": "m",
    "kilomètre": "km",
    "chevaux": "cheval",
}
_AND_A_HALF = re.compile(r" et demie?\b", re.IGNORECASE)

_UNITS = {
    word: value
    for value, word in enumerate(
        (
            "zéro",
            "un",
            "deux",
            "trois",
            "quatre",
            "cinq",
            "six",
            "sept",
            "huit",
            "neuf",
            "dix",
            "onze",
            "douze",
            "treize",
            "quatorze",
            "quinze",
            "seize",
        )
    )
} | {"une": 1}
_TENS = {
    "vingt": 20,
    "trente": 30,
    "quarante": 40,
    "cinquante": 50,
    "soixante": 60,
    "septante": 70,
    "huitante": 80,
    "octante": 80,
    "nonante": 90,
}
# Words that can make a figure, joined by spaces or hyphens.
_WORD_RUN = re.compile(r"[^\W\d_]+(?:[ -][^\W\d_]+)*")
_PLURAL_NEXT = re.compile(r" [^\W\d_]+[sx]\b")
# What may join two numbers sharing one unit, as in "de 2 à 3 mois".
_RANGE = re.compile(r" (?:à|a|ou|au) | ?[-\u2013] ?", re.IGNORECASE)
_BEFORE_AND_RANGE = re.compile(r"\b(?:entre|de|les) $", re.IGNORECASE)

_ORDINAL = re.compile(r"(?:er|re|ère|e|ème|eme|nd|nde)s?(?![^\W\d_])")
# A reference is a name made of digits: an article, a form, a telephone number.
_ITEM = (
    r"(?:[LRDA]\*?\.? ?)?[0-9]+(?:er\b)?(?:[.\-\u2011][0-9]+)*(?:[-\u2011][A-Z][A-Z0-9]*\b)*"
    r"(?:\*[0-9]+)?(?: (?:bis|ter|quater)\b)?(?![^\W_]| ?[%€]|[.,][0-9])"
)
_KEYWORD = re.compile(
    r"(?<!\w)(?i:(?P<form>cerfa|formulaires?|numéro|n[°º])(?: ?n[°º])?|(?P<article>articles?|art\.)) ?"
    rf"(?={_ITEM})"
)
_FIRST_ITEM = re.compile(_ITEM)
_NEXT_ITEM = re.compile(rf"(?:, | et | ou | à )(?P<item>{_ITEM})")
_BARE_REFERENCES = re.compile(
    r"(?<![\w.])(?:[LRD]\*?\. ?[0-9]+(?:[-\u2011][0-9]+)*|[LRD]\*?[0-9]+(?:[-\u2011][0-9]+)+"
    r"|[0-9]+(?:-[0-9]+)*(?:-[A-Z][A-Z0-9]*)+"
    r"|0[1-9](?: [0-9]{2}){4}|0 [89][0-9]{2}(?: [0-9]{3}){2})(?![\w])"
)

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
    for reader in (_read_references, _read_dates, _read_times):
        found = reader(text)
        mentions.extend(found)
        for mention in found:
            hidden = "\0" * (mention.end - mention.start)
            text = text[: mention.start] + hidden + text[mention.end :]
    mentions.extend(_read_quantities(text))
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


def _read_references(text: str) -> list[_Mention]:
    mentions: list[_Mention] = []
    for keyword in _KEYWORD.finditer(text):
        family = "article" if keyword["article"] else "form"
        item = _FIRST_ITEM.match(text, keyword.end())
        mentions.append(_reference(item[0], item.span(), family))
        # Only a plural announces a list: "les articles 50 et 51".
        plural = keyword[0].rstrip().lower().endswith("s")
        while plural and (item := _NEXT_ITEM.match(text, mentions[-1].end)):
            mentions.append(_reference(item["item"], item.span("item"), family))
    for match in _BARE_REFERENCES.finditer(text):
        if not any(match.start() < other.end and other.start < match.end() for other in mentions):
            mentions.append(_reference(match[0], match.span(), ""))
    return mentions


def _reference(written: str, span: tuple[int, int], family: str) -> _Mention:
    name = re.sub(r"^([LRDA]\*?)\.? ?", r"\1", written).replace("\u2011", "-")
    name = re.sub(r"(?<=[0-9])er\b", "", name)
    # "L123-4" names itself; "50" may be an article or a form.
    if re.search(r"[A-Z]", name):
        family = ""
    return _Mention(*span, Figure("reference", name, family))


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


@dataclass
class _Quantity:
    """A number being read: its unit may still come from the number after it."""

    start: int
    end: int
    count: Decimal
    multiplier: Decimal = Decimal(1)
    kind: str = "number"
    unit: str = ""
    word: str = ""
    code: str = ""

    def figure(self) -> Figure:
        if self.code:
            return Figure("code", self.code)
        if self.kind == "date":
            return Figure("date", (None, None, int(self.count)))
        return Figure(self.kind, self.count * self.multiplier, self.unit)


def _read_quantities(text: str) -> list[_Mention]:
    numbers = [(match.start(), match) for match in _NUMBER.finditer(text)]
    numbers += [(start, (start, end, value)) for start, end, value in _number_words(text)]
    quantities: list[_Quantity] = []
    for start, number in sorted(numbers, key=lambda item: item[0]):
        if quantities and start < quantities[-1].end:
            continue
        if isinstance(number, re.Match):
            quantities.append(_read_digits(text, number))
        else:
            start, end, value = number
            quantity = _Quantity(start, end, Decimal(value), word=text[start:end].lower())
            quantities.append(_read_suffix(text, quantity))
    _share_units(text, quantities)
    return [
        _Mention(quantity.start, quantity.end, quantity.figure())
        for quantity in _join_compounds(text, quantities)
        if not _is_only_a_word(text, quantity)
    ]


def _is_only_a_word(text: str, quantity: _Quantity) -> bool:
    """Tell whether a number word is used as something else: "un" article, "neuf" meaning new."""
    if quantity.kind != "number" or quantity.multiplier != 1:
        return False
    if quantity.word in ("un", "une"):
        return True
    return quantity.word == "neuf" and not _PLURAL_NEXT.match(text, quantity.end)


def _number_words(text: str) -> list[tuple[int, int, int]]:
    """Find the numbers written in words, with their place and value."""
    found: list[tuple[int, int, int]] = []
    for run in _WORD_RUN.finditer(text):
        words = list(re.finditer(r"[^\W\d_]+", run[0]))
        names = [word[0].lower() for word in words]
        index = 0
        while index < len(names):
            value, after = _thousands(names, index)
            if after == index:
                index += 1
                continue
            start, end = words[index].start(), words[after - 1].end()
            found.append((run.start() + start, run.start() + end, value))
            index = after
    return found


def _word(names: list[str], index: int) -> str:
    return names[index] if index < len(names) else ""


# Each reader returns the value and the index of the first word left unread.
def _thousands(names: list[str], index: int) -> tuple[int, int]:
    value, after = _hundreds(names, index)
    if _word(names, after) != "mille":
        return value, after
    rest, end = _hundreds(names, after + 1)
    return (value if after > index else 1) * 1000 + rest, end


def _hundreds(names: list[str], index: int) -> tuple[int, int]:
    first, second = _word(names, index), _word(names, index + 1)
    if 2 <= _UNITS.get(first, 0) <= 9 and second in ("cent", "cents"):
        value, after = _UNITS[first] * 100, index + 2
    elif first in ("cent", "cents"):
        value, after = 100, index + 1
    else:
        return _tens(names, index)
    rest, end = _tens(names, after)
    return value + rest, end


def _tens(names: list[str], index: int) -> tuple[int, int]:
    first, second = _word(names, index), _word(names, index + 1)
    if first == "quatre" and second in ("vingt", "vingts"):
        rest, end = _below_twenty(names, index + 2)
        return 80 + rest, end
    if first not in _TENS:
        return _below_twenty(names, index)
    tens = _TENS[first]
    third = _word(names, index + 2)
    if second == "et" and third in ("un", "une"):
        return tens + 1, index + 3
    if first == "soixante":
        if second == "et" and third == "onze":
            return 71, index + 3
        rest, end = _below_twenty(names, index + 1)
        return tens + rest, end
    if 2 <= _UNITS.get(second, 0) <= 9:
        return tens + _UNITS[second], index + 2
    return tens, index + 1


def _below_twenty(names: list[str], index: int) -> tuple[int, int]:
    first, second = _word(names, index), _word(names, index + 1)
    if first == "dix" and 7 <= _UNITS.get(second, 0) <= 9:
        return 10 + _UNITS[second], index + 2
    if first in _UNITS:
        return _UNITS[first], index + 1
    return 0, index


def _read_digits(text: str, match: re.Match) -> _Quantity:
    """Read a number written with digits, with its sign, multiplier and unit."""
    start, end = match.span()
    value = _value_of(match[0])
    if value is None:
        return _Quantity(start, end, Decimal(0), code=match[0])
    if start and _SIGN.match(text, start - 1):
        start, value = start - 1, -value
    quantity = _read_suffix(text, _Quantity(start, end, value))
    if quantity.kind != "number" or quantity.multiplier != 1:
        return quantity
    if _is_glued(text, match):
        code = _code(text, match)
        return _Quantity(code.start, code.end, Decimal(0), code=code.figure.value)
    if start == match.start() and re.fullmatch(r"(?:19|20)[0-9]{2}", match[0]):
        if _is_year(text, match):
            quantity.kind, quantity.count = "date", value
        else:
            quantity.unit = _YEAR_LIKE
    return quantity


def _read_suffix(text: str, quantity: _Quantity) -> _Quantity:
    """Read what follows a number: multiplier, unit and "et demi"."""
    for pattern, factor in _MULTIPLIERS:
        if found := pattern.match(text, quantity.end):
            quantity.multiplier, quantity.end = Decimal(factor), found.end()
            break
    _read_half(text, quantity)
    _read_unit(text, quantity)
    _read_half(text, quantity)
    return quantity


def _read_half(text: str, quantity: _Quantity) -> None:
    if found := _AND_A_HALF.match(text, quantity.end):
        quantity.count += Decimal("0.5")
        quantity.end = found.end()


def _read_unit(text: str, quantity: _Quantity) -> None:
    end = quantity.end
    if found := _ORDINAL.match(text, end):
        quantity.kind, quantity.end = "ordinal", found.end()
    elif found := _CURRENCY.match(text, end):
        currency, quantity.multiplier = _currency_of(found, quantity.multiplier)
        quantity.kind, quantity.unit, quantity.end = "money", currency, found.end()
    elif found := _CURRENCY_BEFORE.search(text, max(0, quantity.start - 3), quantity.start):
        quantity.kind, quantity.unit, quantity.start = "money", _CURRENCIES[found[1]], found.start()
    elif found := _PERCENT.match(text, end):
        quantity.kind, quantity.end = "percent", found.end()
    elif found := _PER_MILLE.match(text, end):
        quantity.kind, quantity.end = "permille", found.end()
    elif found := _DURATION.match(text, end):
        name = found["unit"].lower()
        name = _DURATION_NAMES.get(name, name.removesuffix("s"))
        if quality := found["quality"]:
            name += " " + quality.lower().removesuffix("s")
        quantity.kind, quantity.unit, quantity.end = "duration", name, found.end()
    elif found := _MEASURE.match(text, end):
        name = found["unit"]
        if len(name) > 3:
            name = name.lower().replace("s ", " ").removesuffix("s")
        name = _MEASURE_NAMES.get(name, name)
        quantity.kind, quantity.unit, quantity.end = "measure", name, found.end()


def _share_units(text: str, quantities: list[_Quantity]) -> None:
    """Give a bare number the unit it shares with the next one: "de 2 à 3 mois"."""
    shared: set[int] = set()
    for index in range(len(quantities) - 2, -1, -1):
        first, second = quantities[index], quantities[index + 1]
        if first.code or second.code or first.kind != "number":
            continue
        if second.kind == "date" or (second.kind == "number" and second.multiplier == 1):
            continue
        if first.unit == _YEAR_LIKE and second.kind != "money":
            continue
        gap = text[first.end : second.start]
        if not (
            _RANGE.fullmatch(gap)
            or (gap == " et " and _BEFORE_AND_RANGE.search(text, 0, first.start))
            or (gap == ", " and index + 1 in shared)
        ):
            continue
        if first.multiplier == 1 and second.multiplier != 1:
            # "de 5 à 10 k€" shares the thousands, "de 800 000 à 1 million d'euros" does not.
            if first.count < second.count:
                first.multiplier = second.multiplier
            elif first.count < 1000:
                continue
        first.kind, first.unit = second.kind, second.unit
        shared.add(index)


def _join_compounds(text: str, quantities: list[_Quantity]) -> list[_Quantity]:
    """Add up numbers such as "2 millions 500 000 euros"."""
    joined: list[_Quantity] = []
    for quantity in quantities:
        last = joined[-1] if joined else None
        if (
            last
            and last.kind == "number"
            and not (last.code or quantity.code)
            and text[last.end : quantity.start] == " "
            and last.multiplier > quantity.count * quantity.multiplier
        ):
            quantity.count += last.count * last.multiplier / quantity.multiplier
            quantity.start = last.start
            joined.pop()
        joined.append(quantity)
    return joined


def _currency_of(found: re.Match, value: Decimal) -> tuple[str, Decimal]:
    """Return the currency and the factor to apply to the number."""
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
