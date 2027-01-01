"""Ask a system every question of a set and save what happened."""

import argparse
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from typing import Protocol

from assistant.answer import SCHEMA_WITH_DOCUMENTS, SCHEMA_WITHOUT_DOCUMENTS
from assistant.model import HttpModel, Model, ModelError, ModelUnavailable
from assistant.prompt import (
    SYSTEM_WITH_DOCUMENTS,
    SYSTEM_WITHOUT_DOCUMENTS,
    clean_question,
    without_documents,
)
from assistant.retrieval import Searcher, SearchUnavailable
from assistant.settings import Settings, SettingsError, load_settings
from assistant.systems import BasicRag, CiteOrAbstain, Kind, ModelAlone, Outcome
from tools import questions as question_files
from tools.questions import Question
from tools.runs import (
    FORMAT_VERSION,
    INFO_NAME,
    SYSTEMS,
    Commit,
    Result,
    RunInfo,
    append_result,
    create_folder,
    open_results,
    write_info,
)

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
TIMEOUT_SECONDS = 120
WARM_UP_TIMEOUT_SECONDS = 300  # the first call also loads the model
MAX_TOKENS = 1500
SEED = 42
CRASH = "crash"
WARM_UP_QUESTION = "Qu'est-ce qu'une entreprise ?"
SEARCH_OPTIONS = ("candidates", "limit", "rrf_constant")  # fields of SearchParameters


class System(Protocol):
    def answer(self, question: str) -> Outcome: ...


class WarmUpFailed(Exception):
    """The model or the search failed before the first question: nothing was written."""


class Refused(Exception):
    """The run must not be started."""


@dataclass(frozen=True)
class Metadata:
    """What the caller knows about a run. Nothing secret or local: it is all published."""

    system: str
    question_set: str
    questions_sha256: str
    model_version: str | None
    generation: dict
    system_prompt: str
    reply_schema: dict
    threshold: float | None
    search: dict | None
    commit: Commit


