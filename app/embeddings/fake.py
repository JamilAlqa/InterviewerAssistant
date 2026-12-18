import hashlib
import math
import struct

from app.embeddings.base import EMBEDDING_DIM, check_texts


def _vector(text: str) -> list[float]:
    raw = b""
    counter = 0
    while len(raw) < EMBEDDING_DIM * 4:
        raw += hashlib.sha256(f"{counter}:{text}".encode()).digest()
        counter += 1
    ints = struct.unpack(f">{EMBEDDING_DIM}i", raw[: EMBEDDING_DIM * 4])
    vec = [i / 2**31 for i in ints]
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec]


class FakeEmbedder:
    """Deterministic unit-length vectors derived from a hash of the text. For tests."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        check_texts(texts)
        return [_vector(t) for t in texts]
