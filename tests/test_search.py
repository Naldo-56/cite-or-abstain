import socket
import time
import traceback
from dataclasses import replace
from datetime import date

import psycopg
import pytest

from assistant import search
from assistant.retrieval import SearchResult, SearchUnavailable
from assistant.search import HybridSearcher, Ranked, SearchParameters, fuse
from pipeline.embed import FakeEmbedder
from pipeline.passages import Passage
from pipeline.store import Hit, IndexInfo, create_schema, replace_all


def passage(id="F1:0001", text="Le texte.") -> Passage:
    return Passage(
        id=id,
        sheet_id="F1",
        sheet_title="Guide",
        theme=None,
        updated=date(2026, 5, 4),
        url="https://example.org/F1",
        path=(),
        conditions=(),
        text=text,
    )


def hits(*ids):
    return [Hit(passage(id), 0.0) for id in ids]


def order(ranked):
    return [(each.passage.id, each.meaning_rank, each.keyword_rank) for each in ranked]


def test_fusion_adds_the_reciprocal_ranks():
    # With 60: b = 1/62 + 1/61, c = 1/63 + 1/63, a = 1/61, d = 1/62
    ranked = fuse(hits("a", "b", "c"), hits("b", "d", "c"), 60)

    assert order(ranked) == [("b", 2, 1), ("c", 3, 3), ("a", 1, None), ("d", None, 2)]


def test_the_constant_changes_the_order():
    # a: 1/(k+1). b: twice 1/(k+4), which is larger only when k > 2
    meaning = hits("a", "x", "y", "b")
    keywords = hits("u", "v", "w", "b")

    assert fuse(meaning, keywords, 60)[0].passage.id == "b"
    assert fuse(meaning, keywords, 0)[0].passage.id == "a"


def test_fusion_breaks_ties_on_the_id():
    ranked = fuse(hits("z", "b"), hits("b", "z"), 60)
    assert [each.passage.id for each in ranked] == ["b", "z"]

    # With 0: a = 1/2 exactly equals b = 1/4 + 1/4
    ranked = fuse(hits("x", "a", "y", "b"), hits("u", "v", "w", "b"), 0)
    assert [each.passage.id for each in ranked] == ["u", "x", "a", "b", "v", "w", "y"]


def test_fusion_of_nothing_is_empty():
    assert fuse([], [], 60) == []
    assert fuse([], hits("a"), 60) == [Ranked(passage("a"), None, 1)]


@pytest.mark.parametrize("values", [{"candidates": 0}, {"limit": 0}, {"rrf_constant": -1}])
def test_parameters_that_make_no_sense_are_refused(values):
    with pytest.raises(ValueError):
        SearchParameters(**values)


def build(database_url, passages, dimension=16, model="fake", revision=None):
    info = IndexInfo("abc", model, revision, dimension, "123")
    vectors = FakeEmbedder(dimension).embed_passages([each.context for each in passages])
    with psycopg.connect(database_url) as conn:
        create_schema(conn, dimension)
        replace_all(conn, passages, vectors, info)


TVA = passage("F1:0001", "La franchise en base de TVA")
BAIL = passage("F1:0002", "Le bail commercial dure neuf ans")
CONGES = passage("F1:0003", "Les salariés ont des congés")


def test_search_returns_the_merged_passages_up_to_the_limit(database_url):
    build(database_url, [CONGES, BAIL, TVA])
    searcher = HybridSearcher(database_url, FakeEmbedder(), SearchParameters(limit=2))

    result = searcher.search(TVA.context)

    assert result.passages[0] == TVA
    assert len(result.passages) == 2


def test_the_similarity_is_the_best_cosine_and_not_the_fusion_score(database_url):
    build(database_url, [BAIL, TVA])
    searcher = HybridSearcher(database_url, FakeEmbedder())

    assert searcher.search(TVA.context).similarity == pytest.approx(1.0)


def test_a_passage_found_by_one_list_only_is_kept(database_url):
    build(database_url, [BAIL, TVA])
    searcher = HybridSearcher(database_url, FakeEmbedder())

    ranking = searcher.rank("franchise")

    assert {each.passage.id: each.keyword_rank for each in ranking.passages} == {
        "F1:0001": 1,
        "F1:0002": None,
    }


def test_the_similarity_does_not_come_from_the_keyword_list(database_url):
    build(database_url, [BAIL, TVA])
    embedder = FakeEmbedder()
    # The vector of one passage and the words of the other
    embedder.embed_query = lambda text: FakeEmbedder().embed_query(BAIL.context)
    searcher = HybridSearcher(database_url, embedder, SearchParameters(candidates=1))

    ranking = searcher.rank("franchise")

    assert order(ranking.passages) == [("F1:0001", None, 1), ("F1:0002", 1, None)]
    assert ranking.similarity == pytest.approx(1.0)


def test_an_empty_index_gives_no_result(database_url):
    build(database_url, [])

    result = HybridSearcher(database_url, FakeEmbedder()).search("La TVA")

    assert result == SearchResult((), None)


@pytest.mark.parametrize(
    "change", [{"name": "other"}, {"revision": "other-commit"}, {"dimension": 32}]
)
def test_an_index_built_with_another_model_is_refused(database_url, change):
    build(database_url, [TVA])
    embedder = FakeEmbedder()
    vars(embedder).update(change)

    with pytest.raises(SearchUnavailable, match="another embedding model"):
        HybridSearcher(database_url, embedder).search("La TVA")


