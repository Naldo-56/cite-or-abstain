from datetime import date

import pytest

from pipeline.parse import ParseError, Section, SheetSkipped, _parse, parse_sheet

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
