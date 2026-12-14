"""Spec 006: the chat API. Swagger is at /docs.

Start it with: uvicorn chat_api:create_app_from_env --factory --host 0.0.0.0 --port 8000
"""

import asyncio
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

import psycopg
from fastapi import BackgroundTasks, FastAPI, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import checks
import judge
from checks import Done
from estimates import Estimator, PostgresEstimates
from evaluation import check_turn
from graph import build_graph
from llm import TURN_SECONDS, ChatModel, OpenRouterChat, time_limit
from memory import PROCEDURAL, Memory, PostgresMemory
from pictures import ImageModel, OpenRouterImages, PostgresPictures, address
from recipe_tools import McpRecipeTools, RecipeTools
from rules import describe_meal
from store import Connect, Store
from tracing import NoTracing, Tracing, by_turn, from_env, safe_turn, steps, totals, untraced
from translate import PostgresTranslations

log = logging.getLogger("tastyai")

# An OpenTelemetry trace id: 32 hex characters.
TRACE_ID = re.compile(r"^[0-9a-f]{32}$")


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
    trace_id: str | None = None
    """For a reply: the id of its trace on Langfuse (spec 014). Empty when traces were off."""


class Score(BaseModel):
    """One check or one judge question of a turn (spec 016), as Langfuse keeps it on the trace."""

    name: str
    """Such as "check: rules" or "judge: answered"."""
    value: float
    """A check: 1 for pass, 0 for fail. A judge question: 1 to 5."""
    comment: str | None = None
    """What the check found, or the judge's short reason, in the chat language."""


class TurnTotals(BaseModel):
    """One turn on Langfuse: the time of the whole turn, and all its tokens and cost."""

    trace_id: str
    latency_ms: int
    tokens: int
    cost: float
    scores: list[Score] = []
    """The five checks and the three judge scores (spec 016). Empty until they arrive, a few seconds after the reply."""


class SessionTrace(BaseModel):
    turns: list[TurnTotals]
    """Only the turns that Langfuse already has. A trace can take a few seconds to arrive."""


class TraceStep(BaseModel):
    """One step of a turn. Only the name, the time, the tokens, and the cost: never the text sent to a model."""

    name: str
    kind: str
    """agent, model call, MCP tool, API tool, or function."""
    depth: int
    """0 for a node of the graph, 1 for a step inside it, and so on."""
    start_ms: int
    """When the step started, from the start of the turn."""
    latency_ms: int
    tokens: int
    cost: float
    model: str | None = None


class TurnTrace(BaseModel):
    trace_id: str
    latency_ms: int
    tokens: int
    cost: float
    steps: list[TraceStep]


