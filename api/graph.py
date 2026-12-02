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
import rules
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
    # The rules so far. "read the message" replaces them with the rules after this message.
    always: dict
    this_meal: dict
    # Filled by "read the message".
    language: str
    kind: str
    search_words: str
    # The English name of a dish the person named, or "". Only then does the search look up titles.
    dish_name: str
    refers_to: list[int]
    count: int | None
    # Filled by the work for that kind.
    cards: list[dict]
    compared: list[dict]
    recipe: dict | None
    # For a confirm that picked nothing: the recipes to ask about.
    options: list[str]
    # The avoids that this message added, for the reply to show (spec 008).
    new_avoids: dict
    # Filled by the reply.
    reply: str
    # Each node adds its steps. They are joined, not replaced.
    steps: Annotated[list[dict], operator.add]


def build_graph(model: ChatModel, tools: RecipeTools):
    async def read_message(turn: Turn) -> dict:
        started = time.perf_counter()
        answer = await model.complete(
            prompts.read_message(
                turn["history"], turn["message"], turn["shown"], turn.get("always", {}), turn.get("this_meal", {})
            ),
            temperature=0,
            json=True,
        )
        data = _json(answer.text)
        kind = data.get("kind") if data.get("kind") in KINDS else "other"
        # The model suggests, and the code decides: only ids that this chat really showed.
        shown_ids = {r["recipe_id"] for r in turn["shown"]}
        refers_to = [i for i in _ints(data.get("refers_to")) if i in shown_ids]
        count = data.get("count")
        count = max(1, min(count, MAX_COUNT)) if isinstance(count, int) and not isinstance(count, bool) else None
        search_words = data.get("search_words") if isinstance(data.get("search_words"), str) else ""
        language = data.get("language") if isinstance(data.get("language"), str) else ""
        dish_name = data.get("dish_name") if isinstance(data.get("dish_name"), str) else ""
        latest_ids = [r["recipe_id"] for r in turn["latest_list"]]
        always = rules.merge_always(turn.get("always", {}), data.get("always"))
        this_meal = rules.next_this_meal(kind, turn.get("this_meal", {}), data.get("this_meal"), refers_to, latest_ids)
        return {
            "language": language.strip().lower(),
            "kind": kind,
            "search_words": search_words.strip(),
            "dish_name": dish_name.strip(),
            "refers_to": refers_to,
            "count": count,
            # The model can add a rule for always, but it cannot remove one.
            "always": always,
            "this_meal": this_meal,
            "new_avoids": rules.new_avoids(turn.get("always", {}), turn.get("this_meal", {}), always, this_meal),
            "steps": [_step("read the message", "model call", started, answer.tokens)],
        }

    async def search(turn: Turn) -> dict:
        started = time.perf_counter()
        count = turn.get("count") or DEFAULT_COUNT
        # The title lookup runs only when the person named a dish. Otherwise search words such as
        # "chicken" could "name" a recipe titled "Chicken", and a named recipe skips the filters.
        dish_name = turn.get("dish_name", "")
        # The English words from the read call. The message itself only if the model wrote none.
        query = dish_name or turn.get("search_words") or turn["message"]
        # A refine leaves out every recipe already shown since the latest "new", so the next ones come back.
        leave_out = [] if turn["kind"] == "new" else [r["recipe_id"] for r in turn["shown"]]
        meal = turn.get("this_meal", {})
        found = await tools.search(
            query, count, leave_out,
            must_have=meal.get("must_have", []),
            avoid=rules.avoid_list(turn.get("always", {}), meal),
            title_lookup=bool(dish_name),
        )
        cards = [
            {"position": i, "id": r["id"], "title": r["title"], "avoided": r.get("avoided", [])}
            for i, r in enumerate(found, 1)
        ]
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
        if len(turn["refers_to"]) != 1:
            # No recipe, or more than one ("I like both"): nothing is picked, and the reply asks which one.
            titles = {r["recipe_id"]: r["title"] for r in turn["shown"]}
            asked = turn["refers_to"] or [r["recipe_id"] for r in turn["latest_list"]]
            options = [titles[i] for i in asked if i in titles]
            return {"recipe": None, "options": options, "steps": [_step("open the recipe", "function", started)]}
        found = await tools.get(turn["refers_to"])
        return {"recipe": found[0] if found else None, "steps": [_step("get recipes", "MCP tool", started)]}

    async def reply(turn: Turn) -> dict:
        started = time.perf_counter()
        kind = turn["kind"]
        # A "new" message starts a new topic, so the earlier messages are not sent.
        history = [] if kind == "new" else turn["history"]
        data = {
            "new": lambda: _search_data(turn),
            "refine": lambda: _search_data(turn),
            "compare": lambda: {"recipes": [c["title"] for c in turn.get("compared", [])]},
            "confirm": lambda: {
                "chosen recipe": turn["recipe"]["title"] if turn.get("recipe") else None,
                "options": turn.get("options", []),
            },
            "other": lambda: {},
        }[kind]()
        if turn.get("new_avoids"):
            data["new things to avoid"] = turn["new_avoids"]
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


def _search_data(turn: Turn) -> dict:
    data = {"suggestions": _suggestions(turn)}
    # What the person said ("peanuts", "vegetarian diet"), not the long list of every word.
    avoided = rules.said_avoids(turn.get("always", {}), turn.get("this_meal", {}))
    if avoided:
        # The search already left these out, so the reply can say it without asking the person to check.
        data["the search left out recipes with"] = avoided
    return data


def _suggestions(turn: Turn) -> list:
    """The card titles for the reply. A named recipe with an avoided ingredient says which one (spec 004)."""
    out = []
    for card in turn.get("cards", []):
        if card.get("avoided"):
            out.append({"title": card["title"], "has avoided ingredients": card["avoided"]})
        else:
            out.append(card["title"])
    return out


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
