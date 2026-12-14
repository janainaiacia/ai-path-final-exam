"""Spec 006: the orchestrator, a LangGraph graph. One run is one turn.

load person's memory --> read the message --kind--> search (new, refine) --> recipe agent <-> use the tools, then choose --> estimate --> reply --> save memory
                                           compare               ------------------------------> reply
                                           open recipe (confirm) --> make the picture + translate -->
                                           (other) ---------------------------------------------->

Spec 009 added the recipe agent and the estimates. The first search is ordinary code, and it brings
20 recipes. The agent chooses the best of them, and it can search again (spec 009, Changes 2026-12-04).
Spec 012 added long-term memory: the first node loads it, and the last node saves it.
Spec 013 added the picture of the dish. It runs before the reply, while the recipe is still in English.
Spec 015: every model call has the fallback rule and a safe default. On a confirm, the picture and
the translation run at the same time, in two nodes side by side.
"""

import asyncio
import json
import logging
import operator
import time
from typing import Annotated, TypedDict

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph

import agent
import language as lang
import memory as mem
import pictures
import prompts
import rules
import translate
import words
from answers import ReadAnswer, ReplyAnswer
from estimates import Estimator
from llm import ChatModel, parsed, with_fallback
from memory import Memory
from pictures import ImageModel, PictureTable
from recipe_tools import RecipeTools
from steps import step as _step
from translate import TranslationTable

log = logging.getLogger("tastyai")

KINDS = ("new", "refine", "compare", "confirm", "other")
DEFAULT_COUNT = 3
MAX_COUNT = 20


class Turn(TypedDict, total=False):
    """The state of one turn. It is built new for each message, from Postgres."""

    session_id: str
    message: str
    # The recipe id of a card the person clicked (spec 011). Then the code knows the pick, and no model reads the message.
    picked_id: int | None
    # The messages since the latest "new", before this message: {"role", "content"}.
    history: list[dict]
    # Every recipe shown since the latest "new": {"recipe_id", "title", "position", "message_id"}.
    shown: list[dict]
    # The latest list on screen, in order. "The second one" is position 2 here.
    latest_list: list[dict]
    # The rules so far. "read the message" replaces them with the rules after this message.
    # The rules for always come from long-term memory (spec 012). The rules of this meal come from the chat.
    always: dict
    this_meal: dict
    # The session language (spec 010). Loaded from the session, and decided again after reading the message.
    language: str
    # Filled by "read the message": the language of the last message, and the one the person asked for.
    read_language: str
    asked_language: str
    kind: str
    search_words: str
    # The English name of a dish the person named, or "". Only then does the search look up titles.
    dish_name: str
    refers_to: list[int]
    count: int | None
    # The time or nutrition rules that this message added. They win when a rule is relaxed.
    newest_rules: list[str]
    # Filled by the search: every recipe it found, the limits as numbers, and notes for the agent,
    # such as "only 1 recipes meet the rules".
    candidates: list[dict]
    limits: dict
    reasons: list[str]
    # The recipe agent's work while it runs: the first "recipe agent" starts it, "recipe agent" and "use the tools" change it,
    # and "choose" turns it into cards (spec 009, Changes).
    agent_work: agent.Work | None
    # Filled by the recipe agent.
    relaxed: list[str]
    agent_searches: list[str]
    # Filled by the work for that kind. Each card has its estimate, or None.
    cards: list[dict]
    compared: list[dict]
    recipe: dict | None
    # For a confirm that picked nothing: the recipes to ask about.
    options: list[str]
    # The avoids that this message added, for the reply to show (spec 008).
    new_avoids: dict
    # Filled by the reply.
    reply: str
    quick_replies: list[str]
    # For a confirm in another language: whether every line was translated, and which ones were missing.
    translation: dict
    # Spec 015: filled by "translate the recipe" and "make the picture", which run at the same time.
    # The translated recipe with its language, and the address of the picture. None when there is none.
    translated: dict | None
    picture: str | None
    # Spec 015: True when every try of the read call failed. Then the message is "other".
    read_failed: bool
    # Spec 012: long-term memory. "load person's memory" fills these from the semantic and episodic tables.
    saved_facts: list[dict]
    # The last picked dishes, newest first: {"recipe_id", "title", "picked_at"}.
    picks: list[dict]
    # The recipe picked on this turn, with its English title, for episodic memory.
    picked: dict | None
    # Filled by "save memory": the ids of the facts learned on this turn.
    learned: list[int]
    # Each node adds its steps. They are joined, not replaced.
    steps: Annotated[list[dict], operator.add]


