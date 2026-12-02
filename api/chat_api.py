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

from graph import build_graph
from llm import ChatModel, OpenRouterChat
from recipe_tools import McpRecipeTools, RecipeTools
from store import Connect, Store

log = logging.getLogger("tastyai")


class NewSession(BaseModel):
    id: UUID


class ChatRequest(BaseModel):
    session_id: UUID
    message: str = Field(min_length=1, max_length=2000)


class Card(BaseModel):
    """A short recipe card: the id and the title. No ingredients and no steps."""

    position: int
    id: int
    title: str


class Recipe(BaseModel):
    id: int
    title: str
    ingredients: list[str]
    steps: list[str]
    notes: list[str]


class Step(BaseModel):
    name: str
    kind: str
    """agent, model call, MCP tool, API tool, or function."""
    latency_ms: int
    tokens: int


class ChatResponse(BaseModel):
    reply: str
    kind: str
    steps: list[Step]
    cards: list[Card] | None = None
    """Only for new and refine."""
    recipe: Recipe | None = None
    """Only for confirm."""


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
    graph = build_graph(model, tools)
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
            "turn kind=%s language=%s search_words=%r refers_to=%s count=%s always=%s this_meal=%s",
            kind, turn.get("language"), turn.get("search_words"), turn.get("refers_to"), turn.get("count"),
            json.dumps(turn.get("always")), json.dumps(turn.get("this_meal")),
        )
        await store.save_turn(
            request.session_id, request.message, kind, turn["reply"], cards, turn.get("always"), turn.get("this_meal")
        )
        return ChatResponse(
            reply=turn["reply"],
            kind=kind,
            steps=turn["steps"],
            cards=cards if kind in ("new", "refine") else None,
            recipe=turn.get("recipe") if kind == "confirm" else None,
        )

    @app.get("/sessions")
    async def sessions() -> list[SessionItem]:
        """The chats with at least one message, newest first."""
        return await store.list_sessions()

    @app.get("/sessions/{session_id}/messages")
    async def messages(session_id: UUID) -> list[Message]:
        """The messages of one chat in order. Each reply brings the cards it showed."""
        found = await store.list_messages(session_id)
        if found is None:
            raise HTTPException(404, "Session not found.")
        return found

    return app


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
