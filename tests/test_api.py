"""The local service, with a fake model and a fake search."""

import json
import logging
import threading
from datetime import date

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.index import snapshot_date
from api.reply import DISCLAIMER
from assistant.model import FakeModel, ModelError, ModelUnavailable
from assistant.retrieval import SearchResult, SearchUnavailable
from assistant.systems import CiteOrAbstain
from pipeline.passages import Passage

URL = "https://entreprendre.service-public.gouv.fr/vosdroits/F1"
SECRET = "secret-word"


def passage(number: int, sheet: str = "F1", notice: str | None = None) -> Passage:
    return Passage(
        id=f"{sheet}:{number:04}",
        sheet_id=sheet,
        sheet_title=f"Fiche {sheet}",
        theme=None,
        updated=date(2026, 12, 1),
        url=URL,
        path=("Durée",),
        conditions=("Micro-entreprise",),
        text="Le bail d’été dure 6 mois au maximum.",
        notice=notice,
    )


class FakeSearcher:
    def __init__(self, similarity=0.9, error=None, passages=None):
        self.result = SearchResult(
            passages or (passage(1, notice="Les règles changent."), passage(2), passage(3, "F2")),
            similarity,
        )
        self.error = error

    def search(self, question):
        if self.error:
            raise self.error
        return self.result


def model_reply(quote="Le bail d'été dure 6 mois au maximum."):
    statement = {"text": "**Au plus** 6 mois.", "passage": 1, "quote": quote, "needed": True}
    return json.dumps({"result": "answer", "statements": [statement]})


def client(replies=(), searcher=None, check=lambda: "2027-01-01", answer=None):
    system = CiteOrAbstain(FakeModel(replies), searcher or FakeSearcher(), 0.55)
    app = create_app(answer or system.answer, check)
    return TestClient(app, base_url="http://127.0.0.1:8000")


def ask(http, question="Combien de temps ?"):
    return http.post("/api/questions", json={"question": question})


def test_an_answer_quotes_the_sheet_in_its_own_words():
    response = ask(client([model_reply()]))

    body = response.json()
    assert (response.status_code, body["kind"], body["reason"]) == (200, "answer", None)
    assert body["statements"] == [
        {
            "text": "**Au plus** 6 mois.",
            "quote": "Le bail d’été dure 6 mois au maximum.",
            "sheet_title": "Fiche F1",
            "sheet_url": URL,
            "sheet_date": "2026-12-01",
            "conditions": ["Micro-entreprise"],
            "section_path": ["Durée"],
            "notice": "Les règles changent.",
        }
    ]
    assert body["disclaimer"] == DISCLAIMER
    assert "Licence Ouverte 2.0" in body["source"]["credit"]
    assert "01/01/2027" in body["source"]["credit"]


def test_an_abstention_lists_each_close_sheet_once():
    body = ask(client(searcher=FakeSearcher(similarity=0.1))).json()

    assert (body["kind"], body["reason"]) == ("abstention", "below_threshold")
    assert [sheet["sheet_title"] for sheet in body["closest_sheets"]] == ["Fiche F1", "Fiche F2"]
    assert body["statements"] == []
    assert body["disclaimer"] == DISCLAIMER


def test_a_quote_that_is_not_in_the_sheet_is_never_shown():
    body = ask(client([model_reply("Le bail dure douze ans sans limite.")])).json()

    assert (body["kind"], body["reason"]) == ("abstention", "checks_failed")
    assert "douze ans" not in json.dumps(body)


@pytest.mark.parametrize(
    ("replies", "searcher", "reason"),
    [
        ([ModelUnavailable(f"{SECRET} http://10.0.0.1")], None, "model_unavailable"),
        ([ModelError(SECRET)], None, "model_error"),
        (["not json"], None, "invalid_reply"),
        ([], FakeSearcher(error=SearchUnavailable(SECRET)), "search_unavailable"),
        ([], FakeSearcher(error=RuntimeError(SECRET)), "internal_error"),
    ],
)
def test_a_failure_is_a_technical_error_without_detail(replies, searcher, reason):
    response = ask(client(replies, searcher))

    body = response.json()
    assert response.status_code >= 500
    assert (body["kind"], body["reason"]) == ("error", reason)
    assert body["message"].startswith("Erreur technique")
    assert body["closest_sheets"] == []
    assert SECRET not in response.text and "10.0.0.1" not in response.text


