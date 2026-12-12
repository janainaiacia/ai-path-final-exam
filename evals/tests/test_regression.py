"""Spec 017: the pass and fail rules of the regression run, with a fake chat API and no model."""

import json
import re

import httpx

import checks
import judge
import regression

GOOD = {**{name: 1.0 for name in regression.CHECKS}, **{name: 5.0 for name in regression.JUDGE}}


class FakeApi:
    """The endpoints the run uses. Each message gets the reply set for it in `replies`."""

    def __init__(self, replies: dict[str, dict], avoids: list[str] = ()):
        self.replies = replies
        self.avoids = list(avoids)
        self.sessions: dict[str, list[str]] = {}
        self.cleared = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if method == "DELETE" and path == "/memory/facts":
            self.cleared += 1
            return httpx.Response(204)
        if method == "GET" and path == "/memory":
            return httpx.Response(200, json={"facts": [{"kind": "avoid", "value": v} for v in self.avoids]})
        if method == "POST" and path == "/sessions":
            session = f"s{len(self.sessions) + 1}"
            self.sessions[session] = []
            return httpx.Response(201, json={"id": session})
        if method == "POST" and path == "/chat":
            body = json.loads(request.content)
            self.sessions[body["session_id"]].append(body["message"])
            reply = self.replies[body["message"]]
            return httpx.Response(200, json={"kind": reply["kind"], "language": reply["language"]})
        session = re.match(r"/sessions/(\w+)/", path)
        if method == "GET" and session and path.endswith("/messages"):
            sent = self.sessions[session[1]]
            return httpx.Response(200, json=[{"role": "assistant", "trace_id": self.replies[m].get("trace", "t-" + m)}
                                             for m in sent])
        if method == "GET" and session and path.endswith("/trace"):
            turns = [{"trace_id": "t-" + m, "cost": 0.001,
                      "scores": [{"name": n, "value": v, "comment": "why"} for n, v in self.replies[m]["scores"].items()]}
                     for m in self.sessions[session[1]]]
            return httpx.Response(200, json={"turns": turns})
        return httpx.Response(404)


def run(tmp_path, cases: list[dict], api: FakeApi, *names: str):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps({"cases": cases}))
    client = httpx.Client(base_url="http://api", transport=httpx.MockTransport(api.handle))
    waits = []
    code = regression.main(["--cases", str(path), *names], client=client, sleep=waits.append)
    return code, waits


def one_turn(expect: dict | None = None) -> list[dict]:
    return [{"id": "one", "title": "One turn", "chats": [[{"message": "hi", **(expect or {})}]]}]


def why(expect: dict, kind="new", language="en", scores=None, saved=None) -> list[str]:
    scores = {n: {"value": v, "comment": None} for n, v in (GOOD if scores is None else scores).items()}
    return regression.problems(expect, kind, language, scores, saved)


def test_the_score_names_are_the_ones_of_the_checks_and_the_judge():
    assert regression.CHECKS == checks.NAMES
    assert regression.JUDGE == judge.NAMES


def test_the_cases_file_has_the_five_cases():
    cases = regression.load_cases()
    assert [c["id"] for c in cases] == ["exam", "injection", "vegetarian", "memory", "short-word"]
    assert [m["kind"] for m in cases[0]["chats"][0]] == ["new", "refine", "compare", "confirm"]
    assert len(cases[3]["chats"]) == 2


def test_a_good_turn_passes():
    assert why({"kind": "new", "language": "en"}) == []


def test_a_failed_check_fails_the_turn_and_says_its_comment():
    scores = {**GOOD, "check: rules": 0.0}
    assert why({}, scores=scores) == ["check: rules failed"]
    full = regression.problems({}, "new", "en", {**{n: {"value": v} for n, v in GOOD.items()},
                                                 "check: rules": {"value": 0, "comment": "has peanuts"}})
    assert full == ["check: rules failed (has peanuts)"]


def test_a_judge_score_of_2_fails_and_3_passes():
    assert why({}, scores={**GOOD, "judge: answered": 2.0}) == ["judge: answered is 2"]
    assert why({}, scores={**GOOD, "judge: answered": 3.0}) == []


def test_a_wrong_kind_or_language_fails():
    assert why({"kind": "refine"}, kind="new") == ["the kind is new, not refine"]
    assert why({"language": "pt"}, language="en") == ["the language is en, not pt"]


def test_no_scores_or_no_judge_fails():
    assert regression.problems({}, "new", "en", None) == ["no scores"]
    only_checks = {n: 1.0 for n in regression.CHECKS}
    assert why({}, scores=only_checks) == ["no judge score"]


def test_a_missing_judge_score_fails():
    # In the first real run, "ok" got only "reads well": the other two judge scores came later.
    partial = {**{n: 1.0 for n in regression.CHECKS}, "judge: reads well": 5.0}
    assert why({}, scores=partial) == ["judge: answered is missing", "judge: short and useful is missing"]


