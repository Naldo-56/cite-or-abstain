import base64
import hashlib
import json
import re
from dataclasses import replace
from datetime import date

import pytest

from assistant.answer import Statement
from assistant.decision import Rejected
from assistant.quote_check import QuoteReason
from assistant.systems import Kind, Reason
from pipeline.passages import Passage
from tools.review.__main__ import main
from tools.runs import Commit, Result, RunInfo, append_result, open_results, write_info

SYSTEMS = ("model-alone", "basic-rag", "cite-or-abstain")
PASSAGE = Passage(
    "F1:0001",
    "F1",
    "Fiche inventée",
    None,
    date(2026, 3, 1),
    "https://example.org/F1",
    ("Rubrique",),
    ("Cas A",),
    "Avant. Le délai d\u2019envoi est de\u00a030 jours pleins. Après.",
    "Attention : la règle de cette fiche a changé.",
)
QUESTIONS = {
    "set": "development",
    "snapshot_sha256": "a" * 64,
    "questions": [
        {
            "id": "D01",
            "type": "answer",
            "question": "Quel est le délai ?",
            "expected": "answer",
            "sheet": "F1",
            "other_sheets": [],
            "depends_on_case": True,
            "passages": [{"sheet": "F1", "conditions": ["Cas A"], "quote": "30 jours pleins"}],
            "facts": ["30 jours"],
        },
        {
            "id": "D02",
            "type": "unrelated",
            "question": "Quelle recette ?",
            "expected": "abstain",
            "note": "Rien dans les fiches.",
        },
    ],
}


def result(identifier="D01", *statements, kind=Kind.ANSWER, reason=None, **changes):
    made = Result(
        id=identifier,
        question="Question ?",
        kind=kind,
        reason=reason.value if reason else None,
        statements=statements,
        rejected=(),
        passages=(PASSAGE,),
        similarity=0.8125,
        raw_text="texte brut secret",
        model_seconds=1.5,
        total_seconds=1.75,
        prompt_tokens=100,
        completion_tokens=20,
        finish_reason="stop",
        detail=None,
    )
    return replace(made, **changes)


def abstention(identifier):
    return result(identifier, kind=Kind.ABSTENTION, reason=Reason.BELOW_THRESHOLD)


def answers():
    """The results of each system: two answers are the same, once Markdown is removed."""
    quoted = Statement("Le délai est de 30 jours.", 1, "d'envoi est de 30 jours", True)
    rejected = Rejected(
        Statement("Affirmation rejetée.", 1, "citation rejetée ici", False),
        QuoteReason.NOT_FOUND,
        (),
    )
    return {
        "model-alone": [
            result("D01", Statement("Le délai est de **30 jours**."), passages=()),
            result("D02", Statement("Une recette."), passages=()),
        ],
        "basic-rag": [
            result("D01", Statement("Un mois.\nEnviron.", 1, "citation introuvable ici", True)),
            result("D02", kind=Kind.ERROR, reason=Reason.MODEL_ERROR, detail="panne secrète"),
        ],
        "cite-or-abstain": [
            result("D01", quoted, rejected=(rejected,)),
            abstention("D02"),
        ],
    }


def write_questions(folder, data=QUESTIONS):
    path = folder / "questions.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def write_run(folder, system, results, questions, **changes):
    folder.mkdir()
    info = RunInfo(
        format_version=1,
        system=system,
        question_set="development",
        questions_sha256=hashlib.sha256(questions.read_bytes()).hexdigest(),
        question_count=len(results),
        started_at="2027-01-01T10:00:00+00:00",
        ended_at="2027-01-01T10:05:00+00:00",
        model="modèle-secret",
        models_returned=("modèle-secret",),
        model_version=None,
        generation={},
        system_prompt="Consigne secrète.",
        reply_schema={},
        threshold=None,
        search=None,
        commit=Commit("b" * 40, False),
        warm_up=False,
        complete=True,
    )
    write_info(folder, replace(info, **changes))
    with open_results(folder) as file:
        for one in results:
            append_result(file, one)
    return folder


def write_runs(tmp_path, results=None, questions=QUESTIONS):
    path = write_questions(tmp_path, questions)
    results = results or answers()
    folders = [
        write_run(tmp_path / f"dossier-{number}", system, results[system], path)
        for number, system in enumerate(SYSTEMS)
    ]
    return folders, path


def make(folders, questions, out):
    return main(["make", *map(str, folders), "--questions", str(questions), "--out", str(out)])


def read_page(out):
    page = (out / "review.html").read_text(encoding="utf-8")
    block = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.DOTALL)
    return page, json.loads(block[1])


def made(tmp_path, results=None, questions=QUESTIONS):
    folders, path = write_runs(tmp_path, results, questions)
    assert make(folders, path, tmp_path / "out") == 0
    page, data = read_page(tmp_path / "out")
    key = json.loads((tmp_path / "out" / "key.json").read_text(encoding="utf-8"))
    return page, data, key