def build_graph(model: ChatModel, tools: RecipeTools, estimator: Estimator, translations: TranslationTable,
                memory: Memory, images: ImageModel, saved_pictures: PictureTable):
    async def load_memory(turn: Turn) -> dict:
        """The saved facts become the rules for always, in every chat. Context stays with the chat."""
        started = time.perf_counter()
        saved = await memory.load()
        return {
            "saved_facts": saved["facts"],
            "always": mem.always_from(saved["facts"]),
            "picks": saved["picks"],
            "steps": [_step("load person's memory", "function", started)],
        }

    async def save_memory(turn: Turn) -> dict:
        """Ordinary code decides what is saved (spec 012). The model never chooses a memory kind.

        The rules for always become semantic rows, the language too. A pick becomes an episodic row.
        Nothing in this_meal and nothing in refers_to is saved here.
        """
        started = time.perf_counter()
        learned = await memory.save(
            mem.facts_from(turn.get("always", {})),
            turn.get("language") or None,
            turn.get("picked") if turn["kind"] == "confirm" else None,
            turn.get("session_id"),
        )
        return {"learned": learned, "steps": [_step("save memory", "function", started)]}

    async def read_message(turn: Turn) -> dict:
        started = time.perf_counter()
        shown_ids = {r["recipe_id"] for r in turn["shown"]}
        if turn.get("picked_id") in shown_ids:
            return _picked(turn, started)
        tried = await with_fallback(
            "read the message",
            lambda chosen, timeout: model.complete(
                prompts.read_message(
                    turn["history"], turn["message"], turn["shown"], turn.get("always", {}), turn.get("this_meal", {}),
                    mem.summary(turn.get("picks", [])),
                ),
                temperature=0, schema=ReadAnswer, model=chosen, timeout=timeout, name="read the message",
            ),
            parsed(ReadAnswer),
        )
        if tried.failed:
            return _not_read(turn, started, tried)
        data = tried.value.model_dump()
        kind = data.get("kind") if data.get("kind") in KINDS else "other"
        # The model suggests, and the code decides: only ids that this chat really showed.
        refers_to = [i for i in _ints(data.get("refers_to")) if i in shown_ids]
        count = data.get("count")
        count = max(1, min(count, MAX_COUNT)) if isinstance(count, int) and not isinstance(count, bool) else None
        search_words = data.get("search_words") if isinstance(data.get("search_words"), str) else ""
        read_language = lang.code(data.get("language"))
        asked_language = lang.code(data.get("asked_language"))
        dish_name = data.get("dish_name") if isinstance(data.get("dish_name"), str) else ""
        latest_ids = [r["recipe_id"] for r in turn["latest_list"]]
        always = rules.merge_always(turn.get("always", {}), data.get("always"))
        this_meal = rules.next_this_meal(kind, turn.get("this_meal", {}), data.get("this_meal"), refers_to, latest_ids)
        return {
            "language": lang.next_language(turn.get("language"), read_language, asked_language, turn["message"]),
            "read_language": read_language,
            "asked_language": asked_language,
            "kind": kind,
            "search_words": search_words.strip(),
            "dish_name": dish_name.strip(),
            "refers_to": refers_to,
            "count": count,
            # The model can add a rule for always, but it cannot remove one.
            "always": always,
            "this_meal": this_meal,
            # A "new" message starts the meal again, so all of its rules are new.
            "newest_rules": rules.newest_rules({} if kind == "new" else turn.get("this_meal", {}), this_meal),
            "new_avoids": rules.new_avoids(turn.get("always", {}), turn.get("this_meal", {}), always, this_meal),
            "read_failed": False,
            "steps": [_step("read the message", "model call", started, tried.tokens, tried.model, tried.cost)],
        }

    async def search(turn: Turn) -> dict:
        count = turn.get("count") or DEFAULT_COUNT
        meal, always = turn.get("this_meal", {}), turn.get("always", {})
        steps = []
        # "Faster" and "less carbs" must beat recipes already shown, so their estimates are needed first.
        beat = {}
        if {"faster", "less_carbs"} & set(meal.get("flags", [])) and meal.get("beat_ids"):
            beat, beat_steps = await _estimates(meal["beat_ids"])
            steps += beat_steps
        limits = rules.limits(meal, beat)
        has_rule = bool(rules.active(limits))

        started = time.perf_counter()
        # The title lookup runs only when the person named a dish. Otherwise search words such as
        # "chicken" could "name" a recipe titled "Chicken", and a named recipe skips the filters.
        dish_name = turn.get("dish_name", "")
        # The English words from the read call, with the prefer words at the end: they push the
        # search toward those recipes, but they do not filter. A dish name gets no prefer words,
        # because the title lookup needs the name alone.
        words = turn.get("search_words") or turn["message"]
        query = dish_name or " ".join([words, *rules.prefer_words(always, meal)])
        leave_out = _leave_out(turn)
        found = await tools.search(
            query, agent.search_size(count), leave_out,
            must_have=meal.get("must_have", []),
            avoid=rules.avoid_list(always, meal),
            title_lookup=bool(dish_name),
        )
        steps.append(_step("search recipes", "MCP tool", started))
        candidates = [agent.candidate(r) for r in found]
        if has_rule:
            # With a time or nutrition rule, the code estimates right away, so it can check the rule.
            estimates, estimate_steps = await _estimates([c["id"] for c in candidates])
            steps += estimate_steps
            for c in candidates:
                c["estimate"] = estimates.get(c["id"])

        # Notes for the agent. The agent always chooses (spec 009, Changes 2026-12-04), but these help it
        # see at once why it may need to search again.
        passing = [c for c in candidates if rules.passes(c["estimate"], limits)]
        reasons = []
        if len(candidates) < count:
            reasons.append(f"only {len(candidates)} recipes were found, and {count} are needed")
        elif len(passing) < count:
            reasons.append(f"only {len(passing)} recipes meet the rules, and {count} are needed")
        if not any(c["close"] for c in candidates):
            reasons.append("no recipe is close to the search words")
        return {"candidates": candidates, "limits": limits, "reasons": reasons, "relaxed": [], "steps": steps}

    async def recipe_agent(turn: Turn) -> dict:
        """The recipe agent's model call, which reasons and asks for tools (spec 009, Changes 2026-12-04).

        The first time in a turn, it starts the agent's work from the search. "use the tools" comes back here.
        """
        work = turn.get("agent_work") or agent.begin(_agent_request(turn))
        return {"agent_work": work, "steps": await agent.think(model, work)}

    async def use_the_tools(turn: Turn) -> dict:
        work = turn["agent_work"]
        return {"agent_work": work, "steps": await agent.use_the_tools(tools, estimator, work)}

    async def choose(turn: Turn) -> dict:
        result = agent.choose(turn["agent_work"])
        chosen = result.chosen
        if turn["kind"] == "refine":
            # The person just changed a rule, such as "faster": the best number of that rule comes first.
            # On a "new" message every rule is new, so the agent's order stays.
            chosen = rules.order_by_newest(chosen, turn.get("newest_rules", []))
        return {
            "cards": _cards(chosen),
            "relaxed": result.relaxed,
            "agent_searches": result.searches,
            "agent_work": None,
        }

    async def estimate(turn: Turn) -> dict:
        """Every card gets its estimate. A model call only for the recipes that have no row yet."""
        missing = [c["id"] for c in turn.get("cards", []) if not c.get("estimate")]
        if not missing:
            return {"steps": []}
        estimates, steps = await _estimates(missing)
        cards = [{**c, "estimate": c.get("estimate") or estimates.get(c["id"])} for c in turn["cards"]]
        return {"cards": cards, "steps": steps}

    async def _estimates(ids: list[int], recipes: list[dict] | None = None) -> tuple[dict, list[dict]]:
        started = time.perf_counter()
        estimated = await estimator.estimate(ids, recipes)
        steps = ([_step("estimate recipes", "API tool", started, estimated.tokens, estimated.model, estimated.cost)]
                 if estimated.model_calls else [])
        return estimated.estimates, steps

    async def compare(turn: Turn) -> dict:
        started = time.perf_counter()
        # The recipes the person means, or the whole latest list. Only data the chat already saved.
        wanted = turn["refers_to"] or [r["recipe_id"] for r in turn["latest_list"]]
        titles = {r["recipe_id"]: r["title"] for r in turn["shown"]}
        # Only the saved estimates. A compare turn calls no tool and no model (spec 006).
        estimates = await estimator.saved(wanted)
        compared = [{"id": i, "title": titles[i], "estimate": estimates.get(i)} for i in wanted if i in titles]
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
        steps = [_step("get recipes", "MCP tool", started)]
        if not found:
            return {"recipe": None, "steps": steps}
        # The full recipe comes with its whole estimate. If it has none yet, the code asks for one first.
        estimates, estimate_steps = await _estimates([found[0]["id"]], found)
        recipe = {**found[0], "estimate": estimates.get(found[0]["id"])}
        # The English title, before the reply translates the recipe, for episodic memory.
        picked = {"recipe_id": recipe["id"], "title": recipe["title"]}
        return {"recipe": recipe, "picked": picked, "steps": steps + estimate_steps}

    async def make_picture(turn: Turn) -> dict:
        """One picture for each recipe id (spec 013). A saved picture is reused, and the image model is not called.

        First the chat model describes how the dish looks, then the image model draws it. Both get only
        the recipe data, never the person's message. If the description fails, the ingredient names
        are used. If the image model fails twice, the recipe shows without a picture, and the next pick
        tries again. Spec 015: it runs at the same time as "translate the recipe", and it returns only
        the picture's address, so the two nodes do not write the same field.
        """
        recipe = turn.get("recipe")
        if not recipe:
            return {"picture": None, "steps": []}
        started = time.perf_counter()
        if await saved_pictures.saved_ids([recipe["id"]]):
            return {"picture": pictures.address(recipe["id"]), "steps": [_step("reuse the picture", "function", started)]}
        description, described = await pictures.describe(model, recipe)
        steps = [_step("describe the dish", "model call", started, described.tokens, described.model, described.cost)]
        started = time.perf_counter()
        prompt = pictures.prompt_for(recipe, description)
        # So I can see why a picture looks the way it does.
        log.info("picture prompt for recipe %s: %s", recipe["id"], prompt)
        made = await with_fallback(
            "make the picture",
            lambda _, timeout: asyncio.wait_for(images.make(prompt), timeout),
            lambda picture: picture,
            # The image model has no fallback model: it tries one more time.
            tries=(pictures.IMAGE_MODEL, pictures.IMAGE_MODEL),
        )
        if made.failed:
            return {"picture": None,
                    "steps": steps + [_step("make the picture", "model call", started, model=pictures.IMAGE_MODEL)]}
        await saved_pictures.save(recipe["id"], pictures.shrink(made.value.data), made.value.model)
        return {"picture": pictures.address(recipe["id"]),
                "steps": steps + [_step("make the picture", "model call", started, model=made.value.model,
                                        cost=made.cost)]}

    async def translate_recipe(turn: Turn) -> dict:
        """Spec 015: the picked recipe in the session language, at the same time as the picture.

        A saved translation is reused. When every try failed, the recipe shows in English with a
        short note, and nothing is saved, so the next pick of this recipe tries again (spec 010).
        """
        recipe = turn.get("recipe")
        language = turn.get("language") or lang.DEFAULT
        if not recipe or language == "en":
            return {"translated": None}
        started = time.perf_counter()
        saved = await translations.read(recipe["id"], language)
        if saved is not None:
            return {"translated": {**saved, "language": language},
                    "translation": {"complete": True, "missing": [], "reused": True},
                    "steps": [_step("reuse the translation", "function", started)]}
        done = await translate.translate_recipe(model, recipe, language)
        if done is None:
            return {"translated": None, "translation": {"complete": False, "missing": ["all"], "reused": False},
                    "steps": [_step("translate the recipe", "model call", started)]}
        tokens, cost, first_model = done.first
        steps = [_step("translate the recipe", "model call", started, tokens, first_model, cost)]
        if done.retried:
            steps.append(_step("translate the missing lines", "model call", started, done.tokens, done.model, done.cost))
        if done.complete:
            await translations.save(recipe["id"], language, done.recipe, first_model or "")
        return {"translated": {**done.recipe, "language": language},
                "translation": {"complete": done.complete, "missing": done.missing, "reused": False},
                "steps": steps}

    async def reply(turn: Turn) -> dict:
        started = time.perf_counter()
        kind = turn["kind"]
        language = turn.get("language") or lang.DEFAULT
        cards = turn.get("cards", [])
        recipe = _final_recipe(turn)
        if turn.get("read_failed"):
            # Spec 015: the message was not read, so nothing ran. The reply asks the person to say it again.
            return {"reply": words.fixed("say_again", language), "quick_replies": [],
                    "steps": [_step("write the reply", "function", started)], **({"recipe": recipe} if recipe else {})}
        if kind == "confirm" and not recipe:
            # Nothing was picked. The code asks which one, so the reply can never say "shown below"
            # when no recipe is shown. The options are the quick replies: one tap picks one.
            options = turn.get("options", [])
            return {"reply": words.fixed_reply(kind, language, options=options), "quick_replies": options[:3],
                    "steps": [_step("write the reply", "function", started)]}
        # A "new" message starts a new topic, so the earlier messages are not sent.
        history = [] if kind == "new" else turn["history"]
        data = {
            "new": lambda: _search_data(turn),
            "refine": lambda: _search_data(turn),
            "compare": lambda: _compare_data(turn),
            "confirm": lambda: {
                "chosen recipe": recipe["title"] if recipe else None,
                "options": turn.get("options", []),
            },
            "other": lambda: {},
        }[kind]()
        if turn.get("new_avoids"):
            data["new things to avoid"] = turn["new_avoids"]
        if turn.get("picks"):
            # Spec 012: so the reply can say "Something different from the Cacciatore you had last week?".
            data["dishes the person picked before"] = {"today": mem.today(), "dishes": mem.summary(turn["picks"])}

        # What the reply call writes besides the message (spec 010). English recipes are not translated.
        fields = ["message", "quick_replies"]
        if kind in ("new", "refine") and cards and language != "en":
            fields.append("titles")

        tried = await with_fallback(
            "write the reply",
            lambda chosen, timeout: model.complete(
                prompts.reply(kind, history, turn["message"], data, language, fields), temperature=0.5, json=True,
                model=chosen, timeout=timeout, name="write the reply"),
            lambda answer: _reply_in(language, _titles(turn, cards, recipe), (parsed(ReplyAnswer)(answer), _json(answer.text))[1]),
            # The reply is the last call: it can use all the time that is left.
            keep=0,
        )
        out = {"steps": [_step("write the reply", "model call", started, tried.tokens, tried.model, tried.cost)]}
        if recipe:
            out["recipe"] = recipe
        if tried.failed:
            # Spec 015: a short fixed message, with the cards, the comparison, or the recipe.
            out |= {"reply": words.fixed_reply(kind, language, bool(cards), bool(recipe), turn.get("options", [])),
                    "quick_replies": []}
            return out
        raw = tried.value
        out["reply"] = raw["message"].strip()
        out["quick_replies"] = ([q.strip() for q in raw.get("quick_replies", []) if isinstance(q, str) and q.strip()][:3]
                                if isinstance(raw.get("quick_replies"), list) else [])
        if "titles" in fields:
            # The translated title is the title the card shows and the one saved as shown (spec 010).
            titles = raw.get("titles") if isinstance(raw.get("titles"), dict) else {}
            out["cards"] = [{**c, "title": _title(titles.get(str(c["id"])), c["title"])} for c in cards]
        return out

    graph = StateGraph(Turn)
    graph.add_node("load person's memory", load_memory)
    graph.add_node("read the message", read_message)
    graph.add_node("search", search)
    graph.add_node("recipe agent", recipe_agent)
    graph.add_node("use the tools", use_the_tools)
    graph.add_node("choose", choose)
    graph.add_node("estimate", estimate)
    graph.add_node("compare", compare)
    graph.add_node("open the recipe", open_recipe)
    graph.add_node("make the picture", make_picture)
    graph.add_node("translate the recipe", translate_recipe)
    graph.add_node("reply", reply)
    graph.add_node("save memory", save_memory)
    graph.add_edge(START, "load person's memory")
    graph.add_edge("load person's memory", "read the message")
    # The routers have names, so the trace on Langfuse shows "route by kind", not "<lambda>" (spec 014).
    graph.add_conditional_edges(
        "read the message",
        RunnableLambda(lambda turn: turn["kind"], name="route by kind"),
        {"new": "search", "refine": "search", "compare": "compare", "confirm": "open the recipe", "other": "reply"},
    )
    # The recipe agent chooses the recipes of every search (spec 009, Changes 2026-12-04).
    graph.add_edge("search", "recipe agent")
    # The recipe agent's loop, like ReAct: the agent reasons, uses the tools, reasons again, ..., then choose (spec 009, Changes).
    graph.add_conditional_edges(
        "recipe agent",
        RunnableLambda(lambda turn: "use the tools" if agent.wants_tools(turn["agent_work"]) else "choose",
                       name="route after the agent"),
        {"use the tools": "use the tools", "choose": "choose"},
    )
    # ReAct: the tools' results go back to the agent, which reasons again.
    graph.add_conditional_edges(
        "use the tools",
        RunnableLambda(lambda turn: "recipe agent" if agent.can_think_again(turn["agent_work"]) else "choose",
                       name="route after the tools"),
        {"recipe agent": "recipe agent", "choose": "choose"},
    )
    graph.add_edge("choose", "estimate")
    # Spec 015: the picture and the translation run at the same time. The reply waits for both.
    graph.add_edge("open the recipe", "make the picture")
    graph.add_edge("open the recipe", "translate the recipe")
    graph.add_edge(["make the picture", "translate the recipe"], "reply")
    for node in ("estimate", "compare"):
        graph.add_edge(node, "reply")
    graph.add_edge("reply", "save memory")
    graph.add_edge("save memory", END)
    # The name shows on Langfuse as the span that holds every node of the turn (spec 014).
    return graph.compile(name="orchestrator")


