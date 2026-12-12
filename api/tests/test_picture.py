"""Spec 013: the picture of the dish. The chat model and the image model are fake."""

import io

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from chat_api import create_app
from fakes import DEFAULT_DESCRIPTION, RECIPES, FakeImages, FakeModel, FakeTools, graph_for, png
from pictures import IMAGE_MODEL, MemoryPictures, PostgresPictures, clean_description, prompt_for, shrink

SHOWN = [{"recipe_id": 121648, "title": "Simple Chicken Cacciatore", "position": 1, "message_id": 2},
         {"recipe_id": 4280, "title": "Chicken Cacciatore", "position": 2, "message_id": 2}]
CONFIRM = {"kind": "confirm", "refers_to": [121648], "count": None}


def run(label, images=None, table=None, message="the first one, and draw it with a dog on top", language="en",
        descriptions=()):
    images = images or FakeImages()
    table = MemoryPictures() if table is None else table
    model = FakeModel(label, descriptions=descriptions)
    turn = {"session_id": "s", "message": message, "history": [], "shown": SHOWN, "latest_list": SHOWN,
            "always": {}, "this_meal": {}, "language": language, "steps": []}
    result = anyio.run(graph_for(model, FakeTools(), images=images, pictures=table).ainvoke, turn)
    return result, images, table, model


def names(result):
    return [s["name"] for s in result["steps"]]


GRANDMA = {"title": "Grandma's Casserole",
           "ingredients": ["1 lb ground beef", "4 potatoes", "1 can Fri chik", "1 c. cheddar"],
           "ingredient_names": ["ground beef", "potatoes", " ", "cheddar", "potatoes", "onion", "salt", "pepper"]}


def test_the_prompt_is_the_template_with_the_title_and_the_description():
    assert prompt_for(GRANDMA, "A bubbling beef and potato bake with melted cheddar on top.") == (
        "Food photography of Grandma's Casserole. A bubbling beef and potato bake with melted cheddar on top. "
        "Served on a plate, natural light, no text, no people."
    )


def test_without_a_description_the_prompt_uses_the_first_5_ingredient_names():
    assert prompt_for(GRANDMA) == (
        "Food photography of Grandma's Casserole. The finished, cooked dish, made with ground beef, potatoes, "
        "cheddar, onion, salt. Served on a plate, natural light, no text, no people."
    )


def test_the_description_becomes_one_short_line():
    assert clean_description('  "A golden cutlet\n with a crisp crust"  ') == "A golden cutlet with a crisp crust."
    assert clean_description("") == ""
    assert len(clean_description("word " * 200)) <= 401


def test_shrink_makes_a_webp_of_at_most_512_and_keeps_the_shape():
    for size, expected in [((1024, 1024), (512, 512)), ((1024, 768), (512, 384)), ((300, 200), (300, 200))]:
        with Image.open(io.BytesIO(shrink(png(*size)))) as picture:
            assert picture.format == "WEBP"
            assert picture.size == expected


def test_the_first_pick_makes_the_picture_and_saves_it():
    result, images, table, _ = run(CONFIRM)
    assert names(result) == ["load person's memory", "read the message", "get recipes", "estimate recipes", "describe the dish",
                             "make the picture", "write the reply", "save memory"]
    describe, make = result["steps"][4], result["steps"][5]
    assert describe["kind"] == "model call" and describe["model"] == "fake" and describe["tokens"] == 30
    assert make["kind"] == "model call" and make["model"] == IMAGE_MODEL and make["cost"] == 0.004
    assert result["recipe"]["image"] == "/recipes/121648/image"
    assert 121648 in table.rows
    with Image.open(io.BytesIO(table.rows[121648])) as picture:
        assert picture.format == "WEBP" and picture.size == (512, 512)


def test_the_description_reads_only_the_recipe_and_goes_into_the_prompt():
    _, images, _, model = run(CONFIRM)
    recipe = RECIPES[121648]
    assert model.describe_calls == [{"temperature": 0, "think": False, "recipe": {
        "title": recipe["title"], "ingredients": recipe["ingredients"], "steps": recipe["steps"]}}]
    assert images.prompts == [prompt_for(recipe, DEFAULT_DESCRIPTION)]
    # No text from the person: not in the description call, and not in the prompt.
    assert "dog" not in str(model.describe_calls) and "dog" not in images.prompts[0]


