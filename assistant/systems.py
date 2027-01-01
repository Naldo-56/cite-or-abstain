"""The compared systems: each one turns a question into an Outcome.

Only the failures listed here become an error outcome: anything else is a bug and propagates.
"""

from dataclasses import dataclass
from enum import Enum

from assistant.answer import (
    INSUFFICIENT,
    SCHEMA_WITHOUT_DOCUMENTS,
    InvalidReply,
    Statement,
    parse_reply,
)
from assistant.model import Completion, Messages, Model, ModelError, ModelUnavailable
from assistant.prompt import without_documents
from assistant.retrieval import SearchResult


class Kind(Enum):
    ANSWER = "answer"
    ABSTENTION = "abstention"
    ERROR = "error"


class Reason(Enum):
    """Why there is no answer."""

    # Abstentions
    MODEL_INSUFFICIENT = "model_insufficient"
    # Errors
    MODEL_UNAVAILABLE = "model_unavailable"
    MODEL_ERROR = "model_error"
    INVALID_REPLY = "invalid_reply"


@dataclass(frozen=True)
class Outcome:
    """All that a saved run needs about one question."""

    kind: Kind
    reason: Reason | None = None  # None for an answer
    statements: tuple[Statement, ...] = ()  # what the user is shown
    search: SearchResult | None = None
    completion: Completion | None = None  # None when the model was not called or failed
    detail: str | None = None  # errors only


@dataclass(frozen=True)
class ModelAlone:
    """System A: no documents."""

    model: Model

    def answer(self, question: str) -> Outcome:
        return _ask(self.model, without_documents(question), SCHEMA_WITHOUT_DOCUMENTS)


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
