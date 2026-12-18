"""Trend: how close the candidate's words are to each role's must-haves. Pure functions."""

import math
from uuid import UUID


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity; 0.0 when either vector has zero length."""
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def trend_scores(
    requirement_vecs: dict[UUID, list[list[float]]], chunk_vecs: list[list[float]]
) -> dict[UUID, float]:
    """Per role: the mean over its must-have vectors of the best cosine against any chunk.

    No chunks, or a role with no requirement vectors, scores 0.0.
    """
    scores: dict[UUID, float] = {}
    for role_id, reqs in requirement_vecs.items():
        if not reqs or not chunk_vecs:
            scores[role_id] = 0.0
            continue
        best = [max(_cosine(r, c) for c in chunk_vecs) for r in reqs]
        scores[role_id] = sum(best) / len(best)
    return scores