def _picked(turn: Turn, started: float) -> dict:
    """A click on a card is a pick with one right answer: a confirm of that recipe. No model reads it.

    The rules stay as they are, and the session language does not change.
    """
    language = lang.next_language(turn.get("language"), "", "", turn["message"])
    return {
        "language": language,
        "read_language": "",
        "asked_language": "",
        "kind": "confirm",
        "search_words": "",
        "dish_name": "",
        "refers_to": [turn["picked_id"]],
        "count": None,
        "always": rules.merge_always(turn.get("always", {}), {}),
        "this_meal": rules.clean_this_meal(turn.get("this_meal", {})),
        "newest_rules": [],
        "new_avoids": {},
        "steps": [_step("pick from a card", "function", started)],
    }


def _not_read(turn: Turn, started: float, tried) -> dict:
    """Spec 015: the safe default when every try of the read call failed. The message is "other".

    So no search and no pick happen by mistake. The rules stay as they are. The language comes from
    lingua, which calls no model: so the first message of a chat still sets the right language.
    """
    detected, _ = lang.detect(turn["message"])
    return {
        "language": lang.next_language(turn.get("language"), detected, "", turn["message"]),
        "read_language": "",
        "asked_language": "",
        "kind": "other",
        "search_words": "",
        "dish_name": "",
        "refers_to": [],
        "count": None,
        "always": rules.merge_always(turn.get("always", {}), {}),
        "this_meal": rules.clean_this_meal(turn.get("this_meal", {})),
        "newest_rules": [],
        "new_avoids": {},
        "read_failed": True,
        "steps": [_step("read the message", "model call", started, tried.tokens, tried.model, tried.cost)],
    }


