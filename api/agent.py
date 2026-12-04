"""Spec 009: the recipe agent. It runs only when the first search was not good enough.

The agent decides what needs judgment: are these recipes good enough, how to change the
search words, and which time or nutrition rule to relax. The code keeps the safety rules:
every search gets the avoid list and the must-haves, and every recipe the agent keeps is
checked again against the rules it did not relax. The agent never writes the reply.

The agent's loop is in the orchestrator graph (spec 009, Changes): "recipe agent" starts the work,
"think" makes one model call with the tools, "use the tools" runs the calls the model asked for and
goes back to "think", and "choose" keeps the recipes. So the trace on Langfuse draws the loop.
This file has what each of those nodes does. graph.py adds them to the graph.
"""

import json
import time
from dataclasses import dataclass, field

import prompts
import rules
from estimates import Estimator
from llm import MIN_SECONDS, REPLY_SECONDS, ChatModel, ToolCall, seconds_left, with_fallback
from recipe_tools import RecipeTools
from steps import step

MAX_SEARCHES = 3
MAX_MODEL_CALLS = 6
# Spec 015: the agent thinks again only when the message still has this long left after it, besides the
# reply's time, for the estimates of the cards it chooses.
AFTER_THE_AGENT_SECONDS = 5
# With a time or nutrition rule, each search brings this many recipes, so some can pass the rule.
RULE_SEARCH_SIZE = 10
# Without a rule, a search still brings a few more than needed, so the agent has a choice.
PLAIN_SEARCH_SIZE = 5


@dataclass
class Request:
    """What the agent gets: the request after the read-the-message call, and the candidates. No chat history."""

    search_words: str
    dish_name: str
    must_have: list[str]
    prefer: list[str]
    avoid: list[str]
    leave_out: list[int]
    count: int
    limits: dict
    newest: list[str]
    reasons: list[str]
    # id, title, score, close, avoided, estimate.
    candidates: list[dict]


@dataclass
class Result:
    chosen: list[dict]
    relaxed: list[str]
    searches: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    # False when the agent hit a limit before its answer, so the code chose.
    finished: bool = False


def search_size(count: int, limits: dict) -> int:
    return max(RULE_SEARCH_SIZE if rules.active(limits) else PLAIN_SEARCH_SIZE, count)


@dataclass
class Work:
    """What the agent has so far. It lives in the turn state while the agent runs, and each node changes it."""

    request: Request
    pool: dict
    messages: list
    result: Result
    model_calls: int = 0
    # The tool calls of the latest model answer, for "use the tools".
    calls: list[ToolCall] = field(default_factory=list)
    # The model's answer without tool calls. None when it stopped at the limit.
    answer_text: str | None = None
    # True when every try of a model call failed (spec 015). The agent stops there.
    stopped: bool = False


def begin(request: Request) -> Work:
    """The "recipe agent" node: the candidates, and the first message to the model. No model call yet."""
    pool = {c["id"]: dict(c) for c in request.candidates}
    return Work(request=request, pool=pool, messages=prompts.agent(_opening(request, pool)),
                result=Result(chosen=[], relaxed=[]))


async def think(model: ChatModel, work: Work) -> list[dict]:
    """The "think" node: one model call with the three tools. Returns the new steps.

    Spec 015: with the fallback rule. When every try failed, or the time of the message runs out,
    the agent stops, and "choose" uses the recipes it found so far.
    """
    started = time.perf_counter()

    def check(answer):
        # Tool calls, or a final answer that the code can read. Anything else is a broken answer.
        if not answer.tool_calls and _final(answer.text) is None:
            raise ValueError("no tool call and no readable answer")
        return answer

    tried = await with_fallback(
        "recipe agent",
        lambda chosen, timeout: model.complete_with_tools(work.messages, prompts.AGENT_TOOLS, temperature=0,
                                                          name="recipe agent", model=chosen, timeout=timeout),
        check,
    )
    work.model_calls += 1
    answer = tried.value
    if answer is None:
        work.calls, work.answer_text, work.stopped = [], None, True
    elif answer.tool_calls:
        work.calls = answer.tool_calls
        work.messages.append(_assistant(answer.text, answer.tool_calls))
    else:
        work.calls, work.answer_text = [], answer.text
    new = step("recipe agent", "agent", started, tried.tokens, tried.model, tried.cost)
    work.result.steps.append(new)
    return [new]


async def use_the_tools(tools: RecipeTools, estimator: Estimator, work: Work) -> list[dict]:
    """The "use the tools" node: runs the calls the model asked for, with the code's safety rules. Returns the new steps."""
    before = len(work.result.steps)
    for call in work.calls:
        content = await _call_tool(call, tools, estimator, work.request, work.pool, work.result)
        work.messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(content, ensure_ascii=False)})
    work.calls = []
    return work.result.steps[before:]


def wants_tools(work: Work) -> bool:
    """After "think": the model asked for tools, so "use the tools" runs. Otherwise "choose"."""
    return bool(work.calls)


def can_think_again(work: Work) -> bool:
    """After "use the tools": at most MAX_MODEL_CALLS model calls for one message, and only while the
    message has time left (spec 015). Then the code chooses."""
    left = seconds_left(REPLY_SECONDS + AFTER_THE_AGENT_SECONDS)
    return work.model_calls < MAX_MODEL_CALLS and not work.stopped and (left is None or left > MIN_SECONDS)


def choose(work: Work) -> Result:
    """The "choose" node."""
    _choose(work)
    return work.result


