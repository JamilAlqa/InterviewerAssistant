"""Embedders for simulation runs: bge-large (the app default), a word-based stand-in, and Titan."""

import re
import zlib

from app.embeddings.base import EMBEDDING_DIM, Embedder


class WordEmbedder:
    """Deterministic and offline: texts that share words are close, so the trend means something.

    A crude stand-in from before a real embedding model was available; kept as a baseline. Trend
    numbers from it say little about a real model's.
    """

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * EMBEDDING_DIM
            vec[0] = 0.01
            for word in set(re.findall(r"[a-z]{4,}", text.lower())):
                vec[zlib.crc32(word[:6].encode()) % EMBEDDING_DIM] += 1.0
            out.append(vec)
        return out


def build_embedder(kind: str) -> tuple[Embedder, str]:
    """The embedder and a line saying which one it is."""
    if kind == "word":
        return WordEmbedder(), "word-based (deterministic, offline; not Titan)"
    if kind == "bge-large":
        from app.embeddings import get_embedder

        return get_embedder("BAAI/bge-large-en-v1.5"), "bge-large (open model, runs locally)"
    if kind == "titan":
        from app.embeddings.titan import TitanEmbedder

        return TitanEmbedder(), "Amazon Titan Text Embeddings V2"
    raise ValueError(f"unknown embedder {kind!r}; use 'bge-large', 'word' or 'titan'")
