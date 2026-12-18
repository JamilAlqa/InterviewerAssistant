import math

import pytest

from app.embeddings.base import EmbeddingError
from app.embeddings.fake import FakeEmbedder
from app.embeddings.titan import TitanEmbedder


async def test_fake_is_deterministic_and_1024_wide():
    e = FakeEmbedder()
    a, b = await e.embed(["hello", "world"])
    again = (await e.embed(["hello"]))[0]
    assert len(a) == len(b) == 1024
    assert a == again and a != b
    assert math.isclose(math.sqrt(sum(x * x for x in a)), 1.0, rel_tol=1e-9)


async def test_empty_list_returns_empty_list():
    assert await FakeEmbedder().embed([]) == []
    assert await TitanEmbedder(client=object()).embed([]) == []


@pytest.mark.parametrize("bad", ["", "   \n"])
async def test_blank_text_raises(bad):
    with pytest.raises(ValueError):
        await FakeEmbedder().embed(["ok", bad])
    with pytest.raises(ValueError):
        await TitanEmbedder(client=object()).embed([bad])


class StubBedrock:
    def __init__(self):
        self.requests = []

    def invoke_model(self, *, modelId, body, contentType, accept):
        import io
        import json
        import time

        req = json.loads(body)
        self.requests.append((modelId, req, contentType, accept))
        # Earlier inputs finish later, so order only holds if the embedder preserves it.
        time.sleep(0.05 if req["inputText"] == "first" else 0.0)
        vec = [float(len(req["inputText"]))] + [0.0] * 1023
        return {"body": io.BytesIO(json.dumps({"embedding": vec}).encode())}


async def test_titan_request_body_and_order():
    stub = StubBedrock()
    e = TitanEmbedder(client=stub, concurrency=4)
    out = await e.embed(["first", "second", "third!"])
    assert [v[0] for v in out] == [5.0, 6.0, 6.0]
    assert len(out[0]) == 1024
    model_id, body, ctype, accept = stub.requests[0]
    assert model_id == "amazon.titan-embed-text-v2:0"
    assert body == {"inputText": "first", "dimensions": 1024, "normalize": True}
    assert ctype == accept == "application/json"


@pytest.mark.parametrize("vec", [[0.1] * 3, [0.1] * 1023 + ["x"], None])
async def test_titan_rejects_malformed_vectors(vec):
    class Bad:
        def invoke_model(self, **kw):
            import io
            import json

            return {"body": io.BytesIO(json.dumps({"embedding": vec}).encode())}

    with pytest.raises(EmbeddingError, match="1024"):
        await TitanEmbedder(client=Bad()).embed(["hello"])
