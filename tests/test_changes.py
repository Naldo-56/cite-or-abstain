import hashlib
import json
import zipfile

import pytest

from pipeline.parse import parse_sheet
from tools.changes import CHANGES, LATEST, main
from tools.cited import CITED, MANIFEST, write
from tools.publish import RESULTS
from tools.questions import file_hash

# F1 is published as text, F2 is only known by the hash of the manifest.
IDS = [f"F{n}" for n in range(1, 21)]
SHEET = """<Publication xmlns:dc="http://purl.org/dc/elements/1.1/" ID="{id}" type="Fiche"
    spUrl="https://example.org/{id}">
  <dc:title>Fiche inventée</dc:title>
  <dc:date>modified {date}</dc:date>
  <Texte>
    <Paragraphe>{text}</Paragraphe>
    <BlocCas><Cas>
      <Titre><Paragraphe>{condition}</Paragraphe></Titre>
      <Paragraphe>Le délai est de 8 jours.</Paragraphe>
    </Cas></BlocCas>
  </Texte>
</Publication>
"""


def sheet(identifier, date="2026-01-01", text="Gratuit.", condition="Boutique bleue"):
    return SHEET.format(id=identifier, date=date, text=text, condition=condition)


def snapshot(folder, changes=None, ids=IDS):
    """A ZIP of the made-up sheets, with some replaced (None: left out)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "vosdroits-latest.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for identifier in ids:
            text = (changes or {}).get(identifier, sheet(identifier))
            if text is not None:
                archive.writestr(f"{identifier}.xml", text)
    return path


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "project"
    measured = snapshot(tmp_path / "measured")
    sheets = [
        {
            "id": i,
            "updated": parse_sheet(sheet(i).encode()).updated.isoformat(),
            "sha256": hashlib.sha256(sheet(i).encode()).hexdigest(),
        }
        for i in IDS
    ]
    dump(root / MANIFEST, {"sha256": file_hash(measured), "sheets": sheets})
    write(measured, {"F1"}, root / MANIFEST, root / CITED)
    question = {"id": "D01", "type": "answer", "sheet": "F1", "other_sheets": ["F2"]}
    dump(root / "questions/dev.json", {"questions": [question]})
    dump(root / "questions/test.json", {"questions": []})
    answer = {"passages": [{"sheet": "F3"}], "closest": ["F4"]}
    dump(
        root / RESULTS,
        {"sheets": {"F3": {}, "F4": {}}, "questions": [{"id": "T01", "answers": {"a": answer}}]},
    )
    return root


def check(root, tmp_path, changes=None, ids=IDS):
    return main([str(snapshot(tmp_path / "new", changes, ids))], root)


def found(root):
    data = json.loads((root / CHANGES).read_text(encoding="utf-8"))
    return data["changed"], data["missing"]


def nothing_written(root):
    return not (root / CHANGES).exists() and not (root / LATEST).exists()


def test_the_same_snapshot_writes_nothing(root, tmp_path):
    assert check(root, tmp_path) == 0
    assert nothing_written(root)


def test_a_new_date_alone_is_not_a_change(root, tmp_path):
    changes = {i: sheet(i, date="2027-02-02") for i in ("F1", "F2")}
    assert check(root, tmp_path, changes) == 0
    assert nothing_written(root)


@pytest.mark.parametrize("new", [{"text": "Payant."}, {"condition": "Boutique rouge"}])
def test_new_text_or_condition_is_a_change(root, tmp_path, capsys, new):
    changes = {i: sheet(i, date="2027-02-02", **new) for i in ("F1", "F2")}
    assert check(root, tmp_path, changes) == 0
    assert found(root) == (["F1", "F2"], [])
    assert "F2 changed: D01" in capsys.readouterr().out
    latest = json.loads((root / LATEST).read_text(encoding="utf-8"))
    assert list(latest) == ["date", "sha256", "sheets"]
    assert latest["sheets"]["F1"] == hashlib.sha256(changes["F1"].encode()).hexdigest()
    assert sorted(latest["sheets"]) == ["F1", "F2", "F3", "F4"]


def test_a_notice_is_a_change(root, tmp_path):
    warned = sheet("F1").replace(
        "<Texte>",
        "<Avertissement><Titre>Les règles changent</Titre></Avertissement><Texte>",
    )
    assert check(root, tmp_path, {"F1": warned}) == 0
    assert found(root) == (["F1"], [])


def test_a_sheet_that_disappeared_is_missing(root, tmp_path, capsys):
    assert check(root, tmp_path, {"F3": None}) == 0
    assert found(root) == ([], ["F3"])
    assert "F3 missing: T01" in capsys.readouterr().out


def test_back_to_normal_empties_the_lists(root, tmp_path):
    assert check(root, tmp_path, {"F4": None}) == 0
    assert check(root, tmp_path) == 0
    assert found(root) == ([], [])


def test_the_same_lists_are_not_written_again(root, tmp_path):
    assert check(root, tmp_path, {"F4": None}) == 0
    old = '{"checked_at": "2000-01-01", "changed": [], "missing": ["F4"]}'
    (root / CHANGES).write_text(old, encoding="utf-8")
    (root / LATEST).unlink()
    assert check(root, tmp_path, {"F4": None, "F2": sheet("F2", date="2027-03-03")}) == 0
    assert (root / CHANGES).read_text(encoding="utf-8") == old
    assert not (root / LATEST).exists()


def test_a_folder_of_downloads_gives_the_newest(root, tmp_path):
    raw = tmp_path / "raw"
    snapshot(raw / "2027-01-01")
    snapshot(raw / "2027-02-01", {"F4": None})
    assert main([str(raw)], root) == 0
    assert found(root) == ([], ["F4"])


@pytest.mark.parametrize(
    ("changes", "ids"),
    [
        (None, IDS[:1]),
        (None, IDS[:17]),
        ({i: "" for i in IDS}, IDS),
    ],
)
def test_a_broken_download_is_refused(root, tmp_path, capsys, changes, ids):
    assert check(root, tmp_path, changes, ids) == 1
    assert "looks broken" in capsys.readouterr().err
    assert nothing_written(root)


def test_a_file_that_is_not_a_zip_is_refused(root, tmp_path, capsys):
    path = tmp_path / "bad.zip"
    path.write_bytes(b"<html>")
    assert main([str(path)], root) == 1
    assert "not a valid ZIP" in capsys.readouterr().err
    assert nothing_written(root)
