import json
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from assistant.answer import Statement
from assistant.model import Completion, FakeModel, ModelError, ModelUnavailable
from assistant.retrieval import SearchResult, SearchUnavailable
from assistant.systems import BasicRag, CiteOrAbstain, Kind, ModelAlone
from pipeline.passages import Passage
from tools.questions import Question
from tools.run import Metadata, WarmUpFailed, run
from tools.runs import Commit, read_run

PASSAGE = Passage(
    "F1:0001",
    "F1",
    "La franchise en base de TVA",
    None,
    date(2026, 3, 1),
    "https://example.org/F1",
    ("Seuils",),
    (),
    "Le seuil est fixé à 37 500 € par an.",
)
METADATA = Metadata(
    system="model-alone",
    question_set="development",
    questions_sha256="a" * 64,
    model_version="v1",
    generation={"temperature": 0},
    system_prompt="Réponds.",
    threshold=None,
    search=None,
    commit=Commit("b" * 40, False),
)
MOMENT = datetime(2027, 1, 1, 10, 0, tzinfo=UTC)
WARM = json.dumps({"result": "insufficient", "statements": []})
SECRET = "sk-planted at http://planted.example/v1 for /home/planted"


def questions(count=3):
    return [
        Question(f"D{n:02}", "answer", f" Question {n} é ?\n", "answer", facts=("planted fact",))
        for n in range(1, count + 1)
    ]


def alone(text="Oui."):
    return json.dumps({"result": "answer", "statements": [{"text": text}]})


def record(tmp_path, replies, count=3, metadata=METADATA):
    model = FakeModel([WARM, *replies])
    path = run(
        ModelAlone(model), questions(count), tmp_path, metadata, model=model, now=lambda: MOMENT
    )
    return read_run(path)


def written(folder):
    return "".join(p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file())


def test_questions_are_recorded_in_file_order(tmp_path):
    saved = record(tmp_path, [alone("Un."), alone("Deux."), alone("Trois.")])

    assert [r.id for r in saved.results] == ["D01", "D02", "D03"]
    assert [r.question for r in saved.results] == [f"Question {n} é ?" for n in (1, 2, 3)]
    first = saved.results[0]
    assert (first.kind, first.reason) == (Kind.ANSWER, None)
    assert first.statements == (Statement("Un."),)
    assert first.raw_text == alone("Un.")
    assert (first.model_seconds, first.finish_reason) == (0.0, "stop")
    assert first.total_seconds >= 0
    info = saved.info
    assert (info.system, info.question_set, info.model) == ("model-alone", "development", "fake")
    assert info.models_returned == ("fake",)
    assert info.started_at == info.ended_at == "2027-01-01T10:00:00+00:00"
    assert info.warm_up and info.complete


def test_the_warm_up_call_is_not_a_result(tmp_path):
    saved = record(tmp_path, [alone()], count=1)

    assert len(saved.results) == 1


def test_expected_answers_are_not_in_the_run(tmp_path):
    record(tmp_path, [alone()], count=1)

    assert "planted fact" not in written(tmp_path)


def test_a_crash_is_recorded_and_the_run_continues(tmp_path):
    saved = record(tmp_path, [alone(), RuntimeError(SECRET), alone()])

    crashed = saved.results[1]
    assert (crashed.kind, crashed.reason) == (Kind.ERROR, "crash")
    assert crashed.detail == "RuntimeError"
    assert saved.results[2].kind is Kind.ANSWER
    assert saved.info.complete
    assert "planted" not in written(tmp_path).replace("planted fact", "")


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (ModelUnavailable("the model service timed out"), "model_unavailable"),
        (ModelError("refused"), "model_error"),
        ("pas du JSON", "invalid_reply"),
    ],
)
def test_model_failures_are_results(tmp_path, failure, reason):
    result = record(tmp_path, [failure], count=1).results[0]

    assert (result.kind, result.reason) == (Kind.ERROR, reason)
    assert result.detail


def test_an_interruption_keeps_the_finished_lines(tmp_path):
    class Interrupted(ModelAlone):
        def answer(self, question):
            if "2" in question:
                raise KeyboardInterrupt
            return super().answer(question)

    model = FakeModel([WARM, alone()])
    with pytest.raises(KeyboardInterrupt):
        run(Interrupted(model), questions(), tmp_path, METADATA, model=model, now=lambda: MOMENT)

    saved = read_run(tmp_path / "2027-01-01-model-alone")
    assert [r.id for r in saved.results] == ["D01"]
    assert not saved.info.complete
    assert saved.info.ended_at
    assert saved.info.models_returned == ("fake",)


