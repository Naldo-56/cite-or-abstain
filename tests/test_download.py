import hashlib
import io
import json
import threading
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from pipeline import download as module
from pipeline.download import DownloadError, download

MODIFIED = "Thu, 31 Dec 2026 23:30:00 GMT"


def make_zip(text="<a/>"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("F1.xml", text)
    return buffer.getvalue()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        site = self.server
        site.user_agent = self.headers["User-Agent"]
        if self.path == "/start":
            self.send_response(302)
            self.send_header("Location", "/file.zip")
            self.end_headers()
            return
        self.send_response(200)
        if site.last_modified is not None:
            self.send_header("Last-Modified", site.last_modified)
        self.send_header("Content-Length", str(len(site.body) + site.missing_bytes))
        self.end_headers()
        self.wfile.write(site.body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.body = make_zip()
    server.last_modified = MODIFIED
    server.missing_bytes = 0
    server.url = f"http://127.0.0.1:{server.server_port}/start"
    serve = {"poll_interval": 0.01}  # shutdown() waits for the next poll
    thread = threading.Thread(target=server.serve_forever, kwargs=serve, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def files_under(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_saves_original_bytes_and_metadata(site, tmp_path):
    path, is_new = download(site.url, tmp_path)

    assert is_new
    assert path == tmp_path / "2026-12-31" / "vosdroits-latest.zip"
    assert path.read_bytes() == site.body
    assert files_under(tmp_path) == [
        "2026-12-31/snapshot.json",
        "2026-12-31/vosdroits-latest.zip",
    ]
    metadata = json.loads((path.parent / "snapshot.json").read_text())
    downloaded_at = datetime.fromisoformat(metadata.pop("downloaded_at"))
    assert downloaded_at.utcoffset().total_seconds() == 0
    assert metadata == {
        "source_url": site.url,
        "resolved_url": site.url.replace("/start", "/file.zip"),
        "file_name": "vosdroits-latest.zip",
        "last_modified": "2026-12-31T23:30:00+00:00",
        "size_bytes": len(site.body),
        "sha256": hashlib.sha256(site.body).hexdigest(),
    }
    assert site.user_agent == "cite-or-abstain"


def test_snapshot_date_is_in_utc(site, tmp_path):
    site.last_modified = "Fri, 01 Jan 2027 00:30:00 +0100"

    path, _ = download(site.url, tmp_path)

    assert path.parent.name == "2026-12-31"


def test_same_content_is_kept(site, tmp_path):
    path, _ = download(site.url, tmp_path)
    record = (path.parent / "snapshot.json").read_bytes()

    again, is_new = download(site.url, tmp_path)

    assert (again, is_new) == (path, False)
    assert (path.parent / "snapshot.json").read_bytes() == record
    assert len(files_under(tmp_path)) == 2


def test_different_content_is_refused(site, tmp_path):
    path, _ = download(site.url, tmp_path)
    original = path.read_bytes()
    record = (path.parent / "snapshot.json").read_bytes()
    site.body = make_zip("<b/>")

    with pytest.raises(DownloadError, match="different snapshot"):
        download(site.url, tmp_path)

    assert path.read_bytes() == original
    assert (path.parent / "snapshot.json").read_bytes() == record
    assert len(files_under(tmp_path)) == 2


def test_recorded_hash_protects_a_removed_zip(site, tmp_path):
    path, _ = download(site.url, tmp_path)
    path.unlink()
    site.body = make_zip("<b/>")

    with pytest.raises(DownloadError, match="different snapshot"):
        download(site.url, tmp_path)

    assert not path.exists()


def test_missing_record_is_written_again(site, tmp_path):
    path, _ = download(site.url, tmp_path)
    (path.parent / "snapshot.json").unlink()

    _, is_new = download(site.url, tmp_path)

    assert not is_new
    assert (path.parent / "snapshot.json").exists()


@pytest.mark.parametrize("header", [None, "yesterday"])
def test_bad_last_modified_fails(site, tmp_path, header):
    site.last_modified = header

    with pytest.raises(DownloadError, match="Last-Modified"):
        download(site.url, tmp_path)

    assert files_under(tmp_path) == []


def test_body_that_is_not_a_zip_is_rejected(site, tmp_path):
    site.body = b"<html>maintenance</html>"

    with pytest.raises(DownloadError, match="not a valid ZIP"):
        download(site.url, tmp_path)

    assert files_under(tmp_path) == []


def test_interrupted_download_leaves_nothing(site, tmp_path):
    site.missing_bytes = 100

    with pytest.raises(DownloadError, match="incomplete"):
        download(site.url, tmp_path)

    assert files_under(tmp_path) == []


def test_main_reports_success_and_errors(site, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(module, "SOURCE_URL", site.url)

    assert module.main(["--out", str(tmp_path)]) == 0
    assert module.main(["--out", str(tmp_path)]) == 0
    site.body = make_zip("<b/>")
    assert module.main(["--out", str(tmp_path)]) == 1

    output = capsys.readouterr()
    assert "saved" in output.out
    assert "already present" in output.out
    assert "different snapshot" in output.err
