"""Settings read from the environment, optionally completed by a KEY=VALUE file."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED = ("DATABASE_URL", "LLM_BASE_URL", "LLM_MODEL")
OPTIONAL = ("LLM_API_KEY",)
VARIABLES = REQUIRED + OPTIONAL


class SettingsError(Exception):
    """A required setting is missing or blank."""


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    llm_base_url: str
    llm_model: str
    llm_api_key: str = field(default="", repr=False)


def load_settings(
    env: Mapping[str, str] | None = None,
    env_file: str | Path | None = None,
    require_database: bool = True,
) -> Settings:
    """Build the settings from `env` (default: os.environ) and an optional file.

    A variable present in `env` wins over the file. Without `require_database`, for a
    caller that never searches, DATABASE_URL may be missing.
    """
    values = _values(env, env_file)
    _require(values, tuple(n for n in REQUIRED if require_database or n != "DATABASE_URL"))
    return Settings(**{name.lower(): value for name, value in values.items()})


def load_database_url(
    env: Mapping[str, str] | None = None, env_file: str | Path | None = None
) -> str:
    """The database URL alone, for the commands that call no language model."""
    values = _values(env, env_file)
    _require(values, ("DATABASE_URL",))
    return values["DATABASE_URL"]


def _values(env: Mapping[str, str] | None, env_file: str | Path | None) -> dict[str, str]:
    if env is None:
        env = os.environ
    values = _read_env_file(Path(env_file)) if env_file is not None else {}
    values.update({name: env[name] for name in VARIABLES if name in env})
    return {name: values.get(name, "").strip() for name in VARIABLES}


def _require(values: dict[str, str], names: tuple[str, ...]) -> None:
    missing = [name for name in names if not values[name]]
    if missing:
        raise SettingsError(f"Missing required settings: {', '.join(missing)}")


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip()] = _unquote(value.strip())
    return values


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value
