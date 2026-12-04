"""Spec 009: the estimate_recipes tool. It is a tool, not an agent.

It reads the saved rows first, and calls the chat model only for the recipes that have no
row yet. One model call has at most 10 recipes. The model guesses the numbers from the
ingredients and the steps, which it reads with get_recipes through the MCP server.
"""

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol

from psycopg.rows import dict_row

import prompts
from answers import EstimateAnswer
from llm import PRIMARY, ChatModel, parsed, with_fallback
from recipe_tools import RecipeTools
from store import Connect

BATCH = 10
FIELDS = ("total_minutes", "prep_minutes", "cook_minutes", "servings", "calories", "carbs_g", "protein_g", "fat_g")
# A guess outside these limits is not a guess I can use. Three days covers a long marinade.
LIMITS = {
    "total_minutes": (1, 3 * 24 * 60),
    "servings": (1, 100),
    "calories": (0, 5000),
    "carbs_g": (0, 1000),
    "protein_g": (0, 1000),
    "fat_g": (0, 1000),
}
# Long recipes are cut, so one call stays small. The start of the steps says the most.
MAX_TEXT = 2500


class EstimateTable(Protocol):
    async def read(self, ids: list[int]) -> dict[int, dict]: ...

    async def save(self, rows: dict[int, dict], model: str) -> None: ...


class PostgresEstimates:
    def __init__(self, connect: Connect):
        self._connect = connect

    async def read(self, ids: list[int]) -> dict[int, dict]:
        if not ids:
            return {}
        async with await self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                f"SELECT recipe_id, {', '.join(FIELDS)} FROM recipe_estimates WHERE recipe_id = ANY(%s)", (list(ids),)
            )
            rows = await cur.fetchall()
        return {r.pop("recipe_id"): r for r in rows}

    async def save(self, rows: dict[int, dict], model: str) -> None:
        if not rows:
            return
        async with await self._connect() as conn, conn.cursor() as cur:
            # Two chats can estimate the same recipe at the same time. The first row wins.
            await cur.executemany(
                f"INSERT INTO recipe_estimates (recipe_id, {', '.join(FIELDS)}, model) "
                f"VALUES (%s, {', '.join(['%s'] * len(FIELDS))}, %s) ON CONFLICT (recipe_id) DO NOTHING",
                [(i, *(row[f] for f in FIELDS), model) for i, row in rows.items()],
            )


class MemoryEstimates:
    """The same table in memory, for the tests of the graph."""

    def __init__(self, rows: dict[int, dict] | None = None):
        self.rows = dict(rows or {})

    async def read(self, ids: list[int]) -> dict[int, dict]:
        return {i: dict(self.rows[i]) for i in ids if i in self.rows}

    async def save(self, rows: dict[int, dict], model: str) -> None:
        for i, row in rows.items():
            self.rows.setdefault(i, dict(row))


@dataclass
class Estimated:
    # Recipe id -> estimate. A recipe the model could not estimate is not here.
    estimates: dict[int, dict]
    model_calls: int = 0
    tokens: int = 0
    cost: float = 0.0
    model: str | None = None
    new_ids: list[int] = field(default_factory=list)


class Estimator:
    def __init__(self, model: ChatModel, tools: RecipeTools, table: EstimateTable):
        self._model = model
        self._tools = tools
        self.table = table

    async def saved(self, ids: Iterable[int]) -> dict[int, dict]:
        """Only the rows already saved. No model call."""
        return await self.table.read(_unique(ids))

    async def estimate(self, ids: Iterable[int], recipes: list[dict] | None = None) -> Estimated:
        """The estimate of each recipe: the saved row, or a new guess that is then saved."""
        ids = _unique(ids)
        found = await self.table.read(ids)
        missing = [i for i in ids if i not in found]
        if not missing:
            return Estimated(found)
        known = {r["id"]: r for r in recipes or [] if r["id"] in missing}
        if len(known) < len(missing):
            known |= {r["id"]: r for r in await self._tools.get([i for i in missing if i not in known])}
        texts = [known[i] for i in missing if i in known]
        batches = [texts[n : n + BATCH] for n in range(0, len(texts), BATCH)]
        answers = await asyncio.gather(*(self._ask(batch) for batch in batches))
        result = Estimated(found, model_calls=len(batches))
        for rows, tokens, model, cost in answers:
            result.tokens += tokens
            result.cost += cost
            result.model = model
            await self.table.save(rows, model)
            result.estimates |= rows
            result.new_ids += list(rows)
        return result

    async def _ask(self, recipes: list[dict]) -> tuple[dict[int, dict], int, str, float]:
        """One call for at most 10 recipes. When every try failed, no row: the screen says "not available"."""
        # No reasoning: a guess from the recipe text does not need it, and with it one call took
        # over a minute for 10 recipes. Without it, about 3 seconds, with numbers in the same range.
        wanted = {r["id"] for r in recipes}
        tried = await with_fallback(
            "estimate recipes",
            lambda chosen, timeout: self._model.complete(
                prompts.estimate([_short(r) for r in recipes]), temperature=0, think=False, schema=EstimateAnswer,
                model=chosen, timeout=timeout, name="estimate recipes"),
            lambda answer: (parsed(EstimateAnswer)(answer), parse(answer.text, wanted))[1],
        )
        return tried.value or {}, tried.tokens, tried.model or PRIMARY, tried.cost


def parse(text: str, wanted: set[int]) -> dict[int, dict]:
    """The rows I can read. A recipe with a missing or impossible number gets no row."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    items = data.get("recipes") if isinstance(data, dict) else None
    out = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        recipe_id = _int(item.get("id"))
        if recipe_id not in wanted or recipe_id in out:
            continue
        row = clean(item)
        if row:
            out[recipe_id] = row
    return out


def clean(item: dict) -> dict | None:
    row = {}
    for name, (low, high) in LIMITS.items():
        value = _int(item.get(name))
        if value is None or not low <= value <= high:
            return None
        row[name] = value
    prep, cook = _int(item.get("prep_minutes")), _int(item.get("cook_minutes"))
    # The split is kept only when it fits inside the total. Otherwise only the total is kept.
    if prep is not None and cook is not None and prep >= 0 and cook >= 0 and prep + cook <= row["total_minutes"]:
        row["prep_minutes"], row["cook_minutes"] = prep, cook
    else:
        row["prep_minutes"] = row["cook_minutes"] = None
    return {f: row[f] for f in FIELDS}


def _short(recipe: dict) -> dict:
    text = {"id": recipe["id"], "title": recipe["title"], "ingredients": recipe["ingredients"], "steps": recipe["steps"]}
    while len(json.dumps(text)) > MAX_TEXT and len(text["steps"]) > 1:
        text["steps"] = text["steps"][:-1]
    return text


def _int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value)
    return None


def _unique(ids: Iterable[int]) -> list[int]:
    return list(dict.fromkeys(ids))