def _final_recipe(turn: Turn) -> dict | None:
    """The picked recipe, with its translation and its picture, from the two nodes that ran side by side."""
    recipe = turn.get("recipe")
    if not recipe:
        return None
    out = {**recipe, **(turn.get("translated") or {"language": "en"})}
    if turn.get("picture"):
        out["image"] = turn["picture"]
    return out


def _agent_request(turn: Turn) -> agent.Request:
    """What the recipe agent gets: the request after the read call, and the candidates of the search."""
    meal, always = turn.get("this_meal", {}), turn.get("always", {})
    return agent.Request(
        search_words=turn.get("search_words") or turn["message"],
        dish_name=turn.get("dish_name", ""),
        must_have=meal.get("must_have", []),
        prefer=rules.prefer_words(always, meal),
        # The same avoid list as the first search, joined again by the code.
        avoid=rules.avoid_list(always, meal),
        leave_out=_leave_out(turn),
        count=turn.get("count") or DEFAULT_COUNT,
        limits=turn["limits"],
        newest=turn.get("newest_rules", []),
        reasons=turn["reasons"],
        candidates=turn["candidates"],
    )


def _leave_out(turn: Turn) -> list[int]:
    """The recipes the search must not suggest.

    A refine leaves out every recipe already shown since the latest "new", so the next ones come
    back. "Give me more" reads only this chat, not the episodic table.
    A new request leaves out the last picked dishes, so the person gets something new (spec 012).
    The title lookup still finds a picked dish that the person names.
    """
    if turn["kind"] == "new":
        return [p["recipe_id"] for p in turn.get("picks", [])]
    return [r["recipe_id"] for r in turn["shown"]]


