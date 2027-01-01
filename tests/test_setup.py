"""The one-time setup, with a fake embedding model and no download."""

import json
import zipfile
from pathlib import Path

import pytest

from api import setup
from assistant import final
from pipeline.embed import FakeEmbedder
from pipeline.store import read_info

SHEETS = Path(__file__).parent / "fixtures" / "sheets"


class Model(FakeEmbedder):
    """The expected model, which stops after a number of batches if asked."""

    name = final.EMBEDDING_MODEL
    revision = final.EMBEDDING_REVISION

    def __init__(self, stop_after=None):
        super().__init__()
        self.stop_after = stop_after
        self.embedded = 0

    def embed_passages(self, texts):
        if self.stop_after == 0:
            raise KeyboardInterrupt
        if self.stop_after:
            self.stop_after -= 1
        self.embedded += len(texts)
        return super().embed_passages(texts)


@pytest.fixture
def data(tmp_path, monkeypatch):
    """A folder with a downloaded ZIP; downloading again fails the test."""
    folder = tmp_path / "2027-01-01"
    folder.mkdir()
    with zipfile.ZipFile(folder / "vosdroits-latest.zip", "w") as archive:
        for sheet in sorted(SHEETS.glob("*.xml")):
            archive.write(sheet, sheet.name)
    (folder / "snapshot.json").write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setattr(setup, "download", lambda *args: pytest.fail("downloaded"))
    monkeypatch.setattr(setup, "BATCH", 5)
    return tmp_path


def count(conn):
    return conn.execute("SELECT count(*) FROM passages").fetchone()[0]


def test_an_interrupted_setup_resumes_and_a_done_one_does_nothing(database_url, conn, data, capsys):
    (data / "left.part").write_bytes(b"x")

    with pytest.raises(KeyboardInterrupt):
        setup.prepare(database_url, data, Model(stop_after=2))
    model = Model()
    setup.prepare(database_url, data, model)

    assert model.embedded == count(conn) - 10
    assert read_info(conn).model_revision == final.EMBEDDING_REVISION
    assert not (data / "left.part").exists() and not (data / "vectors").exists()
    conn.commit()

    again = Model(stop_after=0)
    setup.prepare(database_url, data, again)
    assert "nothing to do" in capsys.readouterr().out


def test_saved_vectors_are_those_of_the_model(database_url, conn, data):
    with pytest.raises(KeyboardInterrupt):
        setup.prepare(database_url, data, Model(stop_after=1))
    setup.prepare(database_url, data, Model())

    context, stored = conn.execute(
        "SELECT context, embedding::text FROM passages ORDER BY id LIMIT 1"
    ).fetchone()
    assert json.loads(stored) == pytest.approx(Model().embed_query(context), abs=1e-6)


def test_an_index_of_another_model_is_left_as_it_is(database_url, conn, data):
    setup.prepare(database_url, data, Model())
    conn.execute("UPDATE index_info SET model_name = 'other'")
    conn.commit()

    with pytest.raises(setup.SetupError, match="left as it is"):
        setup.prepare(database_url, data, Model())
    assert read_info(conn).model_name == "other"


def test_without_a_download_the_sheets_are_fetched(tmp_path, monkeypatch):
    fetched = tmp_path / "new.zip"
    monkeypatch.setattr(setup, "download", lambda url, out: (fetched, True))

    assert setup._zip(tmp_path) == fetched
