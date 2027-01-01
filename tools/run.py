"""Ask a system every question of a set and save what happened."""

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from typing import Protocol

from assistant.answer import SCHEMA_WITHOUT_DOCUMENTS
from assistant.model import Model, ModelError, ModelUnavailable
from assistant.prompt import clean_question, without_documents
from assistant.systems import Kind, Outcome
from tools.questions import Question
from tools.runs import (
    FORMAT_VERSION,
    INFO_NAME,
    Commit,
    Result,
    RunInfo,
    append_result,
    create_folder,
    open_results,
    write_info,
)

CRASH = "crash"
WARM_UP_QUESTION = "Qu'est-ce qu'une entreprise ?"


class System(Protocol):
    def answer(self, question: str) -> Outcome: ...


class WarmUpFailed(Exception):
    """The model did not answer before the first question: nothing was written."""


@dataclass(frozen=True)
class Metadata:
    """What the caller knows about a run. Nothing secret or local: it is all published."""

    system: str
    question_set: str
    questions_sha256: str
    model_version: str | None
    generation: dict
    system_prompt: str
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
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Path:
    """Record one run in a new folder inside `folder`, and return it.

    `model` must be the one the system uses. An interruption propagates and leaves the run
    marked incomplete.
    """
    # Checked before anything is written: these are mistakes in the file, not results.
    cleaned = [(question.id, clean_question(question.question)) for question in questions]
    if len({identifier for identifier, _ in cleaned}) != len(cleaned):
        raise ValueError("two questions have the same id")

    _warm_up(model)

    started = now()
    info = RunInfo(
        format_version=FORMAT_VERSION,
        system=metadata.system,
        question_set=metadata.question_set,
        questions_sha256=metadata.questions_sha256,
        started_at=started.isoformat(),
        ended_at=None,
        model=_public_name(model.name),
        models_returned=(),
        model_version=metadata.model_version,
        generation=metadata.generation,
        system_prompt=metadata.system_prompt,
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
