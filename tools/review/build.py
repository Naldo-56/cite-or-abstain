"""Make the page on which answers are marked blind, and the key that says who wrote them."""

import base64
import hashlib
import json
import os
import secrets
from collections.abc import Sequence
from pathlib import Path

from assistant.systems import Kind
from tools.questions import Question, file_hash, load_questions
from tools.runs import SYSTEMS, Result, Run, read_run

FORMAT_VERSION = 1
PAGE_NAME = "review.html"
KEY_NAME = "key.json"
TEMPLATES = Path(__file__).with_name("page")
SCRIPTS = ("logic.js", "page.js")

_RANDOM = secrets.SystemRandom()


class ReviewError(ValueError):
    """The review cannot be made or read."""


def make(folders: Sequence[Path], questions: Path, out: Path) -> tuple[int, int]:
    """Write the page and the key. Return how many answers and quotes there are to mark."""
    targets = (out / PAGE_NAME, out / KEY_NAME)
    for target in targets:
        if os.path.lexists(target):
            raise ReviewError(f"{target} already exists and is not replaced")
    digest = file_hash(questions)
    question_set = load_questions(questions)
    if question_set.problems:
        raise ReviewError(f"{questions.name}: {question_set.problems[0]}")
    ids = [question.id for question in question_set.questions]
    if len(set(ids)) != len(ids):
        raise ReviewError(f"{questions.name}: a question id is used twice")
    runs = _read_runs(folders, digest, set(ids))

    review_id = secrets.token_hex(16)
    key = {
        "format_version": FORMAT_VERSION,
        "review_id": review_id,
        "questions_sha256": digest,
        "runs": {system: runs[system][0] for system in SYSTEMS},
        "questions": ids,
        "answers": {},
        "no_answer": [],
        "quotes": {},
    }
    results = {system: {r.id: r for r in runs[system][1].results} for system in SYSTEMS}
    shown = []
    for question in question_set.questions:
        own = {system: results[system][question.id] for system in SYSTEMS}
        shown.append(_question(question, own, key))

    page = _page({"review_id": review_id, "questions": shown})
    contents = (page, json.dumps(key, ensure_ascii=False, indent=2) + "\n")
    out.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        for target, content in zip(targets, contents, strict=True):
            with open(target, "x", encoding="utf-8", newline="\n") as file:
                written.append(target)
                file.write(content)
    except OSError:
        for target in written:
            target.unlink()
        raise
    return len(key["answers"]), len(key["quotes"])


def _read_runs(folders: Sequence[Path], digest: str, ids: set[str]) -> dict[str, tuple[str, Run]]:
    """One complete run of each system on these questions, with its folder name."""
    runs: dict[str, tuple[str, Run]] = {}
    for folder in folders:
        name = folder.resolve().name
        run = read_run(folder)
        system = run.info.system
        if system not in SYSTEMS:
            raise ReviewError(f"{name}: unknown system {system!r}")
        if system in runs:
            raise ReviewError(f"two runs of {system}")
        if not run.info.complete:
            raise ReviewError(f"{name}: the run is not complete")
        if run.info.questions_sha256 != digest:
            raise ReviewError(f"{name}: the run was not made on this question file")
        if {result.id for result in run.results} != ids:
            raise ReviewError(f"{name}: the run does not have the question ids of the file")
        runs[system] = (name, run)
    missing = [system for system in SYSTEMS if system not in runs]
    if missing:
        raise ReviewError(f"no run of {', '.join(missing)}")
    return runs


def _clean(text: str) -> str:
    """Remove the Markdown that only some systems write."""
    return text.replace("**", "")


def _question(question: Question, results: dict[str, Result], key: dict) -> dict:
    """What the page shows for one question. What it hides is added to the key."""
    cards: dict[tuple[str, ...], list[str]] = {}
    for system, result in results.items():
        if result.kind is Kind.ANSWER:
            texts = tuple(_clean(statement.text) for statement in result.statements)
            cards.setdefault(texts, []).append(system)
        else:
            key["no_answer"].append(
                {"question": question.id, "system": system, "kind": result.kind.value}
            )
    answers = []
    for texts, systems in _shuffled(cards.items()):
        identifier = secrets.token_hex(8)
        key["answers"][identifier] = {"question": question.id, "systems": systems}
        answers.append({"id": identifier, "statements": texts})
    return {
        "id": question.id,
        "question": question.question,
        "expected": question.expected,
        "depends_on_case": question.depends_on_case,
        "facts": question.facts,
        "official": [
            {"sheet": p.sheet, "conditions": p.conditions, "quote": p.quote}
            for p in question.passages
        ],
        "answers": answers,
        "no_answer": sum(result.kind is not Kind.ANSWER for result in results.values()),
    }


def _shuffled(items: Sequence) -> list:
    items = list(items)
    _RANDOM.shuffle(items)
    return items


def _page(data: dict) -> str:
    style = (TEMPLATES / "page.css").read_text(encoding="utf-8")
    script = "".join((TEMPLATES / name).read_text(encoding="utf-8") for name in SCRIPTS)
    # ASCII with no "<": nothing in the data can end its script element or open a comment.
    block = json.dumps(data, allow_nan=False)
    for char in "<>&":
        block = block.replace(char, f"\\u{ord(char):04x}")
    policy = (
        f"default-src 'none'; style-src {_hash(style)}; script-src {_hash(script)}; "
        "base-uri 'none'; form-action 'none'"
    )
    page = (TEMPLATES / "page.html").read_text(encoding="utf-8")
    page = page.replace("__POLICY__", policy).replace("__STYLE__", style)
    # The data goes in last: it may hold the names of the other places.
    return page.replace("__SCRIPT__", script).replace("__DATA__", block)


def _hash(text: str) -> str:
    return f"'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'"