def test_a_failed_or_empty_description_still_makes_the_picture_from_the_names():
    for item in (RuntimeError("the chat model is down"), "   "):
        # Every try fails: DeepSeek, DeepSeek again, and Gemini (spec 015).
        result, images, table, _ = run(CONFIRM, descriptions=[item] * 3)
        assert images.prompts == [prompt_for(RECIPES[121648])]
        assert "describe the dish" in names(result) and 121648 in table.rows


def test_a_saved_picture_is_reused_and_the_image_model_is_not_called():
    table = MemoryPictures()
    table.rows[121648] = b"saved"
    result, images, _, model = run(CONFIRM, table=table)
    assert images.prompts == [] and model.describe_calls == []
    assert "make the picture" not in names(result) and "reuse the picture" in names(result)
    assert result["recipe"]["image"] == "/recipes/121648/image"
    assert table.rows[121648] == b"saved"


def test_the_picture_uses_the_english_recipe_in_a_spanish_chat():
    _, images, _, model = run(CONFIRM, language="es")
    assert model.describe_calls[0]["recipe"]["steps"] == ["Season.", "Bake."]
    assert images.prompts[0].startswith("Food photography of Simple Chicken Cacciatore. ")


def test_a_failed_picture_shows_the_recipe_without_one_and_saves_nothing():
    result, _, table, _ = run(CONFIRM, images=FakeImages(fail=True))
    assert result["recipe"]["title"] == "Simple Chicken Cacciatore"
    assert "image" not in result["recipe"]
    assert table.rows == {}
    assert result["reply"]


@pytest.mark.parametrize("label", [
    {"kind": "new", "refers_to": [], "count": None},
    {"kind": "compare", "refers_to": [], "count": None},
    {"kind": "other", "refers_to": [], "count": None},
    # A confirm that picks nothing ("I like both") has no recipe, so no picture.
    {"kind": "confirm", "refers_to": [121648, 4280], "count": None},
])
def test_only_a_pick_makes_a_picture(label):
    result, images, _, model = run(label)
    assert images.prompts == [] and model.describe_calls == []
    assert not any("picture" in name for name in names(result))


def test_the_postgres_table_keeps_the_first_picture_of_a_recipe(db_url):
    async def connect():
        return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

    async def scenario():
        table = PostgresPictures(connect)
        await table.save(121648, b"first", IMAGE_MODEL)
        await table.save(121648, b"second", IMAGE_MODEL)
        return await table.read(121648), await table.read(4280), await table.saved_ids([121648, 4280])

    saved, missing, ids = anyio.run(scenario)
    assert saved == b"first" and missing is None and ids == {121648}


@pytest.fixture
def client(db_url):
    async def connect():
        return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

    images = FakeImages()
    labels = [{"kind": "new", "refers_to": [], "count": None}, CONFIRM, CONFIRM]
    return TestClient(create_app(connect, FakeModel(*labels), FakeTools(), images)), images


def test_the_api_sends_the_picture_and_an_old_chat_shows_it_again(client):
    client, images = client
    assert client.get("/recipes/121648/image").status_code == 404
    session = client.post("/sessions").json()["id"]
    client.post("/chat", json={"session_id": session, "message": "chicken cacciatore"})
    body = client.post("/chat", json={"session_id": session, "message": "the second one"}).json()
    assert body["recipe"]["image"] == "/recipes/121648/image"

    response = client.get("/recipes/121648/image")
    assert response.status_code == 200 and response.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(response.content)) as picture:
        assert picture.format == "WEBP" and max(picture.size) <= 512

    # A second pick of the same recipe reads the saved picture.
    client.post("/chat", json={"session_id": session, "message": "the second one again"})
    assert len(images.prompts) == 1

    picks = [m for m in client.get(f"/sessions/{session}/messages").json() if m.get("recipe")]
    assert [m["recipe"]["image"] for m in picks] == ["/recipes/121648/image", "/recipes/121648/image"]
