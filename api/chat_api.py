"""Spec 006: the chat API. Swagger is at /docs.

Start it with: uvicorn chat_api:create_app_from_env --factory --host 0.0.0.0 --port 8000
"""

import json
import logging
import os
from datetime import datetime
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from estimates import Estimator, PostgresEstimates
from graph import build_graph
from llm import ChatModel, OpenRouterChat
from memory import PROCEDURAL, Memory, PostgresMemory
from pictures import ImageModel, OpenRouterImages, PostgresPictures, address
from recipe_tools import McpRecipeTools, RecipeTools
from rules import describe_meal
from store import Connect, Store
from translate import PostgresTranslations

log = logging.getLogger("tastyai")


class NewSession(BaseModel):
    id: UUID


class ChatRequest(BaseModel):
    session_id: UUID
    message: str = Field(min_length=1, max_length=2000)
    recipe_id: int | None = None
    """The card the person clicked, if any. It must be a recipe shown in this chat; otherwise the message is read as usual."""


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
    image: str | None = None
    """Where the picture of the dish is, such as /recipes/123/image (spec 013). Empty when it has no picture."""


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
    meal_rules: list[str] = []
    """The rules of this meal after this message, in short words, such as "No mushrooms" (spec 012)."""
    learned: list[int] = []
    """The ids of the long-term facts learned from this message. Insights marks them "new"."""


class SessionInfo(BaseModel):
    id: UUID
    title: str | None
    language: str | None
    """The session language, such as "es". Empty before the first message."""
    meal_rules: list[str] = []
    """The rules of this meal of this chat, in short words, such as "No mushrooms" (spec 012)."""


class Fact(BaseModel):
    """One semantic fact about the person, such as avoid peanuts."""

    id: int
    kind: str
    """language, prefer, avoid, or diet."""
    value: str
    other_names: list[str]
    """Only for an avoid of one food, such as prawn and scampi for shrimp."""
    created_at: datetime


class Pick(BaseModel):
    """One dish the person picked, from episodic memory."""

    recipe_id: int
    title: str
    picked_at: datetime


class LongTermMemory(BaseModel):
    """What a new chat can still see (spec 012). The same in every chat."""

    facts: list[Fact]
    picks: list[Pick]
    """The latest picks, newest first."""
    rules: list[str]
    """Procedural memory: the short rules in the code, the same for every person."""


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
    recipe: Recipe | None = None
    """For a pick: the full recipe again, with its estimate, in the chat language when it was translated."""
    compared: list[Compared] | None = None
    """For a compare: the recipes side by side again."""


def create_app(connect: Connect, model: ChatModel, tools: RecipeTools, images: ImageModel,
               memory: Memory | None = None) -> FastAPI:
    store = Store(connect)
    estimator = Estimator(model, tools, PostgresEstimates(connect))
    translations = PostgresTranslations(connect)
    memory = memory or PostgresMemory(connect)
    saved_pictures = PostgresPictures(connect)
    graph = build_graph(model, tools, estimator, translations, memory, images, saved_pictures)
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
        turn = await graph.ainvoke({"session_id": str(request.session_id), "message": request.message,
                                    "picked_id": request.recipe_id, **loaded, "steps": []})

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
        picked = turn.get("recipe") if kind == "confirm" else None
        await store.save_turn(
            request.session_id, request.message, kind, turn["reply"], cards, turn.get("this_meal"), turn.get("language"),
            recipe_id=picked["id"] if picked else None,
            compared_ids=[c["id"] for c in turn.get("compared", [])] if kind == "compare" else None,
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
            meal_rules=describe_meal(turn.get("this_meal", {})),
            learned=turn.get("learned", []),
        )

    @app.get("/sessions")
    async def sessions() -> list[SessionItem]:
        """The chats with at least one message, newest first."""
        return await store.list_sessions()

    @app.get("/sessions/{session_id}")
    async def session(session_id: UUID) -> SessionInfo:
        """One chat: its title, its language, and its rules of this meal."""
        found = await store.get_session(session_id)
        if found is None:
            raise HTTPException(404, "Session not found.")
        return SessionInfo(**found, meal_rules=describe_meal(found["this_meal"]))

    @app.get("/memory")
    async def long_term_memory() -> LongTermMemory:
        """Long-term memory: the facts, the latest picks, and the rules in the code. The same in every chat."""
        saved = await memory.load()
        return LongTermMemory(facts=saved["facts"], picks=await memory.history(), rules=PROCEDURAL)

    @app.delete("/memory/facts/{fact_id}", status_code=204)
    async def remove_fact(fact_id: int) -> None:
        """The remove button on a badge: deletes that one fact. The language cannot be removed."""
        if not await memory.remove(fact_id):
            raise HTTPException(404, "Fact not found.")

    @app.delete("/memory/facts", status_code=204)
    async def clear_preferences() -> None:
        """"Clear preferences": deletes every prefer, avoid, and diet. The picked dishes and the chats stay."""
        await memory.clear()

    @app.get("/recipes/{recipe_id}/image", responses={200: {"content": {"image/webp": {}}}},
             response_class=Response)
    async def recipe_image(recipe_id: int) -> Response:
        """The picture of a picked dish, as WebP (spec 013). 404 when the recipe has no picture yet."""
        data = await saved_pictures.read(recipe_id)
        if data is None:
            raise HTTPException(404, "This recipe has no picture.")
        return Response(data, media_type="image/webp")

    @app.get("/sessions/{session_id}/messages")
    async def messages(session_id: UUID) -> list[Message]:
        """The messages of one chat in order. Each reply brings the cards it showed."""
        found = await store.list_messages(session_id)
        if found is None:
            raise HTTPException(404, "Session not found.")
        return await _with_picks_and_compares(found, session_id)

    async def _with_picks_and_compares(found: list[dict], session_id: UUID) -> list[dict]:
        """An old chat shows its picks and compares again, from what is already saved (spec 011, Changes).

        No model runs: the recipe text comes from get_recipes, and the estimate, the translation, and
        the picture from their tables. A recipe with no saved translation shows in English.
        """
        picked = list(dict.fromkeys(m["recipe_id"] for m in found if m["recipe_id"]))
        compared = [i for m in found for i in m["compared_ids"]]
        if not picked and not compared:
            return found
        language = (await store.get_session(session_id) or {}).get("language")
        try:
            recipes = {r["id"]: r for r in await tools.get(picked)} if picked else {}
        except Exception:
            # The history still opens when the MCP server is down. The picks then show only their text.
            log.exception("get_recipes failed while opening session %s", session_id)
            recipes = {}
        estimates = await estimator.saved([*picked, *compared])
        with_picture = await saved_pictures.saved_ids(picked)
        titles = {c["id"]: c["title"] for m in found for c in m["cards"]}
        out = []
        for m in found:
            item = dict(m)
            recipe = recipes.get(m["recipe_id"])
            if recipe:
                item["recipe"] = {**recipe, "estimate": estimates.get(recipe["id"]), "language": "en",
                                  "image": address(recipe["id"]) if recipe["id"] in with_picture else None}
                translated = await translations.read(recipe["id"], language) if language and language != "en" else None
                if translated:
                    item["recipe"] |= {**translated, "language": language}
            if m["compared_ids"]:
                item["compared"] = [_short({"id": i, "title": titles[i], "estimate": estimates.get(i)})
                                    for i in m["compared_ids"] if i in titles]
            out.append(item)
        return out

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
        OpenRouterImages(os.environ["OPENROUTER_API_KEY"]),
    )
