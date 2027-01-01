import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg
import pytest

from assistant.answer import SCHEMA_WITH_DOCUMENTS, SCHEMA_WITHOUT_DOCUMENTS, Statement
from assistant.model import Completion, FakeModel, ModelError, ModelUnavailable
from assistant.retrieval import SearchResult, SearchUnavailable
from assistant.systems import BasicRag, CiteOrAbstain, Kind, ModelAlone
from pipeline import embed
from pipeline.embed import FakeEmbedder
from pipeline.passages import Passage
from pipeline.store import IndexInfo, create_schema, replace_all
from tools import questions as question_files
from tools import run as command
from tools.questions import Question, file_hash
from tools.run import Metadata, Refused, WarmUpFailed, git_commit, run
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
    reply_schema=SCHEMA_WITHOUT_DOCUMENTS,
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
    assert info.question_count == 3
    assert info.reply_schema == SCHEMA_WITHOUT_DOCUMENTS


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
    assert saved.info.question_count == 3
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


def test_the_warm_up_can_have_its_own_model(tmp_path):
    warm_up, model = FakeModel([WARM]), FakeModel([alone()])

    run(ModelAlone(model), questions(1), tmp_path, METADATA, model=model, warm_up_model=warm_up)

    assert len(warm_up.received) == len(model.received) == 1
    assert "Question 1" in model.received[0][1]["content"]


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


PLANTED = {
    "DATABASE_URL": "postgresql://planted_user:planted_password@planted.example/db",
    "LLM_BASE_URL": "http://planted.example/v1",
    "LLM_MODEL": "small",
    "LLM_API_KEY": "sk-planted",
}
CLEAN = Commit("c" * 40, False)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """The command with planted settings, a fake model and temporary folders."""

    class Setup:
        def __init__(self):
            self.runs = tmp_path / "runs"
            self.hash_path = tmp_path / "test.sha256"
            self.commit = CLEAN
            self.warm_up_replies = [WARM]
            self.replies = [alone()]
            self.models = []

        def question_file(self, name="development"):
            path = tmp_path / f"{name}.json"
            item = {
                "id": "D01" if name == "development" else "T01",
                "type": "close",
                "question": "Une question ?",
                "expected": "abstain",
                "note": "planted fact",
            }
            data = {"set": name, "snapshot_sha256": "0" * 64, "questions": [item]}
            path.write_text(json.dumps(data), encoding="utf-8")
            return path

        def run(self, *options, system="model-alone", name="development", path=None):
            path = path or self.question_file(name)
            args = ["--system", system, "--questions", str(path), "--set", name]
            return command.main([*args, *options])

    setup = Setup()

    def fake_model(settings, timeout, max_tokens, seed):
        warming = timeout == command.WARM_UP_TIMEOUT_SECONDS
        model = FakeModel(setup.warm_up_replies if warming else setup.replies)
        model.name = settings.llm_model
        setup.models.append((timeout, max_tokens, seed))
        return model

    for name, value in PLANTED.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(command, "ROOT", tmp_path)
    monkeypatch.setattr(command, "RUNS", setup.runs)
    monkeypatch.setattr(command, "HttpModel", fake_model)
    monkeypatch.setattr(command, "git_commit", lambda root: setup.commit)
    monkeypatch.setattr(question_files, "HASH_PATH", setup.hash_path)
    return setup


def only_run(setup):
    (folder,) = setup.runs.iterdir()
    return read_run(folder)


def test_the_command_runs_the_model_alone(setup, capsys):
    assert setup.run("--model-version", "2026-12") == 0

    saved = only_run(setup)
    info = saved.info
    assert info.questions_sha256 == file_hash(setup.runs.parent / "development.json")
    assert (info.model, info.model_version, info.commit) == ("small", "2026-12", CLEAN)
    assert (info.threshold, info.search) == (None, None)
    assert info.system_prompt.startswith("Tu réponds")
    assert info.reply_schema == SCHEMA_WITHOUT_DOCUMENTS
    assert info.question_count == 1
    assert info.generation == {
        "temperature": 0,
        "max_tokens": 1500,
        "seed": 42,
        "timeout_seconds": 120,
    }
    assert setup.models == [(120, 1500, 42), (300, 1500, 42)]
    assert len(saved.results) == 1
    assert "saved:" in capsys.readouterr().out


MODEL_ALONE_SCRIPT = """
import sys
from pathlib import Path

from assistant.model import FakeModel
from tools import run as command

command.ROOT = Path(sys.argv[1])
command.RUNS = command.ROOT / "runs"
command.git_commit = lambda root: command.Commit("c" * 40, False)
command.HttpModel = lambda *args: FakeModel([sys.argv[3]])
code = command.main(
    ["--system", "model-alone", "--questions", sys.argv[2], "--set", "development"]
)
search = {"assistant.search", "pipeline.embed", "pipeline.store", "psycopg", "torch"}
print("loaded:", sorted(search & sys.modules.keys()))
sys.exit(code)
"""