def create_app(connect: Connect, model: ChatModel, tools: RecipeTools, images: ImageModel,
               memory: Memory | None = None, tracing: Tracing | None = None) -> FastAPI:
    store = Store(connect)
    estimator = Estimator(model, tools, PostgresEstimates(connect))
    translations = PostgresTranslations(connect)
    memory = memory or PostgresMemory(connect)
    saved_pictures = PostgresPictures(connect)
    graph = build_graph(model, tools, estimator, translations, memory, images, saved_pictures)
    tracing = tracing or NoTracing()
    # The turns of POST /chat/stream that still run. A task needs a reference until it ends.
    running: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        # Send the last steps to Langfuse before the API stops.
        tracing.close()

    # FastAPI has its own OpenTelemetry spans, and it turns them on when Langfuse sets up OpenTelemetry.
    # They are off: Langfuse would not get them, and the "turn" span would point to a parent it does not have.
    app = FastAPI(title="TastyAI chat API", lifespan=lifespan,
                  telemetry={"tracing": False, "metrics": False, "logs": False})

    @app.post("/sessions", status_code=201)
    async def new_session() -> NewSession:
        """Start a new chat. Postgres makes the id."""
        return NewSession(id=await store.create_session())

    @app.post("/chat")
    async def chat(request: ChatRequest, background: BackgroundTasks) -> ChatResponse:
        """Send one message and get the reply. Every message of a chat sends the same session id.

        The checks of the reply run after it is sent (spec 016).
        """
        response, check = await _run_turn(request, await _load(request))
        background.add_task(check)
        return response

    @app.post("/chat/stream", response_class=StreamingResponse,
              responses={200: {"content": {"application/x-ndjson": {}}}})
    async def chat_stream(request: ChatRequest) -> StreamingResponse:
        """The same as POST /chat, but the screen sees each step of the graph when it finishes (spec 015).

        The answer is one JSON object per line: {"type": "step", "node": ..., "language": ...} for each
        node, then {"type": "reply", "reply": ChatResponse}, or {"type": "error", "detail": ...}.
        The turn runs on its own, so it is still saved when the screen closes before the end.
        After the reply line, the checks of the reply run (spec 016), and then the answer ends. The
        screen does not wait for that: it has the reply.
        """
        loaded = await _load(request)
        events: asyncio.Queue[dict | None] = asyncio.Queue()

        async def run() -> None:
            try:
                response, check = await _run_turn(request, loaded, events.put)
                await events.put({"type": "reply", "reply": response.model_dump(mode="json")})
                await check()
            except Exception:
                log.exception("the turn of session %s failed", request.session_id)
                await events.put({"type": "error", "detail": "The message could not be answered. Please try again."})
            finally:
                await events.put(None)

        task = asyncio.create_task(run())
        running.add(task)
        task.add_done_callback(running.discard)

        async def lines():
            while (event := await events.get()) is not None:
                yield json.dumps(event, ensure_ascii=False) + "\n"

        # nginx in front of the API must send each line right away, not keep them until the end.
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})

    async def _load(request: ChatRequest) -> dict:
        loaded = await store.load_turn(request.session_id)
        if loaded is None:
            raise HTTPException(404, "Session not found. Start one with POST /sessions.")
        return loaded

    async def _run_turn(request: ChatRequest, loaded: dict,
                        on_step: Callable[[dict], Awaitable[None]] | None = None,
                        ) -> tuple[ChatResponse, Callable[[], Awaitable[list[dict]]]]:
        """One turn: the graph, then the saved messages. on_step hears each node when it finishes.

        It also returns the checks of the reply (spec 016), for the caller to run after the reply is sent.
        """
        # One trace on Langfuse for each message, with the chat's session id (spec 014). If Langfuse
        # fails, the turn still runs (spec 015). One message has at most TURN_SECONDS in total.
        with safe_turn(tracing, str(request.session_id), request.message) as traced, time_limit(TURN_SECONDS):
            turn: dict = {}
            # The language of this message is known only after "read the message": the person can switch
            # language in any message. Before that, the steps have no language, and the screen shows no words.
            language: str | None = None
            async for mode, chunk in graph.astream(
                {"session_id": str(request.session_id), "message": request.message,
                 "picked_id": request.recipe_id, **loaded, "steps": []},
                config={"callbacks": traced.callbacks}, stream_mode=["updates", "values"],
            ):
                if mode == "values":
                    turn = chunk
                    continue
                for node, update in chunk.items():
                    if isinstance(update, dict) and update.get("language"):
                        language = update["language"]
                    if on_step is not None:
                        await on_step({"type": "step", "node": node, "language": language})
            traced.finish(turn["reply"])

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
                "search limits=%s reasons=%s agent_searches=%s relaxed=%s",
                json.dumps(turn.get("limits")), turn.get("reasons"),
                turn.get("agent_searches"), turn.get("relaxed"),
            )
        picked = turn.get("recipe") if kind == "confirm" else None
        await store.save_turn(
            request.session_id, request.message, kind, turn["reply"], cards, turn.get("this_meal"), turn.get("language"),
            recipe_id=picked["id"] if picked else None,
            compared_ids=[c["id"] for c in turn.get("compared", [])] if kind == "compare" else None,
            trace_id=traced.trace_id,
        )
        done = Done(
            message=request.message, kind=kind, language=turn.get("language") or "en", reply=turn["reply"],
            quick_replies=turn.get("quick_replies", []), history=turn.get("history", []), cards=cards,
            compared=turn.get("compared", []) if kind == "compare" else [], recipe=picked,
            options=turn.get("options", []) if kind == "confirm" else [], always=turn.get("always", {}),
            this_meal=turn.get("this_meal", {}), limits=turn.get("limits", {}), relaxed=turn.get("relaxed", []),
        )

        async def check() -> list[dict]:
            return await check_turn(done, model, tools, tracing, traced.trace_id, traced.span_id, str(request.session_id))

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
        ), check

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

    @app.get("/sessions/{session_id}/trace")
    async def session_trace(session_id: UUID) -> SessionTrace:
        """The time, tokens, and cost of each turn of one chat, read from Langfuse (spec 014)."""
        if await store.get_session(session_id) is None:
            raise HTTPException(404, "Session not found.")
        found = by_turn(await _read_langfuse(session_id=str(session_id)))
        scores = await asyncio.gather(*(_read_scores(t) for t in found))
        return SessionTrace(turns=[TurnTotals(trace_id=t, **values, scores=s) for (t, values), s in zip(found.items(), scores)])

    @app.get("/sessions/{session_id}/trace/{trace_id}")
    async def turn_trace(session_id: UUID, trace_id: str) -> TurnTrace:
        """What ran for one message, in order, read from Langfuse with its trace id (spec 014).

        Only the step names, the time, the tokens, and the cost. The text sent to the model stays in Langfuse.
        """
        if not TRACE_ID.match(trace_id) or not await store.has_trace(session_id, trace_id):
            raise HTTPException(404, "This chat has no turn with this trace id.")
        found = await _read_langfuse(trace_id=trace_id)
        if not found:
            raise HTTPException(404, "Langfuse does not have this trace yet. Try again in a few seconds.")
        return TurnTrace(trace_id=trace_id, **totals(found), steps=steps(found))

    async def _read_langfuse(**which: str) -> list[dict]:
        if not tracing.enabled:
            raise HTTPException(503, "Traces are off: the Langfuse keys are not in .env.")
        try:
            return await tracing.observations(**which)
        except Exception:
            log.exception("reading Langfuse failed for %s", which)
            raise HTTPException(502, "Could not read the trace from Langfuse.")

    async def _read_scores(trace_id: str) -> list[dict]:
        """The scores of one turn. If Langfuse fails to give them, the turn still shows its time and cost."""
        try:
            found = await tracing.scores(trace_id)
        except Exception:
            log.exception("reading the scores of trace %s failed", trace_id)
            return []
        # Always in the same order: the five checks, then the three judge questions.
        order = {name: i for i, name in enumerate([*checks.NAMES, *judge.NAMES])}
        return sorted(found, key=lambda s: order.get(s["name"], len(order)))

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
            # Not a turn, so not a trace (spec 014).
            with untraced():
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

    # First, so the OpenAI client and the image call send their steps to the same Langfuse client.
    tracing = from_env()
    return create_app(
        connect,
        OpenRouterChat(os.environ["OPENROUTER_API_KEY"]),
        McpRecipeTools(os.environ.get("MCP_URL", "http://mcp:8000/mcp")),
        OpenRouterImages(os.environ["OPENROUTER_API_KEY"]),
        tracing=tracing,
    )
