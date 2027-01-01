from dataclasses import dataclass, replace
from datetime import date

import psycopg
import pytest

from pipeline.embed import FakeEmbedder
from pipeline.passages import Passage
from pipeline.store import (
    IndexInfo,
    create_schema,
    read_info,
    replace_all,
    search_by_keywords,
    search_by_meaning,
)


def passage(id="F1:0001", text="Le texte.", **changes) -> Passage:
    values = {
        "id": id,
        "sheet_id": id.split(":")[0],
        "sheet_title": "Micro-entreprise",
        "theme": "Création",
        "updated": date(2026, 5, 4),
        "url": "https://entreprendre.service-public.gouv.fr/vosdroits/F1",
        "path": (),
        "conditions": (),
        "text": text,
    }
    return Passage(**values | changes)


def test_context_gives_title_path_and_conditions_before_the_text():
    built = passage(
        path=("Impôts", "TVA"),
        conditions=("Vous vendez", "En ligne"),
        text="La franchise s'applique.",
    )

    assert built.context == (
        "Fiche : Micro-entreprise\n"
        "Section : Impôts > TVA\n"
        "Cas : Vous vendez > En ligne\n"
        "La franchise s'applique."
    )


def test_context_leaves_out_empty_path_and_conditions():
    assert passage().context == "Fiche : Micro-entreprise\nLe texte."


INFO = IndexInfo(snapshot_sha256="abc", model_name="fake", model_revision=None, dimension=16)


def build(conn, passages, info=INFO):
    embedder = FakeEmbedder(info.dimension)
    vectors = embedder.embed_passages([passage.context for passage in passages])
    replace_all(conn, passages, vectors, info)


@pytest.fixture
def store(conn):
    create_schema(conn, INFO.dimension)
    return conn


def stored_ids(conn):
    return [id for (id,) in conn.execute("SELECT id FROM passages ORDER BY id")]


def test_creating_the_schema_again_keeps_the_index(store):
    build(store, [passage()])

    create_schema(store, INFO.dimension)

    assert stored_ids(store) == ["F1:0001"]


def test_there_is_no_info_before_the_first_build(store):
    assert read_info(store) is None


def test_a_build_replaces_the_passages_and_the_info(store):
    build(store, [passage("F1:0001"), passage("F1:0002")])
    new_info = replace(INFO, snapshot_sha256="def", model_revision="123")

    build(store, [passage("F2:0001")], new_info)

    assert stored_ids(store) == ["F2:0001"]
    assert read_info(store) == new_info


def test_a_build_is_visible_to_other_connections(database_url, store):
    read_info(store)  # a read must not leave a transaction open that swallows the build

    build(store, [passage()])

    with psycopg.connect(database_url) as other:
        assert stored_ids(other) == ["F1:0001"]


def test_a_failed_build_keeps_the_old_index(store):
    build(store, [passage("F1:0001")])
    duplicated = [passage("F2:0001"), passage("F2:0001")]

    with pytest.raises(psycopg.errors.UniqueViolation):
        build(store, duplicated, replace(INFO, snapshot_sha256="def"))

    assert stored_ids(store) == ["F1:0001"]
    assert read_info(store) == INFO


@pytest.mark.parametrize("vectors", [[], [[1.0, 0.0]]])
def test_a_build_refuses_vectors_that_do_not_fit(store, vectors):
    build(store, [passage("F1:0001")])

    with pytest.raises(ValueError):
        replace_all(store, [passage("F2:0001")], vectors, INFO)

    assert stored_ids(store) == ["F1:0001"]


def test_a_build_can_change_the_dimension(store):
    build(store, [passage("F1:0001")])
    bigger = replace(INFO, model_name="bigger", dimension=32)

    build(store, [passage("F2:0001")], bigger)

    assert stored_ids(store) == ["F2:0001"]
    assert read_info(store) == bigger


