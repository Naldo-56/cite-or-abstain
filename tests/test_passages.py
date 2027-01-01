from datetime import date

from pipeline.passages import Passage


def passage(**changes) -> Passage:
    values = {
        "id": "F1:0001",
        "sheet_id": "F1",
        "sheet_title": "Titre",
        "theme": None,
        "updated": date(2026, 8, 12),
        "url": "https://example.org/F1",
        "path": ("Section",),
        "conditions": ("CDI",),
        "text": "Le texte.",
    }
    return Passage(**values | changes)


def test_context_names_the_surroundings():
    assert passage().context == "Fiche : Titre\nSection : Section\nCas : CDI\nLe texte."


def test_a_passage_has_no_notice_by_default():
    assert passage().notice is None


def test_context_shows_the_title_of_the_notice_after_the_sheet_title():
    context = passage(notice="Règles supprimées\nLe détail.").context

    assert context.splitlines()[:3] == [
        "Fiche : Titre",
        "Avertissement de la fiche : Règles supprimées",
        "Section : Section",
    ]
    assert "Le détail." not in context


def test_the_notice_is_not_announced_on_its_own_passages():
    own = passage(path=("Avertissement", "Règles supprimées"), notice="Règles supprimées")

    assert "Avertissement de la fiche" not in own.context
