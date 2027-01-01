import json

import pytest

from assistant.answer import (
    SCHEMA_WITH_DOCUMENTS,
    SCHEMA_WITHOUT_DOCUMENTS,
    InvalidReply,
    Reply,
    Statement,
    parse_reply,
)

FULL = {"text": "Oui.", "passage": 1, "quote": "Le texte exact.", "needed": True}


def reply(result="answer", statements=(FULL,)):
    return json.dumps({"result": result, "statements": list(statements)})


def test_reply_with_documents():
    assert parse_reply(reply(), True) == Reply(
        "answer", (Statement("Oui.", 1, "Le texte exact.", True),)
    )


def test_reply_without_documents():
    parsed = parse_reply(reply(statements=[{"text": "Oui."}]), False)
    assert parsed == Reply("answer", (Statement("Oui."),))


def test_insufficient_may_be_empty_or_keep_its_statements():
    assert parse_reply(reply("insufficient", []), True) == Reply("insufficient", ())
    kept = parse_reply(reply("insufficient"), True)
    assert kept.result == "insufficient"
    assert len(kept.statements) == 1


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "Oui.",
        '{"result": "answer", "statements": [',
        "```json\n" + reply() + "\n```",
        reply() + " fin",
        "[" * 100_000,
    ],
)
def test_broken_json_is_not_repaired(raw):
    with pytest.raises(InvalidReply) as caught:
        parse_reply(raw, True)
    assert caught.value.reason == "not valid JSON"


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("[]", "reply is not an object"),
        ("null", "reply is not an object"),
        ('{"result": "answer"}', "reply has missing or extra keys"),
        ('{"result": "insufficient", "statements": [], "a": 1}', "reply has missing or extra keys"),
        (reply("maybe"), "unknown result"),
        (reply(1), "unknown result"),
        ('{"result": "answer", "statements": {}}', "statements is not a list"),
        (reply("answer", []), "answer with no statement"),
        (reply(statements=["Oui."]), "statement is not an object"),
        (reply(statements=[{"text": "Oui."}]), "statement has missing or extra keys"),
        (reply(statements=[{**FULL, "a": 1}]), "statement has missing or extra keys"),
        (reply(statements=[{**FULL, "text": 3}]), "text has the wrong type"),
        (reply(statements=[{**FULL, "passage": "1"}]), "passage has the wrong type"),
        (reply(statements=[{**FULL, "passage": 1.0}]), "passage has the wrong type"),
        (reply(statements=[{**FULL, "passage": True}]), "passage has the wrong type"),
        (reply(statements=[{**FULL, "quote": None}]), "quote has the wrong type"),
        (reply(statements=[{**FULL, "needed": 1}]), "needed has the wrong type"),
        (reply(statements=[{**FULL, "text": " \n"}]), "blank text"),
        (reply(statements=[{**FULL, "quote": ""}]), "blank quote"),
        (reply("insufficient", [{**FULL, "text": ""}]), "blank text"),
    ],
)
def test_invalid_replies(raw, reason):
    with pytest.raises(InvalidReply) as caught:
        parse_reply(raw, True)
    assert caught.value.reason == reason


def test_document_fields_are_refused_without_documents():
    with pytest.raises(InvalidReply):
        parse_reply(reply(), False)


@pytest.mark.parametrize("schema", [SCHEMA_WITH_DOCUMENTS, SCHEMA_WITHOUT_DOCUMENTS])
def test_schemas_are_strict(schema):
    for node in (schema, schema["properties"]["statements"]["items"]):
        assert node["additionalProperties"] is False
        assert node["required"] == list(node["properties"])


def test_statement_fields_of_each_schema():
    def fields(schema):
        return list(schema["properties"]["statements"]["items"]["properties"])

    assert fields(SCHEMA_WITH_DOCUMENTS) == ["text", "passage", "quote", "needed"]
    assert fields(SCHEMA_WITHOUT_DOCUMENTS) == ["text"]
