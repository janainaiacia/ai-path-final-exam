"""Spec 012: long-term memory. The model is fake.

The graph tests keep memory in a list and run two chats on the same memory, the way a new
session sees what an earlier one saved. The API tests use the test database.
"""

from datetime import datetime, timedelta, timezone

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient

import prompts
from chat_api import create_app
from fakes import RECIPES, FakeImages, FakeModel, FakeTools, graph_for
from memory import InMemoryMemory, always_from, facts_from, summary
from rules import avoid_list, describe_meal

SHOWN = [
    {"recipe_id": 4280, "title": "Chicken Cacciatore", "position": 1, "message_id": 2},
    {"recipe_id": 121648, "title": "Pollo cacciatore sencillo", "position": 2, "message_id": 2},
]


def turn(message="hi", shown=(), this_meal=None, language=None, session="s", picked_id=None):
    return {"session_id": session, "message": message, "history": [], "shown": list(shown), "latest_list": list(shown),
            "this_meal": this_meal or {}, "language": language, "picked_id": picked_id, "steps": []}


def run(memory, label, model=None, tools=None, **kwargs):
    model = model or FakeModel(label)
    tools = tools or FakeTools()
    result = anyio.run(graph_for(model, tools, memory=memory).ainvoke, turn(**kwargs))
    return result, model, tools


def saved(memory, kind=None):
    """The saved facts. Without a kind, every fact but the language, which every turn saves."""
    return [(f["kind"], f["value"]) for f in memory.facts if f["kind"] == kind or (kind is None and f["kind"] != "language")]


# ---------- What is saved, and what is not ----------

def test_a_fact_for_always_is_saved_and_a_rule_of_this_meal_is_not():
    memory = InMemoryMemory()
    label = {"kind": "new", "search_words": "thai dinner", "language": "en",
             "always": {"avoid": ["peanuts"], "prefer": ["spicy"]},
             "this_meal": {"must_have": ["chicken"], "avoid": ["mushrooms"], "max_carbs_g": 60}}
    result, _, _ = run(memory, label, message="I'm allergic to peanuts and I love spicy food. Chicken tonight, no mushrooms.")
    assert sorted(saved(memory)) == [("avoid", "peanuts"), ("prefer", "spicy")]
    assert saved(memory, "language") == [("language", "en")]
    # The two new facts are marked as learned on this turn. The language is not a badge.
    learned = {f["id"]: f["value"] for f in memory.facts if f["id"] in result["learned"]}
    assert sorted(learned.values()) == ["peanuts", "spicy"]
    assert [s["name"] for s in result["steps"]][0] == "load person's memory"
    assert [s["name"] for s in result["steps"]][-1] == "save memory"


def test_a_new_chat_uses_the_saved_facts_without_asking_the_model_again():
    memory = InMemoryMemory()
    run(memory, {"kind": "other", "always": {"avoid": ["shrimp"], "other_names": {"shrimp": ["prawn", "scampi"]}}},
        message="I'm allergic to shrimp")
    # The next chat: the model says nothing about shrimp, and the search still avoids it, with the same names.
    result, model, tools = run(memory, {"kind": "new", "search_words": "pasta", "always": {}}, session="other chat")
    assert tools.searches[0]["avoid"] == ["shrimp", "prawn", "scampi"]
    assert result["learned"] == []
    read_call = model.calls[0]["messages"][1]["content"]
    assert '"avoid": ["shrimp"]' in read_call


def test_an_allergy_in_an_other_message_is_still_saved():
    memory = InMemoryMemory()
    run(memory, {"kind": "other", "always": {"avoid": ["mushrooms"]}}, message="Thanks! By the way, I'm allergic to mushrooms")
    assert saved(memory, "avoid") == [("avoid", "mushrooms")]


def test_give_me_more_adds_no_memory_row():
    memory = InMemoryMemory()
    run(memory, {"kind": "refine", "search_words": "pasta", "always": {}, "this_meal": {}}, message="give me more", shown=SHOWN)
    assert saved(memory) == [] and memory.picks == []


