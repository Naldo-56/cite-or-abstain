import zipfile
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from pipeline.chunk import (
    chunk_sheet,
    chunk_sheets,
    fingerprint,
    main,
    report,
    split_line,
    split_sentences,
)
from pipeline.parse import Section, Sheet, parse_sheet

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "sheets").glob("*.xml"))


def sheet(*sections, id="F1", notice=None) -> Sheet:
    return Sheet(
        id=id,
        title="Titre",
        theme="Social",
        updated=date(2026, 8, 12),
        url="https://example.org/F1",
        kind="Fiche pratique",
        status=None,
        sections=sections,
        notice=notice,
    )


def section(*lines, path=("Durée",), conditions=()) -> Section:
    return Section(path, conditions, "\n".join(lines))


def texts(max_chars, *lines) -> list[str]:
    return [passage.text for passage in chunk_sheet(sheet(section(*lines)), max_chars)]


def test_sentences_add_up_to_the_line():
    line = "Premier point. Deuxième point ? « Oui. » Fin."

    assert split_sentences(line) == ["Premier point. ", "Deuxième point ? ", "« Oui. » ", "Fin."]


def test_abbreviations_numbers_and_brackets_do_not_end_a_sentence():
    line = "Voir M. Martin, art. L. 1221-1 (ex : un CDI. Ou un CDD) pour 1 000. 5 € de plus."

    assert split_sentences(line) == [line]


def test_a_long_line_is_cut_between_sentences():
    line = "Un deux trois. Quatre cinq six. Sept huit neuf."

    assert split_line(line, 32) == ["Un deux trois. Quatre cinq six.", "Sept huit neuf."]


def test_a_sentence_longer_than_the_limit_stays_whole():
    long = "Le montant est de 1 000 000 euros au total."
    line = f"Court. {long} Fin."

    assert split_line(line, 12) == ["Court.", long, "Fin."]


def test_a_table_row_is_never_cut():
    row = "Cas: Le salarié est cadre. Il est payé. | Durée: 4 mois"

    assert split_line(row, 10) == [row]


def test_a_passage_carries_its_sheet_and_section():
    one = sheet(section("Texte.", conditions=("CDI",)), notice="Règles supprimées")

    (passage,) = chunk_sheet(one)

    assert (passage.id, passage.sheet_id, passage.sheet_title) == ("F1:0001", "F1", "Titre")
    assert (passage.theme, passage.updated, passage.url) == (one.theme, one.updated, one.url)
    assert (passage.path, passage.conditions) == (("Durée",), ("CDI",))
    assert (passage.text, passage.notice) == ("Texte.", "Règles supprimées")


def test_sections_are_never_mixed_and_ids_follow_the_reading_order():
    cdi = section("2 mois.", conditions=("CDI",))
    cdd = section("1 mois.", conditions=("CDD",))

    passages = chunk_sheets([sheet(cdi, cdd), sheet(cdi, id="F2")])

    assert [(p.id, p.conditions, p.text) for p in passages] == [
        ("F1:0001", ("CDI",), "2 mois."),
        ("F1:0002", ("CDD",), "1 mois."),
        ("F2:0001", ("CDI",), "2 mois."),
    ]


def test_lines_are_cut_before_sentences():
    assert texts(30, "Une phrase. Une autre.", "Encore une phrase.") == [
        "Une phrase. Une autre.",
        "Encore une phrase.",
    ]


def test_a_list_that_fits_is_not_cut():
    lines = ("Un paragraphe assez long.", "Selon le cas :", "- 10 ans", "- 5 ans")

    assert texts(35, *lines) == [
        "Un paragraphe assez long.",
        "Selon le cas :\n- 10 ans\n- 5 ans",
    ]


def test_a_cut_list_repeats_its_introducing_line():
    lines = ("La durée est de :", "- 10 ans pour un bail", "- 5 ans pour un prêt", "- 2 ans")

    assert texts(46, *lines) == [
        "La durée est de :\n- 10 ans pour un bail",
        "La durée est de :\n- 5 ans pour un prêt\n- 2 ans",
    ]


def test_an_introducing_line_stays_with_its_first_item_over_the_limit():
    lines = ("Avant.", "La durée est de :", "- 10 ans pour un bail")

    assert texts(20, *lines) == ["Avant.", "La durée est de :\n- 10 ans pour un bail"]


def test_nested_items_repeat_every_line_above_them():
    lines = ("Cas possibles :", "- Si cadre :", "  - 4 mois au plus", "  - 8 mois renouvelée")

    assert texts(50, *lines) == [
        "Cas possibles :\n- Si cadre :\n  - 4 mois au plus",
        "Cas possibles :\n- Si cadre :\n  - 8 mois renouvelée",
    ]


def test_a_cut_table_repeats_its_title_and_the_line_above_it():
    lines = ("Voici :", "Barème", "CV: 3 | Prix: 1 €", "CV: 4 | Prix: 2 €")

    assert texts(35, *lines) == [
        "Voici :\nBarème\nCV: 3 | Prix: 1 €",
        "Voici :\nBarème\nCV: 4 | Prix: 2 €",
    ]


def test_an_item_keeps_the_line_it_introduces_and_its_list_goes_on():
    lines = ("Il faut :", "- Utiliser ce service :", "Formulaire : Demande", "- Ou écrire")

    assert texts(60, *lines) == [
        "Il faut :\n- Utiliser ce service :\nFormulaire : Demande",
        "Il faut :\n- Ou écrire",
    ]


