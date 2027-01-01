"""Turn passages and questions into vectors."""

import hashlib
import math
import os
import re
from pathlib import Path
from typing import Protocol

# What each model expects in front of a question and of a passage
PREFIXES = {
    "BAAI/bge-m3": ("", ""),
    "intfloat/multilingual-e5-small": ("query: ", "passage: "),
}


class Embedder(Protocol):
    """What the store and the search need from an embedding model."""

    name: str
    dimension: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FakeEmbedder:
    """Hashed bag of words for tests: no model, same vectors in every process."""

    name = "fake"

    def __init__(self, dimension: int = 16):
        self.dimension = dimension

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        # The empty word keeps the vector of an empty text different from zero
        for word in ["", *re.findall(r"\w+", text.lower())]:
            digest = hashlib.sha256(word.encode()).digest()
            vector[int.from_bytes(digest[:8]) % self.dimension] += 1.0
        norm = math.hypot(*vector)
        return [value / norm for value in vector]


class LocalEmbedder:
    """A sentence-transformers model run on this machine.

    Needs the optional `local` dependency group.
    """

    def __init__(
        self,
        model_name: str,
        revision: str | None = None,
        device: str | None = None,
        batch_size: int = 32,
    ):
        if model_name not in PREFIXES:
            # A missing prefix would silently degrade the search
            raise ValueError(f"Unknown embedding model {model_name!r}: add its prefixes")

        # Without this, transformers also downloads an unpinned safetensors copy of a
        # model that has none, gigabytes that are never loaded
        os.environ.setdefault("DISABLE_SAFETENSORS_CONVERSION", "1")

        # Imported here: these are heavy and optional
        import torch
        from huggingface_hub import hf_hub_download
        from sentence_transformers import SentenceTransformer

        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        # The commit is resolved first and then loaded, so that an index can record
        # exactly what built it. The cache stores files under their commit.
        self.revision = Path(
            hf_hub_download(model_name, "config.json", revision=revision)
        ).parent.name
        self._model = SentenceTransformer(model_name, revision=self.revision, device=device)
        self._query_prefix, self._passage_prefix = PREFIXES[model_name]
        self.name = model_name
        self.dimension = self._model.get_embedding_dimension()
        self.batch_size = batch_size

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([self._passage_prefix + text for text in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self._query_prefix + text])[0]

    def _encode(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vectors.tolist()
