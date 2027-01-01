import json
import zipfile

import pytest
from test_questions import SHEET

from assistant.quote_check import check_quote
from tools.cited import CITED, cited_sheets, write
from tools.questions import file_hash
from tools.scores import (
    QUESTIONS,
    REVIEW,
    ROOT,
    SYSTEMS,
    clean,
    named_passage,
    quote_found,
    read_review,
)


@pytest.fixture(scope="module")
def review():
    return read_review(ROOT / REVIEW, ROOT / "runs", ROOT / QUESTIONS)


def texts(identifier):
    """The parts of a published sheet that a quote can come from, never joined."""
    sheet = json.loads((ROOT / CITED / f"{identifier}.json").read_text(encoding="utf-8"))
    return [section["text"] for section in sheet["sections"]] + [sheet["notice"] or ""]


def test_the_published_sheets_are_the_cited_ones(review):
    assert {path.stem for path in (ROOT / CITED).glob("*.json")} == cited_sheets(review)


def test_every_accepted_quote_is_in_its_published_sheet(review):
    checked = 0
    for system in SYSTEMS:
        for result in review.results(system).values():
            for statement in result.statements:
                passage = named_passage(statement.passage, result)
                if statement.quote is None or not quote_found(statement.quote, passage):
                    continue
                quote = clean(statement.quote)
                assert any(
                    check_quote(quote, 1, [clean(text)]).ok for text in texts(passage.sheet_id)
                ), (system, result.id)
                checked += 1
    assert checked


def test_the_official_passages_are_in_the_published_sheets(review):
    assert len(review.questions) == 40
    for question in review.questions:
        for passage in question.passages:
            assert any(passage.quote in text for text in texts(passage.sheet)), question.id


def test_only_the_wanted_sheets_of_the_right_zip_are_written(tmp_path):
    archive = tmp_path / "sheets.zip"
    with zipfile.ZipFile(archive, "w") as file:
        for identifier in ("F1", "F2"):
            file.writestr(f"{identifier}.xml", SHEET.replace('ID="F1"', f'ID="{identifier}"'))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"sha256": file_hash(archive)}), encoding="utf-8")
    out = tmp_path / "cited"
    out.mkdir()
    (out / "F9.json").write_text("{}", encoding="utf-8")

    assert write(archive, {"F2"}, manifest, out) == 1
    assert [path.name for path in out.iterdir()] == ["F2.json"]
    sheet = json.loads((out / "F2.json").read_text(encoding="utf-8"))
    assert list(sheet) == ["id", "title", "url", "updated", "notice", "sections"]
    assert sheet["sections"][0].keys() == {"path", "conditions", "text"}
    with pytest.raises(ValueError, match="not read from the ZIP"):
        write(archive, {"F3"}, manifest, out)

    manifest.write_text(json.dumps({"sha256": "0" * 64}), encoding="utf-8")
    with pytest.raises(ValueError, match="not the ZIP"):
        write(archive, {"F2"}, manifest, out)
