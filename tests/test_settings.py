import os
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from assistant.settings import (
    VARIABLES,
    Settings,
    SettingsError,
    load_database_url,
    load_settings,
)

ENV = {
    "DATABASE_URL": "postgresql://localhost/assistant",
    "LLM_BASE_URL": "http://localhost:11434/v1",
    "LLM_MODEL": "some-model",
}


def test_loads_from_mapping():
    settings = load_settings(ENV | {"LLM_API_KEY": "secret-key"})

    assert settings == Settings(
        database_url="postgresql://localhost/assistant",
        llm_base_url="http://localhost:11434/v1",
        llm_model="some-model",
        llm_api_key="secret-key",
    )


def test_api_key_defaults_to_empty():
    assert load_settings(ENV).llm_api_key == ""


def test_settings_are_frozen():
    with pytest.raises(FrozenInstanceError):
        load_settings(ENV).llm_model = "other"


def test_reads_os_environ_by_default(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)

    assert load_settings().llm_model == "some-model"


def test_names_every_missing_or_blank_variable():
    with pytest.raises(SettingsError) as error:
        load_settings({"LLM_MODEL": "   ", "LLM_API_KEY": "secret-key"})

    message = str(error.value)
    for name in ("DATABASE_URL", "LLM_BASE_URL", "LLM_MODEL"):
        assert name in message
    assert "secret-key" not in message


def test_the_database_url_can_be_left_out_by_a_caller_that_never_searches():
    env = {name: value for name, value in ENV.items() if name != "DATABASE_URL"}

    assert load_settings(env, require_database=False).database_url == ""
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_settings(env)
    with pytest.raises(SettingsError, match="LLM_BASE_URL, LLM_MODEL"):
        load_settings({}, require_database=False)


def test_api_key_is_not_in_repr():
    assert "secret-key" not in repr(load_settings(ENV | {"LLM_API_KEY": "secret-key"}))


def test_database_password_is_not_in_repr():
    url = "postgresql://user:db-password@localhost/assistant"
    settings = load_settings(ENV | {"DATABASE_URL": url})

    assert settings.database_url == url
    assert "db-password" not in repr(settings)


def test_reads_env_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment\n"
        "\n"
        "DATABASE_URL=postgresql://localhost/db?sslmode=require\n"
        '  LLM_BASE_URL = "http://localhost:8000/v1"\n'
        "LLM_MODEL='some model'\n"
        "LLM_API_KEY=\"unmatched'\n",
        encoding="utf-8",
    )

    settings = load_settings({}, env_file)

    assert settings.database_url == "postgresql://localhost/db?sslmode=require"
    assert settings.llm_base_url == "http://localhost:8000/v1"
    assert settings.llm_model == "some model"
    assert settings.llm_api_key == "\"unmatched'"


def test_environment_wins_over_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=from-file\n", encoding="utf-8")

    assert load_settings(ENV, env_file).llm_model == "some-model"


def test_missing_env_file_is_ignored(tmp_path):
    assert load_settings(ENV, tmp_path / "absent").llm_model == "some-model"


def test_does_not_modify_os_environ(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in ENV.items()), encoding="utf-8")
    before = dict(os.environ)

    load_settings(env_file=env_file)

    assert dict(os.environ) == before


def test_database_url_does_not_require_the_model_settings():
    url = "postgresql://localhost/assistant"

    assert load_database_url({"DATABASE_URL": url}) == url


def test_a_blank_database_url_is_missing():
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_database_url({"DATABASE_URL": " "})


def test_env_example_lists_every_variable_without_values():
    example = Path(__file__).parent.parent / ".env.example"
    lines = example.read_text(encoding="utf-8").splitlines()
    entries = [line.split("=", 1) for line in lines if line and not line.startswith("#")]

    compose_variables = (
        "POSTGRES_PASSWORD",
        "POSTGRES_PORT",
        "APP_LLM_BASE_URL",
        "APP_LLM_MODEL",
        "APP_LLM_API_KEY",
        "APP_DATABASE_URL",
        "APP_PORT",
    )
    assert sorted(name for name, _ in entries) == sorted(VARIABLES + compose_variables)
    assert all(value == "" for _, value in entries)