def test_the_same_fact_is_never_stored_twice():
    memory = InMemoryMemory()
    for _ in range(3):
        result, _, _ = run(memory, {"kind": "other", "always": {"avoid": ["Peanuts"]}}, message="I'm allergic to peanuts")
    assert saved(memory) == [("avoid", "peanuts")]
    assert result["learned"] == []


def test_a_known_diet_is_one_row_and_a_diet_i_do_not_know_is_one_avoid_row_per_word():
    memory = InMemoryMemory()
    run(memory, {"kind": "other", "always": {"diet": "vegetarian"}}, message="I'm vegetarian")
    run(memory, {"kind": "other", "always": {"diet": "keto", "avoid": ["sugar", "flour", "rice"]}}, message="I'm on keto")
    assert saved(memory) == [("diet", "vegetarian"), ("avoid", "sugar"), ("avoid", "flour"), ("avoid", "rice")]


def test_a_second_diet_is_added_and_does_not_replace_the_first():
    memory = InMemoryMemory()
    run(memory, {"kind": "other", "always": {"diet": "vegetarian"}}, message="I'm vegetarian")
    result, _, tools = run(memory, {"kind": "new", "search_words": "dinner", "always": {"diet": "gluten-free"}},
                           message="I'm celiac. A dinner, please.")
    assert saved(memory, "diet") == [("diet", "vegetarian"), ("diet", "gluten-free")]
    assert "chicken" in tools.searches[0]["avoid"] and "flour" in tools.searches[0]["avoid"]


def test_a_diet_or_a_group_is_saved_by_its_name_and_turned_into_words_every_time():
    always = always_from([{"kind": "avoid", "value": "seafood", "other_names": []},
                          {"kind": "diet", "value": "vegetarian", "other_names": []}])
    assert always["avoid"] == ["seafood"] and always["diets"] == ["vegetarian"]
    words = avoid_list(always, {})
    assert {"shrimp", "salmon", "prosciutto", "chicken"} <= set(words)


def test_the_rules_for_always_and_the_rows_are_the_same_both_ways():
    always = {"prefer": ["spicy"], "avoid": ["shrimp"], "other_names": {"shrimp": ["prawn"]}, "diets": ["vegan"]}
    facts = facts_from(always)
    assert [(f["kind"], f["value"]) for f in facts] == [("prefer", "spicy"), ("avoid", "shrimp"), ("diet", "vegan")]
    assert always_from(facts) == always


def test_the_saved_language_is_one_row_the_latest_one():
    memory = InMemoryMemory()
    run(memory, {"kind": "other", "language": "es"}, message="Hola, ¿qué tal? Busco una cena", language="es")
    run(memory, {"kind": "other", "language": "en"}, message="Hello there, I want a dinner", language="en", session="b")
    assert saved(memory, "language") == [("language", "en")]


# ---------- Picked dishes ----------

def test_a_pick_is_saved_in_episodic_memory_with_its_english_title_and_not_as_a_fact():
    memory = InMemoryMemory()
    replies = [{"message": "¡Listo!", "quick_replies": [], "recipe": {
        "title": "Pollo cacciatore sencillo", "ingredients": {"1": "2 pechugas de pollo"},
        "steps": {"1": "Sazonar.", "2": "Hornear."}, "notes": {"1": "También con muslos."}}}]
    model = FakeModel({"kind": "confirm", "refers_to": [121648], "language": "es"}, replies=replies)
    run(memory, None, model=model, message="la segunda", shown=SHOWN, language="es")
    assert [(p["recipe_id"], p["title"], p["session_id"]) for p in memory.picks] == [(121648, "Simple Chicken Cacciatore", "s")]
    assert saved(memory, "prefer") == []


def test_a_click_on_a_card_is_saved_as_a_pick_too():
    memory = InMemoryMemory()
    run(memory, None, model=FakeModel(), message="I'll take Chicken Cacciatore", shown=SHOWN, picked_id=4280)
    assert [p["recipe_id"] for p in memory.picks] == [4280]


