"""A fake chat model and fake recipe tools. No real model or MCP server is called."""

import json
from itertools import count

import prompts
from llm import Answer, ToolAnswer, ToolCall

RECIPES = {
    4280: {"id": 4280, "title": "Chicken Cacciatore", "ingredients": ["1 chicken"], "ingredient_names": ["chicken"],
           "steps": ["Cook."], "notes": []},
    121648: {"id": 121648, "title": "Simple Chicken Cacciatore", "ingredients": ["2 chicken breasts"],
             "ingredient_names": ["chicken breasts"], "steps": ["Season.", "Bake."], "notes": ["Can also use thighs."]},
    384224: {"id": 384224, "title": "Carl'S Chicken Cacciatore", "ingredients": ["1 chicken"], "ingredient_names": ["chicken"],
             "steps": ["Stew."], "notes": []},
    7: {"id": 7, "title": "Lemon Chicken", "ingredients": ["1 lemon"], "ingredient_names": ["lemon"], "steps": ["Roast."],
        "notes": []},
    8: {"id": 8, "title": "Rice Chicken", "ingredients": ["1 c. rice"], "ingredient_names": ["rice"], "steps": ["Boil."],
        "notes": []},
}


def estimate(total, carbs, prep=None, cook=None, calories=400):
    return {"total_minutes": total, "prep_minutes": prep, "cook_minutes": cook, "servings": 4,
            "calories": calories, "carbs_g": carbs, "protein_g": 30, "fat_g": 15}


# What the fake model "guesses" for each recipe.
ESTIMATES = {
    4280: estimate(60, 10, prep=15, cook=40),
    121648: estimate(45, 8, prep=10, cook=35),
    384224: estimate(90, 12),
    7: estimate(25, 5, prep=5, cook=20),
    8: estimate(35, 50, prep=5, cook=25),
}


DEFAULT_DESCRIPTION = "A golden chicken breast in a red tomato sauce, with herbs on top."
DEFAULT_REPLY = {"message": "Here you go.", "quick_replies": ["Something faster?", "The second one"]}
DEFAULT_JUDGMENT = {"answered": {"score": 5, "reason": "It shows what was asked."},
                    "short_and_useful": {"score": 4, "reason": "Short and clear."},
                    "reads_well": {"score": 5, "reason": "Natural."}}


class FakeModel:
    """Answers each call from the system prompt it gets. No real model is called.

    - read the message: the next label from `labels`.
    - estimate: from ESTIMATES.
    - reply: the next item of `replies`, or DEFAULT_REPLY. An item can also be a function of the
      DATA the reply call got, so a test can translate the ids it sees.
    - the missing lines: the next item of `retries`.
    - the recipe agent: the next step of `agent`, or else keep the first candidates that meet the rules.
    - describe the dish: the next item of `descriptions`, or DEFAULT_DESCRIPTION. An exception item is raised.
    - translate the recipe: the next item of `translations`, or {} (every line missing).
    - judge the reply (spec 016): the next item of `judgments`, or DEFAULT_JUDGMENT.
    - `broken` (spec 015): call name -> how many tries of that call answer with broken JSON. When the
      value is an exception, every try raises it, like a provider that is down.
    `tries` keeps (name, model) of every call, so a test sees the retry and the fallback.
    """

    def __init__(self, *labels: dict, agent=(), estimates=None, replies=(), retries=(), descriptions=(), name="fake",
                 translations=(), broken=None, judgments=()):
        self.labels = list(labels)
        self.agent_steps = list(agent)
        self.estimates = ESTIMATES if estimates is None else estimates
        self.replies = list(replies)
        self.retries = list(retries)
        self.name = name
        self.calls = []
        self.estimate_calls = []
        self.agent_calls = []
        self.retry_calls = []
        self.descriptions = list(descriptions)
        self.describe_calls = []
        self.names = []
        self.translations = list(translations)
        self.translate_calls = []
        self.broken = dict(broken or {})
        self.judgments = list(judgments)
        self.judge_calls = []
        self.tries = []
        self._ids = count(1)

    def _broken(self, name) -> bool:
        """True when this try of the call must fail. An exception in `broken` is raised on every try."""
        value = self.broken.get(name)
        if isinstance(value, Exception):
            raise value
        if value:
            self.broken[name] = value - 1
            return True
        return False

    async def complete(self, messages, temperature, json_mode=False, think=True, model=None, **kwargs):
        json_mode = json_mode or kwargs.get("json", False)
        # The name of each call in the trace (spec 014), in order.
        self.names.append(kwargs.get("name"))
        self.tries.append((kwargs.get("name"), model))
        if self._broken(kwargs.get("name")):
            return Answer('{"broken": ', tokens=10, model=model or self.name, cost=0.00001)
        system = messages[0]["content"]
        if system.startswith("You translate one recipe"):
            self.translate_calls.append({"model": model, "request": json.loads(messages[1]["content"])})
            item = self.translations.pop(0) if self.translations else {}
            return Answer(json.dumps(item, ensure_ascii=False), tokens=90, model=model or self.name, cost=0.0002)
        if system == prompts.ESTIMATE:
            ids = [r["id"] for r in json.loads(messages[1]["content"])["recipes"]]
            self.estimate_calls.append(ids)
            rows = [{"id": i, **self.estimates[i]} for i in ids if i in self.estimates]
            return Answer(json.dumps({"recipes": rows}), tokens=80, model=self.name, cost=0.0001)
        if system == prompts.DESCRIBE_DISH:
            self.describe_calls.append({"temperature": temperature, "think": think,
                                        "recipe": json.loads(messages[1]["content"])})
            item = self.descriptions.pop(0) if self.descriptions else DEFAULT_DESCRIPTION
            if isinstance(item, Exception):
                raise item
            return Answer(item, tokens=30, model=self.name, cost=0.00005)
        if system.startswith("You judge one reply"):
            self.judge_calls.append({"model": model, "temperature": temperature, "system": system,
                                     "request": json.loads(messages[1]["content"])})
            item = self.judgments.pop(0) if self.judgments else DEFAULT_JUDGMENT
            return Answer(json.dumps(item, ensure_ascii=False), tokens=70, model=model or self.name, cost=0.00003)
        if system.startswith("You translate recipe lines"):
            self.retry_calls.append({"model": model, "request": json.loads(messages[1]["content"])})
            return Answer(json.dumps(self.retries.pop(0) if self.retries else {}), tokens=40, model=model)
        self.calls.append({"messages": messages, "temperature": temperature, "json": json_mode, "model": model})
        if system.startswith("You are TastyAI"):
            reply = self.replies.pop(0) if self.replies else DEFAULT_REPLY
            if callable(reply):
                reply = reply(json.loads(system.split("DATA:\n", 1)[1]))
            return Answer(json.dumps(reply, ensure_ascii=False), tokens=50, model=self.name, cost=0.0002)
        return Answer(json.dumps(self.labels.pop(0)), tokens=100, model=self.name, cost=0.0003)

    async def complete_with_tools(self, messages, tools, temperature, name=None, model=None, timeout=None):
        self.tries.append((name, model))
        if self._broken(name):
            return ToolAnswer("not an answer", [], tokens=10, model=model or self.name)
        self.agent_calls.append([dict(m) for m in messages])
        # With no scripted step, the agent keeps the first candidates that meet the rules, like a good
        # first search (the agent chooses on every search turn, spec 009, Changes 2026-12-04).
        step = self.agent_steps.pop(0) if self.agent_steps else _keep_the_first(messages)
        if isinstance(step, dict):
            return ToolAnswer(json.dumps(step), [], tokens=60, model=self.name)
        calls = [ToolCall(f"call_{next(self._ids)}", name, json.dumps(args)) for name, args in step]
        return ToolAnswer("", calls, tokens=60, model=self.name)


