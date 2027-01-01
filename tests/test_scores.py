import json
from dataclasses import replace
from datetime import date

import pytest

from assistant.answer import Statement
from assistant.systems import Kind, Reason
from pipeline.passages import Passage
from tools.questions import file_hash
from tools.review.build import KEY_NAME, PAGE_NAME, ReviewError, make
from tools.runs import Commit, Result, RunInfo, append_result, open_results, write_info
from tools.scores import QUESTIONS, REVIEW, ROOT, SYSTEMS, main, read_review, score, share

SNAPSHOT = "a" * 64
SEARCH = {
    "snapshot_sha256": SNAPSHOT,
    "model_name": "embedding",
    "model_revision": "r1",
    "limit": 2,
    "candidates": 20,
}


def passage(sheet, text="Le délai d\u2019envoi est de 30 jours pleins.", notice=None):
    return Passage(
        f"{sheet}:0001",
        sheet,
        f"Fiche {sheet}",
        None,
        date(2026, 3, 1),
        f"https://example.org/{sheet}",
        ("Rubrique",),
        ("Cas A",),
        text,
        notice,
    )


def question(identifier, kind, expected, other=()):
    data = {"id": identifier, "type": kind, "question": f"Question {identifier} ?"}
    data["expected"] = expected
    if expected == "abstain":
        return data | {"note": "Rien."}
    data |= {"sheet": "F1", "other_sheets": list(other), "facts": ["30 jours"]}
    data["passages"] = [{"sheet": "F1", "conditions": ["Cas A"], "quote": "30 jours pleins"}]
    if kind == "answer":
        data["depends_on_case"] = False
    return data


QUESTION_SET = {
    "set": "development",
    "snapshot_sha256": SNAPSHOT,
    "questions": [
        question("D01", "answer", "answer"),
        question("D02", "answer", "answer", other=("F2",)),
        question("D03", "answer", "answer"),
        question("D04", "unrelated", "abstain"),
        question("D05", "false_assumption", "correct"),
    ],
}


def result(identifier, *statements, passages=None, reason=None, seconds=1.0):
    passages = (passage("F1"),) if passages is None else passages
    kind = Kind.ANSWER
    if reason is not None:
        kind = Kind.ERROR if reason is Reason.MODEL_ERROR else Kind.ABSTENTION
    return Result(
        id=identifier,
        question="Question ?",
        kind=kind,
        reason=reason.value if reason else None,
        statements=statements,
        rejected=(),
        passages=passages,
        similarity=None,
        raw_text=None,
        model_seconds=None,
        total_seconds=seconds,
        prompt_tokens=None,
        completion_tokens=None,
        finish_reason=None,
        detail=None,
    )


def default_results():
    good = Statement("Trente jours.", 1, "d'envoi est de 30 jours", True)
    invented = Statement("Un mois.", 1, "citation tout à fait inventée", True)
    short = Statement("Des jours.", 1, "30 jours", True)
    unknown = Statement("Ailleurs.", 7, "d'envoi est de 30 jours", True)
    noticed = Statement("Changé.", 1, "la règle a changé", True)
    alone = [
        result(i, Statement(f"Réponse {i}."), passages=(), seconds=n)
        for n, i in enumerate(("D01", "D02", "D03", "D04", "D05"), start=1)
    ]
    rag = [
        result("D01", good, invented),
        # Expected sheet only after the limit of two passages.
        result("D02", short, passages=(passage("F8"), passage("F9"), passage("F1"))),
        result("D03", reason=Reason.MODEL_ERROR, passages=(passage("F2"),)),
        result("D04", unknown),
        result("D05", noticed, passages=(passage("F1", notice="Attention : la règle a changé."),)),
    ]
    checked = [
        result("D01", good),
        # An other sheet counts.
        result("D02", good, passages=(passage("F8"), passage("F2"))),
        result("D03", reason=Reason.BELOW_THRESHOLD, passages=()),
        result("D04", reason=Reason.BELOW_THRESHOLD),
        result("D05", good),
    ]
    return {"model-alone": alone, "basic-rag": rag, "cite-or-abstain": checked}


