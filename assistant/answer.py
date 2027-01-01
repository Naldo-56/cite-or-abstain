"""The reply of the answering model: its JSON schemas and a strict reader."""

import json
from dataclasses import dataclass

ANSWER = "answer"
INSUFFICIENT = "insufficient"


def _closed_object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _reply_schema(statement: dict) -> dict:
    return _closed_object(
        {
            "result": {"type": "string", "enum": [ANSWER, INSUFFICIENT]},
            "statements": {"type": "array", "items": _closed_object(statement)},
        }
    )


SCHEMA_WITH_DOCUMENTS = _reply_schema(
    {
        "text": {"type": "string"},
        "passage": {"type": "integer"},
        "quote": {"type": "string"},
        "needed": {"type": "boolean"},
    }
)

SCHEMA_WITHOUT_DOCUMENTS = _reply_schema({"text": {"type": "string"}})


@dataclass(frozen=True)
class Statement:
    """One statement. Without documents, only the text is set."""

    text: str
    passage: int | None = None
    quote: str | None = None
    # True when the question is not answered without this statement.
    needed: bool | None = None


@dataclass(frozen=True)
class Reply:
    result: str
    statements: tuple[Statement, ...]


class InvalidReply(Exception):
    """The model's text is not a reply that follows the schema."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def parse_reply(raw: str, with_documents: bool) -> Reply:
    """Read the model's text, without repairing anything.

    Whether a passage number exists and a quote is in it is not checked here.
    """
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise InvalidReply("not valid JSON") from None

    schema = SCHEMA_WITH_DOCUMENTS if with_documents else SCHEMA_WITHOUT_DOCUMENTS
    _check_keys(data, schema, "reply")

    result = data["result"]
    if result not in (ANSWER, INSUFFICIENT):
        raise InvalidReply("unknown result")
    if not isinstance(data["statements"], list):
        raise InvalidReply("statements is not a list")
    if result == INSUFFICIENT:
        # Nothing of it is shown, so a badly formed explanation is no reason to refuse it.
        return Reply(result, ())

    item_schema = schema["properties"]["statements"]["items"]
    statements = tuple(_statement(item, item_schema) for item in data["statements"])
    if not statements:
        raise InvalidReply("answer with no statement")
    return Reply(result, statements)


def _check_keys(value: object, schema: dict, where: str) -> None:
    if not isinstance(value, dict):
        raise InvalidReply(f"{where} is not an object")
    if value.keys() != schema["properties"].keys():
        raise InvalidReply(f"{where} has missing or extra keys")


# Exact types: bool is a subclass of int, and true must not stand for passage 1.
_TYPES = {"string": str, "integer": int, "boolean": bool}


def _statement(item: object, schema: dict) -> Statement:
    _check_keys(item, schema, "statement")
    for name, rule in schema["properties"].items():
        if type(item[name]) is not _TYPES[rule["type"]]:
            raise InvalidReply(f"{name} has the wrong type")
        if rule["type"] == "string" and not item[name].strip():
            raise InvalidReply(f"blank {name}")
    return Statement(**item)
