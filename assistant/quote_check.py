"""Check that a quote appears word for word in the passage it is attributed to."""

import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import Enum

from assistant.normalise import normalise, normalise_with_spans

MINIMUM_WORDS = 3

_HYPHENS = "-\u2010\u2011"
_NUMBER_JOINERS = ".,/:"
_MINUS_SIGNS = "-\u2212+"
_DIGIT_GROUP_SPACE = re.compile(r"(?<=[0-9]) (?=[0-9]{3}(?![0-9]))")


class QuoteReason(Enum):
    OK = "ok"
    UNKNOWN_PASSAGE = "unknown_passage"
    EMPTY_QUOTE = "empty_quote"
    TOO_SHORT = "too_short"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class QuoteResult:
    ok: bool
    reason: QuoteReason


def check_quote(quote: str, passage_number: int, passages: Sequence[str]) -> QuoteResult:
    """Check a quote against one passage. Passages are numbered from 1."""
    reason = _reason(quote, passage_number, passages)
    return QuoteResult(reason is QuoteReason.OK, reason)


def find_quote(quote: str, passage: str) -> tuple[int, int] | None:
    """Return where the quote first stands in the original passage, to highlight it."""
    wanted = normalise(quote)
    if not wanted:
        return None
    text, spans = normalise_with_spans(passage)
    start = next(_occurrences(wanted, text), None)
    if start is None:
        return None
    return spans[start][0], spans[start + len(wanted) - 1][1]


def _reason(quote: str, passage_number: int, passages: Sequence[str]) -> QuoteReason:
    # bool is a subclass of int: True must not stand for passage 1.
    if type(passage_number) is not int or not 1 <= passage_number <= len(passages):
        return QuoteReason.UNKNOWN_PASSAGE
    wanted = normalise(quote)
    if not wanted:
        return QuoteReason.EMPTY_QUOTE
    if _count_words(wanted) < MINIMUM_WORDS:
        return QuoteReason.TOO_SHORT
    if next(_occurrences(wanted, normalise(passages[passage_number - 1])), None) is None:
        return QuoteReason.NOT_FOUND
    return QuoteReason.OK


def _count_words(text: str) -> int:
    # "2 100 000" is one number, not three words.
    tokens = _DIGIT_GROUP_SPACE.sub("", text).split()
    return sum(any(char.isalnum() for char in token) for token in tokens)


def _occurrences(wanted: str, text: str) -> Iterator[int]:
    """Yield where the wanted text stands in the text as whole words."""
    start = text.find(wanted)
    while start != -1:
        end = start + len(wanted)
        if not _cuts_a_word(text, start) and not _cuts_a_word(text, end):
            yield start
        start = text.find(wanted, start + 1)


def _cuts_a_word(text: str, at: int) -> bool:
    """Tell whether a quote starting or ending at this position would split a word or number."""
    if at <= 0 or at >= len(text):
        return False
    before, after = text[at - 1], text[at]
    before_that = text[at - 2] if at >= 2 else " "
    after_that = text[at + 1] if at + 1 < len(text) else " "

    if unicodedata.combining(after) or (before.isalnum() and after.isalnum()):
        return True
    if after in _HYPHENS and before.isalnum() and after_that.isalnum():
        return True
    if before in _HYPHENS and before_that.isalnum() and after.isalnum():
        return True
    if after in _NUMBER_JOINERS and before.isdigit() and after_that.isdigit():
        return True
    if before in _NUMBER_JOINERS and before_that.isdigit() and after.isdigit():
        return True
    # "doesn't" may not be cut before the apostrophe; "l'aide" may be quoted from "aide".
    if after == "'" and before.isalnum() and after_that.isalnum():
        return True
    # A sign belongs to its number.
    if before in _MINUS_SIGNS and after.isdigit() and not before_that.isalnum():
        return True
    return _splits_digit_groups(text, at)


def _splits_digit_groups(text: str, at: int) -> bool:
    """Tell whether the position is next to the space inside a number such as "2 100"."""
    for space in (at, at - 1):
        if 0 <= space < len(text) and text[space] == " ":
            left = re.search(r"(?<![0-9])[0-9]{1,3}(?: [0-9]{3})*$", text[:space])
            if left and re.match(r"[0-9]{3}(?![0-9])", text[space + 1 :]):
                return True
    return False
