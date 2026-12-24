"""Open embedding models run inside the app (fastembed, ONNX on the CPU). No outside service."""

import asyncio
import threading
from typing import Any

from app.embeddings.base import EmbeddingError, check_texts

LOCAL_MODELS = {
    "bge-small": "BAAI/bge-small-en-v1.5",  # 384 dimensions, about 70 MB; evaluation only
    "bge-large": "BAAI/bge-large-en-v1.5",  # 1,024 dimensions like Titan, about 1.2 GB
}
MODEL_DIMS = {"BAAI/bge-small-en-v1.5": 384, "BAAI/bge-large-en-v1.5": 1024}


class LocalEmbedder:
    """Downloads the model on first use (to fastembed's cache), then works offline.

    dim is the vector size to insist on; None turns the check off (evaluation of other sizes).
    """

    def __init__(self, model_name: str, *, dim: int | None = None, model: Any = None) -> None:
        self.model_name = model_name
        self._dim = dim
        self._model = model
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:  # two first calls at once must not load the model twice
            if self._model is None:
                from fastembed import TextEmbedding

                self._model = TextEmbedding(self.model_name)
        return self._model

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        vecs = [[float(x) for x in v] for v in self._load().embed(texts)]
        for v in vecs:
            if self._dim is not None and len(v) != self._dim:
                raise EmbeddingError(
                    f"expected {self._dim} floats from {self.model_name}, got {len(v)}"
                )
        return vecs

    async def embed(self, texts: list[str]) -> list[list[float]]:
        check_texts(texts)
        if not texts:
            return []
        # The model is CPU-bound and blocking, so it runs in a worker thread.
        return await asyncio.to_thread(self._embed_sync, texts)
