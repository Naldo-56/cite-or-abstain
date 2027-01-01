import hashlib
import json
import zipfile

import pytest

from pipeline.manifest import main

SHEET = (
    '<Publication xmlns:dc="http://purl.org/dc/elements/1.1/" ID="{id}" type="{kind}"'
    ' spUrl="https://example.org/{id}"><dc:title>Société à 1\u00a0€</dc:title>'
    "<dc:date>modified 2026-08-12</dc:date>"
    "<Texte><Paragraphe>Un.</Paragraphe></Texte></Publication>"
)


def sheet(identifier, kind="Fiche"):
    return SHEET.format(id=identifier, kind=kind).encode()


@pytest.fixture
def snapshot(tmp_path):
    folder = tmp_path / "2026-12-31"
    folder.mkdir()
    path = folder / "vosdroits-latest.zip"
    with zipfile.ZipFile(path, "w") as archive:
        noted = sheet("F2").replace(b' type="Fiche"', b' type="Fiche" statut="enCoursDeMiseAJour"')
        notice = "<Avertissement><Titre>Avis</Titre><Texte><Paragraphe>Neuf.</Paragraphe></Texte>"
        noted = noted.replace(b"<Texte>", f"{notice}</Avertissement><Texte>".encode(), 1)
        archive.writestr("F2.xml", noted)
        archive.writestr("F1.xml", sheet("F1"))
        archive.writestr("F3.xml", sheet("F3", "Recherche guidée"))
    record = {
        "source_url": "https://example.org/dataset",
        "resolved_url": "https://example.org/zip/vosdroits-latest.zip",
        "file_name": "vosdroits-latest.zip",
        "last_modified": "2026-12-31T23:30:00+00:00",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    (folder / "snapshot.json").write_text(json.dumps(record))
    return path


def test_manifest_credits_the_source_and_fingerprints_each_sheet(snapshot, tmp_path):
    out = tmp_path / "data" / "manifest.json"

    assert main([str(snapshot), "--out", str(out)]) == 0

    written = out.read_text(encoding="utf-8")
    manifest = json.loads(written)
    sheets = manifest.pop("sheets")
    assert manifest == {
        "source": "Entreprendre.Service-Public.gouv.fr / DILA",
        "licence": "Licence Ouverte 2.0",
        "download_url": "https://example.org/zip/vosdroits-latest.zip",
        "file_name": "vosdroits-latest.zip",
        "snapshot_date": "2026-12-31",
        "sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
    }
    assert [entry["id"] for entry in sheets] == ["F1", "F2"]
    assert sheets[0] == {
        "id": "F1",
        "title": "Société à 1 €",
        "url": "https://example.org/F1",
        "updated": "2026-08-12",
        "sha256": hashlib.sha256(sheet("F1")).hexdigest(),
        "status": None,
        "has_notice": False,
    }
    assert (sheets[1]["status"], sheets[1]["has_notice"]) == ("enCoursDeMiseAJour", True)
    assert "Société" in written
    assert str(tmp_path) not in written

    assert main([str(snapshot), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == written


def test_changed_zip_is_refused(snapshot, tmp_path, capsys):
    with zipfile.ZipFile(snapshot, "a") as archive:
        archive.writestr("F4.xml", sheet("F4"))
    out = tmp_path / "manifest.json"

    assert main([str(snapshot), "--out", str(out)]) == 1

    assert not out.exists()
    assert "SHA-256" in capsys.readouterr().err


def test_missing_download_record_is_refused(snapshot, tmp_path, capsys):
    (snapshot.parent / "snapshot.json").unlink()

    assert main([str(snapshot), "--out", str(tmp_path / "manifest.json")]) == 1
    assert "snapshot.json" in capsys.readouterr().err
