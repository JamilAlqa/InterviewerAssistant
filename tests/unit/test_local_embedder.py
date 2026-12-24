import pytest

from app.embeddings import get_embedder
from app.embeddings.base import EmbeddingError
from app.embeddings.local import LOCAL_MODELS, LocalEmbedder
from app.embeddings.titan import TitanEmbedder
from app.simulate.embed import build_embedder


class StubModel:
    """Stands in for fastembed's TextEmbedding, so no model is downloaded."""

    def __init__(self, dim: int) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    def embed(self, texts):
        self.calls.append(list(texts))
        return [[0.5] * self.dim for _ in texts]


def test_default_embedder_is_bge_large():
    e = get_embedder()
    assert isinstance(e, LocalEmbedder)
    assert e.model_name == "BAAI/bge-large-en-v1.5" == LOCAL_MODELS["bge-large"]


def test_titan_is_still_available_by_setting():
    assert isinstance(get_embedder("amazon.titan-embed-text-v2:0"), TitanEmbedder)


def test_a_model_of_the_wrong_size_is_refused_for_the_app():
    with pytest.raises(ValueError, match="384.*1,024"):
        get_embedder("BAAI/bge-small-en-v1.5")


def test_an_unknown_model_is_refused():
    with pytest.raises(ValueError, match="unknown embedding model"):
        get_embedder("some/other-model")


async def test_local_embedder_returns_floats_in_order():
    stub = StubModel(1024)
    vecs = await LocalEmbedder("BAAI/bge-large-en-v1.5", dim=1024, model=stub).embed(["a", "b"])
    assert len(vecs) == 2 and all(len(v) == 1024 for v in vecs)
    assert all(isinstance(x, float) for x in vecs[0])
    assert stub.calls == [["a", "b"]]


async def test_local_embedder_checks_the_size():
    with pytest.raises(EmbeddingError, match="expected 1024"):
        await LocalEmbedder("x", dim=1024, model=StubModel(384)).embed(["a"])


async def test_size_check_can_be_off_for_evaluation():
    vecs = await LocalEmbedder("x", dim=None, model=StubModel(384)).embed(["a"])
    assert len(vecs[0]) == 384


async def test_blank_text_and_empty_input():
    stub = StubModel(1024)
    e = LocalEmbedder("x", dim=1024, model=stub)
    with pytest.raises(ValueError):
        await e.embed(["  "])
    assert await e.embed([]) == []
    assert stub.calls == []


def test_simulations_can_use_bge_large():
    embedder, label = build_embedder("bge-large")
    assert isinstance(embedder, LocalEmbedder) and "bge-large" in label
