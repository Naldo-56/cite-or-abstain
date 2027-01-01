"""Read and check the question sets the assistant is measured on."""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pipeline.parse import parse_archive

HASH_PATH = Path(__file__).resolve().parents[1] / "questions" / "test.sha256"
PREFIXES = {"development": "D", "test": "T"}
COUNTS = {
    "development": {"answer": 15, "unrelated": 1, "close": 2, "false_assumption": 2},
    "test": {"answer": 30, "unrelated": 4, "close": 3, "false_assumption": 3},
}
MIN_DEPENDS_ON_CASE = 10  # over both sets together
# Two questions are nearly the same when this share of the meaningful words of both
# (words in common over words in either) is reached. At 0.6, two questions of three or
# four meaningful words that differ by one, SAS against SARL, stay distinct.
SAME_QUESTION = 0.6
# French words that say little about the subject, written without accents.
STOP_WORDS = frozenset(
    re.findall(
        "[a-z]+",
        """a ai as au aux avec avoir c ce ces cet cette combien comment d dans de des doit dois
    du elle en est et etre faire faut il ils j je l la le les leur lorsque m ma mais mes mon
    n ne nous on ont ou par pas peut peux pour pourquoi qu quand que quel quelle quelles
    quels qui quoi s sa sans se ses si son sont suis sur t ta te tes ton tu un une vos votre
    vous y""",
    )
)
EXPECTED = {
    "answer": ("answer",),
    "unrelated": ("abstain",),
    "close": ("abstain",),
    "false_assumption": ("correct", "abstain"),
}
BASE_KEYS = ("id", "type", "question", "expected")
KEYS = {
    "answer": ("sheet", "other_sheets", "depends_on_case", "passages", "facts"),
    "correct": ("sheet", "other_sheets", "passages", "facts"),
    "abstain": ("note",),
}


@dataclass(frozen=True)
class FrozenCheck:
    ok: bool
    message: str


@dataclass(frozen=True)
class Passage:
    sheet: str
    conditions: tuple[str, ...]
    quote: str


@dataclass(frozen=True)
class Question:
    id: str
    type: str
    question: str
    expected: str
    sheet: str | None = None
    other_sheets: tuple[str, ...] = ()
    depends_on_case: bool = False
    passages: tuple[Passage, ...] = ()
    facts: tuple[str, ...] = ()
    note: str | None = None


@dataclass(frozen=True)
class QuestionSet:
    set: str
    snapshot_sha256: str
    questions: tuple[Question, ...]
    # What was wrong with the keys and values of the file; validate() reports it.
    problems: tuple[str, ...] = ()


