from typing import Protocol

EMBEDDING_DIM = 1024


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector of 1,024 floats per text, in input order. Blank text raises ValueError."""
        ...


def check_texts(texts: list[str]) -> None:
    for i, t in enumerate(texts):
        if not t.strip():
            raise ValueError(f"cannot embed blank text (item {i})")
