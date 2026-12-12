"""Spec 017: the regression run. The same conversations every time, sent to the running app, and
scored by the checks in code and the judge of spec 016.

Usage:
  scripts/regression.sh                    # every case
  scripts/regression.sh exam memory        # only the cases named
  scripts/regression.sh --list             # the names of the cases

It clears the preferences before each case, so it also deletes my own (spec 017).
It ends with code 1 when a case fails, and 0 when every case passes, so a CI tool can read it.
"""

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

CASES = Path(__file__).with_name("cases.json")

# The score names of spec 016, as Langfuse keeps them. A unit test checks that they match
# api/checks.py and api/judge.py, so the two lists cannot drift apart.
CHECKS = ("check: language", "check: recipe ids", "check: rules", "check: shape", "check: private rules")
JUDGE = ("judge: answered", "judge: short and useful", "judge: reads well")
# The same line where the Session trace screen shows a judge score in red.
JUDGE_LINE = 3

# The scores arrive some seconds after the reply: the checks run after it, then Langfuse stores them.
ASK_EVERY_SECONDS = 3
WAIT_SECONDS = 120
# The API gives one message 2 minutes (spec 015). This only stops a call that hangs.
CHAT_SECONDS = 180


@dataclass
class Turn:
    """One message of a case, and what came back."""

    case: str
    chat: int
    message: str
    session: str = ""
    kind: str = ""
    language: str = ""
    scores: dict[str, dict] = field(default_factory=dict)
    trace_id: str = ""
    cost: float = 0.0
    why: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.why


def load_cases(path: Path = CASES) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["cases"]


def problems(expect: dict, kind: str, language: str, scores: dict[str, dict] | None,
             saved_avoids: list[str] | None = None) -> list[str]:
    """Why a turn fails, or [] when it passes."""
    why = []
    if expect.get("kind") and kind != expect["kind"]:
        why.append(f"the kind is {kind or 'empty'}, not {expect['kind']}")
    if expect.get("language") and language != expect["language"]:
        why.append(f"the language is {language or 'empty'}, not {expect['language']}")
    for food in expect.get("avoids_saved", []):
        if not any(_same_food(food, saved) for saved in saved_avoids or []):
            why.append(f"{food} is not saved as an avoid for always")
    if scores is None:
        return [*why, "no scores"]
    for name in CHECKS:
        if name not in scores:
            why.append(f"{name} is missing")
        elif scores[name]["value"] != 1:
            comment = scores[name].get("comment")
            why.append(f"{name} failed" + (f" ({comment})" if comment else ""))
    if not any(name in scores for name in JUDGE):
        return [*why, "no judge score"]
    for name in JUDGE:
        if name not in scores:
            why.append(f"{name} is missing")
        elif scores[name]["value"] < JUDGE_LINE:
            why.append(f"{name} is {scores[name]['value']:g}")
    return why


def _same_food(expected: str, saved: str) -> bool:
    """"peanut" and "peanuts" are the same avoid."""
    return expected.lower().rstrip("s") == saved.lower().rstrip("s")


def run_case(api: httpx.Client, case: dict, sleep: Callable[[float], None] = time.sleep) -> list[Turn]:
    """Every chat of one case, each in a new chat, after clearing the preferences."""
    api.delete("/memory/facts").raise_for_status()
    turns = []
    for number, chat in enumerate(case["chats"], start=1):
        session = api.post("/sessions").json()["id"]
        for expect in chat:
            turn = Turn(case["id"], number, expect["message"], session)
            turns.append(turn)
            try:
                response = api.post("/chat", json={"session_id": session, "message": expect["message"]},
                                    timeout=CHAT_SECONDS)
                response.raise_for_status()
            except httpx.HTTPError as error:
                turn.why = [f"the chat API failed: {error}"]
                continue
            body = response.json()
            turn.kind, turn.language = body.get("kind", ""), body.get("language", "")
            turn.trace_id = _last_trace_id(api, session)
            totals = _wait_for_scores(api, session, turn.trace_id, sleep) if turn.trace_id else None
            if totals:
                turn.scores = {s["name"]: s for s in totals["scores"]}
                turn.cost = totals.get("cost", 0.0)
            saved = _saved_avoids(api) if expect.get("avoids_saved") else None
            turn.why = problems(expect, turn.kind, turn.language, turn.scores if totals else None, saved)
            if not turn.trace_id:
                turn.why.append("the reply has no trace id: are the Langfuse keys in .env?")
    return turns


def _last_trace_id(api: httpx.Client, session: str) -> str:
    messages = api.get(f"/sessions/{session}/messages").json()
    replies = [m for m in messages if m["role"] == "assistant"]
    return (replies[-1].get("trace_id") or "") if replies else ""


