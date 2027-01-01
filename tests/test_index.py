import hashlib
import zipfile
from functools import partial
from pathlib import Path

import psycopg
import pytest

from pipeline import index
from pipeline.chunk import chunk_sheets, fingerprint
from pipeline.embed import FakeEmbedder
from pipeline.parse import parse_archive
from pipeline.store import read_info

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "sheets").glob("*.xml"))


class StubEmbedder(FakeEmbedder):
    """Stands for LocalEmbedder, with the same arguments."""

    calls = 0
    failure: Exception | None = None

    def __init__(self, model_name, revision=None, device=None, batch_size=32):
        super().__init__()
        self.name = model_name
        self.revision = revision or "latest-commit"

    def embed_passages(self, texts):
        if StubEmbedder.failure:
            raise StubEmbedder.failure
        StubEmbedder.calls += 1
        return super().embed_passages(texts)


@pytest.fixture(autouse=True)
def stub_model(monkeypatch, tmp_path):
    StubEmbedder.calls = 0
    StubEmbedder.failure = None
    monkeypatch.setattr(index, "LocalEmbedder", StubEmbedder)
    monkeypatch.chdir(tmp_path)  # no .env file of the developer


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "sheets.zip"
    with zipfile.ZipFile(path, "w") as file:
        for sheet in FIXTURES:
            file.write(sheet, sheet.name)
    return path


@pytest.fixture
def use_database(monkeypatch, database_url):
    monkeypatch.setenv("DATABASE_URL", database_url)


def stored(database_url):
    with psycopg.connect(database_url) as conn:
        (count,) = conn.execute("SELECT count(*) FROM passages").fetchone()
        return count, read_info(conn)


def test_indexing_stores_every_passage_and_what_built_them(
    use_database, database_url, archive, capsys
):
    assert index.main([str(archive)]) == 0

    passages = chunk_sheets(parse_archive(archive).sheets)
    count, info = stored(database_url)
    assert count == len(passages) > 0
    assert info.snapshot_sha256 == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert info.passages_sha256 == fingerprint(passages)
    assert (info.model_name, info.model_revision, info.dimension) == (
        "intfloat/multilingual-e5-small",
        "latest-commit",
        16,
    )
    output = capsys.readouterr().out
    assert f"Embedded {count}/{count} passages" in output
    assert f"Passages: {count}" in output
    assert "Revision: latest-commit" in output


def test_a_second_run_does_nothing_unless_forced(use_database, archive, capsys):
    index.main([str(archive)])
    capsys.readouterr()

    assert index.main([str(archive)]) == 0
    assert StubEmbedder.calls == 1
    assert "already up to date" in capsys.readouterr().out

    assert index.main([str(archive), "--force"]) == 0
    assert StubEmbedder.calls == 2


def test_another_revision_is_indexed_again(use_database, database_url, archive):
    index.main([str(archive)])

    index.main([str(archive), "--revision", "other-commit"])

    assert StubEmbedder.calls == 2
    assert stored(database_url)[1].model_revision == "other-commit"


def test_changed_passages_are_indexed_again(use_database, database_url, archive, monkeypatch):
    index.main([str(archive)])
    count, info = stored(database_url)

    # As when the cutting code changes: same snapshot, other passages
    monkeypatch.setattr(index, "chunk_sheets", partial(chunk_sheets, max_chars=200))
    assert index.main([str(archive)]) == 0

    new_count, new_info = stored(database_url)
    assert StubEmbedder.calls == 2
    assert new_count > count
    assert new_info.snapshot_sha256 == info.snapshot_sha256
    assert new_info.passages_sha256 != info.passages_sha256


def test_a_failure_keeps_the_old_index(use_database, database_url, archive, capsys):
    index.main([str(archive)])
    before = stored(database_url)
    StubEmbedder.failure = RuntimeError("out of memory")

    assert index.main([str(archive), "--force"]) == 1

    assert stored(database_url) == before
    assert "out of memory" in capsys.readouterr().err


def test_a_zip_without_passages_keeps_the_old_index(
    use_database, database_url, archive, tmp_path, capsys
):
    index.main([str(archive)])
    before = stored(database_url)
    empty = tmp_path / "empty.zip"
    zipfile.ZipFile(empty, "w").close()

    assert index.main([str(empty)]) == 1

    assert stored(database_url) == before
    assert "no passage" in capsys.readouterr().err


def test_an_old_table_gives_a_clear_message(use_database, database_url, archive, capsys):
    with psycopg.connect(database_url) as conn:
        conn.execute(
            "CREATE TABLE index_info (snapshot_sha256 text, model_name text, "
            "model_revision text, dimension integer)"
        )

    assert index.main([str(archive)]) == 1

    assert "older version" in capsys.readouterr().err


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://someone:hidden-password@127.0.0.1:1/cite",
        "hidden-password is not a connection string",
    ],
)
def test_an_unusable_database_is_reported_without_the_url(monkeypatch, archive, capsys, url):
    monkeypatch.setenv("DATABASE_URL", url)

    assert index.main([str(archive)]) == 1

    output = capsys.readouterr()
    assert "cannot connect to the database" in output.err
    for secret in ("hidden-password", "someone", "127.0.0.1"):
        assert secret not in output.out + output.err


def test_a_missing_database_url_is_reported(monkeypatch, archive, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert index.main([str(archive)]) == 1

    assert "DATABASE_URL" in capsys.readouterr().err


def test_a_missing_zip_is_reported(use_database, tmp_path, capsys):
    assert index.main([str(tmp_path / "absent.zip")]) == 1

    assert "cannot read the ZIP" in capsys.readouterr().err
