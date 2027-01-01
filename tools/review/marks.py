"""Read the marks back, strictly, and give each one to the systems it is about."""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from tools.review.build import FORMAT_VERSION, ReviewError
from tools.runs import SYSTEMS

_MARKS_KEYS = {"format_version", "review_id", "step", "answers", "quotes", "saved_at"}
_KEY_KEYS = {
    "format_version",
    "review_id",
    "questions_sha256",
    "runs",
    "questions",
    "answers",
    "no_answer",
    "quotes",
}


class Verdict(Enum):
    """What became of one question with one system."""

    CORRECT = "correct"
    PARTIAL = "partial"
    WRONG = "wrong"
    ABSTAINED = "abstained"
    ERROR = "error"  # technical, never marked


class Support(Enum):
    SUPPORTS = "supports"
    PARTIAL = "partial"
    NO = "no"


# An answer cannot be marked "error": that is only what a run says of itself.
_ALLOWED = {
    "answers": {v.value for v in Verdict if v is not Verdict.ERROR},
    "quotes": {s.value for s in Support},
}
_NO_ANSWER = {"abstention": Verdict.ABSTAINED, "error": Verdict.ERROR}


@dataclass(frozen=True)
class QuoteMark:
    statement: int  # position in the statements of the saved run, from 0
    support: Support
    note: str


@dataclass(frozen=True)
class Resolved:
    system: str
    question: str
    verdict: Verdict
    note: str
    quotes: tuple[QuoteMark, ...]


@dataclass(frozen=True)
class Progress:
    answers: tuple[int, int]  # marked, to mark
    quotes: tuple[int, int]
    missing_answers: tuple[str, ...]  # the question id of each
    missing_quotes: tuple[str, ...]
    locked: bool

    @property
    def complete(self) -> bool:
        return self.locked and not self.missing_answers and not self.missing_quotes


def read_json(path: Path) -> object:
    def unique(pairs: Sequence[tuple[str, object]]) -> dict:
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ReviewError(f"{path.name}: a key is repeated")
        return data

    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise ReviewError(f"{path.name}: not valid JSON") from None


def progress(marks: object, key: object) -> Progress:
    """How far the marking is. Refuse marks that do not belong to the key."""
    _check_key(key)
    _check_marks(marks, key)
    found = {}
    for kind in ("answers", "quotes"):
        done = {i for i, entry in marks[kind].items() if entry["mark"] is not None}
        missing = sorted(key[kind][i]["question"] for i in key[kind] if i not in done)
        found[kind] = ((len(done), len(key[kind])), tuple(missing))
    locked = marks["step"] == 2
    if locked and found["answers"][1]:
        raise ReviewError("the marks are locked but some answers are not marked")
    return Progress(
        found["answers"][0],
        found["quotes"][0],
        found["answers"][1],
        found["quotes"][1],
        locked,
    )


def resolve(marks: object, key: object) -> tuple[Resolved, ...]:
    """Every system on every question, in the order of the questions. Marks must be complete."""
    if not progress(marks, key).complete:
        raise ReviewError("the marks are not complete")
    quotes: dict[tuple[str, str], list[QuoteMark]] = {}
    for identifier, item in key["quotes"].items():
        entry = marks["quotes"][identifier]
        for use in item["shown_by"]:
            mark = QuoteMark(use["statement"], Support(entry["mark"]), entry["note"])
            quotes.setdefault((use["system"], item["question"]), []).append(mark)
    verdicts = {}
    for identifier, card in key["answers"].items():
        entry = marks["answers"][identifier]
        for system in card["systems"]:
            verdicts[system, card["question"]] = (Verdict(entry["mark"]), entry["note"])
    for one in key["no_answer"]:
        verdicts[one["system"], one["question"]] = (_NO_ANSWER[one["kind"]], "")
    return tuple(
        Resolved(
            system,
            question,
            *verdicts[system, question],
            tuple(sorted(quotes.get((system, question), ()), key=lambda q: q.statement)),
        )
        for question in key["questions"]
        for system in SYSTEMS
    )


def _check_marks(marks: object, key: dict) -> None:
    if not isinstance(marks, dict) or marks.keys() != _MARKS_KEYS:
        raise ReviewError("this is not a marks file")
    # Exact types: true is equal to 1.
    if type(marks["format_version"]) is not int or marks["format_version"] != FORMAT_VERSION:
        raise ReviewError("unknown format version of the marks")
    if marks["review_id"] != key["review_id"]:
        raise ReviewError("these marks belong to another review")
    if type(marks["step"]) is not int or marks["step"] not in (1, 2):
        raise ReviewError("the step of the marks is neither 1 nor 2")
    if not isinstance(marks["saved_at"], str):
        raise ReviewError("saved_at is not a text")
    for kind, allowed in _ALLOWED.items():
        if not isinstance(marks[kind], dict):
            raise ReviewError(f"{kind} of the marks is not an object")
        for identifier, entry in marks[kind].items():
            if identifier not in key[kind]:
                raise ReviewError(f"unknown id in {kind}: {identifier!r}")
            if (
                not isinstance(entry, dict)
                or entry.keys() != {"mark", "note"}
                or not isinstance(entry["note"], str)
                or not (entry["mark"] is None or entry["mark"] in tuple(allowed))
            ):
                raise ReviewError(f"value not allowed in {kind}: {identifier}")
    if marks["step"] == 1 and marks["quotes"]:
        raise ReviewError("quotes are marked before the answers are locked")


def _check_key(key: object) -> None:
    """Refuse a key that does not account for every system on every question, once."""
    # The messages say nothing of what is in the key: the marker may read them.
    wrong = ReviewError("this is not a key file, or it is damaged")
    if not isinstance(key, dict) or key.keys() != _KEY_KEYS:
        raise wrong
    if key["format_version"] != FORMAT_VERSION:
        raise wrong
    try:
        seen = Counter((one["system"], one["question"]) for one in key["no_answer"])
        seen.update(
            (system, card["question"])
            for card in key["answers"].values()
            for system in card["systems"]
        )
        if seen != Counter((s, q) for s in SYSTEMS for q in key["questions"]):
            raise wrong
        if any(one["kind"] not in _NO_ANSWER for one in key["no_answer"]):
            raise wrong
        for item in key["quotes"].values():
            for use in item["shown_by"]:
                if (use["system"], item["question"]) not in seen or type(
                    use["statement"]
                ) is not int:
                    raise wrong
    except (KeyError, TypeError, AttributeError):
        raise wrong from None
