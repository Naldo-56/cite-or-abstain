"""Calculate the scores from the saved runs, the questions and the marks.

Nothing here needs a model, a key, a network or a database.
"""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from assistant.quote_check import check_quote
from assistant.systems import Kind
from pipeline.passages import Passage
from tools.questions import Question, file_hash, load_questions
from tools.review.build import KEY_NAME, PAGE_NAME, ReviewError, read_runs
from tools.review.marks import Resolved, Support, Verdict, read_json, resolve
from tools.runs import SYSTEMS, Result, Run

ROOT = Path(__file__).resolve().parents[1]
REVIEW = "reviews/2027-01-01"
QUESTIONS = "questions/test.json"
MARKS = {"human": "marks.json", "sample": "marks.sample.json"}

# The order of the counts of each group.
GROUPS = {
    "answerable": ("correct", "partial", "wrong", "abstained", "error"),
    "decline": ("abstained", "wrong", "partial", "correct", "error"),
    "correct_assumption": ("correct", "partial", "wrong", "abstained", "error"),
    "all": ("correct", "partial", "wrong", "abstained", "error"),
}


@dataclass(frozen=True)
class Review:
    """A review and everything it is about, checked to belong together."""

    kind: str  # "human" or "sample"
    questions: tuple[Question, ...]
    snapshot_sha256: str
    runs: dict[str, tuple[str, Run]]  # system to folder name and run
    marks: dict[tuple[str, str], Resolved]  # by system and question id

    def results(self, system: str) -> dict[str, Result]:
        return {result.id: result for result in self.runs[system][1].results}


def clean(text: str) -> str:
    """Remove the Markdown that only some systems write."""
    return text.replace("**", "")


def named_passage(number: int | None, result: Result) -> Passage | None:
    """The passage a statement names: without checks, it may not be one that was given."""
    if number is None or not 1 <= number <= len(result.passages):
        return None
    return result.passages[number - 1]


def quote_found(quote: str, passage: Passage | None) -> bool:
    """Whether the quote check accepts the quote in the passage's text, or else its notice."""
    if passage is None:
        return False
    texts = (passage.text, passage.notice or "")
    return any(check_quote(clean(quote), 1, [clean(text)]).ok for text in texts)


def read_review(folder: Path, runs: Path, questions: Path) -> Review:
    """Read a review with its runs. Refuse anything that does not match."""
    kind = "human" if (folder / MARKS["human"]).exists() else "sample"
    key = read_json(folder / KEY_NAME)
    resolved = resolve(read_json(folder / MARKS[kind]), key)

    digest = file_hash(questions)
    question_set = load_questions(questions)
    if question_set.problems:
        raise ReviewError(f"{questions.name}: {question_set.problems[0]}")
    ids = [question.id for question in question_set.questions]
    if key["questions_sha256"] != digest or key["questions"] != ids:
        raise ReviewError("the review was not made on this question file")

    names = key["runs"]
    if (
        not isinstance(names, dict)
        or set(names) != set(SYSTEMS)
        or not all(isinstance(n, str) and n == Path(n).name for n in names.values())
    ):
        raise ReviewError("the key does not name one run of each system")
    found = read_runs([runs / names[system] for system in SYSTEMS], digest, set(ids))
    if {system: name for system, (name, _) in found.items()} != names:
        raise ReviewError("a run named by the key is of another system")

    review = Review(
        kind,
        question_set.questions,
        question_set.snapshot_sha256,
        found,
        {(one.system, one.question): one for one in resolved},
    )
    _check_shown(review, key, folder / PAGE_NAME)
    return review


