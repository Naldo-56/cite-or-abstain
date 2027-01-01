from datetime import date

from pipeline.passages import Passage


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