def write_run(folder, system, results, questions, **changes):
    folder.mkdir(parents=True, exist_ok=True)
    info = RunInfo(
        format_version=1,
        system=system,
        question_set="test",
        questions_sha256=file_hash(questions),
        question_count=len(results),
        started_at="2027-01-01T10:00:00+00:00",
        ended_at="2027-01-01T10:05:00+00:00",
        model="model",
        models_returned=("model",),
        model_version="v1",
        generation={},
        system_prompt="Consigne.",
        reply_schema={},
        threshold=0.5 if system == "cite-or-abstain" else None,
        search=None if system == "model-alone" else SEARCH,
        commit=Commit("b" * 40, False),
        warm_up=False,
        complete=True,
    )
    write_info(folder, replace(info, **changes))
    (folder / "results.jsonl").unlink(missing_ok=True)
    with open_results(folder) as file:
        for one in results:
            append_result(file, one)


def marks_for(key, answer="correct", support="supports"):
    return {
        "format_version": 1,
        "review_id": key["review_id"],
        "step": 2,
        "answers": {i: {"mark": answer, "note": ""} for i in key["answers"]},
        "quotes": {i: {"mark": support, "note": ""} for i in key["quotes"]},
        "saved_at": "2027-01-01T11:00:00Z",
    }


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def project(root, results=None):
    """A small project: questions, manifest, three runs and a review with sample marks."""
    results = results or default_results()
    questions = root / QUESTIONS
    save(questions, QUESTION_SET)
    sheets = [
        {"id": i, "title": f"Fiche {i}", "url": f"https://example.org/{i}", "updated": "2026-03-01"}
        for i in ("F1", "F2", "F8", "F9")
    ]
    manifest = {
        "source": "Source",
        "licence": "Licence",
        "download_url": "https://example.org/zip",
        "file_name": "sheets.zip",
        "snapshot_date": "2027-01-01",
        "sha256": SNAPSHOT,
        "sheets": sheets,
    }
    save(root / "data" / "manifest.json", manifest)
    folders = []
    for system in SYSTEMS:
        folders.append(root / "runs" / system)
        write_run(folders[-1], system, results[system], questions)
    make(folders, questions, root / REVIEW)
    key = json.loads((root / REVIEW / KEY_NAME).read_text(encoding="utf-8"))
    save(root / REVIEW / "marks.sample.json", marks_for(key))
    return root


def read(root):
    return read_review(root / REVIEW, root / "runs", root / QUESTIONS)


def key_of(root):
    return json.loads((root / REVIEW / KEY_NAME).read_text(encoding="utf-8"))


def test_the_groups_add_up_and_each_verdict_is_apart(tmp_path):
    root = project(tmp_path)
    marks = marks_for(key_of(root), answer="partial")
    save(root / REVIEW / "marks.sample.json", marks)
    counted = score(read(root))
    assert counted["totals"] == {
        "questions": 5,
        "answerable": 3,
        "decline": 1,
        "correct_assumption": 1,
    }
    for system, entry in counted["scores"].items():
        for group, total in (("answerable", 3), ("decline", 1), ("correct_assumption", 1)):
            assert sum(entry[group].values()) == total, (system, group)
        assert sum(entry["all"].values()) == 5
        assert entry["all"]["wrong"] == 0
    rag = counted["scores"]["basic-rag"]["answerable"]
    assert rag == {"correct": 0, "partial": 2, "wrong": 0, "abstained": 0, "error": 1}
    assert counted["scores"]["cite-or-abstain"]["decline"]["abstained"] == 1
    assert counted["scores"]["model-alone"]["median_seconds"] == 3


def test_the_sheet_is_found_among_the_first_passages(tmp_path):
    scores = score(read(project(tmp_path)))["scores"]
    # D01 only: D02 has it after the limit, D03 retrieved another sheet.
    assert scores["basic-rag"]["sheet_found"] == {"count": 1, "of": 3}
    assert scores["cite-or-abstain"]["sheet_found"] == {"count": 2, "of": 3}
    assert scores["model-alone"]["sheet_found"] is None
    assert scores["model-alone"]["quotes"] is None


def test_quotes_are_checked_again(tmp_path):
    scores = score(read(project(tmp_path)))["scores"]
    # Found: the true one and the one in the notice. Not: invented, too short, no passage.
    assert scores["basic-rag"]["quotes"] == {
        "found": 2,
        "of": 5,
        "supports": 5,
        "partial": 0,
        "no": 0,
    }
    assert scores["cite-or-abstain"]["quotes"]["found"] == 3


