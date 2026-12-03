"""Spec 003: temporary OpenRouter errors are retried, a wrong key stops the load."""

import httpx
import pytest

from common.embedder import AuthError, EmbeddingError, OpenRouterEmbedder


def answer(texts):
    return {"data": [{"index": i, "embedding": [float(i)] * 1536} for i in reversed(range(len(texts)))]}


def embedder(responses):
    calls = []

    def handler(request):
        calls.append(request)
        status, body = responses[min(len(calls) - 1, len(responses) - 1)]
        return httpx.Response(status, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenRouterEmbedder("key", client=client, wait=lambda seconds: None), calls


def test_embeddings_come_back_in_the_same_order():
    e, _ = embedder([(200, answer(["a", "b", "c"]))])
    result = e.embed(["a", "b", "c"])
    assert [v[0] for v in result] == [0.0, 1.0, 2.0]


def test_too_many_requests_is_retried():
    e, calls = embedder([(429, {}), (502, {}), (200, {"error": {"message": "provider down"}}), (200, answer(["a"]))])
    assert len(e.embed(["a"])) == 1
    assert len(calls) == 4


def test_gives_up_after_six_retries():
    e, calls = embedder([(429, {})])
    with pytest.raises(EmbeddingError):
        e.embed(["a"])
    assert len(calls) == 7


def test_a_wrong_key_stops_the_load():
    e, calls = embedder([(401, {"error": "bad key"})])
    with pytest.raises(AuthError):
        e.embed(["a"])
    assert len(calls) == 1


def test_an_empty_key_stops_before_any_call():
    with pytest.raises(AuthError):
        OpenRouterEmbedder("").embed(["a"])
