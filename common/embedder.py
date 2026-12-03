"""Ask OpenRouter for the embeddings of a group of recipes."""

import logging
import time

import httpx

MODEL = "openai/text-embedding-3-small"
DIMENSIONS = 1536
URL = "https://openrouter.ai/api/v1/embeddings"
MAX_RETRIES = 6

log = logging.getLogger(__name__)


class AuthError(Exception):
    """The API key is wrong or missing. The load stops."""


class EmbeddingError(Exception):
    """OpenRouter did not return the embeddings, even after the retries."""


class TemporaryError(Exception):
    pass


class OpenRouterEmbedder:
    def __init__(self, api_key: str, client: httpx.Client | None = None, wait=time.sleep):
        self._api_key = api_key
        self._client = client or httpx.Client(timeout=60)
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._wait = wait

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding for each text, in the same order.

        "Too many requests", a problem on OpenRouter's side, or a network error
        is temporary: wait a little and send the same group again, up to 6 times.
        A wrong API key stops the load.
        """
        if not self._api_key:
            raise AuthError("OPENROUTER_API_KEY is empty. Add it to .env.")
        for attempt in range(MAX_RETRIES + 1):
            try:
                return self._send(texts)
            except TemporaryError as error:
                if attempt == MAX_RETRIES:
                    raise EmbeddingError(f"Gave up after {MAX_RETRIES} retries: {error}") from error
                seconds = min(2**attempt, 30)
                log.warning("Temporary embedding error (%s). Retry %d in %ds.", error, attempt + 1, seconds)
                self._wait(seconds)
        raise AssertionError("unreachable")

    def _send(self, texts: list[str]) -> list[list[float]]:
        try:
            response = self._client.post(URL, headers=self._headers, json={"model": MODEL, "input": texts})
        except httpx.TransportError as error:
            raise TemporaryError(f"network: {error}") from error

        if response.status_code in (401, 403):
            raise AuthError(f"OpenRouter refused the API key ({response.status_code}).")
        if response.status_code in (408, 429) or response.status_code >= 500:
            raise TemporaryError(f"HTTP {response.status_code}")
        if response.status_code != 200:
            raise EmbeddingError(f"HTTP {response.status_code}: {response.text[:300]}")

        body = response.json()
        # OpenRouter can answer 200 with an error inside, when the provider behind it fails.
        if "error" in body:
            raise TemporaryError(f"error in the answer: {str(body['error'])[:300]}")
        items = sorted(body.get("data", []), key=lambda item: item["index"])
        embeddings = [item["embedding"] for item in items]
        if len(embeddings) != len(texts) or any(len(e) != DIMENSIONS for e in embeddings):
            raise TemporaryError("the answer does not have one 1536-number embedding for each recipe")
        return embeddings


def as_vector(numbers: list[float]) -> str:
    """The text form that Postgres reads as a pgvector value: "[0.1,0.2,...]"."""
    return "[" + ",".join(repr(float(n)) for n in numbers) + "]"
