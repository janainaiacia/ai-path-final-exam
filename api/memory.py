"""Spec 012: long-term memory, what a new chat can still see.

- Semantic memory: facts about the person (language, prefer, avoid, diet), one row per fact.
- Episodic memory: the dishes the person picked.
- Procedural memory: the rules in the code, the same for every person. Never in Postgres.

The orchestrator decides what to save, with ordinary code. The model never chooses a memory kind.
Context (the messages, the recipes, and the rules of this meal) stays with each chat (spec 006).
"""

from datetime import date, datetime, timezone
from typing import Protocol

import psycopg

import rules
from store import Connect

KINDS = ("language", "prefer", "avoid", "diet")
# The last picks the read call and the reply call see, and that a new search leaves out.
LAST_PICKS = 3
# The picks Insights shows.
HISTORY_SIZE = 10

# The short rules Insights shows. The real instructions are the prompts and the code.
PROCEDURAL = [
    "Reply in the language of the chat",
    "Show 3 recipes unless you ask for another number",
    "Give more recipes when you ask for more",
    "Never invent a recipe or a number",
    "Never relax an avoid or a diet",
]


def always_from(facts: list[dict]) -> dict:
    """The saved facts as the rules for always that the graph uses."""
    by_kind = {kind: [f for f in facts if f["kind"] == kind] for kind in KINDS}
    return rules.clean_always({
        "prefer": [f["value"] for f in by_kind["prefer"]],
        "avoid": [f["value"] for f in by_kind["avoid"]],
        "other_names": {f["value"]: f.get("other_names") or [] for f in by_kind["avoid"]},
        "diets": [f["value"] for f in by_kind["diet"]],
    })


def facts_from(always: dict) -> list[dict]:
    """The rules for always as fact rows. A diet or a group name is saved only by its name (spec 008)."""
    always = rules.clean_always(always)
    return (
        [{"kind": "prefer", "value": v, "other_names": []} for v in always["prefer"]]
        + [{"kind": "avoid", "value": v, "other_names": always["other_names"].get(v, [])} for v in always["avoid"]]
        + [{"kind": "diet", "value": v, "other_names": []} for v in always["diets"]]
    )


def summary(picks: list[dict]) -> list[str]:
    """The last picks in short words, such as "Chicken Cacciatore, 2026-11-20"."""
    return [f"{p['title']}, {_day(p['picked_at'])}" for p in picks]


def _day(value) -> str:
    return value.date().isoformat() if isinstance(value, datetime) else str(value)[:10]


class Memory(Protocol):
    async def load(self) -> dict:
        """{"facts": [...], "picks": the last picks, newest first, one per recipe}."""

    async def save(self, facts: list[dict], language: str | None, pick: dict | None, session_id: str | None) -> list[int]:
        """Add the facts that are not stored yet, the language, and a pick. Returns the ids of the new facts."""

    async def history(self) -> list[dict]:
        """The picks for Insights, newest first."""

    async def remove(self, fact_id: int) -> bool: ...

    async def clear(self) -> int:
        """"Clear preferences": every prefer, avoid, and diet. The picks stay."""