def refused(capsys, folders, questions, out):
    assert make(folders, questions, out) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert captured.err.count("\n") == 1
    return captured.err


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"complete": False}, "not complete"),
        ({"questions_sha256": "c" * 64}, "question file"),
        ({"system": "basic-rag"}, "two runs of basic-rag"),
        ({"system": "autre"}, "unknown system"),
        ({"format_version": 2}, "format version"),
    ],
)
def test_make_refuses_a_wrong_run(tmp_path, capsys, changes, message):
    folders, path = write_runs(tmp_path)
    info = json.loads((folders[2] / "run.json").read_text(encoding="utf-8"))
    (folders[2] / "run.json").write_text(json.dumps(info | changes), encoding="utf-8")

    assert message in refused(capsys, folders, path, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_make_refuses_other_question_ids(tmp_path, capsys):
    folders, path = write_runs(tmp_path)
    other = write_run(
        tmp_path / "autre", "cite-or-abstain", [abstention("D01"), abstention("D03")], path
    )

    error = refused(capsys, [*folders[:2], other], path, tmp_path / "out")

    assert "question ids" in error
    assert not (tmp_path / "out").exists()


def test_make_refuses_missing_folders_and_bad_question_files(tmp_path, capsys):
    folders, path = write_runs(tmp_path)
    out = tmp_path / "out"

    refused(capsys, [*folders[:2], tmp_path / "absent"], path, out)
    refused(capsys, folders, tmp_path / "absent.json", out)
    path.write_text("[]", encoding="utf-8")
    refused(capsys, folders, path, out)
    path.write_text('{"set": "development"}', encoding="utf-8")
    refused(capsys, folders, path, out)
    twice = QUESTIONS | {"questions": QUESTIONS["questions"][:1] * 2}
    assert "twice" in refused(capsys, folders, write_questions(tmp_path, twice), out)
    assert not out.exists()


@pytest.mark.parametrize("name", ["review.html", "key.json"])
def test_make_never_overwrites(tmp_path, capsys, name):
    folders, path = write_runs(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / name).write_text("ancien", encoding="utf-8")

    refused(capsys, folders, path, out)

    assert (out / name).read_text(encoding="utf-8") == "ancien"
    assert [file.name for file in out.iterdir()] == [name]


def test_the_page_says_nothing_of_who_wrote_what(tmp_path):
    page, data, key = made(tmp_path)

    for secret in (
        *SYSTEMS,
        "dossier-",
        *(reason.value for reason in Reason),
        "rejet",
        "secr",
        "0.8125",
        "1.75",
        "2027-01-01",
        "similarity",
        "abstention",
        "**30",
        str(tmp_path),
    ):
        assert secret not in page
    assert [q["no_answer"] for q in data["questions"]] == [0, 2]
    assert data["review_id"] == key["review_id"]


def test_the_key_holds_the_mapping(tmp_path):
    _, data, key = made(tmp_path)

    assert key["runs"] == {s: f"dossier-{n}" for n, s in enumerate(SYSTEMS)}
    assert str(tmp_path) not in json.dumps(key)
    assert key["questions"] == ["D01", "D02"]
    assert (
        key["questions_sha256"]
        == hashlib.sha256((tmp_path / "questions.json").read_bytes()).hexdigest()
    )
    assert key["no_answer"] == [
        {"question": "D02", "system": "basic-rag", "kind": "error"},
        {"question": "D02", "system": "cite-or-abstain", "kind": "abstention"},
    ]
    shown = [a["id"] for q in data["questions"] for a in q["answers"]]
    assert sorted(shown) == sorted(key["answers"])


def test_identical_answers_are_one_card(tmp_path):
    _, data, key = made(tmp_path)

    first = data["questions"][0]["answers"]
    cards = {tuple(card["statements"]): key["answers"][card["id"]]["systems"] for card in first}
    assert cards == {
        ("Le délai est de 30 jours.",): ["model-alone", "cite-or-abstain"],
        ("Un mois.\nEnviron.",): ["basic-rag"],
    }


def test_the_order_of_answers_is_not_fixed(tmp_path):
    results = answers()
    results["cite-or-abstain"][0] = result("D01", Statement("Autre chose."))
    folders, path = write_runs(tmp_path, results)

    firsts = set()
    for number in range(60):
        assert make(folders, path, tmp_path / str(number)) == 0
        _, data = read_page(tmp_path / str(number))
        firsts.add(data["questions"][0]["answers"][0]["statements"][0])

    assert len(firsts) == 3


def test_hostile_text_stays_inert(tmp_path):
    hostile = '</script><script>alert(1)</script><!--<img src=x onerror="a()">\u2028\u2029&__DATA__'
    results = answers()
    results["model-alone"][0] = result("D01", Statement(hostile + "\ud800"))

    page, data, _ = made(tmp_path, results)

    assert page.count("</script>") == 2
    assert "<!--" not in page and "<img" not in page and "\u2028" not in page
    texts = [card["statements"][0] for card in data["questions"][0]["answers"]]
    assert hostile + "\ud800" in texts


def test_the_policy_allows_only_the_inline_style_and_script(tmp_path):
    page, _, _ = made(tmp_path)

    policy = re.search(r'Content-Security-Policy" content="([^"]*)"', page)[1]
    assert policy.startswith("default-src 'none';")
    assert "unsafe" not in policy
    for tag, directive in (("style", "style-src"), ("script", "script-src")):
        content = re.search(rf"<{tag}>(.*?)</{tag}>", page, re.DOTALL)[1]
        digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
        assert f"{directive} 'sha256-{digest}'" in policy
