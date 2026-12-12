"""Spec 006: the graph takes the right path for each kind. The model is fake."""

import json

import anyio

from fakes import FakeModel, FakeTools, graph_for

SHOWN = [
    {"recipe_id": 4280, "title": "Chicken Cacciatore", "position": 1, "message_id": 2},
    {"recipe_id": 121648, "title": "Simple Chicken Cacciatore", "position": 2, "message_id": 2},
    {"recipe_id": 384224, "title": "Carl'S Chicken Cacciatore", "position": 3, "message_id": 2},
]


def run(label: dict, message="hi", shown=(), history=(), always=None, this_meal=None):
    model, tools = FakeModel(label), FakeTools()
    turn = {"session_id": "s", "message": message, "history": list(history), "shown": list(shown),
            "latest_list": list(shown), "always": always or {}, "this_meal": this_meal or {}, "steps": []}
    result = anyio.run(graph_for(model, tools).ainvoke, turn)
    return result, model, tools


def step_names(result):
    return [s["name"] for s in result["steps"]]


def test_new_searches_with_the_english_words_and_shows_three_cards():
    label = {"kind": "new", "refers_to": [], "count": None, "search_words": "chicken cacciatore"}
    result, model, tools = run(label, message="Quiero un pollo cacciatore")
    assert step_names(result) == ["load person's memory", "read the message", "search recipes", "recipe agent", "estimate recipes", "write the reply", "save memory"]
    assert [c["position"] for c in result["cards"]] == [1, 2, 3]
    assert tools.searches == [
        {"query": "chicken cacciatore", "count": 20, "leave_out_ids": [], "must_have": [], "avoid": [],
         "title_lookup": False}
    ]


def test_refine_leaves_out_the_recipes_already_shown_and_uses_the_count():
    history = [{"role": "user", "content": "chicken cacciatore"}, {"role": "assistant", "content": "Here."}]
    label = {"kind": "refine", "refers_to": [], "count": 2, "search_words": "chicken cacciatore"}
    result, _, tools = run(label, "give me 2 more", SHOWN, history)
    assert step_names(result) == ["load person's memory", "read the message", "search recipes", "recipe agent", "estimate recipes", "write the reply", "save memory"]
    assert tools.searches[0]["leave_out_ids"] == [4280, 121648, 384224]
    # The search brings 20, and the agent keeps the 2 asked for.
    assert tools.searches[0]["count"] == 20
    assert tools.searches[0]["query"] == "chicken cacciatore"
    assert [c["id"] for c in result["cards"]] == [7, 8]


def test_compare_does_not_search_or_call_a_tool():
    result, _, tools = run({"kind": "compare", "refers_to": [4280, 121648], "count": None}, "which is faster?", SHOWN)
    assert step_names(result) == ["load person's memory", "read the message", "compare", "write the reply", "save memory"]
    assert [r["id"] for r in result["compared"]] == [4280, 121648]
    assert tools.searches == [] and tools.gets == []


def test_compare_without_refers_to_uses_the_whole_latest_list():
    result, _, _ = run({"kind": "compare", "refers_to": [], "count": None}, "which one is best?", SHOWN)
    assert [r["id"] for r in result["compared"]] == [4280, 121648, 384224]


def reply_data(model):
    return json.loads(model.calls[-1]["messages"][0]["content"].split("DATA:\n", 1)[1])


def test_compare_sends_the_persons_rules_so_the_reply_knows_what_best_means():
    always = {"avoid": ["peanuts"], "diets": ["vegetarian"], "prefer": ["spicy"]}
    this_meal = {"max_carbs_g": 20, "flags": ["low_carb"]}
    _, model, _ = run({"kind": "compare", "refers_to": [], "count": None}, "which one is best?", SHOWN,
                      always=always, this_meal=this_meal)
    assert reply_data(model)["the person's rules"] == [
        "No peanuts", "Vegetarian", "Prefer spicy", "Low carb · max 20 g carbs"]


def test_compare_without_rules_sends_no_rules():
    _, model, _ = run({"kind": "compare", "refers_to": [], "count": None}, "which one is best?", SHOWN)
    data = reply_data(model)
    assert "the person's rules" not in data
    assert [r["position on screen"] for r in data["recipes"]] == [1, 2, 3]


def test_confirm_opens_the_recipe_and_does_not_search():
    result, _, tools = run({"kind": "confirm", "refers_to": [121648], "count": None}, "the second one", SHOWN)
    assert step_names(result) == ["load person's memory", "read the message", "get recipes", "estimate recipes", "describe the dish", "make the picture", "write the reply", "save memory"]
    assert result["recipe"]["notes"] == ["Can also use thighs."]
    assert tools.searches == [] and tools.gets == [[121648]]


def test_other_goes_straight_to_the_reply():
    result, _, tools = run({"kind": "other", "refers_to": [], "count": None}, "what's the weather?")
    assert step_names(result) == ["load person's memory", "read the message", "write the reply", "save memory"]
    assert tools.searches == [] and tools.gets == []


def test_an_id_that_was_never_shown_is_dropped():
    result, _, tools = run({"kind": "confirm", "refers_to": [999], "count": None}, "number 999", SHOWN)
    assert result["refers_to"] == []
    assert result["recipe"] is None and tools.gets == []


def test_an_unknown_kind_becomes_other():
    result, _, _ = run({"kind": "dance", "refers_to": [], "count": None})
    assert result["kind"] == "other"


def test_reading_uses_temperature_0_and_the_reply_0_5():
    _, model, _ = run({"kind": "other", "refers_to": [], "count": None})
    assert [c["temperature"] for c in model.calls] == [0, 0.5]


def test_every_step_has_a_kind_a_latency_and_tokens():
    result, _, _ = run({"kind": "new", "refers_to": [], "count": None})
    assert [s["kind"] for s in result["steps"]] == ["function", "model call", "MCP tool", "agent", "API tool", "model call", "function"]
    assert all(s["latency_ms"] >= 0 for s in result["steps"])
    assert [s["tokens"] for s in result["steps"]] == [0, 100, 0, 60, 80, 50, 0]
