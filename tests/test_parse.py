from datetime import date

import pytest

from pipeline.parse import ParseError, SheetSkipped, parse_sheet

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