def test_a_confirm_that_picked_nothing_saves_no_pick():
    memory = InMemoryMemory()
    run(memory, {"kind": "confirm", "refers_to": [4280, 121648]}, message="I like both", shown=SHOWN)
    assert memory.picks == []


def picked_before(memory, *recipe_ids):
    start = datetime(2026, 11, 20, tzinfo=timezone.utc)
    for day, recipe_id in enumerate(recipe_ids):
        memory.picks.append({"recipe_id": recipe_id, "title": RECIPES[recipe_id]["title"],
                             "picked_at": start + timedelta(days=day), "session_id": "old"})


def test_a_new_search_leaves_out_the_last_3_picks_and_both_calls_see_them():
    memory = InMemoryMemory()
    picked_before(memory, 7, 4280, 8, 121648)
    # Only 2 recipes are left, so the recipe agent runs and keeps them.
    model = FakeModel({"kind": "new", "search_words": "chicken dinner"}, agent=[{"keep": [7, 384224]}])
    result, model, tools = run(memory, None, model=model, message="a chicken dinner")
    # The last 3 different dishes, newest first. Lemon Chicken (7) was picked before them, so it can come back.
    assert tools.searches[0]["leave_out_ids"] == [121648, 8, 4280]
    read_call = model.calls[0]["messages"][1]["content"]
    assert "Simple Chicken Cacciatore, 2026-11-23; Rice Chicken, 2026-11-22; Chicken Cacciatore, 2026-11-21" in read_call
    reply_data = model.calls[-1]["messages"][0]["content"]
    assert '"dishes the person picked before"' in reply_data and "Simple Chicken Cacciatore, 2026-11-23" in reply_data


def test_the_same_dish_picked_twice_counts_once():
    memory = InMemoryMemory()
    picked_before(memory, 4280, 7, 4280)
    loaded = anyio.run(memory.load)
    assert [p["recipe_id"] for p in loaded["picks"]] == [4280, 7]


def test_give_me_more_does_not_read_the_picks():
    memory = InMemoryMemory()
    picked_before(memory, 8)
    _, _, tools = run(memory, {"kind": "refine", "search_words": "chicken", "this_meal": {}},
                      message="give me more", shown=SHOWN)
    assert tools.searches[0]["leave_out_ids"] == [4280, 121648]


def test_the_summary_is_the_title_and_the_day():
    assert summary([{"title": "Chicken Cacciatore", "picked_at": datetime(2026, 11, 20, 18, 5, tzinfo=timezone.utc)}]) == [
        "Chicken Cacciatore, 2026-11-20"]


def test_the_reply_prompt_says_when_to_talk_about_old_picks():
    assert "dishes the person picked before" in prompts.REPLY


# ---------- The rules of this meal, in short words ----------

def test_the_rules_of_this_meal_in_short_words():
    meal = {"must_have": ["chicken"], "avoid": ["mushrooms"], "max_minutes": 30, "max_carbs_g": 20,
            "flags": ["quick", "low_carb", "faster"], "diet": "vegan", "prefer": ["spicy"]}
    assert describe_meal(meal) == ["With chicken", "No mushrooms", "Vegan", "Quick · max 30 min",
                                   "Low carb · max 20 g carbs", "Faster than the earlier list", "Prefer spicy"]
    assert describe_meal({}) == []


# ---------- The API, on the test database ----------

@pytest.fixture
def client_for(db_url):
    def make(*labels):
        async def connect():
            return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

        return TestClient(create_app(connect, FakeModel(*labels), FakeTools(), FakeImages()))

    return make