def run(
    system: System,
    questions: Sequence[Question],
    folder: Path,
    metadata: Metadata,
    *,
    model: Model,
    warm_up_model: Model | None = None,
    searcher: Searcher | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Path:
    """Record one run in a new folder inside `folder`, and return it.

    `model` must be the one the system uses. `warm_up_model` is the same one with more time to
    answer, when given. `searcher` is the one the system uses, if it searches. An interruption
    propagates and leaves the run marked incomplete.
    """
    # Checked before anything is written: these are mistakes in the file, not results.
    cleaned = [(question.id, clean_question(question.question)) for question in questions]
    if len({identifier for identifier, _ in cleaned}) != len(cleaned):
        raise ValueError("two questions have the same id")

    # The search first: it is the quicker one to fail.
    if searcher is not None:
        _warm_up_search(searcher)
    _warm_up(warm_up_model or model)

    started = now()
    info = RunInfo(
        format_version=FORMAT_VERSION,
        system=metadata.system,
        question_set=metadata.question_set,
        questions_sha256=metadata.questions_sha256,
        question_count=len(cleaned),
        started_at=started.isoformat(),
        ended_at=None,
        model=_public_name(model.name),
        models_returned=(),
        model_version=metadata.model_version,
        generation=metadata.generation,
        system_prompt=metadata.system_prompt,
        reply_schema=metadata.reply_schema,
        threshold=metadata.threshold,
        search=metadata.search,
        commit=metadata.commit,
        warm_up=True,
        complete=False,
    )
    path = create_folder(folder, started.date(), metadata.system)
    try:
        write_info(path, info)
    except (TypeError, ValueError):
        # Metadata that cannot be saved: leave no empty run behind.
        (path / f"{INFO_NAME}.tmp").unlink(missing_ok=True)
        path.rmdir()
        raise

    returned: dict[str, None] = {}  # an ordered set
    complete = False
    try:
        with open_results(path) as file:
            for identifier, question in cleaned:
                result, name = _ask(system, identifier, question)
                if name is not None:
                    returned[_public_name(name)] = None
                append_result(file, result)
        complete = True
    finally:
        ended = now().isoformat()
        write_info(
            path,
            replace(info, ended_at=ended, models_returned=tuple(returned), complete=complete),
        )
    return path


def _warm_up(model: Model) -> None:
    """Have the model loaded before the first measured call: loading can exceed the timeout."""
    try:
        model.complete(without_documents(WARM_UP_QUESTION), SCHEMA_WITHOUT_DOCUMENTS)
    except (ModelUnavailable, ModelError) as error:
        raise WarmUpFailed(f"the warm-up call to the model failed: {error}") from None
    except Exception as error:  # noqa: BLE001 - any failure stops before the run
        kind = type(error).__name__
        raise WarmUpFailed(f"the warm-up call to the model failed: {kind}") from None


def _warm_up_search(searcher: Searcher) -> None:
    """The first search is slower than the others: it must not be a measured one."""
    try:
        searcher.search(WARM_UP_QUESTION)
    except SearchUnavailable as error:
        raise WarmUpFailed(f"the warm-up search failed: {error}") from None
    except Exception as error:  # noqa: BLE001 - any failure stops before the run
        raise WarmUpFailed(f"the warm-up search failed: {type(error).__name__}") from None


def _ask(system: System, identifier: str, question: str) -> tuple[Result, str | None]:
    """The result of one question, and the model name the service returned."""
    start = time.perf_counter()
    try:
        outcome = system.answer(question)
        seconds = time.perf_counter() - start
        search, completion = outcome.search, outcome.completion
        similarity = search.similarity if search else None
        result = Result(
            id=identifier,
            question=question,
            kind=outcome.kind,
            reason=outcome.reason.value if outcome.reason else None,
            statements=outcome.statements,
            rejected=outcome.rejected,
            passages=search.passages if search else (),
            # JSON has no NaN nor infinity.
            similarity=similarity if similarity is None or isfinite(similarity) else None,
            raw_text=completion.text if completion else None,
            model_seconds=completion.seconds if completion else None,
            total_seconds=seconds,
            prompt_tokens=completion.prompt_tokens if completion else None,
            completion_tokens=completion.completion_tokens if completion else None,
            finish_reason=completion.finish_reason if completion else None,
            detail=outcome.detail,
        )
        return result, completion.model if completion else None
    except Exception as error:  # noqa: BLE001 - a crash is a result of the run
        # Only the type: the text of an unforeseen exception may hold a secret.
        result = Result(
            id=identifier,
            question=question,
            kind=Kind.ERROR,
            reason=CRASH,
            statements=(),
            rejected=(),
            passages=(),
            similarity=None,
            raw_text=None,
            model_seconds=None,
            total_seconds=time.perf_counter() - start,
            prompt_tokens=None,
            completion_tokens=None,
            finish_reason=None,
            detail=type(error).__name__,
        )
        return result, None


def _public_name(model: str) -> str:
    """Some local services name a model by its file: keep the file name only."""
    if re.match(r"[/~.\\]|[A-Za-z]:", model) or "\\" in model:
        return re.split(r"[/\\]", model)[-1]
    return model


def build_searcher(
    settings: Settings, chosen: dict[str, int], device: str
) -> tuple[Searcher, dict]:
    """The search of systems B and C, with its settings and index information to save.

    The only place to connect it. What it returns is published: no address, no path.
    """
    # Imported here: the model alone runs without any search or embedding code.
    from assistant.search import HybridSearcher, SearchParameters, read_index_info
    from pipeline.embed import LocalEmbedder

    parameters = SearchParameters(**chosen)
    info = read_index_info(settings.database_url)
    try:
        embedder = LocalEmbedder(info.model_name, info.model_revision, device)
    except ImportError:
        raise SearchUnavailable(
            "the local dependencies are not installed: uv sync --group local"
        ) from None
    except Exception as error:  # noqa: BLE001 - its text may hold a path or an address
        raise SearchUnavailable(
            f"cannot load the embedding model {info.model_name} ({type(error).__name__})"
        ) from None
    searcher = HybridSearcher(settings.database_url, embedder, parameters)
    return searcher, asdict(parameters) | asdict(info) | {"device": device}


def git_commit(root: Path) -> Commit:
    def git(*args: str) -> str:
        command = ["git", "-C", str(root), *args]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()

    try:
        tracked = git("status", "--porcelain", "--untracked-files=no")
        # New files in runs/ are results, not code: one test run must not block the next.
        new = git("ls-files", "--others", "--exclude-standard", "--", ":(top,exclude)runs/")
        return Commit(git("rev-parse", "HEAD"), bool(tracked or new))
    except (OSError, subprocess.CalledProcessError):
        raise Refused("cannot read the Git commit of the code") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.run", description=__doc__)
    parser.add_argument("--system", choices=SYSTEMS, required=True)
    parser.add_argument("--questions", type=Path, required=True, help="question file")
    parser.add_argument("--set", choices=question_files.PREFIXES, required=True)
    parser.add_argument("--threshold", type=_finite, help="only for cite-or-abstain")
    parser.add_argument("--model-version", help="label of the model's version, saved with the run")
    # No default here: they belong to SearchParameters, which the model alone does not load.
    for name in SEARCH_OPTIONS:
        parser.add_argument(_flag(name), type=int, help="search setting, not for model-alone")
    parser.add_argument(
        "--device",
        choices=("cpu", "cuda"),
        help="where questions are embedded (default: cpu), not for model-alone",
    )
    args = parser.parse_args(argv)
    if (args.system == "cite-or-abstain") != (args.threshold is not None):
        parser.error("--threshold is required for cite-or-abstain and refused otherwise")
    for name in (*SEARCH_OPTIONS, "device"):
        if args.system == "model-alone" and getattr(args, name) is not None:
            parser.error(f"{_flag(name)} is refused for model-alone, which does not search")

    try:
        path = _start(args)
    except KeyboardInterrupt:
        print("interrupted: a run that was started stays incomplete", file=sys.stderr)
        return 130
    except (Refused, SearchUnavailable, SettingsError, WarmUpFailed, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"saved: {path}")
    return 0


def _start(args: argparse.Namespace) -> Path:
    digest = question_files.file_hash(args.questions)
    questions = _read_questions(args.questions, args.set)
    commit = git_commit(ROOT)
    if args.set == "test":
        _check_test_run(args.questions, commit)

    searches = args.system != "model-alone"
    settings = load_settings(env_file=ROOT / ".env", require_database=searches)
    model = HttpModel(settings, TIMEOUT_SECONDS, MAX_TOKENS, SEED)
    searcher = search = None
    prompt, schema = SYSTEM_WITHOUT_DOCUMENTS, SCHEMA_WITHOUT_DOCUMENTS
    if not searches:
        system = ModelAlone(model)
    else:
        chosen = {
            name: getattr(args, name) for name in SEARCH_OPTIONS if getattr(args, name) is not None
        }
        # cpu by default: the answering model occupies the graphics card.
        searcher, search = build_searcher(settings, chosen, args.device or "cpu")
        prompt, schema = SYSTEM_WITH_DOCUMENTS, SCHEMA_WITH_DOCUMENTS
        if args.system == "basic-rag":
            system = BasicRag(model, searcher)
        else:
            system = CiteOrAbstain(model, searcher, args.threshold)

    metadata = Metadata(
        system=args.system,
        question_set=args.set,
        questions_sha256=digest,
        model_version=args.model_version,
        generation={
            "temperature": 0,  # fixed by HttpModel
            "max_tokens": MAX_TOKENS,
            "seed": SEED,
            "timeout_seconds": TIMEOUT_SECONDS,
        },
        system_prompt=prompt,
        reply_schema=schema,
        threshold=args.threshold,
        search=search,
        commit=commit,
    )
    warm_up_model = HttpModel(settings, WARM_UP_TIMEOUT_SECONDS, MAX_TOKENS, SEED)
    return run(
        system,
        questions,
        RUNS,
        metadata,
        model=model,
        warm_up_model=warm_up_model,
        searcher=searcher,
    )


def _read_questions(path: Path, name: str) -> tuple[Question, ...]:
    loaded = question_files.load_questions(path)
    if loaded.problems:
        raise Refused("the question file has problems: " + "; ".join(loaded.problems))
    # Otherwise the test file could be run as development, without the checks of a test run.
    if loaded.set != name:
        raise Refused(f"the question file holds the {loaded.set} set, not {name}")
    if not loaded.questions:
        raise Refused("the question file has no question")
    return loaded.questions


def _check_test_run(path: Path, commit: Commit) -> None:
    hash_path = question_files.HASH_PATH
    if not hash_path.exists():
        raise Refused(f"the test set is not frozen: there is no {hash_path.name}")
    frozen = question_files.check_frozen(path, hash_path)
    if not frozen.ok:
        raise Refused(frozen.message)
    if commit.uncommitted:
        raise Refused("a test run needs a Git tree without uncommitted changes")


def _flag(name: str) -> str:
    return "--" + name.replace("_", "-")


def _finite(text: str) -> float:
    value = float(text)
    if not isfinite(value):
        raise argparse.ArgumentTypeError("the threshold must be a finite number")
    return value


if __name__ == "__main__":
    sys.exit(main())