def test_the_model_alone_needs_no_database_and_loads_no_search_code(setup):
    # A new process: the other tests have already loaded the search.
    env = {name: value for name, value in os.environ.items() if name != "DATABASE_URL"}
    path = setup.question_file()

    done = subprocess.run(
        [sys.executable, "-c", MODEL_ALONE_SCRIPT, str(path.parent), str(path), alone()],
        check=False,
        cwd=Path(command.__file__).parents[1],
        env=env,
        capture_output=True,
        text=True,
    )

    assert done.returncode == 0, done.stderr
    assert "loaded: []" in done.stdout
    assert only_run(setup).results[0].kind is Kind.ANSWER


def test_no_setting_or_local_path_reaches_the_files(setup):
    setup.replies = [RuntimeError(" ".join(PLANTED.values()))]

    assert setup.run() == 0

    text = written(setup.runs)
    assert "planted" not in text
    assert str(setup.runs.parent) not in text


SEARCHING = ["basic-rag", "cite-or-abstain"]
# The same text, so that the quote of the reply holds whichever passage ranks first.
OTHER_PASSAGE = replace(PASSAGE, id="F2:0001", sheet_id="F2")


def threshold_of(system):
    return ["--threshold", "0"] if system == "cite-or-abstain" else []


def build_index(url, model="some/model", revision="abc123"):
    passages = [PASSAGE, OTHER_PASSAGE]
    info = IndexInfo("0" * 64, model, revision, 16, "1" * 64)
    vectors = FakeEmbedder().embed_passages([p.context for p in passages])
    with psycopg.connect(url) as conn:
        create_schema(conn, 16)
        replace_all(conn, passages, vectors, info)


@pytest.fixture
def embedders(monkeypatch):
    """Stands in for the local embedding model, and records how it was loaded."""

    class Loader:
        def __init__(self):
            self.loaded = []
            self.questions = []
            self.load_failure = None
            self.failure = None
            self.dimension = 16

        def __call__(self, name, revision, device):
            self.loaded.append((name, revision, device))
            if self.load_failure:
                raise self.load_failure
            loader = self

            class Loaded(FakeEmbedder):
                def embed_query(self, text):
                    loader.questions.append(text)
                    if loader.failure:
                        raise loader.failure
                    return super().embed_query(text)

            embedder = Loaded(self.dimension)
            embedder.name, embedder.revision = name, revision
            return embedder

    loader = Loader()
    monkeypatch.setattr(embed, "LocalEmbedder", loader)
    return loader


@pytest.fixture
def index(setup, monkeypatch, database_url, embedders):
    """The command on a real index, with a password and a name that must not be saved."""
    url = f"{database_url} application_name=planted_application"
    build_index(url)
    monkeypatch.setenv("DATABASE_URL", url)
    setup.replies = [reply()]
    return setup


@pytest.mark.parametrize("system", SEARCHING)
def test_the_command_runs_a_system_that_searches(index, embedders, database_url, system):
    assert index.run(*threshold_of(system), system=system) == 0

    saved = only_run(index)
    assert (saved.info.system, saved.info.complete) == (system, True)
    assert "passages" in saved.info.system_prompt
    assert saved.info.reply_schema == SCHEMA_WITH_DOCUMENTS
    (result,) = saved.results
    assert result.kind is Kind.ANSWER
    assert {p.id for p in result.passages} == {PASSAGE.id, OTHER_PASSAGE.id}
    assert embedders.loaded == [("some/model", "abc123", "cpu")]
    assert saved.info.search == {
        "candidates": 50,
        "rrf_constant": 60,
        "limit": 5,
        "snapshot_sha256": "0" * 64,
        "model_name": "some/model",
        "model_revision": "abc123",
        "dimension": 16,
        "passages_sha256": "1" * 64,
        "device": "cpu",
    }
    text = written(index.runs)
    server = psycopg.conninfo.conninfo_to_dict(database_url)
    # The password itself may be an ordinary word, found in the name of a system
    password = (f"password={server['password']}", f":{server['password']}@")
    for secret in ("planted_", server["host"], server["dbname"], *password, "postgresql:"):
        assert secret not in text


def test_both_systems_that_search_record_the_same_search(index):
    for system in SEARCHING:
        assert index.run(*threshold_of(system), system=system) == 0

    first, second = (read_run(folder).info.search for folder in sorted(index.runs.iterdir()))
    assert first == second


