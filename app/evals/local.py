"""Open embedding models that run on this machine (fastembed, ONNX). For evaluation only."""

import asyncio
from typing import Any

from app.embeddings.base import check_texts

LOCAL_MODELS = {
    "bge-small": "BAAI/bge-small-en-v1.5",  # 384 dimensions, about 70 MB
    "bge-large": "BAAI/bge-large-en-v1.5",  # 1,024 dimensions like Titan, about 1.2 GB
}


class LocalEmbedder:
    """Downloads the model on first use (to fastembed's cache), then works offline."""

    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._model: Any = None

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from fastembed import TextEmbedding  # dev dependency; imported only when used

            self._model = TextEmbedding(self._model_name)
        return [[float(x) for x in v] for v in self._model.embed(texts)]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        check_texts(texts)
        return await asyncio.to_thread(self._embed_sync, texts)
