"""Spec 008: diets, group names, and the other names of one food."""

import json

from common.ingredients import found_in, recipe_text
from rules import avoid_list, left_out_of_request, merge_always, new_avoids, next_this_meal
from test_graph import run


def shown_to(always: dict, *ingredient_lines: str, this_meal: dict | None = None) -> bool:
    """Would the avoid filter (spec 004) let a recipe with these ingredient lines through?"""
    return not found_in(avoid_list(always, this_meal or {}), recipe_text([], ingredient_lines))


# --- diets ---


def test_a_vegetarian_never_gets_bacon_chicken_broth_or_shrimp():
    vegetarian = {"diet": "vegetarian"}
    assert not shown_to(vegetarian, "4 slices bacon")
    assert not shown_to(vegetarian, "2 c. chicken broth")
    assert not shown_to(vegetarian, "1 lb. shrimp, peeled")
    assert shown_to(vegetarian, "2 c. cooked rice", "1 onion")


def test_a_vegetarian_never_gets_game_birds_or_game_meat():
    # The regression run (spec 017) showed "Pheasant Nuggets" to a vegetarian.
    vegetarian = {"diet": "vegetarian"}
    assert not shown_to(vegetarian, "2 pheasants, cut in pieces")
    assert not shown_to(vegetarian, "1 lb. ground bison")
    assert not shown_to(vegetarian, "4 oz. pancetta, diced")
    assert shown_to(vegetarian, "4 oz. goat cheese", "1 c. mushrooms")


def test_a_vegan_never_gets_cheese_or_egg():
    vegan = {"diet": "vegan"}
    assert not shown_to(vegan, "1 c. grated cheddar cheese")
    assert not shown_to(vegan, "2 eggs")
    assert not shown_to(vegan, "2 Tbsp. honey")
    assert not shown_to(vegan, "3/4 c. Romano, grated")  # a cheese without the word "cheese"


def test_gluten_free_never_gets_flour():
    assert not shown_to({"diet": "gluten-free"}, "2 c. all-purpose flour")
    assert not shown_to({"diet": "gluten-free"}, "3 Tbsp. soy sauce")


def test_a_diet_for_this_meal_works_too():
    assert not shown_to({}, "1 lb. ground beef", this_meal={"diet": "vegetarian"})


def test_a_diet_that_is_not_on_my_list_is_not_kept():
    # For keto, the model writes the avoid words itself.
    assert merge_always({}, {"diet": "keto"})["diets"] == []


# --- group names ---


def test_seafood_leaves_out_shrimp_crab_and_salmon():
    seafood = {"avoid": ["seafood"]}
    for line in ("1 lb. shrimp", "1 can crab meat", "2 salmon fillets", "1 tsp. Worcestershire sauce"):
        assert not shown_to(seafood, line), line
    assert shown_to(seafood, "2 chicken breasts")


def test_nuts_leaves_out_pecans_and_almonds():
    assert not shown_to({"avoid": ["nuts"]}, "1 c. chopped pecans")
    assert not shown_to({"avoid": ["nuts"]}, "1/2 c. sliced almonds")


def test_shrimp_alone_does_not_grow_into_its_group():
    assert shown_to({"avoid": ["shrimp"]}, "2 salmon fillets")
    assert shown_to({"avoid": ["shrimp"]}, "1 can crab meat")


# --- other names ---


