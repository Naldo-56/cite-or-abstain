import json
from dataclasses import replace
from datetime import date

import pytest

from assistant.answer import Statement
from assistant.decision import Rejected
from assistant.quote_check import QuoteReason
from assistant.systems import Kind, Reason
from pipeline.passages import Passage
from tools.runs import (
    Commit,
    Result,
    RunError,
    RunInfo,
    append_result,
    create_folder,
    open_results,
    read_run,
    write_info,
)

INFO = RunInfo(
    format_version=1,
    system="cite-or-abstain",
    question_set="development",
    questions_sha256="a" * 64,
    question_count=1,
    started_at="2027-01-01T10:00:00+00:00",
    ended_at="2027-01-01T10:05:00+00:00",
    model="modèle",
    models_returned=("modèle", "modèle-2"),
    model_version="v1",
    generation={"temperature": 0, "seed": 42},
    system_prompt="Réponds en français.\nCite.",
    reply_schema={"type": "object", "required": ["result"]},
    threshold=0.5,
    search={"keywords": True, "index": {"passages": 12}},
    commit=Commit("b" * 40, False),
    warm_up=True,
    complete=True,
)
PASSAGE = Passage(
    "F1:0001",
    "F1",
    "La franchise en base de TVA",
    "Fiscalité",
    date(2026, 3, 1),
    "https://example.org/F1",
    ("Seuils",),
    ("Vente", "Métropole"),
    "Le seuil est fixé à 37\u202f500 €.\u2028Par an.",
    "Les règles ont changé.",
)
STATEMENT = Statement("Le seuil est de 37 500 €.", 1, "fixé à 37 500 €", True)
ANSWER = Result(
    id="D01",
    question="Quel est le seuil « franchise » ?",
    kind=Kind.ANSWER,
    reason=None,
    statements=(STATEMENT,),
    rejected=(Rejected(STATEMENT, QuoteReason.NOT_FOUND, ("39 000 €",)),),
    passages=(PASSAGE, replace(PASSAGE, id="F1:0002", theme=None, notice=None)),
    similarity=0.8125,
    raw_text='{"result": "answer"}',
    model_seconds=1.5,
    total_seconds=1.75,
    prompt_tokens=100,
    completion_tokens=20,
    finish_reason="stop",
    detail=None,
)
EMPTY = Result(
    "D02",
    "Question ?",
    Kind.ABSTENTION,
    Reason.NOTHING_FOUND.value,
    (),
    (),
    (),
    None,
    None,
    None,
    0.1,
    None,
    None,
    None,
    None,
)
ABSTENTIONS = [
    Reason.NOTHING_FOUND,
    Reason.BELOW_THRESHOLD,
    Reason.MODEL_INSUFFICIENT,
    Reason.CHECKS_FAILED,
]
ERRORS = [
    Reason.SEARCH_UNAVAILABLE,
    Reason.MODEL_UNAVAILABLE,
    Reason.MODEL_ERROR,
    Reason.INVALID_REPLY,
]


def save(folder, info=INFO, results=(ANSWER,)):
    write_info(folder, info)
    with open_results(folder) as file:
        for result in results:
            append_result(file, result)
    return folder


def test_writing_then_reading_gives_equal_values(tmp_path):
    results = [ANSWER]
    for number, reason in enumerate(ABSTENTIONS + ERRORS, start=2):
        kind = Kind.ABSTENTION if reason in ABSTENTIONS else Kind.ERROR
        results.append(replace(EMPTY, id=f"D{number:02}", kind=kind, reason=reason.value))
    results.append(replace(EMPTY, id="D10", kind=Kind.ERROR, reason="crash", detail="KeyError"))

    info = replace(INFO, question_count=len(results))

    run = read_run(save(tmp_path, info, results))

    assert run.info == info
    assert run.results == tuple(results)


def test_a_run_without_documents_or_end_is_read_back(tmp_path):
    info = replace(
        INFO,
        system="model-alone",
        ended_at=None,
        question_count=3,
        models_returned=(),
        model_version=None,
        threshold=None,
        search=None,
        complete=False,
    )

    assert read_run(save(tmp_path, info, ())).info == info


