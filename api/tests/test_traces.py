"""Spec 014: traces. Langfuse is fake: these tests check what the API sends and what the screen gets back."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from langchain_core.callbacks import BaseCallbackHandler

from chat_api import create_app
from fakes import FakeImages, FakeModel, FakeTools
from tracing import Turn, _plain, by_turn, steps, totals, untraced

START = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)
TRACE = "0af7651916cd43dd8448eb211c80319c"
NEW = {"kind": "new", "refers_to": [], "count": None}


def seen(id, name, start_ms, end_ms, parent=None, type="SPAN", tokens=0, cost=0.0, model=None, trace_id=TRACE):
    return {"id": id, "trace_id": trace_id, "parent": parent, "type": type, "name": name,
            "start": START + timedelta(milliseconds=start_ms), "end": START + timedelta(milliseconds=end_ms),
            "model": model, "tokens": tokens, "cost": cost}


# One turn as Langfuse keeps it: the turn span, the LangGraph handler's spans, the model calls from the
# OpenAI client, and the MCP tool call with the MCP server's steps inside.
ONE_TURN = [
    seen("turn", "turn", 0, 4000, parent="not-in-langfuse"),
    seen("graph", "LangGraph", 5, 3990, parent="turn"),
    seen("n1", "load person's memory", 10, 30, parent="graph"),
    seen("n2", "read the message", 30, 900, parent="graph"),
    seen("g1", "read the message", 40, 890, parent="n2", type="GENERATION", tokens=700, cost=0.0001, model="deepseek"),
    seen("n3", "search", 900, 1500, parent="graph"),
    seen("c1", "MCP send tools/call search_recipes", 910, 1490, parent="n3"),
    seen("s1", "search_recipes", 920, 1480, parent="c1", type="TOOL"),
    seen("s2", "search the recipes table", 925, 1470, parent="s1"),
    seen("e1", "embed the search words", 930, 1100, parent="s2", type="EMBEDDING", model="text-embedding-3-small"),
    seen("n4", "recipe agent", 1500, 3000, parent="graph"),
    seen("g2", "recipe agent", 1510, 2000, parent="n4", type="GENERATION", tokens=900, cost=0.0002),
    seen("g3", "recipe agent", 2100, 2900, parent="n4", type="GENERATION", tokens=400, cost=0.0001),
    seen("n5", "reply", 3000, 3900, parent="graph"),
    seen("g4", "write the reply", 3010, 3890, parent="n5", type="GENERATION", tokens=1000, cost=0.0003),
]


def test_the_steps_are_in_order_with_their_depth_and_start():
    found = steps(ONE_TURN)
    assert [(s["name"], s["kind"], s["depth"]) for s in found] == [
        ("load person's memory", "function", 0),
        # A node with one model call of the same name is one step.
        ("read the message", "model call", 0),
        ("search", "function", 0),
        # The client side of the tool call shows the tool name. The server side holds its steps.
        ("search_recipes", "MCP tool", 1),
        ("search the recipes table", "function", 2),
        ("embed the search words", "model call", 3),
        ("recipe agent", "agent", 0),
        ("recipe agent", "model call", 1),
        ("recipe agent", "model call", 1),
        ("reply", "function", 0),
        ("write the reply", "model call", 1),
    ]
    read = found[1]
    assert read["start_ms"] == 40 and read["latency_ms"] == 850 and read["tokens"] == 700 and read["model"] == "deepseek"


def test_the_totals_use_the_turn_span_for_the_time_and_add_the_tokens_and_cost():
    assert totals(ONE_TURN) == {"latency_ms": 4000, "tokens": 3000, "cost": pytest.approx(0.0007)}
    other = [seen("x", "turn", 0, 1000, trace_id="other", tokens=0), seen("y", "reply", 0, 900, parent="x",
                                                                         type="GENERATION", tokens=5, trace_id="other")]
    assert by_turn(ONE_TURN + other)["other"] == {"latency_ms": 1000, "tokens": 5, "cost": 0.0}


def test_only_names_time_tokens_and_cost_leave_langfuse():
    observation = SimpleNamespace(
        id="g", trace_id=TRACE, parent_observation_id=None, type="generation", name="write the reply",
        start_time=START, end_time=START + timedelta(seconds=1), model="m", input="SYSTEM PROMPT: secret rules",
        output="reply", usage_details={"input": 10, "output": 5}, cost_details={"total": 0.002}, total_cost=None,
    )
    plain = _plain(observation)
    assert "SYSTEM PROMPT" not in str(plain) and "input" not in plain
    assert plain["tokens"] == 15 and plain["cost"] == 0.002 and plain["type"] == "GENERATION"


class NodeNames(BaseCallbackHandler):
    """Stands in for the Langfuse handler: LangGraph calls it when each node starts."""

    def __init__(self):
        self.names: list[str] = []

    def on_chain_start(self, serialized, inputs, *, name=None, **kwargs):
        self.names.append(name)


class FakeTracing:
    enabled = True

    def __init__(self, observations=(), fail=False):
        self.turns: list[tuple[str, str, str | None]] = []
        self.handlers: list[NodeNames] = []
        self.closed = False
        self._observations = list(observations)
        self._fail = fail
        self.reads: list[dict] = []
        # Spec 016: the check steps that ran, and the scores saved on each trace.
        self.checks: list[tuple[str, str | None, str]] = []
        self.saved: dict[str, list[dict]] = {}

    @contextmanager
    def turn(self, session_id, message):
        handler = NodeNames()
        turn = Turn(TRACE if not self.turns else f"{len(self.turns):032x}", [handler])
        self.handlers.append(handler)
        yield turn
        self.turns.append((session_id, message, turn.trace_id))

    async def observations(self, *, trace_id=None, session_id=None):
        self.reads.append({"trace_id": trace_id, "session_id": session_id})
        if self._fail:
            raise RuntimeError("Langfuse is down")
        return [o for o in self._observations if trace_id is None or o["trace_id"] == trace_id]

    @contextmanager
    def checking(self, trace_id, span_id, session_id):
        self.checks.append((trace_id, span_id, session_id))
        yield

    def save_scores(self, trace_id, scores):
        self.saved.setdefault(trace_id, []).extend(scores)

    async def scores(self, trace_id):
        return [{"name": s["name"], "value": s["value"], "comment": s["comment"]} for s in self.saved.get(trace_id, [])]

    def close(self):
        self.closed = True


@pytest.fixture
def client_for(db_url):
    def make(tracing=None, labels=(NEW,)):
        async def connect():
            return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

        return TestClient(create_app(connect, FakeModel(*labels), FakeTools(), FakeImages(), tracing=tracing))

    return make


def test_each_message_is_one_trace_with_the_session_id_and_the_reply_row_keeps_it(client_for):
    tracing = FakeTracing()
    with client_for(tracing) as client:
        session = client.post("/sessions").json()["id"]
        client.post("/chat", json={"session_id": session, "message": "chicken cacciatore"})
        messages = client.get(f"/sessions/{session}/messages").json()
    assert tracing.turns == [(session, "chicken cacciatore", TRACE)]
    assert [(m["role"], m["trace_id"]) for m in messages] == [("user", None), ("assistant", TRACE)]
    # The graph calls the handler for each node. The API sends the last steps when it stops.
    names = tracing.handlers[0].names
    assert all(n in names for n in ["load person's memory", "read the message", "search", "reply", "save memory"])
    assert tracing.closed


def test_without_langfuse_the_chat_works_and_the_trace_is_empty(client_for):
    client = client_for()
    session = client.post("/sessions").json()["id"]
    assert client.post("/chat", json={"session_id": session, "message": "chicken"}).status_code == 200
    assert client.get(f"/sessions/{session}/messages").json()[1]["trace_id"] is None
    response = client.get(f"/sessions/{session}/trace")
    assert response.status_code == 503 and "Langfuse" in response.json()["detail"]


def test_the_screen_reads_one_turn_from_langfuse_by_its_trace_id(client_for):
    tracing = FakeTracing(ONE_TURN)
    client = client_for(tracing)
    session = client.post("/sessions").json()["id"]
    client.post("/chat", json={"session_id": session, "message": "chicken cacciatore"})

    body = client.get(f"/sessions/{session}/trace/{TRACE}").json()
    assert body["latency_ms"] == 4000 and body["tokens"] == 3000
    assert body["steps"][1] == {"name": "read the message", "kind": "model call", "depth": 0, "start_ms": 40,
                                "latency_ms": 850, "tokens": 700, "cost": 0.0001, "model": "deepseek"}
    assert tracing.reads[-1] == {"trace_id": TRACE, "session_id": None}

    summary = client.get(f"/sessions/{session}/trace").json()
    scores = summary["turns"][0].pop("scores")
    assert summary["turns"] == [{"trace_id": TRACE, "latency_ms": 4000, "tokens": 3000, "cost": pytest.approx(0.0007)}]
    assert tracing.reads[-1] == {"trace_id": None, "session_id": session}
    # Spec 016: the five checks and the three judge scores of the turn, saved after the reply.
    assert [s["name"] for s in scores] == ["check: language", "check: recipe ids", "check: rules", "check: shape",
                                           "check: private rules", "judge: answered", "judge: short and useful",
                                           "judge: reads well"]
    assert tracing.checks == [(TRACE, None, session)]


def test_a_trace_of_another_chat_or_a_strange_id_is_not_read(client_for):
    tracing = FakeTracing(ONE_TURN)
    client = client_for(tracing, labels=(NEW, NEW))
    first, second = client.post("/sessions").json()["id"], client.post("/sessions").json()["id"]
    client.post("/chat", json={"session_id": first, "message": "chicken"})
    for trace_id in (TRACE, "not-a-trace-id"):
        assert client.get(f"/sessions/{second}/trace/{trace_id}").status_code == 404
    assert tracing.reads == []


def test_a_trace_that_langfuse_does_not_have_yet_or_a_failed_read(client_for):
    client = client_for(FakeTracing([]))
    session = client.post("/sessions").json()["id"]
    client.post("/chat", json={"session_id": session, "message": "chicken"})
    response = client.get(f"/sessions/{session}/trace/{TRACE}")
    assert response.status_code == 404 and "yet" in response.json()["detail"]

    client = client_for(FakeTracing(fail=True))
    session = client.post("/sessions").json()["id"]
    client.post("/chat", json={"session_id": session, "message": "chicken"})
    assert client.get(f"/sessions/{session}/trace/{TRACE}").status_code == 502


def test_steps_outside_a_turn_are_not_sampled_on_either_side():
    from opentelemetry.propagate import extract, inject
    from opentelemetry.sdk.trace import TracerProvider

    # The same default sampler that Langfuse uses: it follows the parent.
    tracer = TracerProvider().get_tracer("mcp-python-sdk")
    with untraced():
        with tracer.start_as_current_span("MCP send tools/call get_recipes") as client_span:
            meta: dict = {}
            inject(meta)
    assert not client_span.is_recording()
    # The MCP server reads the same flag from the call and drops its span too.
    with tracer.start_as_current_span("get_recipes", context=extract(meta)) as server_span:
        assert not server_span.is_recording()
    # Outside untraced(), a span is kept as usual.
    with tracer.start_as_current_span("kept") as kept:
        assert kept.is_recording()


def test_the_checks_run_after_the_streamed_reply_and_are_saved_on_its_trace(client_for):
    import json as _json

    tracing = FakeTracing(ONE_TURN)
    client = client_for(tracing)
    session = client.post("/sessions").json()["id"]
    with client.stream("POST", "/chat/stream", json={"session_id": session, "message": "chicken"}) as response:
        events = [_json.loads(line) for line in response.iter_lines() if line]
    # The reply is still the last line: the checks send nothing to the screen.
    assert events[-1]["type"] == "reply"
    saved = tracing.saved[TRACE]
    assert len(saved) == 8 and all(s["value"] == 1.0 for s in saved[:5])
    assert next(s for s in saved if s["name"] == "check: rules")["comment"] == "no rules in this request"