def test_the_other_names_of_shrimp_leave_out_prawns():
    shrimp = {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn", "scampi"]}}
    assert not shown_to(shrimp, "1 lb. prawns")
    assert not shown_to(shrimp, "scampi sauce")


def test_a_group_name_gets_no_other_names_from_the_model():
    always = merge_always({}, {"avoid": ["seafood"], "other_names": {"seafood": ["fish"]}})
    assert always["other_names"] == {}


def test_a_later_message_uses_the_saved_names_not_new_ones():
    saved = {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn", "scampi"]}}
    later = merge_always(saved, {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn"]}})
    assert later["other_names"] == {"shrimp": ["prawn", "scampi"]}

    meal = {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn", "scampi"]}}
    refined = next_this_meal("refine", meal, {"avoid": ["shrimp"], "other_names": {"shrimp": ["langostino"]}}, [], [])
    assert refined["other_names"] == {"shrimp": ["prawn", "scampi"]}


# --- the reply of a new avoid ---


def test_a_new_avoid_lists_every_word_the_model_wrote():
    after = {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn", "scampi"]}}
    assert new_avoids({}, {}, after, {}) == {"words": ["shrimp", "prawn", "scampi"]}


def test_a_new_group_name_or_diet_names_the_groups():
    assert new_avoids({}, {}, {"avoid": ["seafood"]}, {}) == {"groups": ["fish", "shellfish"]}
    assert new_avoids({}, {}, {"diet": "vegetarian"}, {}) == {"groups": ["meat", "poultry", "fish", "shellfish"]}


def test_an_avoid_said_before_is_not_new():
    before = {"avoid": ["peanuts"]}
    assert new_avoids(before, {}, {"avoid": ["peanuts"]}, {}) == {}


def test_the_reply_gets_the_new_avoids():
    label = {"kind": "other", "always": {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn", "scampi"]}},
             "this_meal": {}}
    result, model, _ = run(label, "I'm allergic to shrimp")
    assert result["new_avoids"] == {"words": ["shrimp", "prawn", "scampi"]}
    assert '"new things to avoid"' in model.calls[1]["messages"][0]["content"]


def test_the_reply_gets_the_diet_apart_from_the_avoided_foods():
    from fakes import FakeModel, FakeTools, graph_for
    import anyio
    import json

    label = {"kind": "new", "search_words": "dinner", "always": {"diet": "vegetarian", "avoid": ["peanuts"]}}
    model = FakeModel(label)
    turn = {"session_id": "s", "message": "I'm vegetarian and allergic to peanuts", "history": [], "shown": [],
            "latest_list": [], "always": {}, "this_meal": {}, "steps": []}
    anyio.run(graph_for(model, FakeTools()).ainvoke, turn)
    data = json.loads(model.calls[-1]["messages"][0]["content"].split("DATA:\n", 1)[1])
    assert data["the search left out recipes with"] == ["peanuts"]
    assert data["every suggestion fits the diet"] == ["vegetarian"]


VEGETARIAN = {"prefer": [], "avoid": [], "other_names": {}, "diets": ["vegetarian"]}


def test_a_request_for_chicken_names_chicken_and_the_vegetarian_diet():
    assert left_out_of_request(VEGETARIAN, {}, ["chicken milanesa", ""]) == [
        {"food": "chicken", "rule": "vegetarian diet"}]


def test_a_left_out_food_counts_only_as_a_whole_word_with_its_plural():
    vegan = {"diets": ["vegan"]}
    assert left_out_of_request(VEGETARIAN, {}, ["graham crackers pie"]) == []
    assert left_out_of_request(vegan, {}, ["eggplant curry"]) == []
    assert left_out_of_request(vegan, {}, ["scrambled eggs"]) == [{"food": "egg", "rule": "vegan diet"}]
    assert left_out_of_request({"avoid": ["berries"]}, {}, ["strawberries"]) == []
    assert left_out_of_request({"avoid": ["berry"]}, {}, ["mixed berries tart"]) == [{"food": "berry", "rule": "avoid berry"}]


def test_an_avoid_of_this_meal_and_a_group_name_are_named_too():
    meal = {"avoid": ["seafood"]}
    assert left_out_of_request({}, meal, ["shrimp pasta"]) == [{"food": "shrimp", "rule": "avoid seafood"}]
    assert left_out_of_request({}, {"avoid": ["mushrooms"]}, ["", "mushrooms"]) == [
        {"food": "mushrooms", "rule": "avoid mushrooms"}]


def test_nothing_is_named_when_the_request_has_no_left_out_food():
    assert left_out_of_request(VEGETARIAN, {}, ["vegetarian lasagna"]) == []
    assert left_out_of_request({}, {}, ["chicken milanesa"]) == []


def test_the_reply_gets_the_food_the_diet_left_out():
    label = {"kind": "new", "refers_to": [], "count": None, "search_words": "chicken milanesa", "dish_name": "",
             "always": {}, "this_meal": {}}
    result, model, _ = run(label, "give me a recipe of chicken milanesa", always=VEGETARIAN)
    data = json.loads(model.calls[-1]["messages"][0]["content"].split("DATA:\n", 1)[1])
    assert data["the request has foods the rules leave out"] == [{"food": "chicken", "rule": "vegetarian diet"}]
