import math
import subprocess
import sys
from pathlib import Path

from pipeline.embed import FakeEmbedder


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
