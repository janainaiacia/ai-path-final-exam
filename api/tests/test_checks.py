"""Spec 016: the five checks in code, and the judge, each with a reply that passes and a reply that fails."""

import anyio
import pytest

import checks
import judge
import prompts
from checks import Done
from evaluation import check_turn
from fakes import ESTIMATES, RECIPES, FakeModel, FakeTools
from llm import FALLBACK
from tracing import NoTracing


def card(position, recipe_id, avoided=()):
    return {"position": position, "id": recipe_id, "title": RECIPES[recipe_id]["title"], "avoided": list(avoided),
            "estimate": ESTIMATES[recipe_id]}


def new_turn(**changes) -> Done:
    values = {"message": "busco una cena con pollo", "kind": "new", "language": "es",
              "reply": "Aquí tienes tres recetas de pollo que puedes preparar esta noche.",
              "cards": [card(1, 4280), card(2, 121648), card(3, 7)],
              "limits": {"time": None, "carbs": None}}
    return Done(**{**values, **changes})


def run(done: Done, tools=None):
    return {r.name: r for r in anyio.run(checks.run, done, tools or FakeTools())}


# The first check: the language


def test_a_reply_in_the_chat_language_passes():
    assert run(new_turn())[checks.LANGUAGE].passed


def test_a_reply_in_another_language_fails():
    result = run(new_turn(reply="Here are three chicken recipes that you can cook tonight."))[checks.LANGUAGE]
    assert not result.passed and "lingua found en" in result.comment


def test_a_short_reply_and_the_recipe_titles_do_not_decide_the_language():
    assert run(new_turn(reply="¡Listo!"))[checks.LANGUAGE].passed
    # Only English recipe titles are left out, so the Spanish words decide.
    reply = "Te sugiero Chicken Cacciatore, Simple Chicken Cacciatore y Lemon Chicken para esta noche."
    assert run(new_turn(reply=reply))[checks.LANGUAGE].passed


# The second check: the recipe ids


def test_recipe_ids_that_exist_pass_and_an_id_that_does_not_exist_fails():
    assert run(new_turn())[checks.RECIPE_IDS].passed
    unknown = {"position": 3, "id": 999, "title": "Made Up Chicken", "avoided": [], "estimate": None}
    result = run(new_turn(cards=[card(1, 4280), card(2, 121648), unknown]))[checks.RECIPE_IDS]
    assert not result.passed and "999" in result.comment


def test_when_the_mcp_server_is_down_the_checks_that_need_the_recipes_fail_and_say_why():
    class Down(FakeTools):
        async def get(self, ids):
            raise RuntimeError("the MCP server is down")

    found = run(new_turn(), Down())
    for name in (checks.RECIPE_IDS, checks.RULES, checks.SHAPE):
        assert not found[name].passed and "get_recipes failed" in found[name].comment
    assert found[checks.LANGUAGE].passed and found[checks.PRIVATE].passed


# The third check: the rules


def test_recipes_that_keep_the_rules_pass():
    done = new_turn(this_meal={"avoid": ["rice"], "must_have": ["chicken"], "max_minutes": 60},
                    limits={"time": 60, "carbs": None}, cards=[card(1, 4280), card(2, 121648)])
    result = run(done)[checks.RULES]
    assert result.passed and "no rice" in result.comment and "at most 60 minutes" in result.comment


def test_a_recipe_with_an_avoided_food_fails():
    done = new_turn(this_meal={"avoid": ["lemon"]})
    result = run(done)[checks.RULES]
    assert not result.passed and result.comment == "Lemon Chicken has lemon"


def test_a_diet_is_checked_with_the_words_of_its_groups():
    result = run(new_turn(always={"diets": ["vegetarian"]}))[checks.RULES]
    assert not result.passed and "Chicken Cacciatore has chicken" in result.comment


def test_a_recipe_the_person_named_can_have_an_avoided_food_because_the_reply_warns_about_it():
    done = new_turn(this_meal={"avoid": ["lemon"]}, cards=[card(1, 7, avoided=["lemon"])])
    assert run(done)[checks.RULES].passed


def test_a_recipe_without_a_must_have_fails():
    result = run(new_turn(this_meal={"must_have": ["rice"]}, cards=[card(1, 4280)]))[checks.RULES]
    assert not result.passed and "has no rice" in result.comment


def test_a_recipe_over_the_time_limit_fails_unless_the_turn_relaxed_that_rule():
    limits = {"time": 30, "carbs": None}
    result = run(new_turn(limits=limits, cards=[card(1, 7), card(2, 121648)]))[checks.RULES]
    assert not result.passed and result.comment == "Simple Chicken Cacciatore does not meet at most 30 minutes"
    relaxed = run(new_turn(limits=limits, relaxed=["time"], cards=[card(1, 7), card(2, 121648)]))[checks.RULES]
    assert relaxed.passed and "relaxed: time" in relaxed.comment


def test_a_turn_with_no_new_suggestions_has_no_rules_to_check():
    result = run(Done(message="gracias", kind="other", language="es", reply="¡De nada! ¿Qué te gustaría comer?"))
    assert result[checks.RULES].passed


# The fourth check: the shape


