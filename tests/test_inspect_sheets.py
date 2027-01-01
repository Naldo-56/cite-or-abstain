import zipfile

import pytest

from tools.inspect_sheets import inspect, main

DC = 'xmlns:dc="http://purl.org/dc/elements/1.1/"'


@pytest.fixture
def sheets_zip(tmp_path):
    path = tmp_path / "sheets.zip"
    files = {
        "F2.xml": f'<Publication {DC} type="Fiche"><dc:title>B</dc:title>'
        "<ListeSituations><Situation/></ListeSituations></Publication>",
        "F1.xml": f'<Publication {DC} type="Fiche"><dc:title>A</dc:title><Texte>'
        "<BlocCas><Cas><Titre/><BlocCas><Cas><Titre/></Cas></BlocCas></Cas></BlocCas>"
        "</Texte></Publication>",
        "F3.xml": '<Publication type="Question-réponse"><Texte/></Publication>',
        "F4.xml": "<Publication><broken>",
        "N1.xml": "<Publication><BlocCas><Cas/></BlocCas></Publication>",
        "R1.xml": "<Ressource/>",
        "menu.xml": "<Menu/>",
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return path


def test_inspect_describes_the_zip(sheets_zip):
    assert inspect(sheets_zip) == {
        "files_by_prefix": {"F": 4, "N": 1, "R": 1, "other": 1},
        "unparsable_files": ["F4.xml"],
        "sheet_types": {"Fiche": 2, "Question-réponse": 1},
        "sheets_with_cases": 2,
        "max_case_nesting": 2,
        "sheet_top_level_tags": {"ListeSituations": 1, "Texte": 2, "dc:title": 2},
        "case_child_tags": {"BlocCas": 1, "Titre": 2},
    }


def test_main_prints_the_report_and_extracts_nothing(sheets_zip, capsys):
    assert main([str(sheets_zip)]) == 0

    output = capsys.readouterr().out
    assert "Unparsable files: 1\n  F4.xml" in output
    assert "Sheets with cases: 2" in output
    assert list(sheets_zip.parent.iterdir()) == [sheets_zip]


def test_main_fails_clearly_on_a_bad_file(tmp_path, capsys):
    path = tmp_path / "not.zip"
    path.write_text("nothing")

    assert main([str(path)]) == 1
    assert "error:" in capsys.readouterr().err
