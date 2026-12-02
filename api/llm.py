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


class ChatModel(Protocol):
    async def complete(self, messages: list[dict], temperature: float, json: bool = False, think: bool = True) -> Answer: ...

    async def complete_with_tools(self, messages: list[dict], tools: list[dict], temperature: float) -> ToolAnswer: ...


class OpenRouterChat:
    def __init__(self, api_key: str):
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")

    async def complete(self, messages: list[dict], temperature: float, json: bool = False, think: bool = True) -> Answer:
        """think=False turns off the model's reasoning, for a simple task where speed matters more."""
        extra = {"response_format": {"type": "json_object"}} if json else {}
        response = await self._client.chat.completions.create(
            model=PRIMARY,
            messages=messages,
            temperature=temperature,
            # OpenRouter tries the next model in this list when the first one fails.
            extra_body={"models": [PRIMARY, FALLBACK], **({} if think else {"reasoning": {"enabled": False}})},
            **extra,
        )
        tokens = response.usage.total_tokens if response.usage else 0
        return Answer(response.choices[0].message.content or "", tokens, response.model)

    async def complete_with_tools(self, messages: list[dict], tools: list[dict], temperature: float) -> ToolAnswer:
        response = await self._client.chat.completions.create(
            model=PRIMARY,
            messages=messages,
            tools=tools,
            temperature=temperature,
            extra_body={"models": [PRIMARY, FALLBACK]},
        )
        message = response.choices[0].message
        calls = [ToolCall(c.id, c.function.name, c.function.arguments) for c in message.tool_calls or []]
        tokens = response.usage.total_tokens if response.usage else 0
        return ToolAnswer(message.content or "", calls, tokens, response.model)
