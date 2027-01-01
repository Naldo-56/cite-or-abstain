import zipfile
from datetime import date

import pytest

from pipeline.parse import (
    ParseError,
    Section,
    SheetSkipped,
    _parse,
    main,
    parse_archive,
    parse_sheet,
)

NAMESPACE = 'xmlns:dc="http://purl.org/dc/elements/1.1/"'


def make_sheet(body="", kind="Fiche pratique"):
    return (
        f'<Publication {NAMESPACE} ID="F1" type="{kind}" spUrl="https://example.org/F1">'
        "<dc:title>Titre de la fiche</dc:title><dc:subject>Social</dc:subject>"
        f"<dc:date>modified 2026-08-12</dc:date>{body}</Publication>"
    ).encode()


def test_reads_the_metadata():
    sheet = parse_sheet(make_sheet())

    assert (sheet.id, sheet.title, sheet.theme) == ("F1", "Titre de la fiche", "Social")
    assert sheet.updated == date(2026, 8, 12)
    assert (sheet.url, sheet.kind, sheet.status) == (
        "https://example.org/F1",
        "Fiche pratique",
        None,
    )


def test_theme_may_be_missing():
    data = make_sheet().replace(b"<dc:subject>Social</dc:subject>", b"")

    assert parse_sheet(data).theme is None


def test_guided_search_is_skipped():
    with pytest.raises(SheetSkipped, match="Recherche guidée"):
        parse_sheet(make_sheet(kind="Recherche guidée"))


@pytest.mark.parametrize("data", [b"<a>", make_sheet().replace(b"2026-08-12", b"hier")])
def test_unreadable_sheet_fails(data):
    with pytest.raises(ParseError):
        parse_sheet(data)


def sections(body):
    return parse_sheet(make_sheet(body)).sections


def text(body):
    return "<Texte>" + body + "</Texte>"


def p(content):
    return f"<Paragraphe>{content}</Paragraphe>"


def titled(tag, title, body=""):
    return f"<{tag}><Titre>{p(title)}</Titre>{body}</{tag}>"


def test_sections_follow_the_headings():
    body = f"<Introduction><Texte>{p('Début.')}</Texte></Introduction>" + text(
        titled(
            "Chapitre",
            "Déclaration",
            p("A.")
            + titled("SousChapitre", "Délai", p("B.") + p("C."))
            + f"<TitreFlottant>{p('Coût')}</TitreFlottant>"
            + p("D.")
            + titled("SousChapitre", "Suite", p("E.")),
        )
        + p("F.")
    )

    assert sections(body) == (
        Section(("Introduction",), (), "Début."),
        Section(("Déclaration",), (), "A."),
        Section(("Déclaration", "Délai"), (), "B.\nC."),
        Section(("Déclaration", "Coût"), (), "D."),
        Section(("Déclaration", "Suite"), (), "E."),
        Section((), (), "F."),
    )


def test_words_are_neither_glued_nor_split():
    body = text(
        p(
            "Le 1<Exposant>er</Exposant>  janvier\u00a0: <MiseEnEvidence>25\u202f000\u00a0€"
            "</MiseEnEvidence> d’<LienIntra>aide</LienIntra>."
        )
    )

    assert sections(body)[0].text == "Le 1er janvier : 25 000 € d’aide."


def test_online_service_keeps_only_its_title():
    service = (
        '<ServiceEnLigne type="Simulateur"><Titre>Calculer</Titre>'
        f"<Source>x</Source><Introduction>{p('Détail')}</Introduction></ServiceEnLigne>"
        "<ServiceEnLigne type='Téléservice'><Titre>Déclarer</Titre></ServiceEnLigne>"
    )

    assert sections(text(service))[0].text == ("Simulateur : Calculer\nService en ligne : Déclarer")


def test_side_content_is_left_out():
    body = text(
        p("Garder.")
        + titled("OuSAdresser", "Mairie")
        + titled("PourEnSavoirPlus", "Lien")
        + titled("Reference", "Code")
        + "<QuiPeutMAider/><VoirAussi/><Definition/><Abreviation/><Image/><Video/>"
    )

    assert sections(body) == (Section((), (), "Garder."),)


def test_unknown_tag_is_reported_and_kept():
    sheet, warnings = _parse(make_sheet(text("<Nouveau>Texte neuf</Nouveau>" + p("<X>y</X>"))))

    assert sheet.sections[0].text == "Texte neuf\ny"
    assert warnings == ["unknown tag: Nouveau", "unknown tag: X"]


def case(title, body):
    return f"<Cas><Titre>{p(title)}</Titre><TitreRiche>{p(title)}</TitreRiche>{body}</Cas>"


def cases(*items):
    return "<BlocCas affichage='radio'>" + "".join(items) + "</BlocCas>"


