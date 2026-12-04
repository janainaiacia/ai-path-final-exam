"""Spec 014: one trace on Langfuse for each message.

Three things fill one trace:
- the "turn" span made here, with the chat's session id, around the whole graph;
- the Langfuse handler for LangGraph, which records each node of the graph;
- the Langfuse version of the OpenAI client (llm.py), which records each chat model call.
The image call is recorded by hand (pictures.py). The MCP SDK sends the trace id to the MCP
server inside each tool call, and the MCP server sends its own steps to the same trace.

Langfuse keeps the full text sent to each model. The trace screen of the app reads the trace back
here and gets only the step names, the time, the tokens, and the cost.
"""

import os
from collections import defaultdict
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

# The span around one message. Its time is the time of the whole turn.
TURN = "turn"
# The client side of an MCP tool call, made by the MCP SDK, such as "MCP send tools/call search_recipes".
# The server side of the same call is its child: Langfuse keeps it as a TOOL named only "search_recipes".
TOOL_CALL = "MCP send tools/call "
# Spans that only hold other steps. The screen shows their steps one level up.
WRAPPERS = {TURN, "orchestrator", "LangGraph"}
# Nodes of the graph that are not a plain function.
# The recipe agent's nodes are agent steps (spec 009, Changes).
NODE_KINDS = {"recipe agent": "agent", "think": "agent", "use the tools": "agent", "choose": "agent",
              "estimate": "API tool"}
MODEL_TYPES = {"GENERATION", "EMBEDDING"}
FIELDS = "basic,model,usage,metrics"
PAGE = 1000


def configured() -> bool:
    """Traces are on only when .env has both Langfuse keys."""
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


@dataclass
class Turn:
    trace_id: str | None
    """The trace id that the reply row keeps. Empty when traces are off."""
    callbacks: list = field(default_factory=list)
    """For the graph config: the Langfuse handler for LangGraph."""
    _span: Any = None

    def finish(self, reply: str) -> None:
        if self._span is not None:
            self._span.update(output=reply)


class Tracing(Protocol):
    enabled: bool

    def turn(self, session_id: str, message: str) -> AbstractContextManager[Turn]: ...

    async def observations(self, *, trace_id: str | None = None, session_id: str | None = None) -> list[dict]: ...

    def close(self) -> None: ...


class NoTracing:
    """Traces are off: no Langfuse keys, or a test."""

    enabled = False

    @contextmanager
    def turn(self, session_id: str, message: str) -> Iterator[Turn]:
        yield Turn(None)

    async def observations(self, *, trace_id: str | None = None, session_id: str | None = None) -> list[dict]:
        return []

    def close(self) -> None:
        pass


@contextmanager
def safe_turn(tracing: Tracing, session_id: str, message: str) -> Iterator[Turn]:
    """Spec 015: if Langfuse fails, the turn still works, and the person still gets the reply.

    Only the trace of that turn is lost. An error of the turn itself is not hidden: it goes on as usual.
    """
    import logging

    log = logging.getLogger("tastyai")
    try:
        manager = tracing.turn(session_id, message)
        traced = manager.__enter__()
    except Exception:
        log.exception("Langfuse failed to start the trace. This turn has no trace.")
        yield Turn(None)
        return
    try:
        yield _SafeTurn(traced)
    except BaseException as error:
        try:
            if manager.__exit__(type(error), error, error.__traceback__):
                return
        except Exception:
            log.exception("Langfuse failed to end the trace.")
        raise
    else:
        try:
            manager.__exit__(None, None, None)
        except Exception:
            log.exception("Langfuse failed to end the trace.")


class _SafeTurn(Turn):
    """The same Turn, but finish() never stops the reply."""

    def __init__(self, inner: Turn):
        super().__init__(inner.trace_id, inner.callbacks, inner._span)
        self._inner = inner

    def finish(self, reply: str) -> None:
        try:
            self._inner.finish(reply)
        except Exception:
            import logging

            logging.getLogger("tastyai").exception("Langfuse failed to save the reply in the trace.")


def _export(span) -> bool:
    """What goes to Langfuse: its own spans and the model calls, and the client side of each MCP tool call.

    The MCP server's span of a tool call has this one as its parent. Without it, those steps lose their place.
    """
    from langfuse.span_filter import is_default_export_span

    scope = span.instrumentation_scope.name if span.instrumentation_scope else ""
    return is_default_export_span(span) or (scope == "mcp-python-sdk" and span.name.startswith(TOOL_CALL))


class LangfuseTracing:
    enabled = True

    def __init__(self):
        from langfuse import Langfuse

        # The first client is the one get_client() returns, so the OpenAI client and the image call use it too.
        self._client = Langfuse(should_export_span=_export)

    @contextmanager
    def turn(self, session_id: str, message: str) -> Iterator[Turn]:
        from langfuse import propagate_attributes
        from langfuse.langchain import CallbackHandler

        with (
            self._client.start_as_current_observation(as_type="span", name=TURN, input=message) as span,
            # Every step of the turn gets the session id, so the Sessions page shows the chat together.
            propagate_attributes(session_id=session_id, trace_name="chat turn"),
        ):
            yield Turn(span.trace_id, [_inline(CallbackHandler)()], span)

    async def observations(self, *, trace_id: str | None = None, session_id: str | None = None) -> list[dict]:
        found, cursor = [], None
        while True:
            page = await self._client.async_api.observations.get_many(
                trace_id=trace_id, session_id=session_id, fields=FIELDS, limit=PAGE, cursor=cursor,
            )
            found += [_plain(o) for o in page.data]
            cursor = page.meta.cursor if page.meta else None
            if not cursor or not page.data:
                return found

    def close(self) -> None:
        self._client.shutdown()


