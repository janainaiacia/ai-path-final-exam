"""Spec 006: the chat API. Swagger is at /docs.

Start it with: uvicorn chat_api:create_app_from_env --factory --host 0.0.0.0 --port 8000
"""

import json
import logging
import os
from datetime import datetime
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from estimates import Estimator, PostgresEstimates
from graph import build_graph
from llm import ChatModel, OpenRouterChat
from recipe_tools import McpRecipeTools, RecipeTools
from store import Connect, Store
from translate import PostgresTranslations

log = logging.getLogger("tastyai")


class NewSession(BaseModel):
    id: UUID


class ChatRequest(BaseModel):
    session_id: UUID
    message: str = Field(min_length=1, max_length=2000)


class Card(BaseModel):
    """A short recipe card: the id, the title, and the short estimate. No ingredients and no steps.

    The numbers are estimated by AI (spec 009). A recipe with no estimate has no numbers, not zeros.
    """

    position: int
    id: int
    title: str
    minutes: int | None = None
    calories: int | None = None
    carbs_g: int | None = None
    """For one serving, like the calories."""


class Compared(BaseModel):
    """One recipe of a comparison, for the screen to show side by side."""

    id: int
    title: str
    minutes: int | None = None
    calories: int | None = None
    carbs_g: int | None = None


class Estimate(BaseModel):
    """The whole estimate, made by the chat model. Calories and grams are for one serving."""

    total_minutes: int
    prep_minutes: int | None
    """With cook_minutes, only when the split fits inside the total. Otherwise both are empty."""
    cook_minutes: int | None
    servings: int
    calories: int
    carbs_g: int
    protein_g: int
    fat_g: int


class Recipe(BaseModel):
    """The full recipe, in the session language when it is not English (spec 010)."""

    id: int
    title: str
    ingredients: list[str]
    steps: list[str]
    notes: list[str]
    estimate: Estimate | None = None
    language: str = "en"


class Step(BaseModel):
    name: str
    kind: str
    """agent, model call, MCP tool, API tool, or function."""
    latency_ms: int
    tokens: int
    model: str | None = None
    """The model that answered, only for a step that called one."""
    cost: float = 0.0
    """The real cost of the step in US dollars, as OpenRouter reports it."""


class ChatResponse(BaseModel):
    reply: str
    kind: str
    language: str
    """The session language, such as "es". Every reply of the session is in it."""
    quick_replies: list[str]
    """2 or 3 short things the person could say next, in the session language. A click sends one as the next message."""
    steps: list[Step]
    cards: list[Card] | None = None
    """Only for new and refine."""
    compared: list[Compared] | None = None
    """Only for compare."""
    recipe: Recipe | None = None
    """Only for confirm."""


class SessionInfo(BaseModel):
    id: UUID
    title: str | None
    language: str | None
    """The session language, such as "es". Empty before the first message."""


class SessionItem(BaseModel):
    id: UUID
    title: str
    last_message_at: datetime


class Message(BaseModel):
    id: int
    role: str
    content: str
    kind: str | None
    created_at: datetime
    cards: list[Card]


def create_app(connect: Connect, model: ChatModel, tools: RecipeTools) -> FastAPI:
    store = Store(connect)
    graph = build_graph(model, tools, Estimator(model, tools, PostgresEstimates(connect)), PostgresTranslations(connect))
    app = FastAPI(title="TastyAI chat API")

    @app.post("/sessions", status_code=201)
    async def new_session() -> NewSession:
        """Start a new chat. Postgres makes the id."""
        return NewSession(id=await store.create_session())

    @app.post("/chat")
    async def chat(request: ChatRequest) -> ChatResponse:
        """Send one message and get the reply. Every message of a chat sends the same session id."""
        loaded = await store.load_turn(request.session_id)
        if loaded is None:
            raise HTTPException(404, "Session not found. Start one with POST /sessions.")
        turn = await graph.ainvoke({"session_id": str(request.session_id), "message": request.message, **loaded, "steps": []})

        kind = turn["kind"]
        cards = turn.get("cards", []) if kind in ("new", "refine") else []
        log.info(
            "turn kind=%s language=%s read_language=%s asked_language=%s search_words=%r refers_to=%s count=%s "
            "always=%s this_meal=%s",
            kind, turn.get("language"), turn.get("read_language"), turn.get("asked_language"),
            turn.get("search_words"), turn.get("refers_to"), turn.get("count"),
            json.dumps(turn.get("always")), json.dumps(turn.get("this_meal")),
        )
        if turn.get("translation"):
            log.info("translation %s", json.dumps(turn["translation"]))
        if kind in ("new", "refine"):
            log.info(
                "search limits=%s good_enough=%s reasons=%s agent_searches=%s relaxed=%s",
                json.dumps(turn.get("limits")), turn.get("good_enough"), turn.get("reasons"),
                turn.get("agent_searches"), turn.get("relaxed"),
            )
        await store.save_turn(
            request.session_id, request.message, kind, turn["reply"], cards, turn.get("always"), turn.get("this_meal"),
            turn.get("language"),
        )
        return ChatResponse(
            reply=turn["reply"],
            kind=kind,
            language=turn.get("language") or "en",
            quick_replies=turn.get("quick_replies", []),
            steps=turn["steps"],
            cards=[_short(c) for c in cards] if kind in ("new", "refine") else None,
            compared=[_short(c) for c in turn.get("compared", [])] if kind == "compare" else None,
            recipe=turn.get("recipe") if kind == "confirm" else None,
        )

    @app.get("/sessions")
    async def sessions() -> list[SessionItem]:
        """The chats with at least one message, newest first."""
        return await store.list_sessions()

    @app.get("/sessions/{session_id}")
    async def session(session_id: UUID) -> SessionInfo:
        """One chat: its title and its language."""
        found = await store.get_session(session_id)
        if found is None:
            raise HTTPException(404, "Session not found.")
        return found

    @app.get("/sessions/{session_id}/messages")
    async def messages(session_id: UUID) -> list[Message]:
        """The messages of one chat in order. Each reply brings the cards it showed."""
        found = await store.list_messages(session_id)
        if found is None:
            raise HTTPException(404, "Session not found.")
        return found

    return app


def _short(recipe: dict) -> dict:
    """The id and title, with the short estimate: minutes, and calories and carbs for one serving."""
    estimate = recipe.get("estimate") or {}
    return {**recipe, "minutes": estimate.get("total_minutes"), "calories": estimate.get("calories"),
            "carbs_g": estimate.get("carbs_g")}


def create_app_from_env() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    database_url = os.environ["DATABASE_URL"]

    async def connect() -> psycopg.AsyncConnection:
        return await psycopg.AsyncConnection.connect(database_url, autocommit=True)

    return create_app(
        connect,
        OpenRouterChat(os.environ["OPENROUTER_API_KEY"]),
        McpRecipeTools(os.environ.get("MCP_URL", "http://mcp:8000/mcp")),
    )
