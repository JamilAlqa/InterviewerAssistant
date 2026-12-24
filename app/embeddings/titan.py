import asyncio
import json
from typing import Any

import boto3

from app.config import get_settings
from app.embeddings.base import EMBEDDING_DIM, EmbeddingError, check_texts

TITAN_MODEL = "amazon.titan-embed-text-v2:0"


class TitanEmbedder:
    """Amazon Titan Text Embeddings V2 on Bedrock: normalized, 1,024 dimensions."""

    def __init__(
        self,
        *,
        client: Any | None = None,
        model_id: str | None = None,
        concurrency: int = 4,
    ) -> None:
        settings = get_settings()
        self._client = client
        self._region = settings.aws_region
        self._model_id = model_id or TITAN_MODEL
        self._concurrency = concurrency

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = boto3.client("bedrock-runtime", region_name=self._region)
        return self._client

    def _embed_one(self, text: str) -> list[float]:
        response = self._get_client().invoke_model(
            modelId=self._model_id,
            body=json.dumps({"inputText": text, "dimensions": EMBEDDING_DIM, "normalize": True}),
            contentType="application/json",
            accept="application/json",
        )
        vec = json.loads(response["body"].read()).get("embedding")
        if (
            not isinstance(vec, list)
            or len(vec) != EMBEDDING_DIM
            or not all(isinstance(x, int | float) for x in vec)
        ):
            got = len(vec) if isinstance(vec, list) else type(vec).__name__
            raise EmbeddingError(f"expected {EMBEDDING_DIM} floats from Titan, got {got}")
        return [float(x) for x in vec]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        check_texts(texts)
        if not texts:
            return []
        gate = asyncio.Semaphore(self._concurrency)

        async def one(text: str) -> list[float]:
            async with gate:
                # boto3 is blocking, so each call runs in a worker thread.
                return await asyncio.to_thread(self._embed_one, text)

        return list(await asyncio.gather(*(one(t) for t in texts)))
