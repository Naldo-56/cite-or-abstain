"""The local assistant must run with the settings that were measured."""

import inspect
import json
from dataclasses import asdict
from pathlib import Path

from assistant import final
from assistant.model import HttpModel

RUN = Path(__file__).parents[1] / "runs" / "2027-01-01-cite-or-abstain-2" / "run.json"


def test_search_and_threshold_are_those_of_the_measured_run():
    measured = json.loads(RUN.read_text(encoding="utf-8"))
    search = measured["search"]

    assert asdict(final.SEARCH).items() <= search.items()
    assert final.EMBEDDING_MODEL == search["model_name"]
    assert final.EMBEDDING_REVISION == search["model_revision"]
    assert final.THRESHOLD == measured["threshold"]


def test_generation_defaults_are_those_of_the_measured_run():
    generation = json.loads(RUN.read_text(encoding="utf-8"))["generation"]
    defaults = inspect.signature(HttpModel).parameters

    assert defaults["max_tokens"].default == generation["max_tokens"]
    assert defaults["seed"].default == generation["seed"]