def test_accents_are_written_readably(tmp_path):
    save(tmp_path)

    assert "Réponds en français" in (tmp_path / "run.json").read_text(encoding="utf-8")
    assert "Métropole" in (tmp_path / "results.jsonl").read_bytes().decode("utf-8")


def test_half_a_surrogate_pair_is_still_saved(tmp_path):
    result = replace(ANSWER, raw_text="é \ud800")

    assert read_run(save(tmp_path, results=(result,))).results == (result,)


def test_a_number_that_is_not_json_is_refused(tmp_path):
    with pytest.raises(ValueError):
        save(tmp_path, results=(replace(ANSWER, similarity=float("nan")),))


def test_each_result_is_on_disk_as_soon_as_it_is_appended(tmp_path):
    with open_results(tmp_path) as file:
        append_result(file, ANSWER)

        assert (tmp_path / "results.jsonl").read_bytes().count(b"\n") == 1


def test_results_are_never_written_over(tmp_path):
    save(tmp_path)

    with pytest.raises(FileExistsError):
        open_results(tmp_path)


def test_a_folder_is_never_reused(tmp_path):
    day = date(2027, 1, 1)
    names = [create_folder(tmp_path / "runs", day, "basic-rag").name for _ in range(3)]

    assert names == ["2027-01-01-basic-rag", "2027-01-01-basic-rag-2", "2027-01-01-basic-rag-3"]


def change_info(folder, change):
    path = folder / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def change_result(folder, change):
    path = folder / "results.jsonl"
    data = json.loads(path.read_text(encoding="utf-8").split("\n")[0])
    change(data)
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")


@pytest.mark.parametrize("version", [2, None, "1"])
def test_an_unknown_format_version_is_refused(tmp_path, version):
    change_info(save(tmp_path), lambda data: data.update(format_version=version))

    with pytest.raises(RunError, match="format version"):
        read_run(tmp_path)


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("warm_up"),
        lambda data: data.pop("question_count"),
        lambda data: data.pop("reply_schema"),
        lambda data: data.update(extra=1),
        lambda data: data["commit"].pop("hash"),
        lambda data: data.update(complete="yes"),
        lambda data: data.update(models_returned="modèle"),
    ],
)
def test_a_wrong_run_file_is_refused(tmp_path, change):
    change_info(save(tmp_path), change)

    with pytest.raises(RunError):
        read_run(tmp_path)


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.pop("detail"),
        lambda data: data.update(expected="answer"),
        lambda data: data["passages"][0].pop("notice"),
        lambda data: data["statements"][0].update(extra=1),
        lambda data: data["rejected"][0]["statement"].pop("needed"),
        lambda data: data.update(kind="other"),
        lambda data: data["passages"][0].update(updated="hier"),
        lambda data: data.update(prompt_tokens=True),
    ],
)
def test_a_wrong_result_is_refused(tmp_path, change):
    change_result(save(tmp_path), change)

    with pytest.raises(RunError):
        read_run(tmp_path)


@pytest.mark.parametrize("count", [0, 2])
def test_a_complete_run_with_another_number_of_results_is_refused(tmp_path, count):
    save(tmp_path, replace(INFO, question_count=count))

    with pytest.raises(RunError, match="1 results in a complete run"):
        read_run(tmp_path)


def test_an_incomplete_run_may_have_fewer_results(tmp_path):
    save(tmp_path, replace(INFO, question_count=3, complete=False))

    assert len(read_run(tmp_path).results) == 1


def test_a_duplicate_question_id_is_refused(tmp_path):
    save(tmp_path, replace(INFO, question_count=2), (ANSWER, ANSWER))

    with pytest.raises(RunError, match="duplicate question id D01"):
        read_run(tmp_path)


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("results.jsonl", '{"id": "D01"'),
        ("results.jsonl", "pas du JSON\n"),
        ("results.jsonl", '{"id": "D01", "id": "D02"}\n'),
        ("run.json", "["),
        ("run.json", "[]"),
    ],
)
def test_a_damaged_file_is_refused(tmp_path, name, content):
    save(tmp_path)
    (tmp_path / name).write_text(content, encoding="utf-8")

    with pytest.raises(RunError):
        read_run(tmp_path)
