"""Embedders for simulation runs: a deterministic word-based one, and Titan on request."""

import re
import zlib

from app.embeddings.base import EMBEDDING_DIM, Embedder


class WordEmbedder:
    """Deterministic and offline: texts that share words are close, so the trend means something.

    A stand-in while AWS is not signed in. It is cruder than Titan, so trend numbers from it say
    little about Titan's.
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
    if kind == "titan":
        from app.embeddings.titan import TitanEmbedder

        return TitanEmbedder(), "Amazon Titan Text Embeddings V2"
    raise ValueError(f"unknown embedder {kind!r}; use 'word' or 'titan'")
