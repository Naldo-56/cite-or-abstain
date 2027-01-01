import json
from datetime import date

import pytest

from assistant.answer import SCHEMA_WITH_DOCUMENTS, SCHEMA_WITHOUT_DOCUMENTS, Statement
from assistant.decision import Rejected
from assistant.model import FakeModel, ModelError, ModelUnavailable
from assistant.prompt import EmptyQuestion, QuestionTooLong, with_documents, without_documents
from assistant.quote_check import QuoteReason
from assistant.retrieval import SearchResult, SearchUnavailable
from assistant.systems import BasicRag, CiteOrAbstain, Kind, ModelAlone, Outcome, Reason
from pipeline.passages import Passage

QUESTION = "Quel est le seuil de la franchise ?"


def reply(*statements, result="answer"):
    return json.dumps({"result": result, "statements": list(statements)})


def passage(text="Le seuil de la franchise est fixé à 37 500 € par an.", notice=None):
    return Passage(
        "F1:0001",
        "F1",
        "La franchise en base de TVA",
        None,
        date(2026, 3, 1),
        "https://example.org/F1",
        ("Seuils",),
        (),
        text,
        notice,
    )


def found(*passages, similarity=0.8):
    return SearchResult(passages or (passage(),), similarity)


NOTHING = SearchResult((), None)


class FakeSearcher:
    def __init__(self, result):
        self.result = result
        self.questions = []

    def search(self, question):
        self.questions.append(question)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def statement(quote="fixé à 37 500 €", text="Le seuil est de 37 500 €.", number=1, needed=True):
    return {"text": text, "passage": number, "quote": quote, "needed": needed}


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


def test_basic_rag_shows_the_statements_unchecked():
    invented = statement("une citation inventée de toutes pièces", "Le seuil est de 1 €.", 7)
    model = FakeModel([reply(invented)])
    searcher = FakeSearcher(found(similarity=0.01))

    outcome = BasicRag(model, searcher).answer(f"  {QUESTION}\x00\n")

    assert outcome.kind is Kind.ANSWER
    assert outcome.statements == (Statement(**invented),)
    assert outcome.search == searcher.result
    assert searcher.questions == [QUESTION]
    assert model.received == [with_documents(QUESTION, searcher.result.passages)]


def test_basic_rag_is_given_the_schema_with_documents():
    class SchemaSpy(FakeModel):
        def complete(self, messages, schema):
            self.schema = schema
            return super().complete(messages, schema)

    model = SchemaSpy([reply(statement())])
    BasicRag(model, FakeSearcher(found())).answer(QUESTION)

    assert model.schema == SCHEMA_WITH_DOCUMENTS


def test_basic_rag_does_not_call_the_model_when_nothing_is_found():
    model = FakeModel([])

    outcome = BasicRag(model, FakeSearcher(NOTHING)).answer(QUESTION)

    assert outcome == Outcome(Kind.ABSTENTION, Reason.NOTHING_FOUND, search=NOTHING)
    assert model.received == []


def test_basic_rag_abstains_when_insufficient():
    model = FakeModel([reply(statement(), result="insufficient")])

    outcome = BasicRag(model, FakeSearcher(found())).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ABSTENTION, Reason.MODEL_INSUFFICIENT)
    assert outcome.statements == ()


def test_search_unavailable_is_an_error():
    model = FakeModel([])
    searcher = FakeSearcher(SearchUnavailable("the database is unreachable"))

    outcome = BasicRag(model, searcher).answer(QUESTION)

    assert outcome == Outcome(
        Kind.ERROR, Reason.SEARCH_UNAVAILABLE, detail="the database is unreachable"
    )
    assert model.received == []


def test_a_bug_in_the_search_propagates():
    with pytest.raises(TypeError):
        BasicRag(FakeModel([]), FakeSearcher(TypeError("bug"))).answer(QUESTION)


@pytest.mark.parametrize(
    ("model_reply", "reason"),
    [
        (ModelUnavailable("down"), Reason.MODEL_UNAVAILABLE),
        (ModelError("refused"), Reason.MODEL_ERROR),
        (reply({"text": "Sans citation."}), Reason.INVALID_REPLY),
    ],
)
def test_errors_after_the_search_keep_the_passages(model_reply, reason):
    searcher = FakeSearcher(found())

    outcome = BasicRag(FakeModel([model_reply]), searcher).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ERROR, reason)
    assert outcome.search == searcher.result


