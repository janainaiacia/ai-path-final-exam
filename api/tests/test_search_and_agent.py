"""Spec 009: the first search, the "good enough" check, and the recipe agent. The model is fake."""

import json

import anyio

import prompts
from fakes import ESTIMATES, FakeModel, FakeTools, estimate, graph_for

SHOWN = [
    {"recipe_id": 4280, "title": "Chicken Cacciatore", "position": 1, "message_id": 2},
    {"recipe_id": 121648, "title": "Simple Chicken Cacciatore", "position": 2, "message_id": 2},
    {"recipe_id": 384224, "title": "Carl'S Chicken Cacciatore", "position": 3, "message_id": 2},
]


def meal(**rules):
    return {"must_have": [], "prefer": [], "avoid": [], "diet": None, "max_minutes": None, "max_carbs_g": None,
            "flags": [], **rules}


def run(label, message="hi", agent=(), tools=None, shown=(), history=(), always=None, this_meal=None, saved=None):
    model, tools = FakeModel(label, agent=agent), tools or FakeTools()
    turn = {"session_id": "s", "message": message, "history": list(history), "shown": list(shown),
            "latest_list": list(shown), "always": always or {}, "this_meal": this_meal or {}, "steps": []}
    return anyio.run(graph_for(model, tools, saved).ainvoke, turn), model, tools


def names(result):
    return [s["name"] for s in result["steps"]]


def reply_data(model) -> dict:
    system = model.calls[-1]["messages"][0]["content"]
    return json.loads(system.split("DATA:\n", 1)[1])


# The first search


def test_the_prefer_words_go_at_the_end_of_the_search_words():
    label = {"kind": "new", "search_words": "chicken dinner", "this_meal": meal(prefer=["lemon"])}
    _, _, tools = run(label, always={"prefer": ["spicy"]})
    assert tools.searches[0]["query"] == "chicken dinner spicy lemon"


def test_a_named_dish_gets_no_prefer_words_so_the_title_lookup_still_works():
    label = {"kind": "new", "search_words": "chicken cacciatore", "dish_name": "chicken cacciatore"}
    _, _, tools = run(label, always={"prefer": ["spicy"]})
    assert tools.searches[0]["query"] == "chicken cacciatore"


def test_without_a_rule_the_search_brings_20_and_the_agent_chooses():
    result, model, tools = run({"kind": "new", "search_words": "chicken"})
    assert tools.searches[0]["count"] == 20
    assert len(model.agent_calls) == 1 and model.estimate_calls == [[4280, 121648, 384224]]
    assert names(result) == ["load person's memory", "read the message", "search recipes", "recipe agent", "estimate recipes",
                             "write the reply", "save memory"]
    assert all(c["estimate"] for c in result["cards"])


def test_a_named_number_of_recipes_is_the_number_the_agent_keeps():
    result, _, tools = run({"kind": "new", "search_words": "chicken", "count": 2})
    assert tools.searches[0]["count"] == 20 and len(result["cards"]) == 2


def test_a_time_rule_estimates_the_20_right_away_and_the_agent_sees_which_pass():
    # Under 60 minutes: 4280 (60), 121648 (45), 7 (25), and 8 (35) pass. 384224 (90) does not.
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(max_minutes=60)}
    result, model, tools = run(label)
    assert tools.searches[0]["count"] == 20
    assert model.estimate_calls == [[4280, 121648, 384224, 7, 8]]
    opening = json.loads(model.agent_calls[0][1]["content"])
    assert [c["meets the rules"] for c in opening["candidates"]] == [True, True, False, True, True]
    assert opening["what the code noticed about the first search"] == ["nothing"]
    assert [c["id"] for c in result["cards"]] == [4280, 121648, 7]
    # The estimate node has nothing left to do, so it makes no new step.
    assert names(result) == ["load person's memory", "read the message", "search recipes", "estimate recipes", "recipe agent",
                             "write the reply", "save memory"]


def test_a_search_brings_20_or_more_when_the_person_asks_for_more():
    import agent

    assert agent.search_size(3) == 20 and agent.search_size(25) == 25


def test_quick_means_30_minutes_and_the_agent_is_told_too_few_recipes_pass():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    result, model, _ = run(label, agent=[{"keep": [7]}])
    assert result["limits"] == {"time": 30, "carbs": None}
    assert result["reasons"] == ["only 1 recipes meet the rules, and 3 are needed"]
    assert len(model.agent_calls) == 1
    assert [c["id"] for c in result["cards"]] == [7]


def test_nothing_close_starts_the_agent():
    tools = FakeTools(far={4280, 121648, 384224, 7, 8})
    result, _, _ = run({"kind": "new", "search_words": "durian soup"}, agent=[{"keep": [4280]}], tools=tools)
    assert result["reasons"] == ["no recipe is close to the search words"]


def test_faster_must_beat_the_recipe_it_refers_to():
    # The person means the 45-minute Simple Chicken Cacciatore, so the limit is 44 minutes.
    label = {"kind": "refine", "search_words": "chicken", "refers_to": [121648],
             "this_meal": meal(flags=["faster"])}
    result, _, _ = run(label, shown=SHOWN, agent=[{"keep": [7, 8]}],
                       saved={i: ESTIMATES[i] for i in (4280, 121648, 384224)})
    assert result["limits"]["time"] == 44
    assert [c["id"] for c in result["cards"]] == [7, 8]


