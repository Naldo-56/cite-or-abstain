"""The saved run: everything needed to recheck published numbers without a model or a key.

A run is a folder holding run.json and results.jsonl, described in runs/README.md.
"""

import json
import os
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields, is_dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from types import UnionType
from typing import TextIO, get_args, get_origin, get_type_hints

from assistant.answer import Statement
from assistant.decision import Rejected
from assistant.systems import Kind
from pipeline.passages import Passage

FORMAT_VERSION = 1
SYSTEMS = ("model-alone", "basic-rag", "cite-or-abstain")
INFO_NAME = "run.json"
RESULTS_NAME = "results.jsonl"


class RunError(ValueError):
    """The folder does not hold a run in this format."""


@dataclass(frozen=True)
class Commit:
    hash: str
    uncommitted: bool  # the code that ran may differ from the commit


@dataclass(frozen=True)
class RunInfo:
    format_version: int
    system: str
    question_set: str
    questions_sha256: str
    question_count: int
    started_at: str  # UTC, ISO 8601
    ended_at: str | None  # None while running, or when the process was killed
    model: str  # the name asked for
    models_returned: tuple[str, ...]  # the distinct names the service answered with
    model_version: str | None
    generation: dict
    system_prompt: str
    reply_schema: dict  # the JSON schema sent to the model
    threshold: float | None
    search: dict | None
    commit: Commit
    warm_up: bool
    complete: bool


@dataclass(frozen=True)
class Result:
    id: str
    question: str
    kind: Kind
    reason: str | None  # a value of systems.Reason, or "crash"
    statements: tuple[Statement, ...]
    rejected: tuple[Rejected, ...]
    passages: tuple[Passage, ...]  # in rank order
    similarity: float | None
    raw_text: str | None
    model_seconds: float | None
    total_seconds: float
    prompt_tokens: int | None
    completion_tokens: int | None
    finish_reason: str | None
    detail: str | None


@dataclass(frozen=True)
class Run:
    info: RunInfo
    results: tuple[Result, ...]


def create_folder(runs: Path, day: date, system: str) -> Path:
    """Make a new folder for a run. An existing one is never reused."""
    runs.mkdir(parents=True, exist_ok=True)
    name = f"{day.isoformat()}-{system}"
    number = 1
    while True:
        folder = runs / (name if number == 1 else f"{name}-{number}")
        try:
            folder.mkdir()
        except FileExistsError:
            number += 1
        else:
            return folder


def write_info(folder: Path, info: RunInfo) -> None:
    # Replaced in one step: a stop while writing must not leave half a file.
    temporary = folder / f"{INFO_NAME}.tmp"
    temporary.write_bytes(_encode(info, indent=2))
    os.replace(temporary, folder / INFO_NAME)


def open_results(folder: Path) -> TextIO:
    return open(folder / RESULTS_NAME, "x", encoding="utf-8", newline="\n")


def append_result(file: TextIO, result: Result) -> None:
    file.write(_encode(result).decode("utf-8"))
    file.flush()


def read_run(folder: str | Path) -> Run:
    """Read a run without repairing anything."""
    folder = Path(folder)
    data = _parse((folder / INFO_NAME).read_text(encoding="utf-8"), INFO_NAME)
    version = data.get("format_version") if isinstance(data, dict) else None
    if version != FORMAT_VERSION:
        raise RunError(f"unknown format version: {version!r}")
    info = _decode(RunInfo, data, INFO_NAME)

    # Not splitlines(): a text may hold U+2028, which is written as it is.
    *lines, rest = (folder / RESULTS_NAME).read_text(encoding="utf-8").split("\n")
    if rest:
        raise RunError(f"{RESULTS_NAME}: the last line is cut")
    results = []
    seen = set()
    for number, line in enumerate(lines, start=1):
        where = f"{RESULTS_NAME} line {number}"
        result = _decode(Result, _parse(line, where), where)
        if result.id in seen:
            raise RunError(f"{where}: duplicate question id {result.id}")
        seen.add(result.id)
        results.append(result)
    if info.complete and len(results) != info.question_count:
        raise RunError(
            f"{RESULTS_NAME}: {len(results)} results in a complete run of "
            f"{info.question_count} questions"
        )
    return Run(info, tuple(results))


def _encode(record: RunInfo | Result, indent: int | None = None) -> bytes:
    def plain(value: object) -> object:
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, date):
            return value.isoformat()
        raise TypeError(f"{type(value).__name__} cannot be saved")

    data = asdict(record)
    options = {"indent": indent, "default": plain, "allow_nan": False}
    try:
        return (json.dumps(data, ensure_ascii=False, **options) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        # A model can send half of a surrogate pair: only escaped can it be written.
        return (json.dumps(data, **options) + "\n").encode("ascii")


def _parse(text: str, where: str) -> object:
    def unique(pairs: Sequence[tuple[str, object]]) -> dict:
        data = dict(pairs)
        if len(data) != len(pairs):
            raise RunError(f"{where}: a key is repeated")
        return data

    try:
        return json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError:
        raise RunError(f"{where}: not valid JSON") from None


def _decode(kind: type, value: object, where: str) -> object:
    """Rebuild a value of the given type, refusing any other shape."""
    wrong = RunError(f"{where}: wrong type")
    if is_dataclass(kind):
        names = [field.name for field in fields(kind)]
        if not isinstance(value, dict):
            raise wrong
        if value.keys() != set(names):
            raise RunError(f"{where}: missing or extra keys")
        hints = get_type_hints(kind)
        return kind(**{n: _decode(hints[n], value[n], f"{where}: {n}") for n in names})
    if get_origin(kind) is UnionType:  # only "something or None" is used
        if value is None:
            return None
        (kind,) = (option for option in get_args(kind) if option is not type(None))
        return _decode(kind, value, where)
    if get_origin(kind) is tuple:
        if not isinstance(value, list):
            raise wrong
        return tuple(_decode(get_args(kind)[0], item, where) for item in value)
    if issubclass(kind, Enum) or kind is date:
        try:
            return kind(value) if kind is not date else date.fromisoformat(value)
        except (TypeError, ValueError):
            raise wrong from None
    if kind is float and type(value) is int:
        return float(value)
    if type(value) is not kind:
        raise wrong
    return value