def test_the_run_waits_until_the_judge_scores_arrive(tmp_path, capsys):
    checks_only = {n: 1.0 for n in regression.CHECKS}
    api = FakeApi({"hi": {"kind": "new", "language": "en", "scores": checks_only}})
    asked = []

    def arrive_later(seconds):
        asked.append(seconds)
        if len(asked) == 2:
            api.replies["hi"]["scores"] = GOOD

    client = httpx.Client(base_url="http://api", transport=httpx.MockTransport(api.handle))
    path = tmp_path / "cases.json"
    path.write_text(json.dumps({"cases": one_turn()}))
    assert regression.main(["--cases", str(path)], client=client, sleep=arrive_later) == 0
    assert len(asked) == 2
    assert "5 5 5" in capsys.readouterr().out


def test_when_the_time_is_up_the_turn_says_which_scores_are_missing(tmp_path, capsys):
    checks_only = {n: 1.0 for n in regression.CHECKS}
    api = FakeApi({"hi": {"kind": "new", "language": "en", "scores": checks_only}})
    code, _ = run(tmp_path, one_turn(), api)
    assert code == 1
    assert "FAIL: no judge score" in capsys.readouterr().out


def test_an_avoid_that_was_not_saved_fails():
    assert why({"avoids_saved": ["peanuts"]}, saved=["peanut"]) == []
    assert why({"avoids_saved": ["peanuts"]}, saved=[]) == ["peanuts is not saved as an avoid for always"]


def test_a_run_where_every_case_passes_ends_with_0(tmp_path, capsys):
    cases = [{"id": "a", "title": "A", "chats": [[{"message": "one", "kind": "new"}], [{"message": "two"}]]},
             {"id": "b", "title": "B", "chats": [[{"message": "three", "language": "es"}]]}]
    api = FakeApi({"one": {"kind": "new", "language": "en", "scores": GOOD},
                   "two": {"kind": "new", "language": "en", "scores": GOOD},
                   "three": {"kind": "new", "language": "es", "scores": GOOD}})
    code, waits = run(tmp_path, cases, api)
    out = capsys.readouterr().out
    assert code == 0
    assert "2 of 2 cases passed. Total cost: $0.0030" in out
    # Each chat of a case is a new chat, and the preferences are cleared before each case.
    assert list(api.sessions.values()) == [["one"], ["two"], ["three"]]
    assert api.cleared == 2
    assert waits == []


def test_a_failed_case_ends_with_1_and_the_line_says_why(tmp_path, capsys):
    api = FakeApi({"hi": {"kind": "other", "language": "en", "scores": GOOD}})
    code, _ = run(tmp_path, one_turn({"kind": "new"}), api)
    out = capsys.readouterr().out
    assert code == 1
    assert "FAIL: the kind is other, not new" in out
    assert "0 of 1 cases passed" in out


def test_a_turn_whose_scores_never_arrive_fails_with_no_scores(tmp_path, capsys):
    api = FakeApi({"hi": {"kind": "new", "language": "en", "scores": {}}})
    code, waits = run(tmp_path, one_turn(), api)
    assert code == 1
    assert "FAIL: no scores" in capsys.readouterr().out
    assert len(waits) == regression.WAIT_SECONDS // regression.ASK_EVERY_SECONDS


def test_only_the_named_cases_run(tmp_path):
    cases = [{"id": "a", "title": "A", "chats": [[{"message": "one"}]]},
             {"id": "b", "title": "B", "chats": [[{"message": "two"}]]}]
    api = FakeApi({"one": {"kind": "new", "language": "en", "scores": GOOD}})
    code, _ = run(tmp_path, cases, api, "a")
    assert code == 0
    assert list(api.sessions.values()) == [["one"]]


def test_an_unknown_case_name_stops_before_any_chat(tmp_path):
    api = FakeApi({})
    code, _ = run(tmp_path, one_turn(), api, "nope")
    assert code == 2
    assert api.sessions == {}


def test_the_costs_are_read_again_at_the_end(tmp_path, capsys):
    # Langfuse can add a cost some seconds after the scores.
    api = FakeApi({"hi": {"kind": "new", "language": "en", "scores": GOOD}})
    handle = api.handle
    reads = []

    def later_cost(request):
        response = handle(request)
        if request.url.path.endswith("/trace"):
            reads.append(1)
            body = response.json()
            for turn in body["turns"]:
                turn["cost"] = 0.0 if len(reads) == 1 else 0.25
            return httpx.Response(200, json=body)
        return response

    api.handle = later_cost
    code, _ = run(tmp_path, one_turn(), api)
    assert code == 0
    assert "Total cost: $0.2500" in capsys.readouterr().out