def test_without_an_index_nothing_is_answered():
    def check():
        raise SearchUnavailable("the search index has not been built")

    http = client(check=check, answer=lambda question: pytest.fail("answered"))

    response = ask(http)
    assert (response.status_code, response.json()["reason"]) == (503, "not_ready")
    health = http.get("/api/health")
    assert (health.status_code, health.json()) == (503, {"status": "not_ready"})


def test_an_unknown_date_of_the_sheets_is_said():
    body = ask(client(searcher=FakeSearcher(similarity=0.1), check=lambda: None)).json()

    assert body["source"]["credit"].endswith("version de date inconnue.")


def test_health():
    assert client().get("/api/health").json() == {"status": "ok"}


def test_the_question_is_cleaned():
    searcher = FakeSearcher(similarity=0.1)
    seen = []
    searcher.search = lambda question: seen.append(question) or searcher.result

    ask(client(searcher=searcher), "  Quel\nbail ?\x00 ")

    assert seen == ["Quel bail ?"]


@pytest.mark.parametrize(
    ("body", "status", "reason"),
    [
        (json.dumps({"question": SECRET * 50}), 422, "question_too_long"),
        (json.dumps({"question": " \n "}), 422, "empty_question"),
        (json.dumps({"question": SECRET, "threshold": 0}), 422, "invalid_request"),
        (json.dumps({"question": [SECRET]}), 422, "invalid_request"),
        (json.dumps([SECRET]), 422, "invalid_request"),
        (f'{{"question": "{SECRET}', 400, "invalid_request"),
        (json.dumps({"question": SECRET * 1000}), 413, "request_too_large"),
    ],
)
def test_a_bad_request_is_refused_and_not_repeated(body, status, reason):
    http = client(answer=lambda question: pytest.fail("answered"))

    response = http.post(
        "/api/questions", content=body, headers={"Content-Type": "application/json"}
    )

    assert (response.status_code, response.json()["reason"]) == (status, reason)
    assert not response.json()["message"].startswith("Erreur technique")
    assert "inconnue" not in response.json()["source"]["credit"]
    assert SECRET not in response.text


def test_500_characters_are_accepted():
    assert ask(client(searcher=FakeSearcher(similarity=0.1)), "é" * 500).status_code == 200


def test_another_content_type_is_refused():
    http = client(answer=lambda question: pytest.fail("answered"))

    response = http.post(
        "/api/questions", content='{"question": "a"}', headers={"Content-Type": "text/plain"}
    )

    assert response.status_code == 415


def test_one_question_at_a_time():
    started, release = threading.Event(), threading.Event()
    system = CiteOrAbstain(FakeModel([]), FakeSearcher(similarity=0.1), 0.55)

    def slow(question):
        started.set()
        release.wait(5)
        return system.answer(question)

    with client(answer=slow) as http:
        first = []
        thread = threading.Thread(target=lambda: first.append(ask(http)))
        thread.start()
        assert started.wait(5)
        second = ask(http)
        release.set()
        thread.join(5)
        third = ask(http)

    assert (second.status_code, second.json()["reason"]) == (503, "busy")
    assert second.headers["Retry-After"]
    assert first[0].status_code == third.status_code == 200


def test_another_host_name_is_refused_and_no_other_origin_is_allowed():
    http = client()
    headers = {"Host": "attacker.example", "Origin": "http://attacker.example"}

    assert http.get("/api/health", headers=headers).status_code == 400
    assert http.get("/api/health", headers={"Host": "localhost:8000"}).status_code == 200
    preflight = http.options(
        "/api/questions",
        headers={"Origin": "http://attacker.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in preflight.headers
    assert preflight.status_code == 405


def test_no_generated_documentation():
    http = client()

    assert [http.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3


def test_a_question_is_not_logged(caplog):
    caplog.set_level(logging.DEBUG)
    http = client(searcher=FakeSearcher(error=RuntimeError(SECRET)))

    ask(http, f"{SECRET} ?")

    assert "a question failed: RuntimeError" in caplog.messages
    assert SECRET not in caplog.text


def test_the_date_of_the_sheets_comes_from_the_download_or_the_manifest(tmp_path):
    folder = tmp_path / "2027-02-03"
    folder.mkdir()
    record = {"sha256": "new", "last_modified": "2027-02-03T04:00:00+00:00"}
    (folder / "snapshot.json").write_text(json.dumps(record), encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"sha256": "old", "snapshot_date": "2027-01-01"}', encoding="utf-8")

    assert snapshot_date("new", tmp_path, manifest) == "2027-02-03"
    assert snapshot_date("old", tmp_path, manifest) == "2027-01-01"
    assert snapshot_date("other", tmp_path, manifest) is None