def _cards(chosen: list[dict]) -> list[dict]:
    return [
        {"position": i, "id": c["id"], "title": c["title"], "avoided": c.get("avoided", []),
         "close": c.get("close", True), "estimate": c.get("estimate")}
        for i, c in enumerate(chosen, 1)
    ]


def _search_data(turn: Turn) -> dict:
    data = {"suggestions": _suggestions(turn)}
    # What the person said ("peanuts", "seafood"), not the long list of every word.
    avoided = rules.said_avoids(turn.get("always", {}), turn.get("this_meal", {}))
    if avoided:
        # The search already left these out, so the reply can say it without asking the person to check.
        data["the search left out recipes with"] = avoided
    diets = rules.said_diets(turn.get("always", {}), turn.get("this_meal", {}))
    if diets:
        data["every suggestion fits the diet"] = diets
    # Spec 008: the person asked for a food that a rule leaves out, such as chicken for a vegetarian.
    left_out = rules.left_out_of_request(
        turn.get("always", {}), turn.get("this_meal", {}),
        [turn.get("search_words", ""), turn.get("dish_name", ""), *turn.get("this_meal", {}).get("must_have", [])],
    )
    if left_out:
        data["the request has foods the rules leave out"] = left_out
    limits = rules.active(turn.get("limits", {}))
    if limits:
        data["rules"] = [RULE_TEXT[rule].format(value) for rule, value in limits.items()]
    if turn.get("relaxed"):
        data["relaxed rules"] = [RULE_TEXT[rule].format(limits[rule]) for rule in turn["relaxed"]]
    cards = turn.get("cards", [])
    if cards and not any(c.get("close") for c in cards):
        data["not in the collection"] = True
    return data