def test_the_later_parts_of_a_long_item_repeat_the_introducing_line():
    lines = ("Il faut :", "- Écrire au greffe. Payer les frais. Attendre la réponse.")

    assert texts(40, *lines) == [
        "Il faut :\n- Écrire au greffe.",
        "Il faut :\nPayer les frais.",
        "Il faut :\nAttendre la réponse.",
    ]


def test_a_single_long_sentence_stays_whole():
    line = "Cette phrase unique dépasse largement la limite demandée."

    assert texts(10, line) == [line]


def test_short_sections_with_other_conditions_are_not_merged():
    one = sheet(section("Oui.", conditions=("CDI",)), section("Non.", conditions=("CDD",)))

    assert [passage.text for passage in chunk_sheet(one)] == ["Oui.", "Non."]


def fixture(name) -> Sheet:
    return parse_sheet((Path(__file__).parent / "fixtures" / "sheets" / f"{name}.xml").read_bytes())


def sentence_runs(line) -> set[str]:
    """The line and every run of whole sentences of it."""
    sentences = split_sentences(line)
    ends = range(len(sentences) + 1)
    return {line} | {"".join(sentences[i:j]).strip() for i in ends for j in ends if i < j}


def losses(sheet, max_chars=1200) -> list[str]:
    """What the passages of each section leave out, or say that the section does not."""
    problems = []
    for number, part in enumerate(sheet.sections):
        passages = chunk_sheet(replace(sheet, sections=(part,)), max_chars)
        written = {line for passage in passages for line in passage.text.split("\n")}
        allowed = set()
        for line in part.text.split("\n"):
            runs = sentence_runs(line)
            allowed |= runs
            found = written & runs
            # A line cut in several: each of its sentences has to be in one of the pieces.
            if line not in found and not all(
                any(sentence.strip() in piece for piece in found)
                for sentence in split_sentences(line)
            ):
                problems.append(f"{sheet.id} section {number}: lost {line!r}")
        problems += [
            f"{sheet.id} section {number}: invented {line!r}" for line in written - allowed
        ]
    return problems


@pytest.mark.parametrize("max_chars", [1200, 300, 40])
@pytest.mark.parametrize("path", FIXTURES, ids=lambda path: path.stem)
def test_no_line_of_a_fixture_is_lost_or_changed(path, max_chars):
    assert losses(parse_sheet(path.read_bytes()), max_chars) == []


def test_the_same_fixtures_give_the_same_passages():
    def run():
        return chunk_sheets([parse_sheet(path.read_bytes()) for path in FIXTURES])

    assert FIXTURES
    assert run() == run()


def test_each_trial_period_passage_keeps_its_case():
    passages = chunk_sheet(fixture("F1643"))

    def durations(case):
        return [
            p.text.split("\n")[0]
            for p in passages
            if p.conditions == ("CDI", case) and p.path[-1].startswith("Durée initiale")
        ]

    assert durations("Cadre") == [
        "La durée maximale légale de la période d'essai initiale d'un CDI est de 4 mois."
    ]
    assert durations("Employé ou ouvrier") == [
        "La durée maximale légale de la période d'essai initiale d'un CDI est de 2 mois."
    ]


def test_every_passage_of_an_abolished_rule_carries_the_warning():
    passages = chunk_sheet(fixture("F37880"))
    title = "Suppression des règles encadrant la vente en liquidation (liquidation de stocks)"

    assert passages[0].path[0] == "Avertissement"
    assert "Avertissement de la fiche" not in passages[0].context
    assert all(f"Avertissement de la fiche : {title}" in p.context for p in passages[1:])


def test_a_real_table_cut_in_parts_repeats_its_title():
    title = "Barème kilométrique des voitures applicable en 2026"

    parts = [p.text.split("\n") for p in chunk_sheet(fixture("F33814"), 400) if title in p.text]

    assert len(parts) > 1
    assert all(title in lines[:-1] for lines in parts)


def test_the_report_gives_lengths_reasons_and_a_fingerprint():
    one = sheet(section("Court.", conditions=("CDI",)), section("Une phrase bien plus longue."))
    passages = chunk_sheet(one, 10)

    assert report(1, passages, 10).splitlines() == [
        "Sheets: 1",
        "Passages: 2",
        "Characters: min 6, median 6, 95th percentile 28, max 28",
        "Over 10 characters: 1",
        "  F1:0002: 28, sentence longer than the limit",
        f"SHA-256: {fingerprint(passages)}",
    ]


def test_the_fingerprint_changes_with_any_field():
    passages = chunk_sheet(sheet(section("Texte.")))

    assert fingerprint(passages) != fingerprint([replace(passages[0], notice="Avis")])


def test_command_prints_the_report_of_an_archive(tmp_path, capsys):
    archive = tmp_path / "sheets.zip"
    with zipfile.ZipFile(archive, "w") as opened:
        for path in FIXTURES:
            opened.write(path, path.name)

    assert main([str(archive)]) == 0
    assert f"Sheets: {len(FIXTURES)}\n" in capsys.readouterr().out


def test_command_reports_a_missing_archive(tmp_path, capsys):
    assert main([str(tmp_path / "absent.zip")]) == 1
    assert "error:" in capsys.readouterr().err
