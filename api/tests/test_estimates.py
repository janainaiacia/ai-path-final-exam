"""Spec 009: the estimate_recipes tool and the recipe_estimates table. The model is fake."""

import json

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient

from chat_api import create_app
from estimates import Estimator, MemoryEstimates, PostgresEstimates, parse
from fakes import ESTIMATES, RECIPES, FakeImages, FakeModel, FakeTools, estimate


def item(**changes):
    return {"id": 1, "total_minutes": 45, "prep_minutes": 15, "cook_minutes": 25, "servings": 4,
            "calories": 450, "carbs_g": 30, "protein_g": 25, "fat_g": 20, **changes}


def parsed(*items, wanted=(1,)):
    return parse(json.dumps({"recipes": list(items)}), set(wanted))


def test_the_split_is_kept_when_it_fits_in_the_total():
    assert parsed(item())[1]["prep_minutes"] == 15
    # Waiting, such as marinating, is in the total but not in prep or cook.
    assert parsed(item(total_minutes=240, prep_minutes=10, cook_minutes=20))[1]["cook_minutes"] == 20


def test_the_split_is_dropped_when_prep_plus_cook_is_more_than_the_total():
    row = parsed(item(total_minutes=30, prep_minutes=20, cook_minutes=20))[1]
    assert row["total_minutes"] == 30 and row["prep_minutes"] is None and row["cook_minutes"] is None


def test_a_recipe_with_a_missing_or_impossible_number_gets_no_row():
    assert parsed(item(carbs_g=None)) == {}
    assert parsed(item(total_minutes=0)) == {}
    assert parsed(item(calories=-5)) == {}
    assert parsed(item(servings="four")) == {}


def test_text_that_is_not_json_or_an_id_that_was_not_asked_gives_no_row():
    assert parse("Sorry, I cannot help.", {1}) == {}
    assert parsed(item(id=99)) == {}


def test_whole_numbers_are_kept_and_decimals_are_rounded():
    assert parsed(item(carbs_g=12.6))[1]["carbs_g"] == 13


def test_saved_rows_are_reused_and_only_the_missing_ones_go_to_the_model():
    model, tools = FakeModel(), FakeTools()
    estimator = Estimator(model, tools, MemoryEstimates({4280: ESTIMATES[4280]}))
    result = anyio.run(estimator.estimate, [4280, 7])
    assert set(result.estimates) == {4280, 7} and result.new_ids == [7]
    assert model.estimate_calls == [[7]] and tools.gets == [[7]]

    again = anyio.run(estimator.estimate, [4280, 7])
    assert again.model_calls == 0 and model.estimate_calls == [[7]]


def test_one_model_call_has_at_most_10_recipes():
    many = {i: {"id": i, "title": f"Dish {i}", "ingredients": ["x"], "steps": ["y"], "notes": []} for i in range(100, 112)}
    RECIPES.update(many)
    try:
        model = FakeModel(estimates={i: estimate(20, 5) for i in many})
        result = anyio.run(Estimator(model, FakeTools(), MemoryEstimates()).estimate, list(many))
    finally:
        for i in many:
            RECIPES.pop(i)
    assert [len(ids) for ids in model.estimate_calls] == [10, 2]
    assert len(result.estimates) == 12


def test_a_recipe_the_model_could_not_estimate_has_no_row():
    model = FakeModel(estimates={})
    table = MemoryEstimates()
    result = anyio.run(Estimator(model, FakeTools(), table).estimate, [7])
    assert result.estimates == {} and table.rows == {}


def test_the_postgres_table_saves_one_row_per_recipe_and_the_first_one_wins(db_url):
    async def connect():
        return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

    async def scenario():
        table = PostgresEstimates(connect)
        await table.save({7: ESTIMATES[7]}, "fake")
        await table.save({7: estimate(99, 99)}, "fake")
        return await table.read([7, 8])

    assert anyio.run(scenario) == {7: ESTIMATES[7]}


@pytest.fixture
def client(db_url):
    async def connect():
        return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

    def make(*labels, estimates=None):
        model = FakeModel(*labels, estimates=estimates)
        return TestClient(create_app(connect, model, FakeTools(), FakeImages())), model

    return make


NEW = {"kind": "new", "refers_to": [], "count": None, "search_words": "chicken cacciatore"}


def test_cards_compare_and_the_full_recipe_carry_the_estimates(client):
    compare = {"kind": "compare", "refers_to": [], "count": None}
    confirm = {"kind": "confirm", "refers_to": [4280], "count": None}
    http, _ = client(NEW, compare, confirm)
    session = http.post("/sessions").json()["id"]

    cards = http.post("/chat", json={"session_id": session, "message": "chicken cacciatore"}).json()["cards"]
    assert cards[0] | {"title": None} == {"position": 1, "id": 4280, "title": None, "minutes": 60,
                                           "calories": 400, "carbs_g": 10}

    compared = http.post("/chat", json={"session_id": session, "message": "which one is faster?"}).json()["compared"]
    assert [(c["id"], c["minutes"]) for c in compared] == [(4280, 60), (121648, 45), (384224, 90)]

    recipe = http.post("/chat", json={"session_id": session, "message": "the first one"}).json()["recipe"]
    assert recipe["estimate"] == ESTIMATES[4280]

    history = http.get(f"/sessions/{session}/messages").json()
    assert [c["minutes"] for c in history[1]["cards"]] == [60, 45, 90]


def test_a_recipe_with_no_estimate_has_no_numbers_not_zeros(client):
    http, _ = client(NEW, estimates={4280: ESTIMATES[4280]})
    session = http.post("/sessions").json()["id"]
    cards = http.post("/chat", json={"session_id": session, "message": "chicken cacciatore"}).json()["cards"]
    assert cards[0]["minutes"] == 60
    assert cards[1]["minutes"] is None and cards[1]["calories"] is None and cards[1]["carbs_g"] is None


def test_a_recipe_is_estimated_once_and_a_later_chat_reuses_the_row(client):
    http, model = client(NEW, NEW)
    for _ in range(2):
        session = http.post("/sessions").json()["id"]
        http.post("/chat", json={"session_id": session, "message": "chicken cacciatore"})
    assert model.estimate_calls == [[4280, 121648, 384224]]
