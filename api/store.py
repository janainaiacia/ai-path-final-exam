"""Spec 006: the chat tables. The conversation lives in Postgres, not in the model or in memory."""

from collections.abc import Awaitable, Callable
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

Connect = Callable[[], Awaitable[psycopg.AsyncConnection]]

TITLE_LENGTH = 60


def make_title(message: str) -> str:
    """The first message, cut at 60 characters, with "…" when it was cut."""
    text = " ".join(message.split())
    return text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1].rstrip() + "…"


class Store:
    def __init__(self, connect: Connect):
        self._connect = connect

    async def create_session(self) -> UUID:
        async with await self._connect() as conn:
            row = await (await conn.execute("INSERT INTO sessions DEFAULT VALUES RETURNING id")).fetchone()
        return row[0]

    async def load_turn(self, session_id: UUID) -> dict | None:
        """What the graph needs for one turn: the messages and the recipes since the latest "new"."""
        async with await self._connect() as conn:
            session = await (
                await conn.execute(
                    "SELECT part_start, this_meal, language FROM sessions WHERE id = %s", (session_id,)
                )
            ).fetchone()
            if session is None:
                return None
            part_start = session[0] or 0
            history = await (
                await conn.execute(
                    "SELECT role, content FROM messages WHERE session_id = %s AND id >= %s ORDER BY id",
                    (session_id, part_start),
                )
            ).fetchall()
            shown = await (
                await conn.execute(
                    "SELECT recipe_id, title, position, message_id FROM shown_recipes "
                    "WHERE session_id = %s AND message_id > %s ORDER BY message_id, position",
                    (session_id, part_start),
                )
            ).fetchall()
        shown = [{"recipe_id": r[0], "title": r[1], "position": r[2], "message_id": r[3]} for r in shown]
        latest = max((r["message_id"] for r in shown), default=None)
        return {
            "history": [{"role": r[0], "content": r[1]} for r in history],
            "shown": shown,
            "latest_list": [r for r in shown if r["message_id"] == latest],
            # The rules of this meal belong to this chat. The rules for always come from long-term memory (spec 012).
            "this_meal": session[1],
            "language": session[2],
        }

    async def save_turn(
        self, session_id: UUID, message: str, kind: str, reply: str, cards: list[dict],
        this_meal: dict | None = None, language: str | None = None,
        recipe_id: int | None = None, compared_ids: list[int] | None = None, trace_id: str | None = None,
    ) -> int:
        """Save the message, the reply, the recipes it showed, and the rules of this meal after this message, all together.

        The reply row keeps the trace id of the turn on Langfuse (spec 014). Empty when traces are off.
        """
        async with await self._connect() as conn, conn.transaction():
            user_id = (
                await (
                    await conn.execute(
                        "INSERT INTO messages (session_id, role, content, kind) VALUES (%s, 'user', %s, %s) RETURNING id",
                        (session_id, message, kind),
                    )
                ).fetchone()
            )[0]
            await conn.execute(
                "UPDATE sessions SET title = COALESCE(title, %s) WHERE id = %s", (make_title(message), session_id)
            )
            if kind == "new":
                # A new topic: "since the latest new" starts here.
                await conn.execute("UPDATE sessions SET part_start = %s WHERE id = %s", (user_id, session_id))
            await conn.execute(
                "UPDATE sessions SET this_meal = %s, language = %s WHERE id = %s",
                (Jsonb(this_meal or {}), language, session_id),
            )
            reply_id = (
                await (
                    await conn.execute(
                        # The ids of a pick or a compare, so an old chat can show them again.
                        "INSERT INTO messages (session_id, role, content, recipe_id, compared_ids, trace_id) "
                        "VALUES (%s, 'assistant', %s, %s, %s, %s) RETURNING id",
                        (session_id, reply, recipe_id, compared_ids, trace_id),
                    )
                ).fetchone()
            )[0]
            async with conn.cursor() as cur:
                await cur.executemany(
                    "INSERT INTO shown_recipes (session_id, message_id, recipe_id, position, title) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    [(session_id, reply_id, c["id"], c["position"], c["title"]) for c in cards],
                )
        return reply_id

    async def has_trace(self, session_id: UUID, trace_id: str) -> bool:
        """The trace belongs to a reply of this chat. The API reads only those from Langfuse."""
        async with await self._connect() as conn:
            row = await (
                await conn.execute(
                    "SELECT 1 FROM messages WHERE session_id = %s AND trace_id = %s", (session_id, trace_id)
                )
            ).fetchone()
        return row is not None

    async def get_session(self, session_id: UUID) -> dict | None:
        """One chat: its title, its language (spec 010), and its rules of this meal (spec 012), for the screen."""
        async with await self._connect() as conn:
            row = await (
                await conn.execute("SELECT id, title, language, this_meal FROM sessions WHERE id = %s", (session_id,))
            ).fetchone()
        return {"id": row[0], "title": row[1], "language": row[2], "this_meal": row[3]} if row else None

    async def list_sessions(self) -> list[dict]:
        """The chats with at least one message, newest first."""
        async with await self._connect() as conn:
            rows = await (
                await conn.execute(
                    "SELECT s.id, s.title, max(m.created_at) AS last_message_at "
                    "FROM sessions s JOIN messages m ON m.session_id = s.id "
                    "GROUP BY s.id, s.title ORDER BY last_message_at DESC"
                )
            ).fetchall()
        return [{"id": r[0], "title": r[1], "last_message_at": r[2]} for r in rows]

    async def list_messages(self, session_id: UUID) -> list[dict] | None:
        """The messages of one chat in order. Each reply brings the cards it showed."""
        async with await self._connect() as conn:
            if await (await conn.execute("SELECT 1 FROM sessions WHERE id = %s", (session_id,))).fetchone() is None:
                return None
            messages = await (
                await conn.execute(
                    "SELECT id, role, content, kind, created_at, recipe_id, compared_ids, trace_id "
                    "FROM messages WHERE session_id = %s ORDER BY id",
                    (session_id,),
                )
            ).fetchall()
            # Each card comes with its short estimate (spec 009), when the recipe has one.
            shown = await (
                await conn.execute(
                    "SELECT s.message_id, s.recipe_id, s.position, s.title, e.total_minutes, e.calories, e.carbs_g "
                    "FROM shown_recipes s LEFT JOIN recipe_estimates e ON e.recipe_id = s.recipe_id "
                    "WHERE s.session_id = %s ORDER BY s.message_id, s.position",
                    (session_id,),
                )
            ).fetchall()
        cards: dict[int, list[dict]] = {}
        for message_id, recipe_id, position, title, minutes, calories, carbs_g in shown:
            cards.setdefault(message_id, []).append(
                {"position": position, "id": recipe_id, "title": title,
                 "minutes": minutes, "calories": calories, "carbs_g": carbs_g}
            )
        return [
            {"id": m[0], "role": m[1], "content": m[2], "kind": m[3], "created_at": m[4], "cards": cards.get(m[0], []),
             "recipe_id": m[5], "compared_ids": m[6] or [], "trace_id": m[7]}
            for m in messages
        ]