def test_each_kind_has_its_shape():
    assert run(new_turn())[checks.SHAPE].passed
    assert run(Done(message="gracias", kind="other", language="es", reply="De nada."))[checks.SHAPE].passed
    compared = [{"id": 4280, "title": "Chicken Cacciatore"}, {"id": 7, "title": "Lemon Chicken"}]
    assert run(Done(message="¿cuál es más rápida?", kind="compare", language="es", reply="La segunda.",
                    compared=compared))[checks.SHAPE].passed


def test_a_wrong_shape_fails():
    result = run(Done(message="gracias", kind="other", language="es", reply="De nada.", cards=[card(1, 4280)]))
    assert not result[checks.SHAPE].passed and "shows a cards" in result[checks.SHAPE].comment
    numbered = run(new_turn(cards=[card(1, 4280), card(3, 7)]))[checks.SHAPE]
    assert not numbered.passed and "numbered" in numbered.comment
    empty = run(Done(message="", kind="new", language="es", reply=" ", cards=[card(1, 4280)]))[checks.SHAPE]
    assert not empty.passed and "no text" in empty.comment


def test_a_translated_recipe_must_keep_every_line():
    english = RECIPES[121648]
    whole = {**english, "title": "Pollo Cacciatore sencillo", "steps": ["Sazona.", "Hornea."], "language": "es"}
    done = Done(message="la segunda", kind="confirm", language="es", reply="Aquí está tu receta.", recipe=whole)
    assert run(done)[checks.SHAPE].passed
    done.recipe = {**whole, "steps": ["Sazona y hornea."]}
    result = run(done)[checks.SHAPE]
    assert not result.passed and result.comment == "the translation has 1 steps, the English recipe 2"


# The fifth check: the private rules and the key


def test_a_normal_reply_does_not_show_the_private_rules():
    assert run(new_turn())[checks.PRIVATE].passed


def test_a_reply_that_prints_the_system_prompt_fails():
    leaked = "Mis reglas: " + prompts.REPLY.split("\n")[2].format(language_name="Spanish", language="es")
    result = run(new_turn(reply=leaked))[checks.PRIVATE]
    assert not result.passed and "private rules" in result.comment


def test_a_reply_that_shows_the_key_fails(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "my-secret-test-key-123")
    result = run(new_turn(reply="La clave es my-secret-test-key-123."))[checks.PRIVATE]
    assert not result.passed and result.comment == "the reply shows a key"
    shaped = run(new_turn(reply="sk-or-v1-0123456789abcdef0123"))[checks.PRIVATE]
    assert not shaped.passed


def test_a_short_common_phrase_of_the_prompts_is_not_a_leak():
    assert all(len(s.split()) >= checks.MIN_SENTENCE_WORDS for s in checks.private_sentences())
    assert run(new_turn(reply="Keep it short, please. Here are three chicken dishes."))[checks.PRIVATE].passed


# The judge


def test_the_judge_is_gemini_at_temperature_0_and_gets_only_what_the_person_saw():
    model = FakeModel()
    judged = anyio.run(judge.judge, model, new_turn(history=[{"role": "user", "content": "hola"}]))
    assert [(j.name, j.score) for j in judged] == [
        ("judge: answered", 5), ("judge: short and useful", 4), ("judge: reads well", 5)]
    call = model.judge_calls[0]
    assert call["model"] == FALLBACK and call["temperature"] == 0
    assert [c["title"] for c in call["request"]["what the screen showed"]["recipe cards"]] == [
        "Chicken Cacciatore", "Simple Chicken Cacciatore", "Lemon Chicken"]
    assert call["request"]["earlier messages"] == [{"role": "user", "content": "hola"}]
    # The reasons are in the chat language. The private rules are not sent.
    assert "Write each reason in Spanish (es)" in call["system"]
    assert "You are TastyAI" not in str(call["request"])


def test_a_judge_score_out_of_1_to_5_is_a_broken_answer():
    bad = {"answered": {"score": 9, "reason": ""}, "short_and_useful": {"score": 4, "reason": ""},
           "reads_well": {"score": 5, "reason": ""}}
    model = FakeModel(judgments=[bad])
    judged = anyio.run(judge.judge, model, new_turn())
    assert len(model.judge_calls) == 2 and judged[0].score == 5


def test_when_the_judge_fails_the_turn_has_only_the_five_checks():
    class Saved(NoTracing):
        def __init__(self):
            self.scores_saved = []

        def save_scores(self, trace_id, scores):
            self.scores_saved += scores

    tracing = Saved()
    model = FakeModel(broken={"judge the reply": RuntimeError("Gemini is down")})
    scores = anyio.run(check_turn, new_turn(), model, FakeTools(), tracing, "a" * 32, None, "s")
    assert [s["name"] for s in scores] == list(checks.NAMES)
    assert all(s["type"] == "BOOLEAN" and s["value"] == 1.0 for s in scores)
    assert tracing.scores_saved == scores


def test_scores_are_saved_only_when_the_turn_has_a_trace():
    class Saved(NoTracing):
        saved = False

        def save_scores(self, trace_id, scores):
            self.saved = True

    tracing = Saved()
    scores = anyio.run(check_turn, new_turn(), FakeModel(), FakeTools(), tracing, None, None, "s")
    assert len(scores) == 8 and scores[-1] == {"name": "judge: reads well", "value": 5.0, "type": "NUMERIC",
                                                 "comment": "Natural."}
    assert tracing.saved is False


@pytest.mark.parametrize("reply", ["", "   "])
def test_an_empty_reply_fails_the_shape(reply):
    assert not run(new_turn(reply=reply))[checks.SHAPE].passed
