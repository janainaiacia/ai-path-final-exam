"""Chat model calls through OpenRouter, with the OpenAI-style client."""

from dataclasses import dataclass
from typing import Protocol

from openai import AsyncOpenAI

PRIMARY = "deepseek/deepseek-v4.1-flash"
# From another company, so a problem at DeepSeek does not stop the chat.
FALLBACK = "google/gemini-3.1-flash-lite"


@dataclass
class Answer:
    text: str
    tokens: int
    model: str


class ChatModel(Protocol):
    async def complete(self, messages: list[dict], temperature: float, json: bool = False) -> Answer: ...


class OpenRouterChat:
    def __init__(self, api_key: str):
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")

    async def complete(self, messages: list[dict], temperature: float, json: bool = False) -> Answer:
        extra = {"response_format": {"type": "json_object"}} if json else {}
        response = await self._client.chat.completions.create(
            model=PRIMARY,
            messages=messages,
            temperature=temperature,
            # OpenRouter tries the next model in this list when the first one fails.
            extra_body={"models": [PRIMARY, FALLBACK]},
            **extra,
        )
        tokens = response.usage.total_tokens if response.usage else 0
        return Answer(response.choices[0].message.content or "", tokens, response.model)