def _choose(work: Work) -> None:
    """The ids the agent kept, checked again against the rules it did not relax."""
    request, pool, result, answer_text = work.request, work.pool, work.result, work.answer_text
    final = _final(answer_text) if answer_text is not None else None
    result.finished = final is not None
    relaxed = [r for r in (final or {}).get("relax", []) if r in rules.active(request.limits)]
    keep = [i for i in _ints((final or {}).get("keep")) if i in pool]
    chosen = [pool[i] for i in dict.fromkeys(keep) if rules.passes(pool[i].get("estimate"), request.limits, relaxed)]
    if not chosen:
        # The agent kept nothing that passes, or it stopped at a limit: the code takes the best
        # candidates that pass, so the reply still uses what the agent found.
        chosen = sorted(
            (c for c in pool.values() if rules.passes(c.get("estimate"), request.limits, relaxed)),
            key=lambda c: c["score"], reverse=True,
        )
    result.chosen = chosen[: request.count]
    # Only the rules that were really needed: a relaxed rule the kept recipes all meet is not relaxed.
    result.relaxed = [r for r in relaxed if not all(rules.passes(c.get("estimate"), request.limits) for c in result.chosen)]


async def _call_tool(call: ToolCall, tools, estimator, request: Request, pool: dict, result: Result) -> dict:
    try:
        arguments = json.loads(call.arguments or "{}")
    except json.JSONDecodeError:
        return {"error": "The arguments are not valid JSON."}
    arguments = arguments if isinstance(arguments, dict) else {}

    if call.name == "search_recipes":
        words = arguments.get("search_words")
        if not isinstance(words, str) or not words.strip():
            return {"error": "search_words is empty."}
        if len(result.searches) >= MAX_SEARCHES:
            return {"error": f"No searches left. You can search at most {MAX_SEARCHES} times. Give your answer now."}
        result.searches.append(words.strip())
        started = time.perf_counter()
        # The code adds the prefers, the must-haves and the avoid list. The agent cannot remove an avoid.
        query = " ".join([words.strip(), *request.prefer])
        found = await tools.search(
            query, search_size(request.count, request.limits), [*request.leave_out, *pool],
            must_have=request.must_have, avoid=request.avoid, title_lookup=False,
        )
        result.steps.append(step("agent: search recipes", "MCP tool", started))
        new = [candidate(r) for r in found]
        if rules.active(request.limits):
            await _estimate([c["id"] for c in new], estimator, {c["id"]: c for c in new}, result)
        pool.update({c["id"]: c for c in new})
        return {"recipes": [_view(c, request.limits) for c in new]}

    if call.name == "get_recipes":
        ids = _ints(arguments.get("ids"))[:10]
        started = time.perf_counter()
        found = await tools.get(ids)
        result.steps.append(step("agent: get recipes", "MCP tool", started))
        return {"recipes": [{k: r[k] for k in ("id", "title", "ingredients", "steps")} for r in found]}

    if call.name == "estimate_recipes":
        ids = _ints(arguments.get("ids"))[:10]
        estimates = await _estimate(ids, estimator, pool, result)
        return {"estimates": [{"id": i, **estimates[i]} if i in estimates else {"id": i, "estimate": None} for i in ids]}

    return {"error": f"Unknown tool {call.name}."}


async def _estimate(ids: list[int], estimator: Estimator, into: dict, result: Result) -> dict:
    started = time.perf_counter()
    estimated = await estimator.estimate(ids)
    if estimated.model_calls:
        result.steps.append(step("agent: estimate recipes", "API tool", started, estimated.tokens, estimated.model, estimated.cost))
    for i, value in estimated.estimates.items():
        if i in into:
            into[i]["estimate"] = value
    return estimated.estimates


def _opening(request: Request, pool: dict) -> dict:
    rules_ = {}
    if request.limits.get("time") is not None:
        rules_["time"] = f"at most {request.limits['time']} minutes in total"
    if request.limits.get("carbs") is not None:
        rules_["carbs"] = f"at most {request.limits['carbs']} g of carbs in one serving"
    wanted = {"search words": request.search_words, "number of recipes to show": request.count}
    if request.dish_name:
        wanted["dish the person named"] = request.dish_name
    if request.must_have:
        wanted["must have"] = request.must_have
    if request.prefer:
        wanted["prefer"] = request.prefer
    if rules_:
        wanted["rules"] = rules_
        wanted["newest rule"] = request.newest or "none"
    return {
        "request": wanted,
        "why the first search was not good enough": request.reasons,
        "candidates": [_view(c, request.limits) for c in pool.values()],
    }


def _view(candidate: dict, limits: dict) -> dict:
    """What the agent sees of a candidate. Close is whether its meaning is close to the search words."""
    view = {"id": candidate["id"], "title": candidate["title"], "score": round(candidate["score"], 2),
            "close": candidate["close"]}
    if candidate.get("avoided"):
        view["has avoided ingredients"] = candidate["avoided"]
    estimate = candidate.get("estimate")
    if estimate:
        view |= {"total minutes": estimate["total_minutes"], "carbs g": estimate["carbs_g"],
                 "calories": estimate["calories"]}
    if rules.active(limits):
        view["meets the rules"] = rules.passes(estimate, limits)
    return view


def candidate(found: dict) -> dict:
    return {"id": found["id"], "title": found["title"], "score": found.get("score", 0.0),
            "close": found.get("close", False), "avoided": found.get("avoided", []), "estimate": None}


def _assistant(text: str, calls: list[ToolCall]) -> dict:
    return {
        "role": "assistant",
        "content": text or None,
        "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}} for c in calls
        ],
    }


def _final(text: str) -> dict | None:
    """The agent's answer, {"keep": [...], "relax": [...]}. None when I cannot read it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    relax = value.get("relax")
    return {"keep": value.get("keep"), "relax": [r for r in relax if r in rules.RULES] if isinstance(relax, list) else []}


def _ints(values) -> list[int]:
    out = []
    for value in values if isinstance(values, list) else []:
        if isinstance(value, bool):
            continue
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out