def test_after_faster_the_fastest_recipe_comes_first_whatever_the_agent_order():
    label = {"kind": "refine", "search_words": "chicken", "refers_to": [121648],
             "this_meal": meal(flags=["faster"])}
    # The agent keeps 8 (35 minutes) before 7 (25 minutes).
    result, _, _ = run(label, shown=SHOWN, agent=[{"keep": [8, 7]}],
                       saved={i: ESTIMATES[i] for i in (4280, 121648, 384224)})
    assert result["newest_rules"] == ["time"]
    assert [(c["position"], c["id"]) for c in result["cards"]] == [(1, 7), (2, 8)]


def test_on_a_new_message_the_agent_order_stays():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(max_minutes=60)}
    result, _, _ = run(label, agent=[{"keep": [121648, 7, 4280]}])
    assert [c["id"] for c in result["cards"]] == [121648, 7, 4280]


def test_the_order_by_the_newest_rule_keeps_ties_and_puts_no_estimate_last():
    from rules import order_by_newest

    a, b, c, d = ({"id": 1, "estimate": estimate(30, 9)}, {"id": 2, "estimate": None},
                  {"id": 3, "estimate": estimate(20, 5)}, {"id": 4, "estimate": estimate(30, 1)})
    assert [r["id"] for r in order_by_newest([a, b, c, d], ["time"])] == [3, 1, 4, 2]
    assert [r["id"] for r in order_by_newest([a, b, c, d], ["carbs"])] == [4, 3, 1, 2]
    assert order_by_newest([a, b], []) == [a, b]


def test_a_recipe_with_no_estimate_never_passes_a_rule():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(max_minutes=100)}
    model = FakeModel(label, agent=[{"keep": [4280, 7]}], estimates={7: ESTIMATES[7]})
    turn = {"session_id": "s", "message": "hi", "history": [], "shown": [], "latest_list": [], "always": {},
            "this_meal": {}, "steps": []}
    result = anyio.run(graph_for(model, FakeTools()).ainvoke, turn)
    # Only 7 has an estimate, so the agent runs, and 4280 is dropped even though the agent kept it.
    assert [c["id"] for c in result["cards"]] == [7]


# The recipe agent


def test_the_agent_searches_again_and_the_code_adds_the_safety_rules():
    tools = FakeTools(results={"chicken spicy": [384224], "lemon chicken spicy": [7, 8, 4280]})
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(avoid=["mushrooms"], flags=["quick"])}
    agent = [[("search_recipes", {"search_words": "lemon chicken"})], {"keep": [7], "relax": []}]
    result, model, _ = run(label, agent=agent, tools=tools, always={"prefer": ["spicy"], "avoid": ["peanuts"]})

    first, again = tools.searches
    assert first["query"] == "chicken spicy"
    # The prefer words are added again, the avoid list is the same, and the recipes already seen are left out.
    assert again["query"] == "lemon chicken spicy"
    assert again["avoid"] == first["avoid"] == ["peanuts", "mushrooms"]
    assert again["leave_out_ids"] == [384224] and again["title_lookup"] is False
    assert result["agent_searches"] == ["lemon chicken"]
    assert [c["id"] for c in result["cards"]] == [7]
    assert names(result) == ["load person's memory", "read the message", "search recipes", "estimate recipes", "recipe agent",
                             "agent: search recipes", "agent: estimate recipes", "recipe agent", "write the reply", "save memory"]
    assert [s["kind"] for s in result["steps"] if s["name"] == "recipe agent"] == ["agent", "agent"]


def test_the_agent_loop_is_a_graph_that_the_trace_can_draw():
    """recipe agent -> think -> use the tools -> think -> choose: nodes of the orchestrator, so the trace draws the loop."""
    from langchain_core.callbacks import BaseCallbackHandler

    class NodeNames(BaseCallbackHandler):
        run_inline = True

        def __init__(self):
            self.names = []

        def on_chain_start(self, serialized, inputs, *, name=None, **kwargs):
            self.names.append(name)

    handler = NodeNames()
    tools = FakeTools(results={"lemon chicken": [7, 8, 4280]})
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    agent = [[("search_recipes", {"search_words": "lemon chicken"})], {"keep": [7]}]
    model = FakeModel(label, agent=agent)
    turn = {"session_id": "s", "message": "hi", "history": [], "shown": [], "latest_list": [], "always": {},
            "this_meal": {}, "steps": []}
    result = anyio.run(lambda: graph_for(model, tools).ainvoke(turn, config={"callbacks": [handler]}))
    loop = [n for n in handler.names if n in ("recipe agent", "use the tools", "choose")]
    assert loop == ["recipe agent", "use the tools", "recipe agent", "choose"]
    # The orchestrator graph has a name, so Langfuse shows "orchestrator" and not "LangGraph".
    assert handler.names[0] == "orchestrator"
    assert [c["id"] for c in result["cards"]] == [7]