def _check_shown(review: Review, key: dict, page: Path) -> None:
    """The answers and quotes of the runs must be those that were marked."""
    results = {system: review.results(system) for system in SYSTEMS}
    differ = ReviewError("the answers of the runs are not those of the review")
    for one in key["no_answer"]:
        if results[one["system"]][one["question"]].kind.value != one["kind"]:
            raise differ

    answers: dict[str, list[str]] = {}
    seen = set()
    for identifier, card in key["answers"].items():
        shown = set()
        for system in card["systems"]:
            result = results[system][card["question"]]
            if result.kind is not Kind.ANSWER:
                raise differ
            shown.add(tuple(clean(s.text) for s in result.statements))
        if len(shown) != 1 or (card["question"], *shown) in seen:
            raise differ
        texts = shown.pop()
        seen.add((card["question"], texts))
        answers[identifier] = list(texts)

    quotes: dict[str, tuple[str, str]] = {}
    listed = []
    for identifier, item in key["quotes"].items():
        shown = set()
        for use in item["shown_by"]:
            result = results[use["system"]][item["question"]]
            if not 0 <= use["statement"] < len(result.statements):
                raise differ
            statement = result.statements[use["statement"]]
            if statement.quote is None:
                raise differ
            passage = named_passage(statement.passage, result)
            shown.add((clean(statement.text), clean(statement.quote), passage))
            listed.append((use["system"], item["question"], use["statement"]))
        if len(shown) != 1:
            raise differ
        text, quote, _ = shown.pop()
        quotes[identifier] = (text, quote)
    wanted = [
        (system, result.id, position)
        for system in SYSTEMS
        for result in results[system].values()
        for position, statement in enumerate(result.statements)
        if statement.quote is not None
    ]
    if sorted(listed) != sorted(wanted):
        raise differ

    # The key holds no text: the page does, when it is there.
    if page.exists():
        block = re.search(
            r'<script type="application/json" id="data">(.*?)</script>',
            page.read_text(encoding="utf-8"),
            re.DOTALL,
        )
        if block is None:
            raise ReviewError(f"{page.name}: the data of the page is missing")
        data = json.loads(block[1])["questions"]
        paged = {a["id"]: a["statements"] for q in data for a in q["answers"]}
        cited = {c["id"]: (c["statement"], c["quote"]) for q in data for c in q["quotes"]}
        if paged != answers or cited != quotes:
            raise differ


def score(review: Review) -> dict:
    """The totals and the scores of each system."""
    members = {
        "answerable": [q for q in review.questions if q.type == "answer"],
        "decline": [q for q in review.questions if q.expected == "abstain"],
        "correct_assumption": [q for q in review.questions if q.expected == "correct"],
        "all": list(review.questions),
    }
    totals = {"questions": len(review.questions)}
    totals |= {group: len(found) for group, found in members.items() if group != "all"}
    scores = {}
    for system in SYSTEMS:
        run = review.runs[system][1]
        results = review.results(system)
        entry: dict = {}
        for group, verdicts in GROUPS.items():
            given = [review.marks[system, q.id].verdict for q in members[group]]
            entry[group] = {v: given.count(Verdict(v)) for v in verdicts}
        entry["sheet_found"] = entry["quotes"] = None
        if run.info.search is not None:
            limit = run.info.search["limit"]
            entry["sheet_found"] = {
                "count": sum(
                    any(
                        p.sheet_id in (q.sheet, *q.other_sheets)
                        for p in results[q.id].passages[:limit]
                    )
                    for q in members["answerable"]
                ),
                "of": len(members["answerable"]),
            }
            entry["quotes"] = _quotes(review, system)
        entry["median_seconds"] = round(median(r.total_seconds for r in run.results), 2)
        scores[system] = entry
    return {"totals": totals, "scores": scores}


def _quotes(review: Review, system: str) -> dict:
    """The shown quotes: how many are word for word, and how they were marked."""
    found = total = 0
    support = {s.value: 0 for s in Support}
    for result in review.runs[system][1].results:
        for statement in result.statements:
            if statement.quote is None:
                continue
            total += 1
            found += quote_found(statement.quote, named_passage(statement.passage, result))
        for mark in review.marks[system, result.id].quotes:
            support[mark.support.value] += 1
    return {"found": found, "of": total, **support}


