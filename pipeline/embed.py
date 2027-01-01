"""Turn passages and questions into vectors."""

import hashlib
import math
import re
from typing import Protocol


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
