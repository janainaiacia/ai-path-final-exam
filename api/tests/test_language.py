"""Spec 010: the session language. The model is fake; lingua-py is real."""

import json

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient

from chat_api import create_app
from fakes import FakeImages, FakeModel, FakeTools, graph_for
from language import detect, next_language


def test_the_first_message_sets_the_language():
    assert next_language(None, "es", "", "Quiero una cena italiana") == "es"
    assert next_language(None, "", "", "???") == "en"


def test_short_messages_never_change_the_language():
    for message in ("ok", "Lasagna", "Chicken Parmesan, please"):
        assert next_language("es", "en", "", message) == "es"


def test_a_full_sentence_in_another_language_changes_it_when_lingua_agrees():
    assert next_language("es", "en", "", "Can you give me something faster?") == "en"
    assert next_language("en", "es", "", "Quiero una cena italiana baja en carbohidratos") == "es"


def test_the_model_and_lingua_must_find_the_same_language():
    # The model says Portuguese, but lingua reads this English sentence as English: no change.
    assert next_language("es", "pt", "", "Can you give me something faster?") == "es"


def test_asking_for_a_language_changes_it_even_with_few_words():
    assert next_language("es", "en", "en", "In English, please") == "en"
    assert next_language("en", "pt", "pt", "Em português") == "pt"
    # Written in Spanish, but asking for English.
    assert next_language("es", "es", "en", "Responde en inglés") == "en"


def test_lingua_is_sure_about_full_sentences_and_not_about_short_ones():
    assert detect("I'd like the second one, please") == ("en", pytest.approx(0.96, abs=0.05))
    assert detect("la segunda")[1] < 0.9


def run(label, message, language=None, shown=(), replies=()):
    model, tools = FakeModel(label, replies=replies), FakeTools()
    turn = {"session_id": "s", "message": message, "history": [], "shown": list(shown), "latest_list": list(shown),
            "always": {}, "this_meal": {}, "language": language, "steps": []}
    return anyio.run(graph_for(model, tools).ainvoke, turn), model


def reply_system(model) -> str:
    return model.calls[-1]["messages"][0]["content"]


def test_the_reply_call_writes_in_the_session_language_not_the_message_language():
    # A Spanish session, and a short English message: the reply stays in Spanish.
    result, model = run({"kind": "other", "language": "en"}, "ok", language="es")
    assert result["language"] == "es"
    assert "in Spanish (es), whatever language the person wrote in" in reply_system(model)


def test_the_reply_returns_the_message_and_the_quick_replies():
    reply = {"message": "Aquí tienes.", "quick_replies": ["¿Algo más rápido?", "La segunda", "Más opciones", "extra"]}
    result, _ = run({"kind": "new", "search_words": "chicken", "language": "es"}, "Pollo", replies=[reply])
    assert result["reply"] == "Aquí tienes."
    assert result["quick_replies"] == ["¿Algo más rápido?", "La segunda", "Más opciones"]


def test_a_reply_that_is_not_json_is_tried_again_and_then_the_fixed_message_is_used():
    # Before spec 015, plain text was used as the message. Now it is a broken answer, like any other call.
    class PlainModel(FakeModel):
        async def complete(self, messages, temperature, **kwargs):
            if messages[0]["content"].startswith("You are TastyAI"):
                from llm import Answer
                return Answer("Plain text.", tokens=1, model="fake")
            return await super().complete(messages, temperature, **kwargs)

    model = PlainModel({"kind": "other", "language": "en"})
    turn = {"session_id": "s", "message": "hi", "history": [], "shown": [], "latest_list": [], "always": {},
            "this_meal": {}, "steps": []}
    result = anyio.run(graph_for(model, FakeTools()).ainvoke, turn)
    assert result["reply"] == "What would you like to eat?" and result["quick_replies"] == []


def test_card_titles_are_translated_and_english_cards_are_not():
    def translate(data):
        return {"message": "Aquí.", "quick_replies": [],
                "titles": {str(s["id"]): f"ES {s['title']}" for s in data["suggestions"]}}

    result, model = run({"kind": "new", "search_words": "chicken", "language": "es"}, "Pollo cacciatore", replies=[translate])
    assert [c["title"] for c in result["cards"]][:2] == ["ES Chicken Cacciatore", "ES Simple Chicken Cacciatore"]
    assert '"titles"' in reply_system(model)

    result, model = run({"kind": "new", "search_words": "chicken", "language": "en"}, "chicken cacciatore")
    assert result["cards"][0]["title"] == "Chicken Cacciatore"
    assert '"titles"' not in reply_system(model)


def test_a_missing_translated_title_keeps_the_english_one():
    reply = {"message": "Aquí.", "quick_replies": [], "titles": {"4280": "Pollo a la Cacciatore", "121648": ""}}
    result, _ = run({"kind": "new", "search_words": "chicken", "language": "es"}, "Pollo cacciatore", replies=[reply])
    assert [c["title"] for c in result["cards"]][:2] == ["Pollo a la Cacciatore", "Simple Chicken Cacciatore"]


@pytest.fixture
def client(db_url):
    async def connect():
        return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

    def make(*labels, replies=()):
        return TestClient(create_app(connect, FakeModel(*labels, replies=replies), FakeTools(), FakeImages()))

    return make


def chat(http, session, message):
    return http.post("/chat", json={"session_id": session, "message": message}).json()


def test_the_session_language_is_saved_and_the_translated_titles_are_the_shown_titles(client):
    translate = lambda data: {"message": "Aquí.", "quick_replies": ["¿Algo más rápido?"],
                              "titles": {str(s["id"]): "Pollo " + str(s["id"]) for s in data["suggestions"]}}
    http = client(
        {"kind": "new", "search_words": "chicken", "language": "es"},
        {"kind": "other", "language": "en"},
        {"kind": "new", "search_words": "chicken", "language": "en"},
        replies=[translate],
    )
    session = http.post("/sessions").json()["id"]
    first = chat(http, session, "Quiero pollo cacciatore")
    assert first["language"] == "es" and first["quick_replies"] == ["¿Algo más rápido?"]
    assert first["cards"][0]["title"] == "Pollo 4280"

    # "ok" does not change the language. A full English sentence does.
    assert chat(http, session, "ok")["language"] == "es"
    assert chat(http, session, "Can you give me something with chicken?")["language"] == "en"

    messages = http.get(f"/sessions/{session}/messages").json()
    assert messages[1]["cards"][0]["title"] == "Pollo 4280"
