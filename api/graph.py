"""Spec 006: the orchestrator, a LangGraph graph. One run is one turn.

read the message --kind--> search (new, refine)  --> reply
                           compare               -->
                           open recipe (confirm) -->
                           (other) ------------------>
"""

import json
import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

import prompts
from llm import ChatModel
from recipe_tools import RecipeTools

KINDS = ("new", "refine", "compare", "confirm", "other")
DEFAULT_COUNT = 3
MAX_COUNT = 20


class Turn(TypedDict, total=False):
    """The state of one turn. It is built new for each message, from Postgres."""

    session_id: str
    message: str
    # The messages since the latest "new", before this message: {"role", "content"}.
    history: list[dict]
    # Every recipe shown since the latest "new": {"recipe_id", "title", "position", "message_id"}.
    shown: list[dict]
    # The latest list on screen, in order. "The second one" is position 2 here.
    latest_list: list[dict]
    this_meal: dict
    # Filled by "read the message".
    kind: str
    refers_to: list[int]
    count: int | None
    # Filled by the work for that kind.
    cards: list[dict]
    compared: list[dict]
    recipe: dict | None
    # Filled by the reply.
    reply: str
    # Each node adds its steps. They are joined, not replaced.
    steps: Annotated[list[dict], operator.add]


def build_graph(model: ChatModel, tools: RecipeTools):
    async def read_message(turn: Turn) -> dict:
        started = time.perf_counter()
        answer = await model.complete(
            prompts.read_message(turn["history"], turn["message"], turn["latest_list"]), temperature=0, json=True
        )
        data = _json(answer.text)
        kind = data.get("kind") if data.get("kind") in KINDS else "other"
        # The model suggests, and the code decides: only ids that this chat really showed.
        shown_ids = {r["recipe_id"] for r in turn["shown"]}
        refers_to = [i for i in _ints(data.get("refers_to")) if i in shown_ids]
        count = data.get("count")
        count = max(1, min(count, MAX_COUNT)) if isinstance(count, int) and not isinstance(count, bool) else None
        return {
            "kind": kind,
            "refers_to": refers_to,
            "count": count,
            "steps": [_step("read the message", "model call", started, answer.tokens)],
        }

    async def search(turn: Turn) -> dict:
        started = time.perf_counter()
        count = turn.get("count") or DEFAULT_COUNT
        if turn["kind"] == "new":
            query, leave_out = turn["message"], []
        else:
            # A refine continues the request: search with everything the person asked since the latest "new",
            # and leave out every recipe already shown since then, so the next ones come back.
            asked = [m["content"] for m in turn["history"] if m["role"] == "user"] + [turn["message"]]
            query, leave_out = " ".join(asked), [r["recipe_id"] for r in turn["shown"]]
        found = await tools.search(query, count, leave_out)
        cards = [{"position": i, "id": r["id"], "title": r["title"]} for i, r in enumerate(found, 1)]
        return {"cards": cards, "steps": [_step("search recipes", "MCP tool", started)]}

    async def compare(turn: Turn) -> dict:
        started = time.perf_counter()
        # The recipes the person means, or the whole latest list. Only data the chat already saved.
        wanted = turn["refers_to"] or [r["recipe_id"] for r in turn["latest_list"]]
        titles = {r["recipe_id"]: r["title"] for r in turn["shown"]}
        compared = [{"id": i, "title": titles[i]} for i in wanted if i in titles]
        return {"compared": compared, "steps": [_step("compare", "function", started)]}

    async def open_recipe(turn: Turn) -> dict:
        started = time.perf_counter()
        if not turn["refers_to"]:
            return {"recipe": None, "steps": [_step("open the recipe", "function", started)]}
        found = await tools.get([turn["refers_to"][0]])
        return {"recipe": found[0] if found else None, "steps": [_step("get recipes", "MCP tool", started)]}

    async def reply(turn: Turn) -> dict:
        started = time.perf_counter()
        kind = turn["kind"]
        # A "new" message starts a new topic, so the earlier messages are not sent.
        history = [] if kind == "new" else turn["history"]
        data = {
            "new": lambda: {"suggestions": [c["title"] for c in turn.get("cards", [])]},
            "refine": lambda: {"suggestions": [c["title"] for c in turn.get("cards", [])]},
            "compare": lambda: {"recipes": [c["title"] for c in turn.get("compared", [])]},
            "confirm": lambda: {"chosen recipe": turn["recipe"]["title"] if turn.get("recipe") else None},
            "other": lambda: {},
        }[kind]()
        answer = await model.complete(prompts.reply(kind, history, turn["message"], data), temperature=0.5)
        return {"reply": answer.text.strip(), "steps": [_step("write the reply", "model call", started, answer.tokens)]}

    graph = StateGraph(Turn)
    graph.add_node("read the message", read_message)
    graph.add_node("search", search)
    graph.add_node("compare", compare)
    graph.add_node("open the recipe", open_recipe)
    graph.add_node("reply", reply)
    graph.add_edge(START, "read the message")
    graph.add_conditional_edges(
        "read the message",
        lambda turn: turn["kind"],
        {"new": "search", "refine": "search", "compare": "compare", "confirm": "open the recipe", "other": "reply"},
    )
    for node in ("search", "compare", "open the recipe"):
        graph.add_edge(node, "reply")
    graph.add_edge("reply", END)
    return graph.compile()


def _step(name: str, kind: str, started: float, tokens: int = 0) -> dict:
    return {"name": name, "kind": kind, "latency_ms": round((time.perf_counter() - started) * 1000), "tokens": tokens}


def _json(text: str) -> dict:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _ints(values) -> list[int]:
    out = []
    for value in values if isinstance(values, list) else []:
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out