def _inline(handler: type) -> type:
    """The Langfuse handler, called inside each node and not on another thread.

    In an async graph LangChain runs a handler on a worker thread unless it says run_inline. There, the
    span of the node is not the current span of the node's code, so the model calls and the tool calls
    inside the node would hang from the turn and not from their node.
    """
    return type("InlineCallbackHandler", (handler,), {"run_inline": True})


def from_env() -> Tracing:
    return LangfuseTracing() if configured() else NoTracing()


@contextmanager
def untraced() -> Iterator[None]:
    """Steps made here are not sent to Langfuse, also not by the MCP server.

    Opening an old chat reads its picked recipes with get_recipes, outside any turn. Without this, the MCP SDK's
    span of that call starts a trace of its own. Here the parent says "not sampled", so the API drops the span, and
    the MCP server gets the same flag inside the call and drops its steps too.
    """
    import random

    from opentelemetry import context, trace
    from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

    parent = NonRecordingSpan(SpanContext(trace_id=random.getrandbits(128) or 1, span_id=random.getrandbits(64) or 1,
                                          is_remote=False, trace_flags=TraceFlags(TraceFlags.DEFAULT)))
    token = context.attach(trace.set_span_in_context(parent))
    try:
        yield
    finally:
        context.detach(token)


@contextmanager
def generation(name: str, model: str, prompt: str) -> Iterator[Any]:
    """Records one model call by hand, for a call that does not use the OpenAI client (the image model)."""
    if not configured():
        yield _NoGeneration()
        return
    from langfuse import get_client

    with get_client().start_as_current_observation(as_type="generation", name=name, model=model, input=prompt) as made:
        yield made


class _NoGeneration:
    def update(self, **kwargs) -> None:
        pass


def _plain(o) -> dict:
    """Only what the screen needs from one Langfuse observation. Not its input or output."""
    usage = o.usage_details or {}
    cost = o.total_cost if o.total_cost is not None else (o.cost_details or {}).get("total", 0)
    return {
        "id": o.id, "trace_id": o.trace_id, "parent": o.parent_observation_id, "type": (o.type or "").upper(),
        "name": o.name or "", "start": o.start_time, "end": o.end_time or o.start_time, "model": o.model,
        "tokens": int(usage.get("total") or usage.get("input", 0) + usage.get("output", 0)),
        "cost": float(cost or 0),
    }


def _ms(start: datetime, end: datetime) -> int:
    return max(0, round((end - start).total_seconds() * 1000))


def totals(observations: list[dict]) -> dict:
    """The time of the turn, and all its tokens and cost. The time is the "turn" span, or first start to last end."""
    if not observations:
        return {"latency_ms": 0, "tokens": 0, "cost": 0.0}
    ids = {o["id"] for o in observations}
    root = next((o for o in observations if o["name"] == TURN and o["parent"] not in ids), None)
    start = root["start"] if root else min(o["start"] for o in observations)
    end = root["end"] if root else max(o["end"] for o in observations)
    return {"latency_ms": _ms(start, end), "tokens": sum(o["tokens"] for o in observations),
            "cost": sum(o["cost"] for o in observations)}


def by_turn(observations: list[dict]) -> dict[str, dict]:
    """The totals of each trace of a session, by trace id."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for o in observations:
        grouped[o["trace_id"]].append(o)
    return {trace_id: totals(found) for trace_id, found in grouped.items()}


def steps(observations: list[dict]) -> list[dict]:
    """The steps of one turn, in order, each with its depth and its start from the start of the turn."""
    if not observations:
        return []
    ids = {o["id"] for o in observations}
    children: dict[str | None, list[dict]] = defaultdict(list)
    for o in sorted(observations, key=lambda o: (o["start"], o["end"])):
        children[o["parent"] if o["parent"] in ids else None].append(o)
    begin = min(o["start"] for o in observations)
    out: list[dict] = []

    def walk(parent: str | None, depth: int) -> None:
        for o in children[parent]:
            if o["name"] in WRAPPERS:
                walk(o["id"], depth)
                continue
            inner = children[o["id"]]
            if o["name"].startswith(TOOL_CALL):
                # The server side of the call holds the MCP server's steps. They show under the tool call.
                tool = o["name"].removeprefix(TOOL_CALL)
                out.append(_step(o, depth, begin))
                for server in inner:
                    if server["name"] == tool or server["type"] == "TOOL":
                        walk(server["id"], depth + 1)
                continue
            # A node with one model call of the same name, such as "read the message", shows as one step.
            if len(inner) == 1 and inner[0]["name"] == o["name"]:
                o = inner[0]
            out.append(_step(o, depth, begin))
            walk(o["id"], depth + 1)

    walk(None, 0)
    return out


def _step(o: dict, depth: int, begin: datetime) -> dict:
    name = o["name"]
    if o["type"] in MODEL_TYPES:
        kind = "model call"
    elif name.startswith(TOOL_CALL):
        kind, name = "MCP tool", name.removeprefix(TOOL_CALL)
    else:
        kind = NODE_KINDS.get(name, "function")
    return {"name": name, "kind": kind, "depth": depth, "start_ms": _ms(begin, o["start"]),
            "latency_ms": _ms(o["start"], o["end"]), "tokens": o["tokens"], "cost": o["cost"], "model": o["model"]}