def test_text_of_a_case_carries_every_enclosing_title():
    inner = cases(case("Moins de 11 salariés", p("Taux A.")), case("11 et plus", p("Taux B.")))
    body = text(
        titled(
            "Chapitre",
            "Taux",
            p("Avant.")
            + cases(case("En Alsace", p("Local.") + inner + p("Encore.")))
            + p("Après."),
        )
    )

    assert sections(body) == (
        Section(("Taux",), (), "Avant."),
        Section(("Taux",), ("En Alsace",), "Local."),
        Section(("Taux",), ("En Alsace", "Moins de 11 salariés"), "Taux A."),
        Section(("Taux",), ("En Alsace", "11 et plus"), "Taux B."),
        Section(("Taux",), ("En Alsace",), "Encore."),
        Section(("Taux",), (), "Après."),
    )


def test_situation_title_is_a_condition():
    body = (
        "<ListeSituations affichage='onglet'>"
        f"<Situation><Titre>{p('SARL')}</Titre><TitreRiche>{p('SARL')}</TitreRiche>"
        f"<Introduction><Texte>{p('Pour commencer.')}</Texte></Introduction>"
        + text(titled("Chapitre", "Siège", cases(case("Même ville", p("Oui.")))))
        + "</Situation></ListeSituations>"
    )

    assert sections(body) == (
        Section((), ("SARL",), "Pour commencer."),
        Section(("Siège",), ("SARL", "Même ville"), "Oui."),
    )


def test_floating_title_stays_inside_its_case():
    body = text(
        cases(case("SA", f"<TitreFlottant>{p('Vote')}</TitreFlottant>" + p("A."))) + p("B.")
    )

    assert sections(body) == (
        Section(("Vote",), ("SA",), "A."),
        Section((), (), "B."),
    )


def choice(label, sentence, variable):
    return (
        f"<Choix><Titre>{p(label)}</Titre>"
        f"<IntituleSiSelectionne>{p(sentence)}</IntituleSiSelectionne>"
        f'<SiSelectionne><affecteVrai var="{variable}"/><affecteFaux var="T0"/></SiSelectionne>'
        "</Choix>"
    )


def branch(title, body):
    return f"<Branche><Titre>{p(title)}</Titre>{body}</Branche>"


def sets(variable):
    return f'<SiSelectionne><affecteVrai var="{variable}"/></SiSelectionne>'


def when(variable):
    return f'<Condition><estVrai var="{variable}"/></Condition>'


def test_condition_is_said_with_the_questionnaire_sentence():
    questionnaire = (
        f"<Questionnaire><Question><Titre>{p('Forme ?')}</Titre>"
        + choice("SARL", "Vous créez une SARL", "T1")
        + "</Question></Questionnaire>"
    )
    body = questionnaire + text(
        titled("Chapitre", "Annonce", when("T1") + p("A."))
        + cases(case("Gérant", when("T1") + p("B.")))
        + f"<FragmentConditionne>{when('T1')}{p('C.')}</FragmentConditionne>"
    )

    assert sections(body) == (
        Section(("Annonce",), ("Vous créez une SARL",), "A."),
        Section((), ("Gérant", "Vous créez une SARL"), "B."),
        Section((), ("Vous créez une SARL",), "C."),
    )


def test_condition_is_said_with_the_full_branch_path():
    questionnaire = (
        "<Questionnaire>"
        + branch("En France", branch("Cotée", sets("T1")) + branch("Non cotée", sets("T2")))
        + branch("Hors UE", sets("T1"))
        + "</Questionnaire>"
    )
    body = questionnaire + text(cases(case("Cas", when("T1") + p("A."))))

    assert sections(body)[0].conditions == ("Cas", "En France > Cotée ou Hors UE")


@pytest.mark.parametrize(
    "condition",
    [
        when("T9"),
        '<Condition><estFaux var="T1"/></Condition>',
        '<Condition><non><estVrai var="T1"/></non></Condition>',
    ],
)
def test_content_with_an_unsayable_condition_is_left_out(condition):
    questionnaire = "<Questionnaire>" + branch("Oui", sets("T1")) + "</Questionnaire>"
    body = questionnaire + text(p("Avant.") + titled("Chapitre", "Secret", condition + p("Caché.")))

    sheet, warnings = _parse(make_sheet(body))

    assert sheet.sections == (Section((), (), "Avant."),)
    assert len(warnings) == 1
    assert "content left out" in warnings[0] and "Secret" in warnings[0]


def item(*content):
    return "<Item>" + "".join(content) + "</Item>"