def load_questions(path: str | Path) -> QuestionSet:
    """Read one question file.

    Raise OSError, or ValueError if it is not a JSON object. Anything else that is
    wrong is kept in the result, so that validate() can name it all at once.
    """
    data = json.loads(Path(path).read_bytes().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("a question file holds one JSON object")  # noqa: TRY004
    problems: list[str] = []
    top = _Fields(data, "file", problems)
    top.check_keys(("set", "snapshot_sha256", "questions"))
    name = top.text("set")
    if name and name not in PREFIXES:
        problems.append(f"file: set must be development or test, not {name!r}")
    snapshot = top.text("snapshot_sha256")
    if snapshot and not re.fullmatch(r"[0-9a-f]{64}", snapshot):
        problems.append("file: snapshot_sha256 is not a SHA-256 in lower case")
    questions = tuple(
        _question(item, number, problems)
        for number, item in enumerate(top.items("questions"), start=1)
    )
    return QuestionSet(name, snapshot, questions, tuple(problems))


def validate(question_set: QuestionSet) -> list[str]:
    """Every problem of one set."""
    problems = list(question_set.problems)
    prefix = PREFIXES.get(question_set.set)
    for question in question_set.questions:
        if prefix and question.id and not re.fullmatch(prefix + r"\d{2}", question.id):
            problems.append(f"{question.id}: id must be {prefix} followed by two digits")
    for identifier, count in Counter(q.id for q in question_set.questions if q.id).items():
        if count > 1:
            problems.append(f"{identifier}: id used {count} times")
    same: dict[str, list[str]] = {}
    for question in question_set.questions:
        if question.question.strip():
            same.setdefault(_plain(question.question), []).append(question.id)
    problems.extend(
        f"{', '.join(identifiers)}: same question"
        for identifiers in same.values()
        if len(identifiers) > 1
    )
    counts = Counter(q.type for q in question_set.questions)
    for kind, wanted in COUNTS.get(question_set.set, {}).items():
        if counts[kind] != wanted:
            problems.append(
                f"{question_set.set} set: {counts[kind]} questions of type {kind}, not {wanted}"
            )
    return problems


def check_depends_on_case(first: QuestionSet, second: QuestionSet) -> list[str]:
    """Enough questions over both sets must depend on the asker's case."""
    found = sum(q.depends_on_case for q in (*first.questions, *second.questions))
    if found >= MIN_DEPENDS_ON_CASE:
        return []
    return [f"both sets: {found} questions depend on the case, at least {MIN_DEPENDS_ON_CASE}"]


def file_hash(path: str | Path) -> str:
    """SHA-256 of the exact bytes of a file."""
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_passages(question_set: QuestionSet, zip_path: str | Path) -> list[str]:
    """Check the snapshot, the sheets named, and that every quote is where it says.

    A quote must appear as it is, whole words, in one section of its sheet whose
    conditions are the passage's, no more and no fewer, in any order.
    """
    problems = []
    if file_hash(zip_path) != question_set.snapshot_sha256:
        problems.append("file: snapshot_sha256 is not the hash of the ZIP")
    sheets = {sheet.id: sheet for sheet in parse_archive(zip_path).sheets}
    for question in question_set.questions:
        named = tuple(filter(None, (question.sheet, *question.other_sheets)))
        problems.extend(
            f"{question.id}: sheet {sheet} is not read from the ZIP"
            for sheet in dict.fromkeys(named)
            if sheet not in sheets
        )
        for position, passage in enumerate(question.passages, start=1):
            where = f"{question.id} passage {position}"
            if passage.sheet not in named:
                problems.append(
                    f"{where}: sheet {passage.sheet} is neither sheet nor in other_sheets"
                )
            if passage.sheet not in sheets:
                problems.append(f"{where}: sheet {passage.sheet} is not read from the ZIP")
                continue
            quote = re.compile(rf"(?<!\w){re.escape(passage.quote)}(?!\w)")
            found = [s for s in sheets[passage.sheet].sections if quote.search(s.text)]
            wanted = sorted(passage.conditions)
            if not passage.quote or not found:
                problems.append(f"{where}: quote not found word for word in {passage.sheet}")
            elif all(sorted(section.conditions) != wanted for section in found):
                problems.append(f"{where}: quote found, but not under these conditions")
    return problems


def overlap(first: QuestionSet, second: QuestionSet) -> list[str]:
    """Questions, and expected sheets, that the two sets share.

    Questions are compared without case, accents, punctuation, common words or a final
    plural letter; see SAME_QUESTION for the threshold.
    """
    problems = []
    for one in first.questions:
        for two in second.questions:
            if _same_question(one.question, two.question):
                problems.append(f"{one.id}, {two.id}: same or nearly the same question")
    sheets = _expected_sheets(second)
    for sheet, identifiers in sorted(_expected_sheets(first).items()):
        if sheet in sheets:
            both = ", ".join((*identifiers, *sheets[sheet]))
            problems.append(f"sheet {sheet} is expected in both sets: {both}")
    return problems


def _same_question(one: str, two: str) -> bool:
    if not one.strip() or not two.strip():
        return False
    if _plain(one) == _plain(two):
        return True
    words, others = _meaningful(one), _meaningful(two)
    union = words | others
    return bool(union) and len(words & others) / len(union) >= SAME_QUESTION


def _meaningful(text: str) -> set[str]:
    words = (word for word in _plain(text).split() if word not in STOP_WORDS)
    return {word[:-1] if len(word) > 3 and word[-1] in "sx" else word for word in words}


def _expected_sheets(question_set: QuestionSet) -> dict[str, list[str]]:
    """For each sheet a set relies on, the questions that do."""
    found: dict[str, list[str]] = {}
    for question in question_set.questions:
        sheets = (question.sheet, *question.other_sheets, *(p.sheet for p in question.passages))
        for sheet in dict.fromkeys(filter(None, sheets)):
            found.setdefault(sheet, []).append(question.id)
    return found


def check_frozen(path: str | Path, hash_path: str | Path) -> FrozenCheck:
    """Compare the test file with the frozen hash. Either may not exist yet."""
    path, hash_path = Path(path), Path(hash_path)
    if not hash_path.exists():
        return FrozenCheck(True, f"test set not frozen: there is no {hash_path.name}")
    frozen = _read_hash(hash_path)
    if frozen is None:
        return FrozenCheck(False, f"{hash_path.name} is not one line in sha256sum format")
    if not path.exists():
        return FrozenCheck(
            True, f"test set frozen ({frozen}), file not published: nothing to compare"
        )
    found = file_hash(path)
    if found != frozen:
        return FrozenCheck(False, f"{path.name} differs from the frozen test set: {found}")
    return FrozenCheck(True, f"{path.name} matches the frozen hash")


def _read_hash(path: Path) -> str | None:
    match = re.fullmatch(rb"([0-9a-f]{64}) [ *][^\n]+\n?", path.read_bytes())
    return match[1].decode("ascii") if match else None


def check(development: Path, test: Path | None, zip_path: Path | None) -> tuple[list[str], str]:
    """Every problem of the given files, and the state of the frozen test set."""
    published = test if test else HASH_PATH.with_name("test.json")
    frozen = check_frozen(published, HASH_PATH)
    problems = [] if frozen.ok else [frozen.message]
    paths = {"development": development}
    # Until it is published, the test file is absent and only its hash can be named.
    if test and (test.exists() or not HASH_PATH.exists()):
        paths["test"] = test
    sets = {name: load_questions(path) for name, path in paths.items()}
    for name, loaded in sets.items():
        found = validate(loaded)
        if loaded.set != name:
            found.append(f"file: set must be {name} here")
        if zip_path:
            found += check_passages(loaded, zip_path)
        problems += [f"{paths[name].name}: {problem}" for problem in found]
    if "test" in sets:
        problems += check_depends_on_case(sets["development"], sets["test"])
        problems += overlap(sets["development"], sets["test"])
    return problems, frozen.message


def freeze(test: Path, development: Path, zip_path: Path) -> int:
    """Write the hash of the test set, never over a different one.

    Freezing cannot be undone, so every check of both sets has to pass first.
    """
    digest = file_hash(test)
    if HASH_PATH.exists() and _read_hash(HASH_PATH) != digest:
        print(f"error: {HASH_PATH} holds another hash and is not replaced", file=sys.stderr)
        return 1
    problems, _ = check(development, test, zip_path)
    if problems:
        print("\n".join(problems))
        print("not frozen")
        return 1
    if HASH_PATH.exists():
        print(f"already frozen: {digest}")
        return 0
    HASH_PATH.parent.mkdir(exist_ok=True)
    HASH_PATH.write_text(f"{digest}  {test.name}\n", encoding="utf-8")
    print(f"frozen: {digest}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.questions", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check", help="check the question files")
    checking.add_argument("development", type=Path, help="development set")
    checking.add_argument("--test", type=Path, help="test set")
    checking.add_argument("--zip", type=Path, help="sheets ZIP, to check the quotes")
    freezing = commands.add_parser("freeze", help="record the hash of the test set")
    freezing.add_argument("test", type=Path, help="test set")
    freezing.add_argument("--dev", type=Path, required=True, help="development set")
    freezing.add_argument("--zip", type=Path, required=True, help="sheets ZIP")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            return freeze(args.test, args.dev, args.zip)
        problems, state = check(args.development, args.test, args.zip)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(state)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems" if problems else "no problems")
    return 1 if problems else 0


def _plain(text: str) -> str:
    """The text without case, accents or punctuation."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", letters))


class _Fields:
    """Read the values of one JSON object, noting what is wrong with them."""

    def __init__(self, data: object, where: str, problems: list[str]):
        self.where = where
        self.problems = problems
        self.data = data if isinstance(data, dict) else {}
        if not isinstance(data, dict):
            problems.append(f"{where}: not a JSON object")

    def check_keys(self, keys: tuple[str, ...]) -> None:
        self.problems.extend(f"{self.where}: missing key {k}" for k in keys if k not in self.data)
        self.problems.extend(f"{self.where}: unknown key {k}" for k in self.data if k not in keys)

    def _wrong(self, key: str, what: str) -> None:
        # A missing key is already reported by check_keys.
        if key in self.data:
            self.problems.append(f"{self.where}: {key} {what}")

    def text(self, key: str) -> str:
        value = self.data.get(key)
        if isinstance(value, str) and value.strip():
            return value
        self._wrong(key, "must be a non-empty string")
        return ""

    def flag(self, key: str) -> bool:
        value = self.data.get(key)
        if isinstance(value, bool):
            return value
        self._wrong(key, "must be true or false")
        return False

    def items(self, key: str, empty_allowed: bool = False) -> list:
        value = self.data.get(key)
        if isinstance(value, list) and (value or empty_allowed):
            return value
        self._wrong(key, "must be a list" if empty_allowed else "must be a non-empty list")
        return []

    def texts(self, key: str, empty_allowed: bool = False) -> tuple[str, ...]:
        values = self.items(key, empty_allowed)
        if all(isinstance(value, str) and value.strip() for value in values):
            return tuple(values)
        self._wrong(key, "must hold only non-empty strings")
        return ()


def _question(item: object, number: int, problems: list[str]) -> Question:
    identifier = item.get("id") if isinstance(item, dict) else None
    where = identifier if isinstance(identifier, str) and identifier else f"question {number}"
    fields = _Fields(item, where, problems)
    if not isinstance(item, dict):
        return Question("", "", "", "")
    kind = fields.text("type")
    expected = fields.text("expected")
    allowed = EXPECTED.get(kind)
    if kind and not allowed:
        problems.append(f"{where}: unknown type {kind!r}")
    if allowed and expected and expected not in allowed:
        problems.append(f"{where}: type {kind} expects {' or '.join(allowed)}, not {expected!r}")
    # Which other keys belong here is only known once type and expected agree.
    if allowed and (expected in allowed or len(allowed) == 1):
        keys = KEYS[expected if expected in allowed else allowed[0]]
        fields.check_keys(BASE_KEYS + keys)
    else:
        keys = ()
        problems.extend(f"{where}: missing key {k}" for k in BASE_KEYS if k not in item)
    values: dict = {}
    if "sheet" in keys:
        values["sheet"] = fields.text("sheet") or None
        values["passages"] = tuple(
            _passage(passage, f"{where} passage {position}", problems)
            for position, passage in enumerate(fields.items("passages"), start=1)
        )
        values["facts"] = fields.texts("facts")
    if "other_sheets" in keys:
        values["other_sheets"] = fields.texts("other_sheets", empty_allowed=True)
    if "depends_on_case" in keys:
        values["depends_on_case"] = fields.flag("depends_on_case")
    if "note" in keys:
        values["note"] = fields.text("note") or None
    return Question(fields.text("id"), kind, fields.text("question"), expected, **values)


def _passage(item: object, where: str, problems: list[str]) -> Passage:
    fields = _Fields(item, where, problems)
    if not isinstance(item, dict):
        return Passage("", (), "")
    fields.check_keys(("sheet", "conditions", "quote"))
    return Passage(
        fields.text("sheet"),
        fields.texts("conditions", empty_allowed=True),
        fields.text("quote"),
    )


if __name__ == "__main__":
    sys.exit(main())