def test_a_second_run_does_not_touch_the_first(tmp_path):
    record(tmp_path, [alone("Premier.")], count=1)
    before = written(tmp_path / "2027-01-01-model-alone")

    record(tmp_path, [alone("Second.")], count=1)

    assert written(tmp_path / "2027-01-01-model-alone") == before
    assert read_run(tmp_path / "2027-01-01-model-alone-2").results[0].statements


@pytest.mark.parametrize(
    "failure", [ModelUnavailable("the model service timed out"), RuntimeError(SECRET)]
)
def test_a_failed_warm_up_writes_nothing(tmp_path, failure):
    model = FakeModel([failure])

    with pytest.raises(WarmUpFailed, match="warm-up") as raised:
        run(ModelAlone(model), questions(), tmp_path / "runs", METADATA, model=model)

    assert "planted" not in str(raised.value)
    assert not (tmp_path / "runs").exists()


def test_two_questions_with_one_id_are_refused_before_any_call(tmp_path):
    model = FakeModel([])

    with pytest.raises(ValueError, match="same id"):
        run(ModelAlone(model), questions(1) * 2, tmp_path, METADATA, model=model)

    assert model.received == []


def test_metadata_that_cannot_be_saved_leaves_no_folder(tmp_path):
    with pytest.raises(ValueError):
        record(tmp_path, [], metadata=replace(METADATA, search={"k": float("nan")}))

    assert list(tmp_path.iterdir()) == []


class FakeSearcher:
    def __init__(self, result):
        self.result = result

    def search(self, question):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def reply(quote="fixé à 37 500 €", result="answer"):
    statement = {"text": "C'est 37 500 €.", "passage": 1, "quote": quote, "needed": True}
    return json.dumps({"result": result, "statements": [statement]})


def found(similarity=0.8):
    return SearchResult((PASSAGE,), similarity)


@pytest.mark.parametrize(
    ("search", "model_reply", "kind", "reason"),
    [
        (found(), reply(), Kind.ANSWER, None),
        (SearchResult((), None), None, Kind.ABSTENTION, "nothing_found"),
        (found(0.1), None, Kind.ABSTENTION, "below_threshold"),
        (found(float("nan")), None, Kind.ABSTENTION, "below_threshold"),
        (found(), reply(result="insufficient"), Kind.ABSTENTION, "model_insufficient"),
        (found(), reply("une citation inventée ici"), Kind.ABSTENTION, "checks_failed"),
        (SearchUnavailable("unreachable"), None, Kind.ERROR, "search_unavailable"),
    ],
)
def test_every_outcome_of_a_search_is_saved(tmp_path, search, model_reply, kind, reason):
    model = FakeModel([WARM, model_reply] if model_reply else [WARM])
    system = CiteOrAbstain(model, FakeSearcher(search), 0.5)
    metadata = replace(METADATA, system="cite-or-abstain", threshold=0.5, search={"k": 5})

    saved = read_run(run(system, questions(1), tmp_path, metadata, model=model))

    (result,) = saved.results
    assert (result.kind, result.reason) == (kind, reason)
    assert result.passages == (() if isinstance(search, Exception) else search.passages)
    assert bool(result.rejected) == (reason == "checks_failed")
    assert (result.raw_text is None) == (model_reply is None)
    assert saved.info.threshold == 0.5


class NamedModel(FakeModel):
    name = "/home/planted/models/small.gguf"

    def complete(self, messages, schema):
        done = super().complete(messages, schema)
        return Completion(done.text, "C:\\Users\\planted\\small.gguf", 2.0, 10, 5, "stop")


def test_model_names_that_are_files_lose_their_directory(tmp_path):
    model = NamedModel([WARM, reply()])
    system = BasicRag(model, FakeSearcher(found()))

    saved = read_run(run(system, questions(1), tmp_path, METADATA, model=model))

    assert saved.info.model == "small.gguf"
    assert saved.info.models_returned == ("small.gguf",)
    assert (saved.results[0].prompt_tokens, saved.results[0].completion_tokens) == (10, 5)
    assert "planted" not in written(tmp_path).replace("planted fact", "")