def test_lists_keep_one_line_per_item():
    inner = f"<Liste type='puce'>{item(p('en métropole'))}{item(p('outre-mer'))}</Liste>"
    body = text(
        p("Sont concernés :")
        + "<Liste type='puce'>"
        + item(p("les SARL"), inner)
        + item(p("les SA."), p("Même cotées."))
        + "</Liste>"
    )

    assert sections(body)[0].text == (
        "Sont concernés :\n- les SARL\n  - en métropole\n  - outre-mer\n- les SA.\n  Même cotées."
    )


def row(kind, *cells):
    return f"<Rangée type='{kind}'>" + "".join(cells) + "</Rangée>"


def cell(value, **spans):
    attributes = "".join(f' {name}="{count}"' for name, count in spans.items())
    return f"<Cellule{attributes}>{p(value) if value else ''}</Cellule>"


def table(columns, *rows, title="Tarifs"):
    return (
        f"<Tableau><TitreRiche>{p(title)}</TitreRiche>"
        + "<Colonne type='normal'/>" * columns
        + "".join(rows)
        + "</Tableau>"
    )


def test_table_repeats_headers_and_merged_cells():
    body = text(
        table(
            3,
            row("header", cell("Ville"), cell("Course"), cell("Prix")),
            row("normal", cell("Lyon", fusionVerticale=2), cell("Immédiate"), cell("2 €")),
            row("normal", cell("Réservée"), cell("4 €")),
            row("normal", cell("Nice"), cell("Toute course", fusionHorizontale=2)),
            row("normal", cell("Hors bagages.", fusionHorizontale=3)),
        )
    )

    assert sections(body)[0].text == (
        "Tarifs\n"
        "Ville: Lyon | Course: Immédiate | Prix: 2 €\n"
        "Ville: Lyon | Course: Réservée | Prix: 4 €\n"
        "Ville: Nice | Course: Toute course | Prix: Toute course\n"
        "Hors bagages."
    )


def test_table_joins_stacked_headers_and_takes_new_ones():
    body = text(
        table(
            3,
            row(
                "header",
                cell("Surface", fusionVerticale=2),
                cell("Autorisation", fusionHorizontale=2),
            ),
            row("header", cell("Cas général"), cell("Secteur protégé")),
            row("normal", cell("5 m²"), cell("Aucune"), cell("Déclaration")),
            row("header", cell("Puissance"), cell("Cas général"), cell("")),
            row("normal", cell("3 KW"), cell("Aucune"), cell("Permis")),
        )
    )

    assert sections(body)[0].text == (
        "Tarifs\n"
        "Surface: 5 m² | Autorisation - Cas général: Aucune | "
        "Autorisation - Secteur protégé: Déclaration\n"
        "Puissance: 3 KW | Cas général: Aucune | Permis"
    )


def test_note_starts_with_its_own_title():
    body = text(
        titled("ANoter", "À noter", p("Un.") + p("Deux."))
        + titled("Attention", "Attention", f"<Liste>{item(p('trois'))}</Liste>")
        + f"<Evolution><Titre>{p('Évolution')}</Titre><SousTitre>{p('Nouveau délai')}</SousTitre>"
        + "</Evolution>"
        + titled("ASavoir", "À savoir", titled("Reference", "Code"))
    )

    assert sections(body)[0].text == (
        "À noter : Un.\nDeux.\nAttention :\n- trois\nÉvolution : Nouveau délai"
    )


def test_note_with_cases_heads_all_of_them():
    body = text(titled("Complement", "Outre-mer", p("Règle.") + cases(case("Mayotte", p("Taux.")))))

    assert sections(body) == (
        Section(("Outre-mer",), (), "Règle."),
        Section(("Outre-mer",), ("Mayotte",), "Taux."),
    )


def write_zip(path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def test_report_counts_read_skipped_failed_and_warnings(tmp_path, capsys):
    path = write_zip(
        tmp_path / "sheets.zip",
        {
            "F2.xml": make_sheet(text(p("A."))).replace(b'ID="F1"', b'ID="F2"'),
            "F1.xml": make_sheet(text("<Neuf>B.</Neuf>")),
            "F3.xml": make_sheet(kind="Recherche guidée"),
            "F4.xml": b"<broken",
            "N5.xml": b"<broken",
        },
    )

    result = parse_archive(path)

    assert [sheet.id for sheet in result.sheets] == ["F1", "F2"]
    assert result.skipped == {"F3": "sheet type: Recherche guidée"}
    assert list(result.failed) == ["F4"]
    assert result.warnings == {"F1": ["unknown tag: Neuf"]}
    assert main([str(path)]) == 0
    output = capsys.readouterr().out
    for line in ("Sheets read: 2", "Sheets skipped: 1", "Sheets failed: 1", "unknown tag: 1"):
        assert line in output
    assert "F3: sheet type: Recherche guidée" in output


def test_missing_archive_is_an_error(tmp_path, capsys):
    assert main([str(tmp_path / "absent.zip")]) == 1
    assert "error" in capsys.readouterr().err