def _compare_data(turn: Turn) -> dict:
    data = {"recipes": [
        {"position on screen": _position(turn, c["id"]), **_with_estimate(c["title"], c.get("estimate"), full=True)}
        for c in turn.get("compared", [])
    ]}
    # "Which one is best?" has no single right answer. The person's rules say what "best" means for them.
    said = rules.describe_always(turn.get("always", {})) + rules.describe_meal(turn.get("this_meal", {}))
    if said:
        data["the person's rules"] = said
    return data


def _title(translated, english: str) -> str:
    return translated.strip() if isinstance(translated, str) and translated.strip() else english


def _position(turn: Turn, recipe_id: int) -> int | None:
    """The position of a recipe in the latest list, the list the person sees last."""
    return next((r["position"] for r in turn["latest_list"] if r["recipe_id"] == recipe_id), None)


RULE_TEXT = {"time": "at most {} minutes in total", "carbs": "at most {} g of carbs in one serving"}


def _suggestions(turn: Turn) -> list:
    """The cards for the reply, with their estimates. A named recipe with an avoided ingredient says which one (spec 004)."""
    out = []
    for card in turn.get("cards", []):
        item = {"id": card["id"], **_with_estimate(card["title"], card.get("estimate"))}
        if card.get("avoided"):
            item["has avoided ingredients"] = card["avoided"]
        out.append(item)
    return out


