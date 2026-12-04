"""Chat model calls through OpenRouter, with the OpenAI-style client.

Spec 014: the client comes from langfuse.openai, the same OpenAI client that also records each call
in the trace: its name, its model, its tokens, and the real cost that OpenRouter returns. With no
Langfuse keys it records nothing.
"""

from dataclasses import dataclass
from typing import Protocol

from langfuse.openai import AsyncOpenAI

PRIMARY = "deepseek/deepseek-v4.1-flash"
# From another company, so a problem at DeepSeek does not stop the chat.
FALLBACK = "google/gemini-3.1-flash-lite"


def _cost(usage) -> float:
    """OpenRouter adds the cost of the call to the usage, when the request asks for it."""
    value = getattr(usage, "cost", None) if usage else None
    if value is None and usage is not None:
        value = (usage.model_extra or {}).get("cost")
    return float(value) if isinstance(value, (int, float)) else 0.0


def other_model(model: str) -> str:
    """The other of the two models. A retry asks it, so the same mistake is less likely (spec 010)."""
    return PRIMARY if model == FALLBACK else FALLBACK


@dataclass
class Answer:
    text: str
    tokens: int
    model: str
    # The real cost of the call in US dollars, as OpenRouter reports it. 0 when it does not say.
    cost: float = 0.0


@dataclass
class ToolCall:
    id: str
    name: str
    # The arguments as the model wrote them: a JSON text that the code still has to check.
    arguments: str


@dataclass
class ToolAnswer:
    """One step of the recipe agent: tool calls, or a final text with no tool call."""

    text: str
    tool_calls: list[ToolCall]
    tokens: int
    model: str
    cost: float = 0.0


class ChatModel(Protocol):
    async def complete(
        self, messages: list[dict], temperature: float, json: bool = False, think: bool = True, model: str | None = None,
        name: str = "model call",
    ) -> Answer: ...

    async def complete_with_tools(
        self, messages: list[dict], tools: list[dict], temperature: float, name: str = "model call"
    ) -> ToolAnswer: ...


class OpenRouterChat:
    def __init__(self, api_key: str):
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")

    async def complete(
        self, messages: list[dict], temperature: float, json: bool = False, think: bool = True, model: str | None = None,
        name: str = "model call",
    ) -> Answer:
        """think=False turns off the model's reasoning, for a simple task where speed matters more.

        model asks one model only, with no fallback: the retry of a translation asks the other model.
        name is the name of the call in the trace, such as "read the message".
        """
        extra = {"response_format": {"type": "json_object"}} if json else {}
        # OpenRouter tries the next model in this list when the first one fails.
        models = [model] if model else [PRIMARY, FALLBACK]
        response = await self._client.chat.completions.create(
            model=models[0],
            messages=messages,
            temperature=temperature,
            extra_body={"models": models, "usage": {"include": True}, **({} if think else {"reasoning": {"enabled": False}})},
            name=name,
            **extra,
        )
        tokens = response.usage.total_tokens if response.usage else 0
        return Answer(response.choices[0].message.content or "", tokens, response.model, _cost(response.usage))

    async def complete_with_tools(
        self, messages: list[dict], tools: list[dict], temperature: float, name: str = "model call"
    ) -> ToolAnswer:
        response = await self._client.chat.completions.create(
            model=PRIMARY,
            messages=messages,
            tools=tools,
            temperature=temperature,
            extra_body={"models": [PRIMARY, FALLBACK], "usage": {"include": True}},
            name=name,
        )
        message = response.choices[0].message
        calls = [ToolCall(c.id, c.function.name, c.function.arguments) for c in message.tool_calls or []]
        tokens = response.usage.total_tokens if response.usage else 0
        return ToolAnswer(message.content or "", calls, tokens, response.model, _cost(response.usage))
