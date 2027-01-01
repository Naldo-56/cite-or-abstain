"""Start the service: `python -m api`."""

import os
import sys
from functools import partial
from pathlib import Path

import uvicorn

from api.app import create_app
from api.index import check_index
from assistant import final
from assistant.model import HttpModel
from assistant.search import HybridSearcher
from assistant.settings import SettingsError, load_settings
from assistant.systems import CiteOrAbstain
from pipeline.embed import LocalEmbedder

ROOT = Path(__file__).resolve().parents[1]
# Longer than in the measured run: without a graphics card an answer takes minutes.
MODEL_TIMEOUT_SECONDS = 600


def main() -> int:
    try:
        settings = load_settings(env_file=ROOT / ".env")
    except SettingsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        # On the CPU: the answering model occupies the graphics card.
        embedder = LocalEmbedder(final.EMBEDDING_MODEL, final.EMBEDDING_REVISION, "cpu")
    except Exception as error:  # noqa: BLE001 - its text may hold a path or an address
        print(f"error: cannot load the embedding model ({type(error).__name__})", file=sys.stderr)
        return 1
    searcher = HybridSearcher(settings.database_url, embedder, final.SEARCH)
    system = CiteOrAbstain(HttpModel(settings, MODEL_TIMEOUT_SECONDS), searcher, final.THRESHOLD)
    data = Path(os.environ.get("APP_DATA_DIR", ROOT / "data" / "raw"))
    check = partial(check_index, settings.database_url, data, ROOT / "data" / "manifest.json")
    uvicorn.run(
        create_app(system.answer, check),
        # Only this computer, except in a container, whose port Docker publishes
        host=os.environ.get("APP_BIND", "127.0.0.1"),
        port=int(os.environ.get("APP_BIND_PORT", "8000")),
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