class PostgresMemory:
    def __init__(self, connect: Connect):
        self._connect = connect

    async def load(self) -> dict:
        async with await self._connect() as conn:
            return {"facts": await self._facts(conn), "picks": await self._picks(conn, LAST_PICKS, distinct=True)}

    async def history(self) -> list[dict]:
        async with await self._connect() as conn:
            return await self._picks(conn, HISTORY_SIZE, distinct=False)

    async def save(self, facts: list[dict], language: str | None, pick: dict | None, session_id: str | None) -> list[int]:
        new_ids = []
        async with await self._connect() as conn, conn.transaction():
            for fact in facts:
                row = await (await conn.execute(
                    "INSERT INTO semantic_memory (kind, value, other_names) VALUES (%s, %s, %s) "
                    "ON CONFLICT (kind, value) DO NOTHING RETURNING id",
                    (fact["kind"], fact["value"], fact.get("other_names") or []),
                )).fetchone()
                if row:
                    new_ids.append(row[0])
            if language:
                # One language row: the latest one. It is only information for Insights (spec 010).
                await conn.execute("DELETE FROM semantic_memory WHERE kind = 'language' AND value <> %s", (language,))
                await conn.execute(
                    "INSERT INTO semantic_memory (kind, value) VALUES ('language', %s) ON CONFLICT (kind, value) DO NOTHING",
                    (language,),
                )
            if pick:
                await conn.execute(
                    "INSERT INTO episodic_memory (recipe_id, title, session_id) VALUES (%s, %s, %s)",
                    (pick["recipe_id"], pick["title"], session_id),
                )
        return new_ids

    async def remove(self, fact_id: int) -> bool:
        async with await self._connect() as conn:
            row = await (await conn.execute(
                "DELETE FROM semantic_memory WHERE id = %s AND kind <> 'language' RETURNING id", (fact_id,)
            )).fetchone()
        return row is not None

    async def clear(self) -> int:
        async with await self._connect() as conn:
            result = await conn.execute("DELETE FROM semantic_memory WHERE kind IN ('prefer', 'avoid', 'diet')")
        return result.rowcount

    @staticmethod
    async def _facts(conn: psycopg.AsyncConnection) -> list[dict]:
        rows = await (await conn.execute(
            "SELECT id, kind, value, other_names, created_at FROM semantic_memory ORDER BY id"
        )).fetchall()
        return [{"id": r[0], "kind": r[1], "value": r[2], "other_names": list(r[3]), "created_at": r[4]} for r in rows]

    @staticmethod
    async def _picks(conn: psycopg.AsyncConnection, limit: int, distinct: bool) -> list[dict]:
        if distinct:
            # The same dish picked twice counts once, at its latest pick.
            sql = ("SELECT recipe_id, max(title), max(created_at) AS picked_at FROM episodic_memory "
                   "GROUP BY recipe_id ORDER BY picked_at DESC LIMIT %s")
        else:
            sql = "SELECT recipe_id, title, created_at FROM episodic_memory ORDER BY id DESC LIMIT %s"
        rows = await (await conn.execute(sql, (limit,))).fetchall()
        return [{"recipe_id": r[0], "title": r[1], "picked_at": r[2]} for r in rows]


class InMemoryMemory:
    """The same memory in a list, for the graph tests."""

    def __init__(self, always: dict | None = None):
        self.facts: list[dict] = []
        self.picks: list[dict] = []
        self._next = 1
        if always:
            self.seed(always)

    def seed(self, always: dict) -> None:
        """Start with saved rules for always, as if an earlier chat had saved them."""
        for fact in facts_from(always):
            self._add(fact)

    def _add(self, fact: dict) -> int | None:
        if any(f["kind"] == fact["kind"] and f["value"] == fact["value"] for f in self.facts):
            return None
        self.facts.append({**fact, "id": self._next, "created_at": datetime.now(timezone.utc)})
        self._next += 1
        return self._next - 1

    async def load(self) -> dict:
        latest: dict[int, dict] = {}
        for p in self.picks:
            latest[p["recipe_id"]] = p
        picks = sorted(latest.values(), key=lambda p: p["picked_at"], reverse=True)[:LAST_PICKS]
        return {"facts": [dict(f) for f in self.facts], "picks": picks}

    async def save(self, facts, language, pick, session_id) -> list[int]:
        new_ids = [i for i in (self._add(f) for f in facts) if i is not None]
        if language:
            self.facts = [f for f in self.facts if f["kind"] != "language" or f["value"] == language]
            self._add({"kind": "language", "value": language, "other_names": []})
        if pick:
            self.picks.append({**pick, "picked_at": datetime.now(timezone.utc), "session_id": session_id})
        return new_ids

    async def history(self) -> list[dict]:
        return list(reversed(self.picks))[:HISTORY_SIZE]

    async def remove(self, fact_id: int) -> bool:
        before = len(self.facts)
        self.facts = [f for f in self.facts if f["id"] != fact_id or f["kind"] == "language"]
        return len(self.facts) < before

    async def clear(self) -> int:
        before = len(self.facts)
        self.facts = [f for f in self.facts if f["kind"] == "language"]
        return before - len(self.facts)


def today() -> str:
    return date.today().isoformat()