def _keep_the_first(messages) -> dict:
    opening = json.loads(messages[1]["content"])
    count = opening["request"]["number of recipes to show"]
    fit = [c["id"] for c in opening["candidates"] if c.get("meets the rules", True)]
    return {"keep": fit[:count], "relax": []}


class FakeTools:
    """Returns the recipes in RECIPES. `results` can give other recipes for some search words."""

    def __init__(self, results: dict[str, list[int]] | None = None, far: set[int] = frozenset()):
        self.results = results or {}
        # Recipes whose meaning is not close to the search words.
        self.far = set(far)
        self.searches = []
        self.gets = []

    async def search(self, query, count, leave_out_ids, must_have=(), avoid=(), title_lookup=True):
        self.searches.append({"query": query, "count": count, "leave_out_ids": list(leave_out_ids),
                              "must_have": list(must_have), "avoid": list(avoid), "title_lookup": title_lookup})
        ids = self.results.get(query, list(RECIPES))
        found = [RECIPES[i] for i in ids if i not in leave_out_ids][:count]
        return [{"id": r["id"], "title": r["title"], "score": 0.3 if r["id"] in self.far else 0.7,
                 "close": r["id"] not in self.far, "avoided": []} for r in found]

    async def get(self, ids):
        self.gets.append(list(ids))
        return [RECIPES[i] for i in ids if i in RECIPES]


def png(width=1024, height=1024) -> bytes:
    """A real PNG picture, so the code can make it smaller."""
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 120, 60)).save(out, format="PNG")
    return out.getvalue()


class FakeImages:
    """The image model. It answers with a plain PNG and keeps every prompt. fail=True raises instead."""

    def __init__(self, fail=False, size=(1024, 1024)):
        self.fail = fail
        self.size = size
        self.prompts = []

    async def make(self, prompt):
        from pictures import IMAGE_MODEL, MadePicture

        self.prompts.append(prompt)
        if self.fail:
            raise RuntimeError("the image model is down")
        return MadePicture(png(*self.size), IMAGE_MODEL, cost=0.004)


def graph_for(model, tools, saved: dict | None = None, translations=None, memory=None, images=None, pictures=None):
    """The graph with the estimate, translation, memory, and picture tables in memory. `saved` holds estimate rows that already exist.

    A test turn can start with "always": those rules are put in long-term memory first, as if an
    earlier chat had saved them, because "load person's memory" reads the rules for always from there (spec 012).
    """
    from estimates import Estimator, MemoryEstimates
    from graph import build_graph
    from memory import InMemoryMemory
    from pictures import MemoryPictures
    from translate import MemoryTranslations

    memory = memory or InMemoryMemory()
    graph = build_graph(model, tools, Estimator(model, tools, MemoryEstimates(saved)), translations or MemoryTranslations(),
                        memory, images or FakeImages(), MemoryPictures() if pictures is None else pictures)
    return SeededGraph(graph, memory)


class SeededGraph:
    def __init__(self, graph, memory):
        self.graph = graph
        self.memory = memory

    async def ainvoke(self, turn: dict, config: dict | None = None) -> dict:
        if turn.get("always"):
            self.memory.seed(turn["always"])
        return await self.graph.ainvoke(turn, config=config)

    async def astream(self, turn: dict, config: dict | None = None, **kwargs):
        if turn.get("always"):
            self.memory.seed(turn["always"])
        async for chunk in self.graph.astream(turn, config=config, **kwargs):
            yield chunk
