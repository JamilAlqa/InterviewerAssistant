import pytest

from app.embeddings.titan import TitanEmbedder

pytestmark = pytest.mark.live


async def test_titan_returns_1024_floats():
    vecs = await TitanEmbedder().embed(["Python and dbt data engineer in Austin"])
    assert len(vecs) == 1 and len(vecs[0]) == 1024
    assert all(isinstance(x, float) for x in vecs[0])