def cite(model, result=None, threshold=0.5):
    return CiteOrAbstain(model, FakeSearcher(result or found()), threshold)


def test_the_threshold_has_no_default():
    with pytest.raises(TypeError):
        CiteOrAbstain(FakeModel([]), FakeSearcher(found()))


def test_cite_or_abstain_answers_with_a_proven_statement():
    model = FakeModel([reply(statement())])

    outcome = cite(model).answer(QUESTION)

    assert outcome.kind is Kind.ANSWER
    assert outcome.reason is None
    assert outcome.statements == (Statement(**statement()),)
    assert outcome.rejected == ()
    assert outcome.search == found()
    assert outcome.completion is not None


def test_basic_rag_and_cite_or_abstain_send_the_same_messages():
    result = found(passage(), passage("Autre texte « cité ».", "Règles modifiées."))
    basic_model, cite_model = FakeModel([reply(statement())]), FakeModel([reply(statement())])
    basic_searcher, cite_searcher = FakeSearcher(result), FakeSearcher(result)
    question = f" {QUESTION}\x00\t"

    BasicRag(basic_model, basic_searcher).answer(question)
    CiteOrAbstain(cite_model, cite_searcher, 0.5).answer(question)

    assert basic_model.received == cite_model.received
    assert basic_searcher.questions == cite_searcher.questions == [QUESTION]


@pytest.mark.parametrize("similarity", [0.49, -0.2, float("nan")])
def test_below_the_threshold_the_model_is_not_called(similarity):
    model = FakeModel([])
    result = found(similarity=similarity)

    outcome = cite(model, result).answer(QUESTION)

    # The closest passages are kept: the page shows them.
    assert outcome == Outcome(Kind.ABSTENTION, Reason.BELOW_THRESHOLD, search=result)
    assert model.received == []


def test_a_similarity_equal_to_the_threshold_passes():
    model = FakeModel([reply(statement())])

    outcome = cite(model, found(similarity=0.5)).answer(QUESTION)

    assert outcome.kind is Kind.ANSWER


def test_nothing_found_comes_before_the_threshold():
    model = FakeModel([])

    outcome = cite(model, NOTHING).answer(QUESTION)

    assert outcome == Outcome(Kind.ABSTENTION, Reason.NOTHING_FOUND, search=NOTHING)
    assert model.received == []


def test_cite_or_abstain_abstains_when_insufficient_whatever_the_statements():
    outcome = cite(FakeModel([reply(statement(), result="insufficient")])).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ABSTENTION, Reason.MODEL_INSUFFICIENT)
    assert outcome.statements == outcome.rejected == ()


def test_failed_checks_abstain_and_record_why():
    wrong = statement(text="Le seuil est de 39 000 €.")

    outcome = cite(FakeModel([reply(statement(), wrong)])).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ABSTENTION, Reason.CHECKS_FAILED)
    assert outcome.statements == ()
    assert outcome.rejected == (Rejected(Statement(**wrong), QuoteReason.OK, ("39 000 €",)),)
    assert outcome.search == found()
    assert outcome.completion.text == reply(statement(), wrong)


def test_an_unneeded_failure_is_dropped_from_the_answer():
    extra = statement("une citation inventée ici", "Autre chose.", needed=False)

    outcome = cite(FakeModel([reply(statement(), extra)])).answer(QUESTION)

    assert outcome.kind is Kind.ANSWER
    assert outcome.statements == (Statement(**statement()),)
    assert outcome.rejected == (Rejected(Statement(**extra), QuoteReason.NOT_FOUND, ()),)


def test_search_unavailable_is_an_error_for_cite_or_abstain():
    result = SearchUnavailable("the database is unreachable")

    outcome = cite(FakeModel([]), result).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ERROR, Reason.SEARCH_UNAVAILABLE)


@pytest.mark.parametrize(
    ("model_reply", "reason"),
    [
        (ModelUnavailable("down"), Reason.MODEL_UNAVAILABLE),
        (ModelError("refused"), Reason.MODEL_ERROR),
        ("pas du JSON", Reason.INVALID_REPLY),
    ],
)
def test_a_failure_is_never_an_abstention(model_reply, reason):
    outcome = cite(FakeModel([model_reply])).answer(QUESTION)

    assert (outcome.kind, outcome.reason) == (Kind.ERROR, reason)
    assert outcome.search == found()
