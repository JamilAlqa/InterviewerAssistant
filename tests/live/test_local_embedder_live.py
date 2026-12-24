import math

import pytest

from app.embeddings import get_embedder
from app.evals.embedding_eval import cosine

pytestmark = pytest.mark.live  # downloads the 1.2 GB model the first time; no charge


async def test_bge_large_gives_unit_vectors_that_put_paraphrases_closer():
    req, para, other = await get_embedder().embed([
        "Builds and maintains data pipelines",
        "I developed ETL workflows in Airflow that loaded nightly sales data",
        "Taught high school chemistry for six years",
    ])  # fmt: skip
    assert len(req) == 1024
    assert math.isclose(math.sqrt(sum(x * x for x in req)), 1.0, abs_tol=1e-3)
    assert cosine(req, para) > cosine(req, other)