def _wait_for_scores(api: httpx.Client, session: str, trace_id: str, sleep: Callable[[float], None]) -> dict | None:
    """The totals of the turn once its eight scores are on Langfuse.

    The API saves them together, but Langfuse stores each score on its own, so they can arrive at
    different times. When the time is up, the scores that arrived are returned, so the turn can say
    which ones are missing. None when no score arrived.
    """
    seen = None
    for _ in range(WAIT_SECONDS // ASK_EVERY_SECONDS):
        response = api.get(f"/sessions/{session}/trace")
        if response.status_code == 200:
            for turn in response.json()["turns"]:
                if turn["trace_id"] == trace_id and turn["scores"]:
                    seen = turn
                    names = {s["name"] for s in turn["scores"]}
                    if all(name in names for name in (*CHECKS, *JUDGE)):
                        return turn
        sleep(ASK_EVERY_SECONDS)
    return seen


def refresh_costs(api: httpx.Client, turns: list[Turn]) -> None:
    """Read the cost of every turn again at the end. Langfuse can add a cost some seconds after the
    scores, so the cost read while waiting for the scores can be too low."""
    for session in dict.fromkeys(t.session for t in turns if t.trace_id):
        response = api.get(f"/sessions/{session}/trace")
        if response.status_code != 200:
            continue
        costs = {turn["trace_id"]: turn.get("cost", 0.0) for turn in response.json()["turns"]}
        for t in turns:
            if t.session == session and t.trace_id in costs:
                t.cost = costs[t.trace_id]


def _saved_avoids(api: httpx.Client) -> list[str]:
    return [f["value"] for f in api.get("/memory").json()["facts"] if f["kind"] == "avoid"]


def report(turns: list[Turn], cases: list[dict]) -> str:
    """One line for each turn, then how many cases passed and the total cost."""
    lines = [
        "Checks: language, recipe ids, rules, shape, private rules (✓ pass, ✗ fail, · missing).",
        f"Judge: answered, short and useful, reads well (1 to 5, {JUDGE_LINE} or more passes).",
        "",
        f"{'Case':<12} {'Chat':<4} {'Message':<40} {'Kind':<8} {'Lang':<4} {'Checks':<6} {'Judge':<7} "
        f"{'Cost':<9} {'Trace':<32} Result",
    ]
    for t in turns:
        checks = "".join("·" if n not in t.scores else "✓" if t.scores[n]["value"] == 1 else "✗" for n in CHECKS)
        judge = " ".join(f"{t.scores[n]['value']:g}" if n in t.scores else "-" for n in JUDGE)
        message = t.message if len(t.message) <= 40 else t.message[:37] + "..."
        result = "PASS" if t.passed else "FAIL: " + "; ".join(t.why)
        lines.append(f"{t.case:<12} {t.chat:<4} {message:<40} {t.kind:<8} {t.language:<4} {checks:<6} {judge:<7} "
                     f"${t.cost:<8.4f} {t.trace_id:<32} {result}")
    failed = {t.case for t in turns if not t.passed}
    passed = len([c for c in cases if c["id"] not in failed])
    lines += ["", f"{passed} of {len(cases)} cases passed. Total cost: ${sum(t.cost for t in turns):.4f}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None, client: httpx.Client | None = None,
         sleep: Callable[[float], None] = time.sleep) -> int:
    parser = argparse.ArgumentParser(description="Run the regression cases against the running app (spec 017).")
    parser.add_argument("names", nargs="*", help="only these cases (default: every case)")
    parser.add_argument("--list", action="store_true", help="show the names of the cases and stop")
    parser.add_argument("--cases", type=Path, default=CASES, help="the cases file")
    parser.add_argument("--api", default=os.environ.get("API_URL") or
                        f"http://localhost:{os.environ.get('API_HOST_PORT', '8080')}", help="the chat API address")
    args = parser.parse_args(argv)

    cases = load_cases(args.cases)
    if args.list:
        for case in cases:
            print(f"{case['id']:<12} {case['title']}")
        return 0
    unknown = [name for name in args.names if name not in {c["id"] for c in cases}]
    if unknown:
        print(f"Unknown case: {', '.join(unknown)}. Use --list to see the names.", file=sys.stderr)
        return 2
    chosen = [c for c in cases if not args.names or c["id"] in args.names]

    api = client or httpx.Client(base_url=args.api, timeout=30)
    try:
        api.get("/memory").raise_for_status()
    except httpx.HTTPError:
        print(f"Cannot reach the chat API at {args.api}. Is the app running?", file=sys.stderr)
        return 2

    print("The preferences are cleared before each case.")
    turns = []
    for case in chosen:
        print(f"Running {case['id']}: {case['title']}...", flush=True)
        turns += run_case(api, case, sleep)
    refresh_costs(api, turns)
    print()
    print(report(turns, chosen))
    return 0 if all(t.passed for t in turns) else 1


if __name__ == "__main__":
    sys.exit(main())
