"""Spec 006: the endpoints and the chat tables, on the test database. The model is fake."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from chat_api import create_app
from fakes import FakeImages, FakeModel, FakeTools
from store import make_title


@pytest.fixture
def client_for(db_url):
    def make(*labels, agent=()):
        async def connect():
            return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

        tools = FakeTools()
        return TestClient(create_app(connect, FakeModel(*labels, agent=agent), tools, FakeImages())), tools

    return make


NEW = {"kind": "new", "refers_to": [], "count": None}


def chat(client, session_id, message):
    response = client.post("/chat", json={"session_id": session_id, "message": message})
    assert response.status_code == 200, response.text
    return response.json()


def test_post_sessions_returns_an_id_made_by_postgres(client_for):
    client, _ = client_for()
    response = client.post("/sessions")
    assert response.status_code == 201
    assert len(response.json()["id"]) == 36


def test_chat_with_an_unknown_session_is_404(client_for):
    client, _ = client_for()
    response = client.post("/chat", json={"session_id": "00000000-0000-0000-0000-000000000000", "message": "hi"})
    assert response.status_code == 404


def test_new_returns_cards_and_saves_what_was_shown(client_for):
    client, _ = client_for(NEW)
    session = client.post("/sessions").json()["id"]
    body = chat(client, session, "chicken cacciatore")
    assert body["kind"] == "new"
    assert [c["title"] for c in body["cards"]] == ["Chicken Cacciatore", "Simple Chicken Cacciatore", "Carl'S Chicken Cacciatore"]
    assert body["recipe"] is None
    assert [s["name"] for s in body["steps"]] == ["load person's memory", "read the message", "search recipes", "recipe agent", "estimate recipes", "write the reply", "save memory"]

    messages = client.get(f"/sessions/{session}/messages").json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["kind"] == "new"
    assert [c["position"] for c in messages[1]["cards"]] == [1, 2, 3]


def test_refine_leaves_out_what_was_shown_and_new_starts_again(client_for):
    # Only 2 recipes are left for "give me more", and the recipe agent keeps both.
    client, tools = client_for(NEW, {"kind": "refine", "refers_to": [], "count": None}, NEW,
                               agent=[{"keep": [4280, 121648, 384224]}, {"keep": [7, 8]}])
    session = client.post("/sessions").json()["id"]
    chat(client, session, "chicken cacciatore")
    body = chat(client, session, "give me more")
    assert tools.searches[1]["leave_out_ids"] == [4280, 121648, 384224]
    assert [c["id"] for c in body["cards"]] == [7, 8]

    chat(client, session, "now a dessert")
    assert tools.searches[2]["leave_out_ids"] == []


def test_confirm_returns_the_full_recipe_with_notes(client_for):
    client, tools = client_for(NEW, {"kind": "confirm", "refers_to": [121648], "count": None})
    session = client.post("/sessions").json()["id"]
    chat(client, session, "chicken cacciatore")
    body = chat(client, session, "the second one")
    assert body["cards"] is None
    assert body["recipe"]["title"] == "Simple Chicken Cacciatore"
    assert body["recipe"]["notes"] == ["Can also use thighs."]
    assert len(tools.searches) == 1


def test_compare_and_other_return_only_the_reply(client_for):
    client, _ = client_for(NEW, {"kind": "compare", "refers_to": [], "count": None}, {"kind": "other", "refers_to": [], "count": None})
    session = client.post("/sessions").json()["id"]
    chat(client, session, "chicken cacciatore")
    for message in ("which one is faster?", "thanks!"):
        body = chat(client, session, message)
        assert body["reply"] and body["cards"] is None and body["recipe"] is None


def test_the_session_list_has_titles_and_hides_empty_chats(client_for):
    client, _ = client_for(NEW, NEW)
    empty = client.post("/sessions").json()["id"]
    first = client.post("/sessions").json()["id"]
    chat(client, first, "Hola, busco una cena italiana que sea baja en carbohidratos para esta noche")
    second = client.post("/sessions").json()["id"]
    chat(client, second, "chicken cacciatore")

    listed = client.get("/sessions").json()
    assert [s["id"] for s in listed] == [second, first]
    assert empty not in [s["id"] for s in listed]
    assert listed[1]["title"] == "Hola, busco una cena italiana que sea baja en carbohidratos…"
    assert listed[0]["title"] == "chicken cacciatore"


def test_make_title_cuts_at_60_characters():
    assert make_title("short") == "short"
    long = "a" * 80
    assert len(make_title(long)) == 60 and make_title(long).endswith("…")


def test_messages_of_an_unknown_session_is_404(client_for):
    client, _ = client_for()
    assert client.get("/sessions/00000000-0000-0000-0000-000000000000/messages").status_code == 404


def test_rules_are_saved_on_the_session_between_messages(client_for):
    allergy = {"kind": "other", "always": {"avoid": ["peanuts"]}, "this_meal": {}}
    dinner = {"kind": "new", "search_words": "thai dinner", "always": {"avoid": []},
              "this_meal": {"avoid": ["mushrooms"], "flags": ["low_carb"]}}
    faster = {"kind": "refine", "search_words": "quick thai dinner", "always": {},
              "this_meal": {"avoid": ["mushrooms"], "flags": ["low_carb", "quick"]}}
    # Only Lemon Chicken is under 30 minutes, so the agent runs on the last message.
    client, tools = client_for(allergy, dinner, faster, agent=[{"keep": [7]}])
    session = client.post("/sessions").json()["id"]
    chat(client, session, "I'm allergic to peanuts")
    chat(client, session, "a thai dinner without mushrooms, low carb")
    chat(client, session, "something quicker")
    # The allergy from the first message is still in the avoid list two messages later.
    assert tools.searches[0]["avoid"] == ["peanuts", "mushrooms"]
    assert tools.searches[1]["avoid"] == ["peanuts", "mushrooms"]
    assert tools.searches[1]["query"] == "quick thai dinner"


def test_steps_with_a_model_carry_the_model_and_the_cost(client_for):
    client, _ = client_for(NEW)
    session = client.post("/sessions").json()["id"]
    steps = chat(client, session, "chicken cacciatore")["steps"]
    by_name = {s["name"]: s for s in steps}
    assert by_name["read the message"]["model"] == "fake" and by_name["read the message"]["cost"] == 0.0003
    assert by_name["search recipes"]["model"] is None and by_name["search recipes"]["cost"] == 0.0
    assert by_name["estimate recipes"]["cost"] == 0.0001


def test_get_session_returns_the_title_and_the_language(client_for):
    client, _ = client_for({"kind": "new", "refers_to": [], "count": None, "language": "es"})
    session = client.post("/sessions").json()["id"]
    assert client.get(f"/sessions/{session}").json() == {"id": session, "title": None, "language": None, "meal_rules": []}
    chat(client, session, "Quiero pollo cacciatore")
    assert client.get(f"/sessions/{session}").json() == {"id": session, "title": "Quiero pollo cacciatore", "language": "es", "meal_rules": []}
    assert client.get("/sessions/00000000-0000-0000-0000-000000000000").status_code == 404


def test_a_click_on_a_card_picks_that_recipe_without_reading_the_message(client_for):
    client, tools = client_for(NEW)
    session = client.post("/sessions").json()["id"]
    chat(client, session, "chicken cacciatore")
    response = client.post("/chat", json={"session_id": session, "message": "I'll take Simple Chicken Cacciatore",
                                          "recipe_id": 121648})
    body = response.json()
    assert body["kind"] == "confirm"
    assert body["recipe"]["id"] == 121648
    # The first step is code, not a model call: no label was used for this message.
    assert body["steps"][1] == {**body["steps"][1], "name": "pick from a card", "kind": "function", "model": None}
    messages = client.get(f"/sessions/{session}/messages").json()
    assert messages[-2]["content"] == "I'll take Simple Chicken Cacciatore" and messages[-2]["kind"] == "confirm"


def test_a_click_on_a_recipe_that_was_not_shown_is_read_as_a_normal_message(client_for):
    client, _ = client_for(NEW, {"kind": "other", "refers_to": [], "count": None})
    session = client.post("/sessions").json()["id"]
    chat(client, session, "chicken cacciatore")
    body = client.post("/chat", json={"session_id": session, "message": "I'll take that", "recipe_id": 999}).json()
    assert body["kind"] == "other"
    assert body["steps"][1]["name"] == "read the message"


def test_an_old_chat_shows_its_pick_and_its_compare_again(client_for):
    compare = {"kind": "compare", "refers_to": [4280, 121648], "count": None}
    confirm = {"kind": "confirm", "refers_to": [121648], "count": None}
    client, tools = client_for(NEW, compare, confirm)
    session = client.post("/sessions").json()["id"]
    chat(client, session, "chicken cacciatore")
    chat(client, session, "which one is faster?")
    chat(client, session, "the second one")

    messages = client.get(f"/sessions/{session}/messages").json()
    compare_reply, pick_reply = messages[3], messages[5]
    assert [(c["id"], c["minutes"]) for c in compare_reply["compared"]] == [(4280, 60), (121648, 45)]
    assert compare_reply["recipe"] is None
    assert pick_reply["recipe"]["title"] == "Simple Chicken Cacciatore"
    assert pick_reply["recipe"]["notes"] == ["Can also use thighs."]
    assert pick_reply["recipe"]["estimate"]["total_minutes"] == 45
    assert pick_reply["compared"] is None
    # A reply with no pick and no compare has neither.
    assert messages[1]["recipe"] is None and messages[1]["compared"] is None
