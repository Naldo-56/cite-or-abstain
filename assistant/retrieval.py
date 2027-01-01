"""What the systems that search expect from a search. The search itself lives elsewhere."""

from dataclasses import dataclass
from typing import Protocol

from pipeline.passages import Passage


@dataclass(frozen=True)
class SearchResult:
    passages: tuple[Passage, ...]  # in rank order
    # Best cosine similarity between the question and any passage, None when nothing was found.
    similarity: float | None


class SearchUnavailable(Exception):
    """The search could not be run. The message is saved with the run: no secret in it."""


class Searcher(Protocol):
    def search(self, question: str) -> SearchResult: ...
