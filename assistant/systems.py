"""The compared systems: each one turns a question into an Outcome.

Only the failures listed here become an error outcome: anything else is a bug and propagates.
"""

from dataclasses import dataclass, replace
from enum import Enum

from assistant.answer import (
    INSUFFICIENT,
    SCHEMA_WITH_DOCUMENTS,
    SCHEMA_WITHOUT_DOCUMENTS,
    InvalidReply,
    Statement,
    parse_reply,
)
from assistant.decision import Rejected, decide
from assistant.model import Completion, Messages, Model, ModelError, ModelUnavailable
from assistant.prompt import clean_question, with_documents, without_documents
from assistant.retrieval import Searcher, SearchResult, SearchUnavailable


class Kind(Enum):
    ANSWER = "answer"
    ABSTENTION = "abstention"
    ERROR = "error"


class Reason(Enum):
    """Why there is no answer."""

    # Abstentions
    NOTHING_FOUND = "nothing_found"
    BELOW_THRESHOLD = "below_threshold"
    MODEL_INSUFFICIENT = "model_insufficient"
    CHECKS_FAILED = "checks_failed"
    # Errors
    SEARCH_UNAVAILABLE = "search_unavailable"
    MODEL_UNAVAILABLE = "model_unavailable"
    MODEL_ERROR = "model_error"
    INVALID_REPLY = "invalid_reply"


@dataclass(frozen=True)
class Outcome:
    """All that a saved run needs about one question."""

    kind: Kind
    reason: Reason | None = None  # None for an answer
    statements: tuple[Statement, ...] = ()  # what the user is shown
    rejected: tuple[Rejected, ...] = ()
    search: SearchResult | None = None
    completion: Completion | None = None  # None when the model was not called or failed
    detail: str | None = None  # errors only


@dataclass(frozen=True)
class ModelAlone:
    """System A: no documents."""

    model: Model

    def answer(self, question: str) -> Outcome:
        return _ask(self.model, without_documents(question), SCHEMA_WITHOUT_DOCUMENTS)


@dataclass(frozen=True)
class BasicRag:
    """System B: search, then answer, with no checks."""

    model: Model
    searcher: Searcher

    def answer(self, question: str) -> Outcome:
        question = clean_question(question)
        search = _search(self.searcher, question)
        if isinstance(search, Outcome):
            return search
        return _ask_with_passages(self.model, question, search)


@dataclass(frozen=True)
class CiteOrAbstain:
    """System C: relevance threshold, then checks in code on what the model says."""

    model: Model
    searcher: Searcher
    threshold: float  # no default: it is chosen on the development questions

    def answer(self, question: str) -> Outcome:
        question = clean_question(question)
        search = _search(self.searcher, question)
        if isinstance(search, Outcome):
            return search
        # Written so that a similarity that cannot be compared (NaN) does not pass.
        if not search.similarity >= self.threshold:
            return Outcome(Kind.ABSTENTION, Reason.BELOW_THRESHOLD, search=search)

        outcome = _ask_with_passages(self.model, question, search)
        if outcome.kind is not Kind.ANSWER:
            return outcome
        decision = decide(outcome.statements, search.passages)
        if not decision.kept:
            return replace(
                outcome,
                kind=Kind.ABSTENTION,
                reason=Reason.CHECKS_FAILED,
                statements=(),
                rejected=decision.rejected,
            )
        return replace(outcome, statements=decision.kept, rejected=decision.rejected)


# B and C both go through the two functions below, so that they see the same search and prompt.
def _search(searcher: Searcher, question: str) -> SearchResult | Outcome:
    """Return what was found, or the outcome when there is nothing to show the model."""
    try:
        search = searcher.search(question)
    except SearchUnavailable as error:
        return _error(Reason.SEARCH_UNAVAILABLE, error)
    if not search.passages:
        return Outcome(Kind.ABSTENTION, Reason.NOTHING_FOUND, search=search)
    return search


def _ask_with_passages(model: Model, question: str, search: SearchResult) -> Outcome:
    messages = with_documents(question, search.passages)
    return _ask(model, messages, SCHEMA_WITH_DOCUMENTS, search)


def _ask(
    model: Model, messages: Messages, schema: dict, search: SearchResult | None = None
) -> Outcome:
    """Call the model and read its reply. The statements are not checked."""
    try:
        completion = model.complete(messages, schema)
    except ModelUnavailable as error:
        return _error(Reason.MODEL_UNAVAILABLE, error, search)
    except ModelError as error:
        return _error(Reason.MODEL_ERROR, error, search)

    try:
        reply = parse_reply(completion.text, with_documents=search is not None)
    except InvalidReply as error:
        return _error(Reason.INVALID_REPLY, error, search, completion)

    if reply.result == INSUFFICIENT:
        return Outcome(
            Kind.ABSTENTION, Reason.MODEL_INSUFFICIENT, search=search, completion=completion
        )
    return Outcome(Kind.ANSWER, statements=reply.statements, search=search, completion=completion)


def _error(
    reason: Reason,
    error: Exception,
    search: SearchResult | None = None,
    completion: Completion | None = None,
) -> Outcome:
    return Outcome(Kind.ERROR, reason, search=search, completion=completion, detail=str(error))
