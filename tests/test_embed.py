import math
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from pipeline.embed import FakeEmbedder, LocalEmbedder


def test_fake_vectors_are_normalised_and_of_the_declared_dimension():
    embedder = FakeEmbedder(dimension=8)

    vectors = embedder.embed_passages(["Créer une entreprise", ""])

    assert [len(vector) for vector in vectors] == [8, 8]
    assert all(math.isclose(math.hypot(*vector), 1.0) for vector in vectors)


def test_fake_query_and_passage_of_the_same_text_match():
    embedder = FakeEmbedder()

    assert embedder.embed_query("la TVA") == embedder.embed_passages(["la TVA"])[0]
    assert embedder.embed_query("la TVA") != embedder.embed_query("le bail commercial")


def test_fake_vectors_are_the_same_in_another_process():
    code = "from pipeline.embed import FakeEmbedder; print(FakeEmbedder().embed_query('la TVA'))"
    output = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parent.parent,
        env={"PYTHONHASHSEED": "123"},
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert output.strip() == str(FakeEmbedder().embed_query("la TVA"))


class StubModel:
    """Stands for SentenceTransformer, and records what it is given."""

    def __init__(self, name, revision=None, device=None):
        self.revision = revision
        self.device = device
        self.encoded = []

    def get_embedding_dimension(self):
        return 2

    def encode(self, texts, **options):
        self.encoded.append((texts, options))
        return SimpleNamespace(tolist=lambda: [[1.0, 0.0] for _ in texts])


@pytest.fixture
def stub_libraries(monkeypatch):
    torch = ModuleType("torch")
    torch.cuda = SimpleNamespace(is_available=lambda: False)
    huggingface_hub = ModuleType("huggingface_hub")
    huggingface_hub.hf_hub_download = lambda name, filename, revision=None: (
        f"/cache/snapshots/{revision or 'latest-commit'}/{filename}"
    )
    sentence_transformers = ModuleType("sentence_transformers")
    sentence_transformers.SentenceTransformer = StubModel
    # Restored after the test, whatever LocalEmbedder sets
    monkeypatch.setenv("DISABLE_SAFETENSORS_CONVERSION", "1")
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "huggingface_hub", huggingface_hub)
    monkeypatch.setitem(sys.modules, "sentence_transformers", sentence_transformers)


@pytest.mark.parametrize(
    ("model_name", "query", "passage"),
    [
        ("BAAI/bge-m3", "la TVA", "le bail"),
        ("intfloat/multilingual-e5-small", "query: la TVA", "passage: le bail"),
    ],
)
def test_local_embedder_applies_the_prefixes_of_the_model(
    stub_libraries, model_name, query, passage
):
    embedder = LocalEmbedder(model_name)

    embedder.embed_query("la TVA")
    embedder.embed_passages(["le bail"])

    texts = [texts for texts, _ in embedder._model.encoded]
    assert texts == [[query], [passage]]
    assert all(options["normalize_embeddings"] for _, options in embedder._model.encoded)


def test_local_embedder_describes_the_loaded_model(stub_libraries):
    embedder = LocalEmbedder("BAAI/bge-m3")

    assert (embedder.name, embedder.revision, embedder.dimension) == (
        "BAAI/bge-m3",
        "latest-commit",
        2,
    )
    assert embedder._model.revision == "latest-commit"
    assert embedder._model.device == "cpu"


def test_local_embedder_refuses_a_model_without_known_prefixes():
    with pytest.raises(ValueError, match="prefixes"):
        LocalEmbedder("some/other-model")
