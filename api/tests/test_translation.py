"""Spec 010: the translated recipe, line by line. The model is fake."""

import anyio
import psycopg

from fakes import RECIPES, FakeModel, FakeTools, graph_for
from llm import FALLBACK, PRIMARY
from translate import MemoryTranslations, PostgresTranslations, fill, missing_lines, read_translation, with_english

RECIPE = RECIPES[121648]  # 1 ingredient, 2 steps, 1 note
SHOWN = [{"recipe_id": 121648, "title": "Simple Chicken Cacciatore", "position": 1, "message_id": 2}]


def spanish(**changes):
    return {"title": "Cacciatore de pollo sencillo", "ingredients": {"1": "2 pechugas de pollo"},
            "steps": {"1": "Sazonar.", "2": "Hornear."}, "notes": {"1": "También con muslos."}, **changes}


def test_a_complete_translation_has_no_missing_line():
    translation = read_translation(spanish(), RECIPE)
    assert missing_lines(translation) == {}
    assert with_english(translation, RECIPE)["steps"] == ["Sazonar.", "Hornear."]


def test_the_code_knows_which_line_is_missing():
    translation = read_translation(spanish(steps={"1": "Sazonar."}, notes={"1": "  "}, title=None), RECIPE)
    assert missing_lines(translation) == {"title": [1], "steps": [2], "notes": [1]}


def test_fill_puts_only_the_missing_lines_and_english_fills_the_rest():
    translation = read_translation(spanish(steps={"1": "Sazonar."}), RECIPE)
    filled = fill(translation, {"steps": {"1": "IGNORED", "2": "Hornear."}})
    assert filled["steps"] == ["Sazonar.", "Hornear."]
    assert with_english(read_translation(spanish(steps={}), RECIPE), RECIPE)["steps"] == ["Season.", "Bake."]


def run(language="es", replies=(), retries=(), translations=None, name=PRIMARY):
    model = FakeModel({"kind": "confirm", "refers_to": [121648], "language": language}, replies=replies,
                      retries=retries, name=name)
    translations = translations or MemoryTranslations()
    turn = {"session_id": "s", "message": "la segunda", "history": [], "shown": SHOWN, "latest_list": SHOWN,
            "always": {}, "this_meal": {}, "language": language, "steps": []}
    result = anyio.run(graph_for(model, FakeTools(), translations=translations).ainvoke, turn)
    return result, model, translations


def test_a_complete_translation_is_shown_and_saved():
    result, model, table = run(replies=[{"message": "Listo.", "quick_replies": [], "recipe": spanish()}])
    assert result["recipe"]["title"] == "Cacciatore de pollo sencillo"
    assert result["recipe"]["steps"] == ["Sazonar.", "Hornear."] and result["recipe"]["language"] == "es"
    assert result["translation"] == {"complete": True, "missing": [], "reused": False}
    assert table.rows[(121648, "es")]["notes"] == ["También con muslos."]
    # The reply call got the recipe as numbered lines.
    assert '"recipe to translate"' in model.calls[-1]["messages"][0]["content"]
    assert model.retry_calls == []


def test_a_missing_line_is_asked_from_the_other_model_with_the_whole_recipe():
    replies = [{"message": "Listo.", "quick_replies": [], "recipe": spanish(steps={"1": "Sazonar."})}]
    result, model, table = run(replies=replies, retries=[{"steps": {"2": "Hornear."}}])
    assert len(model.retry_calls) == 1
    retry = model.retry_calls[0]
    assert retry["model"] == FALLBACK
    assert retry["request"]["missing lines to translate"] == {"steps": [2]}
    assert retry["request"]["english recipe"]["steps"] == {"1": "Season.", "2": "Bake."}
    assert retry["request"]["lines already translated"]["ingredients"] == {"1": "2 pechugas de pollo"}
    assert result["recipe"]["steps"] == ["Sazonar.", "Hornear."]
    assert result["translation"] == {"complete": True, "missing": ["steps 2"], "reused": False}
    assert (121648, "es") in table.rows
    assert [s["name"] for s in result["steps"]][-3:] == ["write the reply", "translate the missing lines", "save memory"]


def test_when_the_fallback_translated_the_retry_asks_deepseek():
    replies = [{"message": "Listo.", "quick_replies": [], "recipe": spanish(steps={"1": "Sazonar."})}]
    _, model, _ = run(replies=replies, retries=[{"steps": {"2": "Hornear."}}], name=FALLBACK)
    assert model.retry_calls[0]["model"] == PRIMARY


def test_a_line_still_missing_shows_the_english_line_and_nothing_is_saved():
    replies = [{"message": "Listo.", "quick_replies": [], "recipe": spanish(steps={"1": "Sazonar."})}]
    result, _, table = run(replies=replies, retries=[{}])
    assert result["recipe"]["steps"] == ["Sazonar.", "Bake."]
    assert result["translation"]["complete"] is False
    assert table.rows == {}


def test_a_saved_translation_is_reused_and_the_reply_call_does_not_translate():
    table = MemoryTranslations()
    anyio.run(table.save, 121648, "es", {"title": "Guardado", "ingredients": ["a"], "steps": ["b", "c"], "notes": ["d"]}, "fake")
    result, model, _ = run(translations=table)
    assert result["recipe"]["title"] == "Guardado" and result["recipe"]["language"] == "es"
    assert result["translation"]["reused"] is True
    assert '"recipe to translate"' not in model.calls[-1]["messages"][0]["content"].split("DATA:")[1]


def test_an_english_session_translates_nothing():
    result, model, table = run(language="en")
    assert result["recipe"]["title"] == "Simple Chicken Cacciatore" and result["recipe"]["language"] == "en"
    assert '"recipe"' not in model.calls[-1]["messages"][0]["content"].split("DATA:")[0].split("fields:")[1]
    assert table.rows == {} and "translation" not in result


def test_the_postgres_table_keeps_one_row_per_recipe_and_language(db_url):
    async def connect():
        return await psycopg.AsyncConnection.connect(db_url, autocommit=True)

    async def scenario():
        table = PostgresTranslations(connect)
        row = {"title": "Pollo", "ingredients": ["a"], "steps": ["b", "c"], "notes": []}
        await table.save(121648, "es", row, "fake")
        await table.save(121648, "es", {**row, "title": "Otro"}, "fake")
        return await table.read(121648, "es"), await table.read(121648, "pt")

    saved, missing = anyio.run(scenario)
    assert saved == {"title": "Pollo", "ingredients": ["a"], "steps": ["b", "c"], "notes": []}
    assert missing is None
