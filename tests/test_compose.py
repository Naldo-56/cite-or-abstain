"""The Docker files: what starts by default, what is published and what is copied."""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
RUN = ROOT / "runs" / "2027-01-01-cite-or-abstain-2" / "run.json"


def services():
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def test_only_the_database_starts_without_the_app_profile():
    assert [name for name, service in services().items() if "profiles" not in service] == ["db"]


def test_ports_are_published_on_this_computer_only():
    published = [port for service in services().values() for port in service.get("ports", [])]

    assert len(published) == 2
    assert all(port.startswith("127.0.0.1:") for port in published)


def test_the_default_model_is_the_measured_one_and_images_are_pinned():
    model = json.loads(RUN.read_text(encoding="utf-8"))["model"]
    for name in ("model", "api"):
        assert services()[name]["environment"]["LLM_MODEL"] == f"${{APP_LLM_MODEL:-{model}}}"
    assert re.fullmatch(r"ollama/ollama:\d+\.\d+\.\d+", services()["ollama"]["image"])


def test_a_setting_made_for_outside_docker_does_not_reach_the_containers():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    used = set(re.findall(r"(?<!\$)\$\{(\w+)", text))

    assert used
    assert all(name.startswith(("APP_", "POSTGRES_")) for name in used)


def test_the_image_holds_no_secret_nor_downloaded_sheet():
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]

    assert rules[0] == "*"
    assert {rule for rule in rules if rule.startswith("!data")} == {"!data/manifest.json"}
    assert not any("env" in rule for rule in rules)
