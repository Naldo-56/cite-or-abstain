"""Write the published results and the score tables of the READMEs from the saved files."""

import argparse
import json
import sys
from pathlib import Path

from assistant.quote_check import find_quote
from pipeline.passages import Passage
from tools.cited import MANIFEST
from tools.runs import SYSTEMS, Result
from tools.scores import (
    QUESTIONS,
    REVIEW,
    ROOT,
    SAMPLE_WARNING,
    Review,
    clean,
    named_passage,
    quote_found,
    read_review,
    score,
    share,
    table,
)

FORMAT_VERSION = 1
RESULTS = "web/data/results.json"
READMES = {"en": "README.md", "fr": "README.fr.md"}
START, END = "<!-- scores:start -->", "<!-- scores:end -->"

_POINTS = {
    "en": "One question out of {questions} is {points} points.",
    "fr": "Une question sur {questions} vaut {points} points.",
}


def results(review: Review, review_folder: str, manifest: dict) -> dict:
    """Everything the page shows."""
    info = {system: review.runs[system][1].info for system in SYSTEMS}
    model, version = _same("model", ((i.model, i.model_version) for i in info.values()))
    searches = [i.search for i in info.values() if i.search is not None]
    shared = ("snapshot_sha256", "model_name", "model_revision", "limit", "candidates")
    snapshot, embedding, revision, limit, candidates = _same(
        "search settings", (tuple(s[name] for name in shared) for s in searches)
    )
    if not manifest["sha256"] == snapshot == review.snapshot_sha256:
        raise ValueError("the manifest, the runs and the questions are not of one snapshot")

    counted = score(review)
    by_system = {system: review.results(system) for system in SYSTEMS}
    questions = []
    used = set()
    for question in review.questions:
        answers = {}
        for system in SYSTEMS:
            mark = review.marks[system, question.id]
            support = {q.statement: q for q in mark.quotes}
            answer = _answer(by_system[system][question.id], support)
            used.update(p["sheet"] for p in answer["passages"])
            used.update(answer["closest"])
            answers[system] = {"verdict": mark.verdict.value, "note": mark.note, **answer}
        used.update(passage.sheet for passage in question.passages)
        questions.append(
            {
                "id": question.id,
                "type": question.type,
                "expected": question.expected,
                "question": question.question,
                "facts": list(question.facts),
                "depends_on_case": question.depends_on_case,
                "official": [
                    {"sheet": p.sheet, "conditions": list(p.conditions), "quote": p.quote}
                    for p in question.passages
                ],
                "answers": answers,
            }
        )
    sheets = {sheet["id"]: sheet for sheet in manifest["sheets"]}
    if unknown := sorted(used - sheets.keys()):
        raise ValueError(f"not in the manifest: {', '.join(unknown)}")
    source = ("source", "licence", "download_url", "file_name", "snapshot_date", "sha256")
    data = {
        "format_version": FORMAT_VERSION,
        "review": {"folder": review_folder, "kind": review.kind},
        "source": {"credit" if k == "source" else k: manifest[k] for k in source},
        "model": {"name": model, "version": version},
        "embedding": {"name": embedding, "revision": revision},
        "settings": {
            "threshold": info["cite-or-abstain"].threshold,
            "limit": limit,
            "candidates": candidates,
        },
        "runs": {
            system: {
                "folder": f"runs/{review.runs[system][0]}",
                "date": info[system].started_at[:10],
                "commit": info[system].commit.hash,
            }
            for system in SYSTEMS
        },
        **counted,
        "sheets": {
            i: {name: sheets[i][name] for name in ("title", "url", "updated")} for i in sorted(used)
        },
        "questions": questions,
    }
    return _without_bold(data)


def _same(what: str, values) -> tuple:
    found = set(values)
    if len(found) != 1:
        raise ValueError(f"the runs do not have the same {what}")
    return found.pop()


def _answer(result: Result, support: dict) -> dict:
    """What one system answered to one question, with the passages it points to."""
    everything = [*result.statements, *(r.statement for r in result.rejected)]
    numbers = sorted(
        {s.passage for s in everything if named_passage(s.passage, result) is not None}
    )
    index = {number: position for position, number in enumerate(numbers)}

    statements = []
    for position, statement in enumerate(result.statements):
        passage = named_passage(statement.passage, result)
        mark = support.get(position)
        statements.append(
            {
                "text": statement.text,
                "quote": statement.quote,
                "found": None if statement.quote is None else quote_found(statement.quote, passage),
                "support": mark.support.value if mark else None,
                "support_note": mark.note if mark else None,
                "passage": index.get(statement.passage),
            }
        )
    return {
        "reason": result.reason,
        "statements": statements,
        "rejected": [
            {
                "text": r.statement.text,
                "quote": r.statement.quote,
                "quote_status": r.quote.value,
                "missing_figures": list(r.missing_figures),
                "passage": index.get(r.statement.passage),
            }
            for r in result.rejected
        ],
        "passages": [
            _passage(
                result.passages[number - 1],
                [s.quote for s in everything if s.passage == number and s.quote is not None],
            )
            for number in numbers
        ],
        "closest": list(dict.fromkeys(p.sheet_id for p in result.passages)),
    }


def _passage(passage: Passage, quotes: list[str]) -> dict:
    return {
        "sheet": passage.sheet_id,
        "path": list(passage.path),
        "conditions": list(passage.conditions),
        "notice": passage.notice,
        "text": passage.text,
        "quoted": quoted(passage, quotes),
    }


