"""The messages sent to the answering model, in French.

Question and passages travel as one JSON document, so that their text cannot pass for
anything else than a value.
"""

import json
import unicodedata

MAX_QUESTION_LENGTH = 500


class QuestionError(ValueError):
    """The question cannot be sent to a model."""


class EmptyQuestion(QuestionError):
    pass


class QuestionTooLong(QuestionError):
    pass


def clean_question(question: str) -> str:
    """Remove control characters and outer spaces, then check the length."""
    # Line breaks and tabs become spaces so that words do not stick together.
    kept = (
        " " if char.isspace() else char
        for char in question
        if char.isspace() or unicodedata.category(char) not in ("Cc", "Cs")
    )
    cleaned = "".join(kept).strip()
    if not cleaned:
        raise EmptyQuestion("the question is empty")
    if len(cleaned) > MAX_QUESTION_LENGTH:
        raise QuestionTooLong(f"the question is longer than {MAX_QUESTION_LENGTH} characters")
    return cleaned


def _messages(system: str, document: dict) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(document, ensure_ascii=False)},
    ]