def _with_estimate(title: str, estimate: dict | None, full: bool = False) -> dict:
    """Only saved numbers go to the reply, so it never makes one up."""
    if not estimate:
        return {"title": title, "estimate": "not available"}
    numbers = {"total minutes": estimate["total_minutes"], "carbs g per serving": estimate["carbs_g"],
               "calories per serving": estimate["calories"]}
    if full:
        numbers |= {"protein g per serving": estimate["protein_g"], "fat g per serving": estimate["fat_g"],
                    "servings": estimate["servings"]}
        if estimate.get("prep_minutes") is not None:
            numbers |= {"prep minutes": estimate["prep_minutes"], "cook minutes": estimate["cook_minutes"]}
        else:
            numbers["prep and cook minutes"] = "not split, only the total"
    return {"title": title, "estimate": numbers}


def _titles(turn: Turn, cards: list[dict], recipe: dict | None) -> list[str]:
    """Every recipe title the reply can name: the cards, the shown recipes, and the picked recipe in English."""
    titles = [c["title"] for c in cards] + [r["title"] for r in turn.get("shown", [])]
    if recipe:
        titles += [recipe["title"], (turn.get("recipe") or {}).get("title", "")]
    return [t for t in titles if t]


def _reply_in(language: str, titles: list[str], raw: dict) -> dict:
    """The reply must be in the chat language. After a switch, the earlier replies are all in the old
    language, and a model can follow them. lingua checks it before the reply is sent, with the same rule
    as the language check after the reply (spec 016). A reply in another language is a broken answer:
    the call tries again, like any broken answer (spec 015)."""
    found = lang.other_language(str(raw.get("message", "")), language, titles)
    if found:
        raise ValueError(f"the reply is in {found}, but the chat is in {language}")
    return raw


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
