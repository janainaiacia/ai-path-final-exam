"""Spec 005: the two MCP tools, called through the MCP protocol, on the test database."""

import contextlib
import math

import anyio
from mcp import Client

from common.embedder import as_vector
from common.text import title_key
from recipe_server import MAX_RESULTS, build_server


def embedding(angle_degrees: float) -> list[float]:
    angle = math.radians(angle_degrees)
    return [math.cos(angle), math.sin(angle)] + [0.0] * 1534


def fake_embed(texts):
    return [embedding(0) for _ in texts]


def add(db, recipe_id, title, angle, ner=("chicken",), notes=()):
    db.execute(
        "INSERT INTO recipes (id, title, title_key, ingredients, steps, notes, ner, embedding) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)",
        (recipe_id, title, title_key(title), [f"1 c. {n}" for n in ner], ["Mix.", "Bake for 30 minutes."],
         list(notes), list(ner), as_vector(embedding(angle))),
    )


def call(db, tool, arguments):
    server = build_server(lambda: contextlib.nullcontext(db), fake_embed)

    async def run():
        async with Client(server) as client:
            result = await client.call_tool(tool, arguments)
            assert not result.is_error, result.content
            return result.structured_content["result"]

    return anyio.run(run)


def test_the_server_offers_two_tools():
    server = build_server(contextlib.nullcontext, fake_embed)

    async def run():
        async with Client(server) as client:
            return sorted(tool.name for tool in (await client.list_tools()).tools)

    assert anyio.run(run) == ["get_recipes", "search_recipes"]


def test_search_returns_short_results(db):
    add(db, 1, "Chicken Cacciatore", 40, ner=("chicken", "mushrooms"))
    add(db, 2, "Skillet Chicken", 5)
    add(db, 3, "Chicken Stew", 10)
    results = call(db, "search_recipes", {"query": "chicken cacciatore", "avoid": ["mushrooms"]})
    assert [r["id"] for r in results] == [1, 2, 3]
    assert set(results[0]) == {"id", "title", "ingredient_names", "score", "close", "named", "avoided"}
    assert results[0]["named"] and results[0]["avoided"] == ["mushrooms"]
    assert results[1]["close"] and not results[1]["named"]


def test_search_passes_the_filters_and_the_ids_to_leave_out(db):
    add(db, 1, "Mushroom Chicken", 5, ner=("chicken", "mushrooms"))
    add(db, 2, "Lemon Chicken", 10, ner=("chicken", "lemon"))
    add(db, 3, "Rice Chicken", 15, ner=("chicken", "rice"))
    add(db, 4, "Plain Chicken", 20)
    results = call(db, "search_recipes", {"query": "a chicken dinner", "avoid": ["mushrooms"], "leave_out_ids": [2]})
    assert [r["id"] for r in results] == [3, 4]


def test_search_never_returns_more_than_20(db):
    for recipe_id in range(1, 31):
        add(db, recipe_id, f"Dish {recipe_id}", recipe_id)
    assert len(call(db, "search_recipes", {"query": "a dinner", "count": 50})) == MAX_RESULTS


def test_get_recipes_returns_full_recipes_in_the_same_order(db):
    add(db, 1, "Strawberry Pie", 5, notes=["Can also use blueberries."])
    add(db, 2, "Lemon Chicken", 10)
    recipes = call(db, "get_recipes", {"ids": [2, 1]})
    assert [r["id"] for r in recipes] == [2, 1]
    assert recipes[1] == {
        "id": 1,
        "title": "Strawberry Pie",
        "ingredients": ["1 c. chicken"],
        "ingredient_names": ["chicken"],
        "steps": ["Mix.", "Bake for 30 minutes."],
        "notes": ["Can also use blueberries."],
    }


def test_an_unknown_id_is_left_out(db):
    add(db, 1, "Strawberry Pie", 5)
    assert [r["id"] for r in call(db, "get_recipes", {"ids": [999, 1, 1]})] == [1]


def test_search_can_turn_off_the_title_lookup(db):
    add(db, 1, "Chicken", 40, ner=("chicken", "mushrooms"))
    add(db, 2, "Lemon Chicken", 5)
    results = call(db, "search_recipes", {"query": "chicken", "avoid": ["mushrooms"], "title_lookup": False})
    assert [r["id"] for r in results] == [2]
