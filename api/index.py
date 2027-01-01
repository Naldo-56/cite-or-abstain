"""Whether the search index can be used, and the date of the sheets it was built from."""

import json
from datetime import datetime
from pathlib import Path

from assistant import final
from assistant.retrieval import SearchUnavailable
from assistant.search import read_index_info
from pipeline.store import IndexInfo


def usable(info: IndexInfo) -> bool:
    built = (info.model_name, info.model_revision)
    return built == (final.EMBEDDING_MODEL, final.EMBEDDING_REVISION)


def check_index(database_url: str, data: Path, manifest: Path) -> str | None:
    """The snapshot date of the index, or None when it is unknown.

    Raise SearchUnavailable when there is no index built by the expected model.
    """
    info = read_index_info(database_url)
    if not usable(info):
        raise SearchUnavailable("the index was built with another embedding model")
    return snapshot_date(info.snapshot_sha256, data, manifest)


def snapshot_date(sha256: str, data: Path, manifest: Path) -> str | None:
    """Look for the ZIP with this fingerprint: downloaded here, or the measured one."""
    for record in data.glob("*/snapshot.json"):
        try:
            values = json.loads(record.read_text(encoding="utf-8"))
            if values["sha256"] == sha256:
                return datetime.fromisoformat(values["last_modified"]).date().isoformat()
        except (OSError, ValueError, KeyError, TypeError):
            continue
    try:
        values = json.loads(manifest.read_text(encoding="utf-8"))
        return values["snapshot_date"] if values["sha256"] == sha256 else None
    except (OSError, ValueError, KeyError, TypeError):
        return None