def test_human_marks_replace_the_sample(tmp_path, capsys):
    root = project(tmp_path)
    arguments = ["--review", str(root / REVIEW), "--runs", str(root / "runs")]
    arguments += ["--questions", str(root / QUESTIONS)]
    assert read(root).kind == "sample"
    assert main(arguments) == 0
    assert capsys.readouterr().out.startswith("Provisional scores")

    save(root / REVIEW / "marks.json", marks_for(key_of(root), answer="wrong", support="no"))
    review = read(root)
    assert review.kind == "human"
    assert score(review)["scores"]["basic-rag"]["answerable"]["wrong"] == 2
    assert score(review)["scores"]["basic-rag"]["quotes"]["no"] == 5
    assert main(arguments) == 0
    output = capsys.readouterr().out
    assert "Provisional" not in output and "no person" not in output


def test_what_does_not_belong_together_is_refused(tmp_path):
    root = project(tmp_path)
    marks = marks_for(key_of(root)) | {"review_id": "other"}
    save(root / REVIEW / "marks.json", marks)
    with pytest.raises(ReviewError, match="another review"):
        read(root)
    (root / REVIEW / "marks.json").unlink()

    questions = root / QUESTIONS
    content = questions.read_bytes()
    questions.write_bytes(content + b"\n")
    with pytest.raises(ReviewError, match="this question file"):
        read(root)
    questions.write_bytes(content)

    key = key_of(root)
    names = key["runs"]
    swapped = {"basic-rag": names["cite-or-abstain"], "cite-or-abstain": names["basic-rag"]}
    save(root / REVIEW / KEY_NAME, key | {"runs": names | swapped})
    with pytest.raises(ReviewError, match="another system"):
        read(root)


@pytest.mark.parametrize("changes", [{"complete": False}, {"questions_sha256": "0" * 64}])
def test_a_wrong_run_is_refused(tmp_path, changes):
    root = project(tmp_path)
    write_run(
        root / "runs" / "basic-rag",
        "basic-rag",
        default_results()["basic-rag"],
        root / QUESTIONS,
        **changes,
    )
    with pytest.raises(ReviewError, match="not complete|not made on this"):
        read(root)


@pytest.mark.parametrize(
    "tampered",
    [
        lambda r: replace(r, kind=Kind.ABSTENTION, statements=()),
        lambda r: replace(r, statements=(replace(r.statements[0], text="Autre."),)),
        lambda r: replace(r, statements=(replace(r.statements[0], quote="de 30 jours pleins"),)),
        lambda r: replace(r, statements=r.statements * 2),
    ],
)
@pytest.mark.parametrize("with_page", [True, False])
def test_a_tampered_run_is_refused(tmp_path, tampered, with_page):
    root = project(tmp_path)
    results = default_results()["cite-or-abstain"]
    changed = tampered(results[0])
    write_run(
        root / "runs" / "cite-or-abstain",
        "cite-or-abstain",
        [changed, *results[1:]],
        root / QUESTIONS,
    )
    if not with_page:
        (root / REVIEW / PAGE_NAME).unlink()
        # The key alone holds no text: only a change of what is shown can be seen.
        if len(changed.statements) == 1:
            return
    with pytest.raises(ReviewError, match="not those of the review"):
        read(root)


def test_percentages():
    assert share(1, 40, "en") == "1 (2.5%)"
    assert share(1, 40, "fr") == "1 (2,5 %)"
    assert share(30, 30, "en") == "30 (100%)"
    assert share(0, 0, "en") == "0"


def test_the_saved_files_give_scores():
    review = read_review(ROOT / REVIEW, ROOT / "runs", ROOT / QUESTIONS)
    counted = score(review)
    assert (ROOT / REVIEW / PAGE_NAME).exists()
    assert counted["totals"] == {
        "questions": 40,
        "answerable": 30,
        "decline": 8,
        "correct_assumption": 2,
    }
    for entry in counted["scores"].values():
        assert sum(entry["all"].values()) == 40
        for verdict, count in entry["all"].items():
            groups = ("answerable", "decline", "correct_assumption")
            assert count == sum(entry[group][verdict] for group in groups)
        if quotes := entry["quotes"]:
            assert quotes["supports"] + quotes["partial"] + quotes["no"] == quotes["of"]