@pytest.mark.parametrize("system", SEARCHING)
def test_the_search_options_are_used_and_recorded(index, embedders, system):
    options = ["--candidates", "3", "--limit", "1", "--rrf-constant", "7", "--device", "cuda"]

    assert index.run(*threshold_of(system), *options, system=system) == 0

    saved = only_run(index)
    search = saved.info.search
    assert (search["candidates"], search["limit"], search["rrf_constant"]) == (3, 1, 7)
    assert search["device"] == "cuda"
    assert embedders.loaded == [("some/model", "abc123", "cuda")]
    assert len(saved.results[0].passages) == 1


@pytest.mark.parametrize(
    "option",
    [["--candidates", "50"], ["--limit", "5"], ["--rrf-constant", "0"], ["--device", "cpu"]],
)
def test_the_model_alone_refuses_the_search_options(setup, capsys, option):
    with pytest.raises(SystemExit):
        setup.run(*option)

    assert f"{option[0]} is refused for model-alone" in capsys.readouterr().err
    assert not setup.runs.exists()


@pytest.mark.parametrize(
    "option", [["--candidates", "0"], ["--limit", "0"], ["--rrf-constant", "-1"]]
)
def test_search_settings_out_of_range_stop_the_command(index, embedders, capsys, option):
    assert index.run(*option, system="basic-rag") == 1

    assert "Invalid search parameters" in capsys.readouterr().err
    assert embedders.loaded == []
    assert not index.runs.exists()


@pytest.mark.parametrize("system", SEARCHING)
def test_one_unmeasured_search_comes_before_the_first_question(index, embedders, system):
    assert index.run(*threshold_of(system), system=system) == 0

    assert embedders.questions == [command.WARM_UP_QUESTION, "Une question ?"]
    assert len(only_run(index).results) == 1


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (SearchUnavailable("unreachable"), "the warm-up search failed: unreachable"),
        (RuntimeError(SECRET), "the warm-up search failed: RuntimeError"),
    ],
)
def test_a_failed_warm_up_search_stops_the_command(index, embedders, capsys, failure, message):
    embedders.failure = failure

    search_fails(index, capsys, message, "basic-rag")


def test_an_index_of_another_dimension_stops_the_command(index, embedders, capsys):
    embedders.dimension = 8

    search_fails(index, capsys, "built with another embedding model", "basic-rag")


def test_a_failed_warm_up_search_does_not_call_the_model(tmp_path):
    model = FakeModel([])
    searcher = FakeSearcher(SearchUnavailable("unreachable"))
    system = BasicRag(model, searcher)

    with pytest.raises(WarmUpFailed, match="warm-up search"):
        run(system, questions(), tmp_path / "runs", METADATA, model=model, searcher=searcher)

    assert model.received == []
    assert not (tmp_path / "runs").exists()


def search_fails(setup, capsys, message, system):
    assert setup.run(*threshold_of(system), system=system) == 1

    out, err = capsys.readouterr()
    assert err.startswith("error: ") and err.count("\n") == 1
    assert message in err
    for secret in ("planted", "password", "Traceback", "127.0.0.1"):
        assert secret not in out + err
    assert not setup.runs.exists()


@pytest.mark.parametrize("system", SEARCHING)
def test_an_unreachable_database_stops_the_command(setup, capsys, monkeypatch, system):
    # hostaddr: the planted host name is never looked up.
    url = "postgresql://planted_user:planted_password@planted.invalid:1/db?hostaddr=127.0.0.1"
    monkeypatch.setenv("DATABASE_URL", url)

    search_fails(setup, capsys, "cannot connect to the search database", system)


@pytest.mark.parametrize("system", SEARCHING)
def test_a_system_that_searches_needs_a_database_url(setup, capsys, monkeypatch, system):
    monkeypatch.delenv("DATABASE_URL")

    search_fails(setup, capsys, "Missing required settings: DATABASE_URL", system)


@pytest.mark.parametrize("schema", [False, True])
def test_a_missing_index_stops_the_command(setup, capsys, monkeypatch, database_url, schema):
    if schema:
        with psycopg.connect(database_url) as conn:
            create_schema(conn, 16)
    monkeypatch.setenv("DATABASE_URL", database_url)

    search_fails(setup, capsys, "the search index has not been built", "basic-rag")


@pytest.mark.parametrize("failure", [OSError(SECRET), ValueError(SECRET), RuntimeError(SECRET)])
def test_a_model_that_cannot_be_loaded_stops_the_command(index, embedders, capsys, failure):
    embedders.load_failure = failure

    message = f"cannot load the embedding model some/model ({type(failure).__name__})"
    search_fails(index, capsys, message, "basic-rag")


def test_missing_local_dependencies_stop_the_command(setup, capsys, monkeypatch, database_url):
    # The real loader: its first import fails before any model is looked for.
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setenv("DISABLE_SAFETENSORS_CONVERSION", "1")
    build_index(database_url, model="BAAI/bge-m3")
    monkeypatch.setenv("DATABASE_URL", database_url)

    search_fails(setup, capsys, "uv sync --group local", "basic-rag")