def chat(client, session_id, message, **extra):
    response = client.post("/chat", json={"session_id": session_id, "message": message, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_long_term_memory_is_the_same_in_every_chat_and_context_is_not(client_for):
    allergy = {"kind": "new", "search_words": "dinner", "language": "en", "always": {"avoid": ["peanuts"]},
               "this_meal": {"avoid": ["mushrooms"]}}
    onions = {"kind": "new", "search_words": "dinner", "language": "en", "always": {}, "this_meal": {"avoid": ["onions"]}}
    client = client_for(allergy, onions)
    a = client.post("/sessions").json()["id"]
    b = client.post("/sessions").json()["id"]
    body = chat(client, a, "I'm allergic to peanuts. No mushrooms tonight.")
    assert body["meal_rules"] == ["No mushrooms"]
    memory = client.get("/memory").json()
    peanuts = next(f for f in memory["facts"] if f["value"] == "peanuts")
    assert body["learned"] == [peanuts["id"]]

    chat(client, b, "No onions tonight.")
    # Each chat keeps its own rules of this meal. Long-term memory is the same.
    assert client.get(f"/sessions/{a}").json()["meal_rules"] == ["No mushrooms"]
    assert client.get(f"/sessions/{b}").json()["meal_rules"] == ["No onions"]
    assert [(f["kind"], f["value"]) for f in client.get("/memory").json()["facts"]] == [("avoid", "peanuts"), ("language", "en")]


def test_the_memory_tables_start_empty_and_the_rules_list_is_in_the_code(client_for):
    client = client_for()
    memory = client.get("/memory").json()
    assert memory["facts"] == [] and memory["picks"] == []
    assert "Never relax an avoid or a diet" in memory["rules"]


def test_remove_one_fact_and_clear_preferences_keep_the_picks_and_the_chats(client_for, db):
    labels = [
        {"kind": "new", "search_words": "chicken", "language": "en",
         "always": {"avoid": ["peanuts"], "prefer": ["spicy"], "diet": "vegetarian"}},
        {"kind": "confirm", "refers_to": [121648]},
        {"kind": "compare", "refers_to": []},
    ]
    client = client_for(*labels)
    session = client.post("/sessions").json()["id"]
    chat(client, session, "I'm vegetarian, allergic to peanuts, and I love spicy food. Chicken-free dinner?")
    chat(client, session, "the second one")
    facts = {f["value"]: f["id"] for f in client.get("/memory").json()["facts"]}

    assert client.delete(f"/memory/facts/{facts['spicy']}").status_code == 204
    assert client.delete(f"/memory/facts/{facts['spicy']}").status_code == 404
    # The language is not a badge, so it cannot be removed.
    assert client.delete(f"/memory/facts/{facts['en']}").status_code == 404
    assert sorted(f["value"] for f in client.get("/memory").json()["facts"]) == ["en", "peanuts", "vegetarian"]

    assert client.delete("/memory/facts").status_code == 204
    memory = client.get("/memory").json()
    assert [(f["kind"], f["value"]) for f in memory["facts"]] == [("language", "en")]
    assert [p["title"] for p in memory["picks"]] == ["Simple Chicken Cacciatore"]
    # The chat and its shown recipes stay, so "the second one" still works.
    assert len(client.get(f"/sessions/{session}/messages").json()) == 4
    assert chat(client, session, "which one is faster?")["kind"] == "compare"


def test_the_session_table_has_no_rules_for_always_any_more(db):
    columns = [r[0] for r in db.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'sessions' AND table_schema = current_schema()"
    ).fetchall()]
    assert "this_meal" in columns and "always" not in columns


def test_postgres_keeps_one_row_per_fact_and_one_language(client_for, db):
    labels = [{"kind": "other", "language": "es", "always": {"avoid": ["peanuts"]}},
              {"kind": "other", "language": "en", "always": {"avoid": ["peanuts"]}}]
    client = client_for(*labels)
    a = client.post("/sessions").json()["id"]
    b = client.post("/sessions").json()["id"]
    chat(client, a, "Soy alérgica al maní, gracias por la ayuda")
    chat(client, b, "I'm allergic to peanuts, thanks for the help")
    rows = db.execute("SELECT kind, value FROM semantic_memory ORDER BY id").fetchall()
    assert sorted(rows) == [("avoid", "peanuts"), ("language", "en")]