def quoted(passage: Passage, quotes: list[str]) -> list[list[int]]:
    """Where the accepted quotes stand in the text, in UTF-16 units, overlaps joined.

    A quote found only in the notice has no place here.
    """
    text = clean(passage.text)
    spans = sorted(
        span
        for quote in quotes
        if quote_found(quote, passage) and (span := find_quote(clean(quote), text))
    )
    joined: list[list[int]] = []
    for start, end in spans:
        if joined and start <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end])

    def units(at: int) -> int:
        return len(text[:at].encode("utf-16-le", "surrogatepass")) // 2

    return [[units(start), units(end)] for start, end in joined]


def _without_bold(value: object) -> object:
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {key: _without_bold(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_bold(item) for item in value]
    return value


_RESULT = {
    "en": {
        "sentence": "**Compared with the same search without checks (basic-rag), cite-or-abstain "
        "gave {correct} correct answers, {wrong} wrong answers and {abstained} needless refusals.**",
        "words": ("fewer", "as many", "more"),
        "head": "| | Correct (of {answerable}) | Partly correct (of {answerable}) "
        "| Needless refusals (of {answerable}) | Wrong (of {questions}) "
        "| Right refusals (of {decline}) |",
        "details": "All the measures",
    },
    "fr": {
        "sentence": "**Comparé à la même recherche sans contrôle (basic-rag), cite-or-abstain a "
        "donné {correct} réponses justes, {wrong} réponses fausses et {abstained} refus "
        "inutiles.**",
        "words": ("moins de", "autant de", "plus de"),
        "head": "| | Justes (sur {answerable}) | Partiellement justes (sur {answerable}) "
        "| Refus inutiles (sur {answerable}) | Fausses (sur {questions}) "
        "| Refus justifiés (sur {decline}) |",
        "details": "Toutes les mesures",
    },
}


def _result(totals: dict, scores: dict, language: str) -> list[str]:
    """One sentence and a short table, true whichever system did better."""
    texts = _RESULT[language]
    checked, basic = scores["cite-or-abstain"], scores["basic-rag"]

    def compared(group: str, verdict: str) -> str:
        ours, theirs = checked[group][verdict], basic[group][verdict]
        return texts["words"][(ours > theirs) - (ours < theirs) + 1]

    sentence = texts["sentence"].format(
        correct=compared("answerable", "correct"),
        wrong=compared("all", "wrong"),
        abstained=compared("answerable", "abstained"),
    )
    lines = [sentence, "", texts["head"].format(**totals), "| --- |" + " ---: |" * 5]
    for system in SYSTEMS:
        answerable, one = scores[system]["answerable"], scores[system]
        cells = [
            *(
                share(answerable[v], totals["answerable"], language)
                for v in ("correct", "partial", "abstained")
            ),
            share(one["all"]["wrong"], totals["questions"], language),
            share(one["decline"]["abstained"], totals["decline"], language),
        ]
        lines.append(f"| {system} | {' | '.join(cells)} |")
    return lines


def markdown(data: dict, language: str) -> str:
    """The result of a README, with its warning when the marks are a sample."""
    totals = data["totals"]
    lines = []
    if data["review"]["kind"] == "sample":
        lines += [f"**{SAMPLE_WARNING[language]}**", ""]
    lines += [*_result(totals, data["scores"], language), ""]
    points = f"{100 / totals['questions']:g}"
    if language == "fr":
        points = points.replace(".", ",")
    lines += [_POINTS[language].format(questions=totals["questions"], points=points), ""]
    lines += ["<details>", f"<summary>{_RESULT[language]['details']}</summary>", ""]
    lines += [f"| | {' | '.join(SYSTEMS)} |", "| --- |" + " ---: |" * len(SYSTEMS)]
    for label, cells in table(totals, data["scores"], language):
        if cells is None:
            lines.append(f"| **{label}** |" + " |" * len(SYSTEMS))
        else:
            lines.append(f"| {label} | {' | '.join(cells)} |")
    return "\n".join([*lines, "", "</details>"])


def update_readme(text: str, data: dict, language: str) -> str:
    """The README with the table between its two markers, the rest untouched."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError(f"{READMES[language]} needs one {START} followed by one {END}")
    before = text[: text.index(START) + len(START)]
    after = text[text.index(END) :]
    return f"{before}\n{markdown(data, language)}\n{after}"


def published(root: Path, review_folder: str = REVIEW) -> dict[Path, str]:
    """Every file to publish, with what the saved files give for it."""
    review = read_review(root / review_folder, root / "runs", root / QUESTIONS)
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    data = results(review, review_folder, manifest)
    files = {root / RESULTS: json.dumps(data, ensure_ascii=False, indent=1) + "\n"}
    for language, name in READMES.items():
        path = root / name
        if path.exists():
            files[path] = update_readme(path.read_bytes().decode("utf-8"), data, language)
    return files


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.publish", description=__doc__)
    parser.add_argument("--check", action="store_true", help="write nothing, compare")
    args = parser.parse_args(argv)
    try:
        files = published(root)
        different = [
            path
            for path, text in files.items()
            if not path.exists() or path.read_bytes() != text.encode("utf-8")
        ]
        if not args.check:
            for path in different:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(files[path].encode("utf-8"))
    except (OSError, ValueError) as error:
        print(f"error: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    names = ", ".join(path.relative_to(root).as_posix() for path in different)
    if args.check and different:
        print(
            f"error: {names} not what the saved files give: run python -m tools.publish "
            "and commit the result",
            file=sys.stderr,
        )
        return 1
    if args.check:
        print("the published files are what the saved files give")
    else:
        print(f"written: {names}" if different else "nothing to change")
    return 0


if __name__ == "__main__":
    sys.exit(main())
