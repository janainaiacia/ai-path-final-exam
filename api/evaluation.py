"""Spec 016: after the reply is sent, the five code checks and the judge run, and their scores are
saved on Langfuse, on the trace of that turn.

Nothing here can change the reply: the person already has it. An error is only logged.
"""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager

import checks
import judge
from checks import Done
from llm import ChatModel
from recipe_tools import RecipeTools
from tracing import Tracing

log = logging.getLogger("tastyai")


async def check_turn(done: Done, model: ChatModel, tools: RecipeTools, tracing: Tracing,
                     trace_id: str | None, span_id: str | None, session_id: str) -> list[dict]:
    """The scores of one turn: five pass or fail checks, and up to three judge scores."""
    try:
        with _checking(tracing, trace_id, span_id, session_id):
            found, judged = await asyncio.gather(checks.run(done, tools), judge.judge(model, done))
    except Exception:
        log.exception("the checks of this turn failed")
        return []
    scores = [{"name": r.name, "value": 1.0 if r.passed else 0.0, "type": "BOOLEAN", "comment": r.comment}
              for r in found]
    scores += [{"name": j.name, "value": float(j.score), "type": "NUMERIC", "comment": j.reason} for j in judged]
    log.info("checks %s", "; ".join(f"{s['name']}={s['value']:g}" for s in scores))
    if trace_id:
        try:
            tracing.save_scores(trace_id, scores)
        except Exception:
            log.exception("Langfuse failed to save the scores of trace %s", trace_id)
    return scores


@contextmanager
def _checking(tracing: Tracing, trace_id: str | None, span_id: str | None, session_id: str) -> Iterator[None]:
    """The "check the reply" step, inside the trace of the turn. If Langfuse fails, the checks still run."""
    manager = None
    if trace_id:
        try:
            manager = tracing.checking(trace_id, span_id, session_id)
            manager.__enter__()
        except Exception:
            log.exception("Langfuse failed to start the check step")
            manager = None
    try:
        yield
    finally:
        if manager is not None:
            try:
                manager.__exit__(None, None, None)
            except Exception:
                log.exception("Langfuse failed to end the check step")
