"""A fake chat model and fake recipe tools. No real model or MCP server is called."""

import json
from itertools import count

import prompts
from llm import Answer, ToolAnswer, ToolCall

RECIPES = {
    4280: {"id": 4280, "title": "Chicken Cacciatore", "ingredients": ["1 chicken"], "steps": ["Cook."], "notes": []},
    121648: {"id": 121648, "title": "Simple Chicken Cacciatore", "ingredients": ["2 chicken breasts"],
             "steps": ["Season.", "Bake."], "notes": ["Can also use thighs."]},
    384224: {"id": 384224, "title": "Carl'S Chicken Cacciatore", "ingredients": ["1 chicken"], "steps": ["Stew."], "notes": []},
    7: {"id": 7, "title": "Lemon Chicken", "ingredients": ["1 lemon"], "steps": ["Roast."], "notes": []},
    8: {"id": 8, "title": "Rice Chicken", "ingredients": ["1 c. rice"], "steps": ["Boil."], "notes": []},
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


class FakeModel:
    """Labels each message with the next answer from the list, and writes a fixed reply.

    Estimate calls answer from ESTIMATES. Agent calls play the next step of `agent`: a list of
    tool calls as (name, arguments), or a final answer as a dict.
    """

    def __init__(self, *labels: dict, agent=(), estimates=None):
        self.labels = list(labels)
        self.agent_steps = list(agent)
        self.estimates = ESTIMATES if estimates is None else estimates
        self.calls = []
        self.estimate_calls = []
        self.agent_calls = []
        self._ids = count(1)

    async def complete(self, messages, temperature, json_mode=False, **kwargs):
        json_mode = json_mode or kwargs.get("json", False)
        if messages[0]["content"] == prompts.ESTIMATE:
            ids = [r["id"] for r in json.loads(messages[1]["content"])["recipes"]]
            self.estimate_calls.append(ids)
            rows = [{"id": i, **self.estimates[i]} for i in ids if i in self.estimates]
            return Answer(json.dumps({"recipes": rows}), tokens=80, model="fake")
        self.calls.append({"messages": messages, "temperature": temperature, "json": json_mode})
        if json_mode:
            return Answer(json.dumps(self.labels.pop(0)), tokens=100, model="fake")
        return Answer("Here you go.", tokens=50, model="fake")

    async def complete_with_tools(self, messages, tools, temperature):
        self.agent_calls.append([dict(m) for m in messages])
        step = self.agent_steps.pop(0)
        if isinstance(step, dict):
            return ToolAnswer(json.dumps(step), [], tokens=60, model="fake")
        calls = [ToolCall(f"call_{next(self._ids)}", name, json.dumps(args)) for name, args in step]
        return ToolAnswer("", calls, tokens=60, model="fake")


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


def graph_for(model, tools, saved: dict | None = None):
    """The graph with the estimate table in memory. `saved` holds rows that already exist."""
    from estimates import Estimator, MemoryEstimates
    from graph import build_graph

    return build_graph(model, tools, Estimator(model, tools, MemoryEstimates(saved)))
