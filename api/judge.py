"""Spec 016: a model judges every reply, after it is sent.

The judge is Gemini, not DeepSeek, so the model that writes the replies does not grade itself. It
only gives an opinion on how good the reply is. The facts are checked by code (checks.py).
"""

import json
import logging
from dataclasses import dataclass

import prompts
from answers import JudgeAnswer
from checks import Done
from llm import FALLBACK, ChatModel, parsed, time_limit, with_fallback

log = logging.getLogger("tastyai")

# The names of the scores on Langfuse, by the field of the judge's answer.
QUESTIONS = {"answered": "judge: answered", "short_and_useful": "judge: short and useful",
             "reads_well": "judge: reads well"}
NAMES = tuple(QUESTIONS.values())
# The judge runs after the reply, so no person waits for it. This only stops a call that hangs.
JUDGE_SECONDS = 30


@dataclass
class Judged:
    name: str
    score: int
    reason: str


def shown(done: Done) -> dict:
    """What the screen showed with the reply: titles and short numbers, not whole recipes."""
    def short(recipe: dict) -> dict:
        estimate = recipe.get("estimate") or {}
        numbers = {k: estimate[k] for k in ("total_minutes", "calories", "carbs_g") if estimate.get(k) is not None}
        return {"title": recipe["title"], **numbers}

    if done.kind in ("new", "refine"):
        return {"recipe cards": [short(c) for c in done.cards]}
    if done.kind == "compare":
        return {"comparison": [short(c) for c in done.compared]}
    if done.kind == "confirm" and done.recipe:
        return {"full recipe": {"title": done.recipe["title"], "ingredients": len(done.recipe.get("ingredients", [])),
                                "steps": len(done.recipe.get("steps", []))}}
    if done.kind == "confirm":
        return {"the reply asks which of": done.options}
    return {}


async def judge(model: ChatModel, done: Done) -> list[Judged]:
    """Three scores from 1 to 5, each with a short reason in the chat language. [] when the call failed."""
    messages = prompts.judge(done.history, done.message, done.reply, shown(done), done.language)
    with time_limit(JUDGE_SECONDS):
        tried = await with_fallback(
            "judge the reply",
            lambda chosen, timeout: model.complete(messages, temperature=0, think=False, model=chosen, timeout=timeout,
                                                   schema=JudgeAnswer, name="judge the reply"),
            parsed(JudgeAnswer),
            # Only Gemini: DeepSeek writes the replies.
            tries=(FALLBACK, FALLBACK),
            keep=0,
        )
    if tried.failed:
        log.warning("the judge failed, so this turn has no judge score")
        return []
    answer: JudgeAnswer = tried.value
    log.info("judge %s", json.dumps(answer.model_dump(), ensure_ascii=False))
    return [Judged(name, getattr(answer, field).score, getattr(answer, field).reason.strip())
            for field, name in QUESTIONS.items()]
