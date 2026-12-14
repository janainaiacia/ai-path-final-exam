"""Spec 007: the code part of reading the message. The model is fake."""

from rules import avoid_list, merge_always, next_this_meal
from test_graph import SHOWN, run

EMPTY_MEAL = {"must_have": [], "prefer": [], "avoid": [], "diet": None, "max_minutes": None, "max_carbs_g": None, "flags": []}


def meal(**changes):
    return {**EMPTY_MEAL, **changes}


# --- ids and confirm ---


def test_a_confirm_with_no_recipe_asks_which_one():
    result, _, tools = run({"kind": "confirm", "refers_to": []}, "I'll take it", SHOWN)
    assert result["recipe"] is None and tools.gets == []
    assert result["options"] == ["Chicken Cacciatore", "Simple Chicken Cacciatore", "Carl'S Chicken Cacciatore"]


def test_a_confirm_with_two_recipes_asks_which_one():
    result, _, tools = run({"kind": "confirm", "refers_to": [4280, 384224]}, "I like both", SHOWN)
    assert result["recipe"] is None and tools.gets == []
    assert result["options"] == ["Chicken Cacciatore", "Carl'S Chicken Cacciatore"]


def test_a_confirm_with_no_recipe_gets_a_question_from_the_code_not_from_the_model():
    # A model once wrote "Great choice, it is shown below" when nothing was picked. The code asks instead.
    result, model, _ = run({"kind": "confirm", "refers_to": [4280, 384224]}, "I like both", SHOWN)
    assert result["reply"] == "Which one do you want? Chicken Cacciatore, Carl'S Chicken Cacciatore"
    assert result["quick_replies"] == ["Chicken Cacciatore", "Carl'S Chicken Cacciatore"]
    assert "write the reply" not in model.names


def test_a_confirm_with_one_recipe_opens_it():
    result, _, tools = run({"kind": "confirm", "refers_to": [384224]}, "the third one", SHOWN)
    assert result["recipe"]["id"] == 384224 and tools.gets == [[384224]]


# --- word flags ---


def test_low_carb_becomes_20_grams_and_quick_becomes_30_minutes():
    rules = next_this_meal("new", {}, meal(flags=["low_carb", "quick"]), [], [])
    assert rules["max_carbs_g"] == 20 and rules["max_minutes"] == 30


def test_a_stricter_number_from_the_person_is_kept():
    rules = next_this_meal("new", {}, meal(max_minutes=15, flags=["quick"]), [], [])
    assert rules["max_minutes"] == 15


def test_faster_keeps_the_recipes_to_beat():
    assert next_this_meal("refine", {}, meal(flags=["faster"]), [121648], [1, 2, 3])["beat_ids"] == [121648]
    assert next_this_meal("refine", {}, meal(flags=["faster"]), [], [1, 2, 3])["beat_ids"] == [1, 2, 3]


def test_an_unknown_flag_is_dropped():
    assert next_this_meal("new", {}, meal(flags=["spicy", "quick"]), [], [])["flags"] == ["quick"]


# --- rules across messages ---


def test_a_refine_takes_the_full_new_list_so_a_rule_can_be_removed():
    saved = meal(avoid=["mushrooms"], flags=["low_carb"], max_carbs_g=20)
    from_model = meal(flags=["low_carb", "faster"])  # "actually, mushrooms are fine, and faster"
    rules = next_this_meal("refine", saved, from_model, [], [7])
    assert rules["avoid"] == [] and rules["flags"] == ["low_carb", "faster"] and rules["max_carbs_g"] == 20


def test_a_new_message_starts_the_rules_of_this_meal_again():
    saved = meal(avoid=["mushrooms"], must_have=["chicken"])
    rules = next_this_meal("new", saved, meal(must_have=["beef"]), [], [])
    assert rules["must_have"] == ["beef"] and rules["avoid"] == []


def test_compare_confirm_and_other_do_not_change_the_meal():
    saved = meal(avoid=["mushrooms"], flags=["faster"], beat_ids=[7])
    for kind in ("compare", "confirm", "other"):
        rules = next_this_meal(kind, saved, meal(), [], [])
        assert rules["avoid"] == ["mushrooms"] and rules["beat_ids"] == [7]


def test_the_model_cannot_remove_a_rule_for_always():
    saved = {"prefer": ["spicy"], "avoid": ["peanuts"], "diet": "vegetarian"}
    merged = merge_always(saved, {"prefer": [], "avoid": ["Pork"], "diet": None})
    assert merged == {"prefer": ["spicy"], "avoid": ["peanuts", "pork"], "other_names": {}, "diets": ["vegetarian"]}


def test_the_search_gets_the_avoids_for_always_and_for_this_meal():
    assert avoid_list({"avoid": ["peanuts"]}, meal(avoid=["mushrooms", "peanuts"])) == ["peanuts", "mushrooms"]


# --- through the graph ---


def test_the_search_gets_must_haves_and_the_joined_avoid_list():
    label = {"kind": "new", "search_words": "chicken dinner",
             "always": {"avoid": []}, "this_meal": meal(must_have=["chicken"], avoid=["mushrooms"])}
    _, _, tools = run(label, "algo con pollo, sin champiñones", always={"avoid": ["peanuts"]})
    assert tools.searches[0]["must_have"] == ["chicken"]
    assert tools.searches[0]["avoid"] == ["peanuts", "mushrooms"]


def test_an_allergy_in_an_other_message_is_still_kept():
    label = {"kind": "other", "always": {"avoid": ["peanuts"]}, "this_meal": meal()}
    result, _, _ = run(label, "by the way, I'm allergic to peanuts")
    assert result["always"]["avoid"] == ["peanuts"]


def test_a_named_recipe_with_an_avoided_ingredient_is_shown_to_the_reply_with_the_warning():
    class ToolsWithAvoided:
        searches, gets = [], []

        async def search(self, query, count, leave_out_ids, must_have=(), avoid=(), title_lookup=True):
            return [{"id": 4280, "title": "Chicken Cacciatore", "score": 0.9, "close": True, "avoided": ["mushrooms"]},
                    {"id": 7, "title": "Lemon Chicken", "score": 0.6, "close": True, "avoided": []},
                    {"id": 8, "title": "Rice Chicken", "score": 0.5, "close": True, "avoided": []}]

        async def get(self, ids):
            from fakes import RECIPES
            return [RECIPES[i] for i in ids]

    from fakes import FakeModel, graph_for
    import anyio

    model = FakeModel({"kind": "new", "search_words": "chicken cacciatore", "this_meal": meal(avoid=["mushrooms"])})
    turn = {"session_id": "s", "message": "chicken cacciatore", "history": [], "shown": [], "latest_list": [],
            "always": {}, "this_meal": {}, "steps": []}
    anyio.run(graph_for(model, ToolsWithAvoided()).ainvoke, turn)
    reply_prompt = model.calls[1]["messages"][0]["content"]
    assert '"has avoided ingredients"' in reply_prompt and "mushrooms" in reply_prompt


def test_the_title_lookup_runs_only_when_the_person_named_a_dish():
    described = {"kind": "new", "search_words": "chicken", "dish_name": ""}
    _, _, tools = run(described, "something with chicken and no mushrooms")
    assert tools.searches[0]["title_lookup"] is False and tools.searches[0]["query"] == "chicken"

    named = {"kind": "new", "search_words": "chicken cacciatore dinner", "dish_name": "chicken cacciatore"}
    _, _, tools = run(named, "Quiero el Pollo Cacciatore")
    assert tools.searches[0]["title_lookup"] is True and tools.searches[0]["query"] == "chicken cacciatore"