@pytest.mark.parametrize(
    ("system", "options"),
    [
        ("cite-or-abstain", []),
        ("cite-or-abstain", ["--threshold", "nan"]),
        ("model-alone", ["--threshold", "0.5"]),
        ("basic-rag", ["--threshold", "0"]),
    ],
)
def test_the_threshold_belongs_to_cite_or_abstain(setup, system, options):
    with pytest.raises(SystemExit):
        setup.run(*options, system=system)

    assert not setup.runs.exists()


def freeze(setup):
    path = setup.question_file("test")
    setup.hash_path.write_text(f"{file_hash(path)}  test.json\n", encoding="utf-8")
    return path


def test_a_frozen_test_set_can_be_run(setup):
    path = freeze(setup)

    assert setup.run(name="test", path=path) == 0

    assert only_run(setup).info.question_set == "test"


def refused(setup, capsys, message, **options):
    assert setup.run(**options) == 1
    assert message in capsys.readouterr().err
    assert setup.models == []
    assert not setup.runs.exists()


def test_a_test_set_that_is_not_frozen_is_refused(setup, capsys):
    refused(setup, capsys, "not frozen", name="test")


def test_a_wrong_hash_is_refused(setup, capsys):
    path = freeze(setup)
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")

    refused(setup, capsys, "differs from the frozen test set", name="test", path=path)


def test_uncommitted_changes_are_refused_for_the_test_set_only(setup, capsys):
    setup.commit = Commit("c" * 40, True)
    path = freeze(setup)

    refused(setup, capsys, "uncommitted changes", name="test", path=path)

    assert setup.run() == 0
    assert only_run(setup).info.commit.uncommitted


def test_the_test_file_cannot_be_run_as_development(setup, capsys):
    path = setup.question_file("test")

    refused(setup, capsys, "holds the test set", path=path)


def test_a_warm_up_that_fails_stops_the_command(setup, capsys):
    setup.warm_up_replies = [ModelUnavailable("the model service timed out")]

    assert setup.run() == 1

    assert "warm-up" in capsys.readouterr().err
    assert not setup.runs.exists()


def test_a_missing_question_file_is_an_error(setup, capsys, tmp_path):
    refused(setup, capsys, "error:", path=tmp_path / "absent.json")


def test_an_interrupted_command_says_so(setup, capsys, monkeypatch):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(command, "run", interrupt)

    assert setup.run() == 130
    assert "incomplete" in capsys.readouterr().err


def git(folder, *args):
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.org"]
    options = [*identity, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    subprocess.run(["git", "-C", str(folder), *options, *args], check=True)


def add_file(repository, name):
    path = repository / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x = 1\n", encoding="utf-8")
    return path


@pytest.fixture
def repository(tmp_path):
    git(tmp_path, "init", "--quiet")
    # A setting that hides new files must not hide them from the check.
    git(tmp_path, "config", "status.showUntrackedFiles", "no")
    for name in ("code.py", "runs/README.md", "runs/old/run.json"):
        add_file(tmp_path, name)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "--quiet", "-m", "Start")
    return tmp_path


def test_the_git_commit_of_a_clean_tree_is_read(repository):
    commit = git_commit(repository)

    assert len(commit.hash) == 40
    assert not commit.uncommitted


@pytest.mark.parametrize(
    "name", ["runs/new.json", "runs/2027-01-01-model-alone/run.json", 'runs/é " x/run.json']
)
def test_new_files_in_runs_are_not_uncommitted_changes(repository, name):
    add_file(repository, name)

    assert not git_commit(repository).uncommitted


@pytest.mark.parametrize("name", ["new.py", "é.py", "runs-old/run.json", "tools/runs/new.py"])
def test_new_files_elsewhere_are_uncommitted_changes(repository, name):
    add_file(repository, name)

    assert git_commit(repository).uncommitted


@pytest.mark.parametrize("name", ["code.py", "runs/README.md", "runs/old/run.json"])
@pytest.mark.parametrize("change", ["modified", "deleted", "staged"])
def test_a_change_to_a_tracked_file_is_uncommitted(repository, name, change):
    path = repository / name
    if change == "deleted":
        path.unlink()
    else:
        path.write_text("x = 2\n", encoding="utf-8")
    if change == "staged":
        git(repository, "add", name)

    assert git_commit(repository).uncommitted


def test_a_new_file_of_runs_that_is_staged_is_uncommitted(repository):
    add_file(repository, "runs/new.json")
    git(repository, "add", "runs")

    assert git_commit(repository).uncommitted


def test_a_folder_without_git_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    with pytest.raises(Refused):
        git_commit(tmp_path)
