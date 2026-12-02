"""A fake chat model and fake recipe tools. No real model or MCP server is called."""

import json

from llm import Answer

RECIPES = {
    4280: {"id": 4280, "title": "Chicken Cacciatore", "ingredients": ["1 chicken"], "steps": ["Cook."], "notes": []},
    121648: {"id": 121648, "title": "Simple Chicken Cacciatore", "ingredients": ["2 chicken breasts"],
             "steps": ["Season.", "Bake."], "notes": ["Can also use thighs."]},
    384224: {"id": 384224, "title": "Carl'S Chicken Cacciatore", "ingredients": ["1 chicken"], "steps": ["Stew."], "notes": []},
    7: {"id": 7, "title": "Lemon Chicken", "ingredients": ["1 lemon"], "steps": ["Roast."], "notes": []},
    8: {"id": 8, "title": "Rice Chicken", "ingredients": ["1 c. rice"], "steps": ["Boil."], "notes": []},
}


class FakeModel:
    """Labels each message with the next answer from the list, and writes a fixed reply."""

    def __init__(self, *labels: dict):
        self.labels = list(labels)
        self.calls = []

    async def complete(self, messages, temperature, json_mode=False, **kwargs):
        json_mode = json_mode or kwargs.get("json", False)
        self.calls.append({"messages": messages, "temperature": temperature, "json": json_mode})
        if json_mode:
            return Answer(json.dumps(self.labels.pop(0)), tokens=100, model="fake")
        return Answer("Here you go.", tokens=50, model="fake")


class FakeTools:
    def __init__(self):
        self.searches = []
        self.gets = []

    async def search(self, query, count, leave_out_ids, must_have=(), avoid=(), title_lookup=True):
        self.searches.append({"query": query, "count": count, "leave_out_ids": list(leave_out_ids),
                              "must_have": list(must_have), "avoid": list(avoid), "title_lookup": title_lookup})
        found = [r for r in RECIPES.values() if r["id"] not in leave_out_ids][:count]
        return [{"id": r["id"], "title": r["title"]} for r in found]

    async def get(self, ids):
        self.gets.append(list(ids))
        return [RECIPES[i] for i in ids if i in RECIPES]