def test_search_by_meaning_returns_the_nearest_passages_first(store):
    tva = passage("F1:0001", "La franchise en base de TVA", path=("Impôts",))
    bail = passage("F1:0002", "Le bail commercial dure neuf ans", conditions=("Local",))
    build(store, [bail, tva])

    hits = search_by_meaning(store, FakeEmbedder(16).embed_query(tva.context), limit=2)

    assert [hit.passage for hit in hits] == [tva, bail]
    assert hits[0].score == pytest.approx(1.0)
    assert hits[0].score > hits[1].score


def test_search_by_meaning_breaks_ties_on_the_id(store):
    build(store, [passage(f"F1:000{n}") for n in (3, 1, 2)])

    hits = search_by_meaning(store, FakeEmbedder(16).embed_query("Le texte"), limit=2)

    assert [hit.passage.id for hit in hits] == ["F1:0001", "F1:0002"]


@dataclass(frozen=True)
class NoticedPassage(Passage):
    notice: str | None = None


@pytest.mark.parametrize("notice", ["Les règles ont changé.", None])
def test_the_notice_of_a_passage_is_stored_and_returned(store, monkeypatch, notice):
    # The subclass stands for a Passage with a notice field
    monkeypatch.setattr("pipeline.store.Passage", NoticedPassage)
    build(store, [NoticedPassage(**vars(passage()) | {"notice": notice})])

    (hit,) = search_by_meaning(store, FakeEmbedder(16).embed_query("Le texte"), limit=1)

    assert hit.passage.notice == notice


def found(store, query, limit=10):
    return [hit.passage.id for hit in search_by_keywords(store, query, limit)]


def test_keyword_search_ranks_the_passage_matching_more_words_first(store):
    build(
        store,
        [
            passage("F1:0001", "Les salariés ont des congés.", sheet_title="Guide"),
            passage("F1:0002", "La franchise de TVA concerne les salariés.", sheet_title="Guide"),
            passage("F1:0003", "La franchise de TVA est un régime.", sheet_title="Guide"),
        ],
    )

    question = "Quelle franchise de TVA pour les salariés ?"

    assert found(store, question) == ["F1:0002", "F1:0003", "F1:0001"]
    assert found(store, question, limit=1) == ["F1:0002"]


@pytest.mark.parametrize("query", ["société", "societe", "SOCIETES", "l'société", "d’une société"])
def test_keyword_search_tolerates_accents_plurals_and_elisions(store, query):
    build(store, [passage("F1:0001", "Les sociétés commerciales"), passage("F1:0002", "Le bail")])

    assert found(store, query) == ["F1:0001"]


def test_keyword_search_reads_the_sheet_title_path_and_conditions(store):
    build(store, [passage("F1:0001", path=("Cotisations",), conditions=("Artisan",))])

    assert found(store, "micro-entreprise") == ["F1:0001"]
    assert found(store, "cotisations") == ["F1:0001"]
    assert found(store, "artisans") == ["F1:0001"]


@pytest.mark.parametrize(
    "query", ["", "   ", "les", "Comment ? Quels sont les", "de la le", "&|!:*()<->", "'\"\\", "\0"]
)
def test_keyword_search_with_nothing_to_look_for_finds_nothing(store, query):
    build(store, [passage("F1:0001", "Comment faire les démarches, quels sont les délais")])

    assert found(store, query) == []


@pytest.mark.parametrize(
    "query",
    [
        "bail & !commercial:*",
        "(bail | )",
        "bail'); DROP TABLE passages; --",
        'le "bail" <-> \\',
        "bail http://exemple.fr/a'b?c=d\\e",
        "bail\0",
    ],
)
def test_keyword_search_takes_operators_and_quotes_as_plain_text(store, query):
    build(store, [passage("F1:0001", "Le bail commercial")])

    assert found(store, query) == ["F1:0001"]


def test_keyword_search_breaks_ties_on_the_id(store):
    build(store, [passage(f"F1:000{n}", "Le bail") for n in (3, 1, 2)])

    assert found(store, "bail", limit=2) == ["F1:0001", "F1:0002"]
