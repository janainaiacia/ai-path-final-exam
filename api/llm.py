"""Chat model calls through OpenRouter, with the OpenAI-style client.

Spec 014: the client comes from langfuse.openai, the same OpenAI client that also records each call
in the trace: its name, its model, its tokens, and the real cost that OpenRouter returns. With no
Langfuse keys it records nothing.

Spec 015: every call follows the same rule when it fails (with_fallback), and one message has at
most TURN_SECONDS in total (time_limit).
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from langfuse.openai import AsyncOpenAI
from pydantic import BaseModel

log = logging.getLogger("tastyai")

PRIMARY = "deepseek/deepseek-v4.1-flash"
# From another company, so a problem at DeepSeek does not stop the chat.
FALLBACK = "google/gemini-3.1-flash-lite"

# Spec 015: one message can take at most this long in total.
TURN_SECONDS = 120
# The time kept for the reply at the end. Every call before the reply stops this long before the end.
REPLY_SECONDS = 10
# A call with less time than this is not started: it would only fail.
MIN_SECONDS = 2
# The tries of one call: DeepSeek (OpenRouter moves to Gemini by itself when DeepSeek is down),
# DeepSeek one more time, then Gemini. None means the usual list.
TRIES = (None, None, FALLBACK)

_deadline: ContextVar[float | None] = ContextVar("deadline", default=None)


@contextmanager
def time_limit(seconds: float = TURN_SECONDS) -> Iterator[None]:
    """Every model call inside gets only the time that is left. The graph's nodes see it too."""
    token = _deadline.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def seconds_left(keep: float = 0) -> float | None:
    """The seconds left for a call, keeping `keep` seconds for later. None when there is no limit."""
    deadline = _deadline.get()
    return None if deadline is None else deadline - time.monotonic() - keep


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
        name: str = "model call", schema: type[BaseModel] | None = None, timeout: float | None = None,
    ) -> Answer: ...

    async def complete_with_tools(
        self, messages: list[dict], tools: list[dict], temperature: float, name: str = "model call",
        model: str | None = None, timeout: float | None = None,
    ) -> ToolAnswer: ...


class OpenRouterChat:
    def __init__(self, api_key: str):
        # No retries inside the client: with_fallback decides the tries, inside the time of the message.
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1", max_retries=0)

    async def complete(
        self, messages: list[dict], temperature: float, json: bool = False, think: bool = True, model: str | None = None,
        name: str = "model call", schema: type[BaseModel] | None = None, timeout: float | None = None,
    ) -> Answer:
        """think=False turns off the model's reasoning, for a simple task where speed matters more.

        model asks one model only, with no fallback: the retry of a translation asks the other model.
        name is the name of the call in the trace, such as "read the message".
        schema asks for that JSON shape (spec 015). Only providers that can follow a schema answer it.
        """
        extra: dict[str, Any] = {}
        body: dict[str, Any] = {}
        if schema is not None:
            extra["response_format"] = {"type": "json_schema", "json_schema": {
                "name": schema.__name__, "strict": False, "schema": schema.model_json_schema()}}
            body["provider"] = {"require_parameters": True}
        elif json:
            extra["response_format"] = {"type": "json_object"}
        if not think:
            body["reasoning"] = {"enabled": False}
        if timeout is not None:
            extra["timeout"] = timeout
        # OpenRouter tries the next model in this list when the first one fails.
        models = [model] if model else [PRIMARY, FALLBACK]
        response = await self._client.chat.completions.create(
            model=models[0],
            messages=messages,
            temperature=temperature,
            extra_body={"models": models, "usage": {"include": True}, **body},
            name=name,
            **extra,
        )
        tokens = response.usage.total_tokens if response.usage else 0
        return Answer(response.choices[0].message.content or "", tokens, response.model, _cost(response.usage))

    async def complete_with_tools(
        self, messages: list[dict], tools: list[dict], temperature: float, name: str = "model call",
        model: str | None = None, timeout: float | None = None,
    ) -> ToolAnswer:
        models = [model] if model else [PRIMARY, FALLBACK]
        response = await self._client.chat.completions.create(
            model=models[0],
            messages=messages,
            tools=tools,
            temperature=temperature,
            extra_body={"models": models, "usage": {"include": True}},
            name=name,
            **({"timeout": timeout} if timeout is not None else {}),
        )
        message = response.choices[0].message
        calls = [ToolCall(c.id, c.function.name, c.function.arguments) for c in message.tool_calls or []]
        tokens = response.usage.total_tokens if response.usage else 0
        return ToolAnswer(message.content or "", calls, tokens, response.model, _cost(response.usage))


T = TypeVar("T")


@dataclass
class Tried:
    """A call after its tries. value is None when every try failed: then the caller uses its safe default."""

    value: Any = None
    tries: int = 0
    tokens: int = 0
    cost: float = 0.0
    model: str | None = None

    @property
    def failed(self) -> bool:
        return self.value is None


async def with_fallback(
    name: str,
    call: Callable[[str | None, float | None], Awaitable[Any]],
    check: Callable[[Any], T],
    tries: tuple[str | None, ...] = TRIES,
    keep: float = REPLY_SECONDS,
) -> Tried:
    """Spec 015: the same rule for every call. Try DeepSeek, DeepSeek one more time, then Gemini.

    call(model, timeout) makes one call. check(answer) returns what the caller needs, or raises
    ValueError when the answer is broken, such as JSON that does not parse or does not fit the
    schema. A call that raises (a timeout, the provider is down) is a failed try too.
    keep is the time kept for the steps after this call. A call with too little time is not started.
    """
    tried = Tried()
    for model in tries:
        left = seconds_left(keep)
        if left is not None and left < MIN_SECONDS:
            log.warning("%s: no time left for another try", name)
            break
        tried.tries += 1
        try:
            # The client's timeout is only the longest wait between two pieces of data, and OpenRouter
            # sends small "still working" pieces, so a call could run for minutes. wait_for is a real
            # deadline: the call is stopped when the time is over.
            answer = await (call(model, left) if left is None else asyncio.wait_for(call(model, left), left))
        except TimeoutError:
            log.warning("%s: try %d took more than %.0f seconds and was stopped", name, tried.tries, left)
            continue
        except Exception as error:
            log.warning("%s: try %d failed: %s", name, tried.tries, error)
            continue
        tried.tokens += getattr(answer, "tokens", 0)
        tried.cost += getattr(answer, "cost", 0.0)
        tried.model = getattr(answer, "model", None) or tried.model
        try:
            tried.value = check(answer)
            return tried
        except ValueError as error:
            log.warning("%s: try %d gave a broken answer: %s", name, tried.tries, str(error)[:300])
    log.warning("%s: every try failed, the safe default is used", name)
    return tried


def parsed(shape: type[BaseModel]) -> Callable[[Answer], BaseModel]:
    """A check for with_fallback: the answer must be JSON that fits this Pydantic model."""
    return lambda answer: shape.model_validate_json(answer.text)