_LABELS = {
    "en": {
        "answerable": "Questions with an answer in the sheets",
        "decline": "Questions to decline",
        "correct_assumption": "False assumptions to correct",
        "all": "All questions",
        "correct": "Correct",
        "partial": "Partly correct",
        "wrong": "Wrong",
        "abstained": "Abstained",
        "error": "Technical error",
        "retrieval": "Search and quotes",
        "sheet_found": "Expected sheet found by the search",
        "found": "Shown quotes found word for word",
        "supports": "Quote supports the statement",
        "quote_partial": "Quote supports it partly",
        "no": "Quote does not support it",
        "seconds": "Median seconds per question",
    },
    "fr": {
        "answerable": "Questions dont la réponse est dans les fiches",
        "decline": "Questions à refuser",
        "correct_assumption": "Fausses suppositions à corriger",
        "all": "Toutes les questions",
        "correct": "Correct",
        "partial": "Partiellement correct",
        "wrong": "Faux",
        "abstained": "Abstention",
        "error": "Erreur technique",
        "retrieval": "Recherche et citations",
        "sheet_found": "Fiche attendue trouvée par la recherche",
        "found": "Citations affichées retrouvées mot pour mot",
        "supports": "La citation prouve l'affirmation",
        "quote_partial": "La citation la prouve en partie",
        "no": "La citation ne la prouve pas",
        "seconds": "Secondes par question (médiane)",
    },
}


def share(count: int, of: int, language: str) -> str:
    """A count with its percentage, or the count alone when there is nothing to divide by."""
    if not of:
        return str(count)
    percent = f"{100 * count / of:.1f}".removesuffix(".0")
    if language == "fr":
        return f"{count} ({percent.replace('.', ',')} %)"
    return f"{count} ({percent}%)"


def table(totals: dict, scores: dict, language: str = "en") -> list[tuple[str, list[str] | None]]:
    """The rows of the score table: a label and one cell per system, or None for a title."""
    labels = _LABELS[language]
    rows: list[tuple[str, list[str] | None]] = []
    for group, verdicts in GROUPS.items():
        of = totals["questions" if group == "all" else group]
        rows.append((f"{labels[group]} ({of})", None))
        rows.extend(
            (labels[v], [share(scores[s][group][v], of, language) for s in SYSTEMS])
            for v in verdicts
        )

    def cells(name: str, count: str, of: str = "of") -> list[str]:
        return [
            "-" if (one := scores[s][name]) is None else share(one[count], one[of], language)
            for s in SYSTEMS
        ]

    rows.append((labels["retrieval"], None))
    answerable = totals["answerable"]
    rows.append((f"{labels['sheet_found']} (/{answerable})", cells("sheet_found", "count")))
    rows.append((labels["found"], cells("quotes", "found")))
    rows.append((labels["supports"], cells("quotes", "supports")))
    rows.append((labels["quote_partial"], cells("quotes", "partial")))
    rows.append((labels["no"], cells("quotes", "no")))
    seconds = [str(scores[s]["median_seconds"]) for s in SYSTEMS]
    if language == "fr":
        seconds = [value.replace(".", ",") for value in seconds]
    rows.append((labels["seconds"], seconds))
    return rows


SAMPLE_WARNING = {
    "en": "Provisional scores: the marks are a sample made by a language model, "
    "and no person has reviewed the answers yet.",
    "fr": "Scores provisoires : les notes sont un échantillon produit par un modèle de langage, "
    "et personne n'a encore relu les réponses.",
}


def text_report(review: Review) -> str:
    counted = score(review)
    rows = table(counted["totals"], counted["scores"])
    width = max(len(label) for label, _ in rows) + 2
    lines = [SAMPLE_WARNING["en"] if review.kind == "sample" else "Marks of the human review."]
    lines.append("")
    lines.append(" " * width + "".join(f"{system:>18}" for system in SYSTEMS))
    for label, cells in rows:
        if cells is None:
            lines += ["", label]
        else:
            lines.append(f"  {label:<{width - 2}}" + "".join(f"{cell:>18}" for cell in cells))
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.scores", description=__doc__)
    parser.add_argument("--review", type=Path, default=ROOT / REVIEW, help="review folder")
    parser.add_argument("--runs", type=Path, default=ROOT / "runs", help="folder of the runs")
    parser.add_argument("--questions", type=Path, default=ROOT / QUESTIONS, help="question file")
    args = parser.parse_args(argv)
    try:
        review = read_review(args.review, args.runs, args.questions)
    except (OSError, ValueError) as error:
        print(f"error: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    print(text_report(review))
    return 0


if __name__ == "__main__":
    sys.exit(main())