def test_the_agent_gets_the_request_and_the_candidates_but_not_the_chat_history():
    history = [{"role": "user", "content": "SECRET OLD MESSAGE"}, {"role": "assistant", "content": "Here."}]
    label = {"kind": "refine", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    _, model, _ = run(label, history=history, shown=SHOWN, agent=[{"keep": [7]}])
    sent = json.dumps(model.agent_calls[0])
    assert "SECRET OLD MESSAGE" not in sent
    request = json.loads(model.agent_calls[0][1]["content"])
    assert request["request"]["rules"] == {"time": "at most 30 minutes in total"}
    assert request["request"]["newest rule"] == ["time"]
    assert {c["id"] for c in request["candidates"]} == {7, 8}


def test_the_agent_has_only_three_tools():
    assert [t["function"]["name"] for t in prompts.AGENT_TOOLS] == ["search_recipes", "get_recipes", "estimate_recipes"]


def test_the_agent_can_search_at_most_3_times():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    search = [("search_recipes", {"search_words": "x"})]
    result, model, tools = run(label, agent=[search, search, search, search, {"keep": [7]}])
    assert len(tools.searches) == 1 + 3
    last_tool_answer = json.loads(model.agent_calls[-1][-1]["content"])
    assert "No searches left" in last_tool_answer["error"]


def test_the_agent_stops_after_6_model_calls_and_the_code_uses_what_it_has():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    look = [("get_recipes", {"ids": [7]})]
    result, model, _ = run(label, agent=[look] * 10)
    assert len(model.agent_calls) == 6
    # The code takes the candidates that pass the rules.
    assert [c["id"] for c in result["cards"]] == [7]


def test_the_agent_can_relax_a_time_rule_but_the_code_checks_the_other_rules():
    # Low carb and under 20 minutes: no recipe fits. The agent relaxes the time rule.
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(max_minutes=20, flags=["low_carb"])}
    result, model, _ = run(label, agent=[{"keep": [7, 8, 121648], "relax": ["time"]}])
    # 8 has 50 g of carbs, so it still fails the carbs rule, which was not relaxed.
    assert [c["id"] for c in result["cards"]] == [7, 121648]
    assert result["relaxed"] == ["time"]
    assert reply_data(model)["relaxed rules"] == ["at most 20 minutes in total"]


def test_the_avoid_list_cannot_be_relaxed():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    result, _, _ = run(label, agent=[{"keep": [7], "relax": ["avoid", "diet"]}])
    assert result["relaxed"] == []


def test_a_kept_id_that_the_agent_never_saw_is_dropped():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(flags=["quick"])}
    result, _, _ = run(label, agent=[{"keep": [999, 7]}])
    assert [c["id"] for c in result["cards"]] == [7]


def test_when_nothing_is_close_the_reply_says_the_dish_is_not_in_the_collection():
    tools = FakeTools(far={4280, 121648, 384224, 7, 8})
    _, model, _ = run({"kind": "new", "search_words": "durian soup"}, agent=[{"keep": [7]}], tools=tools)
    assert reply_data(model)["not in the collection"] is True


# The reply and the compare step


def test_the_reply_gets_the_estimates_of_the_cards():
    _, model, _ = run({"kind": "new", "search_words": "chicken"})
    first = reply_data(model)["suggestions"][0]
    assert first == {"id": 4280, "title": "Chicken Cacciatore",
                     "estimate": {"total minutes": 60, "carbs g per serving": 10, "calories per serving": 400}}


def test_compare_uses_the_saved_split_or_says_there_is_only_the_total():
    saved = {4280: ESTIMATES[4280], 384224: ESTIMATES[384224]}
    _, model, _ = run({"kind": "compare", "refers_to": [4280, 384224, 121648]}, shown=SHOWN, saved=saved)
    recipes = reply_data(model)["recipes"]
    assert [r["position on screen"] for r in recipes] == [1, 3, 2]
    assert recipes[0]["estimate"]["prep minutes"] == 15 and recipes[0]["estimate"]["cook minutes"] == 40
    assert recipes[1]["estimate"]["prep and cook minutes"] == "not split, only the total"
    # A compare turn makes no model call to estimate: 121648 has no row, so it has no numbers.
    assert recipes[2]["estimate"] == "not available"
    assert model.estimate_calls == []


def test_confirm_estimates_the_recipe_first_when_it_has_no_row():
    result, model, _ = run({"kind": "confirm", "refers_to": [4280]}, shown=SHOWN)
    assert result["recipe"]["estimate"] == ESTIMATES[4280]
    assert model.estimate_calls == [[4280]]


def test_rules_text_uses_the_numbers():
    label = {"kind": "new", "search_words": "chicken", "this_meal": meal(max_minutes=60, max_carbs_g=15)}
    _, model, _ = run(label)
    assert reply_data(model)["rules"] == ["at most 60 minutes in total", "at most 15 g of carbs in one serving"]


def test_an_estimate_helper_matches_the_table_columns():
    assert set(estimate(1, 1)) == {"total_minutes", "prep_minutes", "cook_minutes", "servings", "calories",
                                    "carbs_g", "protein_g", "fat_g"}
