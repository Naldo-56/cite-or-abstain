import json

import pytest

from assistant.answer import SCHEMA_WITHOUT_DOCUMENTS, Statement
from assistant.model import FakeModel, ModelError, ModelUnavailable
from assistant.prompt import EmptyQuestion, QuestionTooLong, without_documents
from assistant.systems import Kind, ModelAlone, Outcome, Reason

QUESTION = "Quel est le seuil de la franchise ?"


def reply(*statements, result="answer"):
    return json.dumps({"result": result, "statements": list(statements)})


def test_model_alone_answers():
    model = FakeModel([reply({"text": "Le seuil est de 37 500 €."})])

    outcome = ModelAlone(model).answer(f"  {QUESTION}\n")

    assert outcome.kind is Kind.ANSWER
    assert outcome.reason is None
    assert outcome.statements == (Statement("Le seuil est de 37 500 €."),)
    assert outcome.search is None
    assert outcome.completion.text == reply({"text": "Le seuil est de 37 500 €."})
    assert model.received == [without_documents(QUESTION)]


def test_model_alone_is_given_the_schema_without_documents():
    class SchemaSpy(FakeModel):
        def complete(self, messages, schema):
            self.schema = schema
            return super().complete(messages, schema)

    model = SchemaSpy([reply({"text": "Oui."})])
    ModelAlone(model).answer(QUESTION)

    assert model.schema == SCHEMA_WITHOUT_DOCUMENTS


@pytest.mark.parametrize("statements", [(), ({"text": "Peut-être 37 500 €."},)])
def test_model_alone_abstains_when_insufficient(statements):
    model = FakeModel([reply(*statements, result="insufficient")])

    outcome = ModelAlone(model).answer(QUESTION)

    assert outcome.kind is Kind.ABSTENTION
    assert outcome.reason is Reason.MODEL_INSUFFICIENT
    assert outcome.statements == ()
    assert outcome.completion is not None


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (ModelUnavailable("the model service timed out"), Reason.MODEL_UNAVAILABLE),
        (ModelError("HTTP 400 from the model service"), Reason.MODEL_ERROR),
    ],
)
def test_model_failure_is_an_error(failure, reason):
    outcome = ModelAlone(FakeModel([failure])).answer(QUESTION)

    assert outcome == Outcome(Kind.ERROR, reason, detail=str(failure))


def test_invalid_reply_is_an_error_that_keeps_the_raw_text():
    outcome = ModelAlone(FakeModel(["pas du JSON"])).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ERROR, Reason.INVALID_REPLY)
    assert outcome.detail == "not valid JSON"
    assert outcome.completion.text == "pas du JSON"
    assert outcome.statements == ()


def test_a_programming_error_propagates():
    with pytest.raises(KeyError):
        ModelAlone(FakeModel([KeyError("bug")])).answer(QUESTION)


@pytest.mark.parametrize(
    ("question", "mistake"), [(" \x00 ", EmptyQuestion), ("a" * 501, QuestionTooLong)]
)
def test_a_bad_question_is_the_caller_s_mistake(question, mistake):
    model = FakeModel([])

    with pytest.raises(mistake):
        ModelAlone(model).answer(question)
    assert model.received == []
