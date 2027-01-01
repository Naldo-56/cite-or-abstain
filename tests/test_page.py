"""The local page: its policy, and what its script accepts as a link."""

import json
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from api.app import PAGE_FILES, STATIC, create_app


def test_the_page_and_its_files_are_served_with_a_strict_policy():
    http = TestClient(create_app(None, lambda: None), base_url="http://localhost")

    for path, name in PAGE_FILES.items():
        response = http.get(path)
        assert response.content == (STATIC / name).read_bytes()
        policy = response.headers["Content-Security-Policy"]
        assert policy.startswith("default-src 'none'")
        assert "unsafe" not in policy and "http" not in policy


def test_the_page_asks_nothing_elsewhere_and_writes_text_only():
    html = (STATIC / "page.html").read_text(encoding="utf-8")
    script = (STATIC / "page.js").read_text(encoding="utf-8")
    style = (STATIC / "page.css").read_text(encoding="utf-8")

    assert '<html lang="fr">' in html
    assert not re.search(r"https?:|//|@import|url\(", html + style)
    assert re.findall(r"fetch\(([^,]+),", script) == ['"/api/questions"']
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", script)
    assert "style=" not in html and "onclick" not in html


def test_only_the_official_sites_become_a_link(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    official = [
        "https://entreprendre.service-public.gouv.fr/vosdroits/F1",
        "https://www.service-public.gouv.fr/particuliers/vosdroits/F2",
    ]
    refused = [
        "http://entreprendre.service-public.gouv.fr/vosdroits/F1",
        "https://entreprendre.service-public.gouv.fr.example.org/F1",
        "https://example.org/?https://entreprendre.service-public.gouv.fr",
        "https://user@entreprendre.service-public.gouv.fr/F1",
        "javascript:alert(1)",
        "/vosdroits/F1",
    ]
    script = tmp_path / "check.js"
    script.write_text(
        f"const page = require({json.dumps(str(STATIC / 'page.js'))});\n"
        f"const links = {json.dumps([*official, *refused])}.map(page.officialLink);\n"
        'console.log(JSON.stringify([links, page.plain("**a** b"), '
        'page.frenchDate("2027-01-02")]));\n',
        encoding="utf-8",
    )

    done = subprocess.run(
        [node, str(script)], capture_output=True, text=True, timeout=30, check=True
    )

    assert json.loads(done.stdout) == [official + [None] * len(refused), "a b", "02/01/2027"]