def test_a_missing_index_is_unavailable(database_url):
    searcher = HybridSearcher(database_url, FakeEmbedder())

    with pytest.raises(SearchUnavailable, match="not been built"):
        searcher.search("La TVA")

    with psycopg.connect(database_url) as conn:
        create_schema(conn, 16)
    with pytest.raises(SearchUnavailable, match="not been built"):
        searcher.search("La TVA")


def test_an_index_from_an_older_version_is_unavailable(database_url):
    with psycopg.connect(database_url) as conn:
        conn.execute("CREATE TABLE index_info (snapshot_sha256 text)")

    with pytest.raises(SearchUnavailable, match="older version"):
        HybridSearcher(database_url, FakeEmbedder()).search("La TVA")


def shown(error):
    """All that a log or a saved run could hold about an exception."""
    return "".join(traceback.format_exception(error))


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://someone:hidden-password@127.0.0.1:1/cite",
        "hidden-password is not a connection string",
    ],
)
def test_an_unreachable_database_is_unavailable_without_secrets(url):
    with pytest.raises(SearchUnavailable) as error:
        HybridSearcher(url, FakeEmbedder()).search("La TVA")

    for secret in ("hidden-password", "someone", "127.0.0.1"):
        assert secret not in shown(error.value)


def test_a_silent_server_does_not_block_for_long(monkeypatch):
    monkeypatch.setattr(search, "CONNECT_TIMEOUT_SECONDS", 2)
    with socket.create_server(("127.0.0.1", 0)) as server:
        url = f"postgresql://127.0.0.1:{server.getsockname()[1]}/cite"
        started = time.monotonic()

        with pytest.raises(SearchUnavailable):
            HybridSearcher(url, FakeEmbedder()).search("La TVA")

    assert time.monotonic() - started < 5


def test_a_failure_during_the_search_is_unavailable_without_secrets(database_url, monkeypatch):
    build(database_url, [TVA])

    def fail(*args):
        raise psycopg.OperationalError("server at secret-host closed the connection")

    monkeypatch.setattr(search, "search_by_keywords", fail)

    with pytest.raises(SearchUnavailable) as error:
        HybridSearcher(database_url, FakeEmbedder()).search("La TVA")

    assert "secret-host" not in shown(error.value)


@pytest.mark.parametrize("bug", [TypeError("bug"), psycopg.errors.SyntaxError("bug")])
def test_programming_errors_propagate(database_url, monkeypatch, bug):
    build(database_url, [TVA])

    def fail(*args):
        raise bug

    monkeypatch.setattr(search, "search_by_keywords", fail)

    with pytest.raises(type(bug)):
        HybridSearcher(database_url, FakeEmbedder()).search("La TVA")


def test_a_rebuild_during_a_search_does_not_mix_two_indexes(database_url, monkeypatch):
    build(database_url, [TVA])
    original = search.search_by_keywords

    def rebuild_first(*args):
        build(database_url, [replace(BAIL, text="franchise")])
        return original(*args)

    monkeypatch.setattr(search, "search_by_keywords", rebuild_first)

    ranking = HybridSearcher(database_url, FakeEmbedder()).rank("franchise")

    assert order(ranking.passages) == [("F1:0001", 1, 1)]


@pytest.fixture
def command(monkeypatch, tmp_path, database_url):
    """The command over a stub model, which records how it was loaded."""
    loaded = []

    def load(model_name, revision=None, device=None):
        loaded.append((model_name, revision, device))
        embedder = FakeEmbedder()
        embedder.name, embedder.revision = model_name, revision
        return embedder

    monkeypatch.setattr(search, "LocalEmbedder", load)
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.chdir(tmp_path)  # no .env file of the developer
    return loaded


def test_the_command_shows_each_passage_and_its_ranks(database_url, command, capsys):
    tva = replace(TVA, path=("Impôts", "TVA"), conditions=("Vous vendez",))
    build(database_url, [tva, BAIL], model="some/model", revision="abc123")

    assert search.main(["franchise"]) == 0

    output = capsys.readouterr().out
    assert command == [("some/model", "abc123", "cpu")]
    for expected in (
        "F1:0001  Guide",
        "Headings: Impôts > TVA",
        "Conditions: Vous vendez",
        "by keywords: 1",
        "by keywords: -",
        "Best similarity: 0.",
    ):
        assert expected in output


def test_the_command_takes_a_limit_and_a_device(database_url, command, capsys):
    build(database_url, [TVA, BAIL])

    assert search.main(["franchise", "--limit", "1", "--device", "cuda"]) == 0

    assert command == [("fake", None, "cuda")]
    output = capsys.readouterr().out
    assert "F1:0001" in output
    assert "F1:0002" not in output


def test_the_command_says_when_nothing_is_found(database_url, command, capsys):
    build(database_url, [])

    assert search.main(["franchise"]) == 0
    assert "Nothing found." in capsys.readouterr().out


def test_the_command_reports_a_missing_index(command, capsys):
    assert search.main(["franchise"]) == 1

    assert "not been built" in capsys.readouterr().err
    assert command == []


def test_the_command_does_not_show_the_database_url(command, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://someone:hidden-password@127.0.0.1:1/cite")

    assert search.main(["franchise"]) == 1

    output = capsys.readouterr()
    assert "cannot connect" in output.err
    for secret in ("hidden-password", "someone", "127.0.0.1"):
        assert secret not in output.out + output.err


@pytest.mark.parametrize("limit", ["0", "-1", "x"])
def test_the_command_refuses_a_limit_below_one(limit):
    with pytest.raises(SystemExit):
        search.main(["franchise", "--limit", limit])
