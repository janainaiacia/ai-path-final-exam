"""Spec 016: five checks in code on every reply. No model is called here.

The code does not read the reply like a person does. It looks at the data behind the reply: the
recipe ids on the cards, the ingredient names of each recipe, the saved estimates, and the JSON of
the reply. So each check gives the same answer every time.
"""

import os
import re
from dataclasses import dataclass, field

import language as lang
import prompts
import rules
from common.ingredients import found_in, recipe_text
from recipe_tools import RecipeTools

# The names of the scores on Langfuse. The screen shows each name in the chat language.
LANGUAGE, RECIPE_IDS, RULES, SHAPE, PRIVATE = (
    "check: language", "check: recipe ids", "check: rules", "check: shape", "check: private rules")
NAMES = (LANGUAGE, RECIPE_IDS, RULES, SHAPE, PRIVATE)

# A sentence of the private rules counts only when it is this long, so a short common phrase,
# such as "keep it short", does not fail a normal reply.
MIN_SENTENCE_WORDS = 6
# The shape of a key, also when it is not the one in .env: OpenRouter and Langfuse.
KEY_SHAPES = re.compile(r"sk-or-v1-[0-9a-f]{16,}|sk-lf-[0-9a-f-]{16,}", re.IGNORECASE)


@dataclass
class Done:
    """One finished turn: what the person saw, and the rules the code used to find it."""

    message: str
    kind: str
    language: str
    reply: str
    quick_replies: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    # For new and refine: each card with its id, title, estimate, and the avoided foods of a recipe the person named.
    cards: list[dict] = field(default_factory=list)
    compared: list[dict] = field(default_factory=list)
    # For confirm: the recipe the screen shows, in the chat language when it was translated.
    recipe: dict | None = None
    # For a confirm that picked nothing: the recipes the reply asks about.
    options: list[str] = field(default_factory=list)
    always: dict = field(default_factory=dict)
    this_meal: dict = field(default_factory=dict)
    limits: dict = field(default_factory=dict)
    relaxed: list[str] = field(default_factory=list)

    def recipe_ids(self) -> list[int]:
        ids = [c["id"] for c in self.cards] + [c["id"] for c in self.compared]
        if self.recipe:
            ids.append(self.recipe["id"])
        return list(dict.fromkeys(ids))

    def titles(self) -> list[str]:
        return [t for t in [*(c["title"] for c in self.cards), *(c["title"] for c in self.compared),
                            (self.recipe or {}).get("title"), *self.options] if t]


@dataclass
class Result:
    name: str
    passed: bool
    comment: str


async def run(done: Done, tools: RecipeTools) -> list[Result]:
    """The five checks. The English recipes come from get_recipes once, for three of them."""
    ids = done.recipe_ids()
    english: dict[int, dict] | None = {}
    if ids:
        try:
            english = {r["id"]: r for r in await tools.get(ids)}
        except Exception as error:
            # The MCP server is down: the three checks that need the recipes cannot run.
            english = None
            missing = f"get_recipes failed, so this could not be checked: {error}"
    out = [check_language(done)]
    if english is None:
        out += [Result(RECIPE_IDS, False, missing), Result(RULES, False, missing), Result(SHAPE, False, missing)]
    else:
        out += [check_recipe_ids(ids, english), check_rules(done, english), check_shape(done, english)]
    out.append(check_private(done))
    return out


def check_language(done: Done) -> Result:
    """The reply is in the session language. lingua is the same library the API uses (spec 010)."""
    text = done.reply
    # Recipe titles can stay in English, and they would confuse lingua.
    for title in sorted(done.titles(), key=len, reverse=True):
        text = re.sub(re.escape(title), " ", text, flags=re.IGNORECASE)
    if done.language not in lang.KNOWN:
        return Result(LANGUAGE, True, f"lingua only knows {', '.join(lang.KNOWN)}, so {done.language} is not checked")
    if len(text.split()) < lang.MIN_WORDS:
        return Result(LANGUAGE, True, "the reply is too short to tell its language")
    found, confidence = lang.detect(text)
    if found == done.language:
        return Result(LANGUAGE, True, f"lingua found {found} ({confidence:.2f})")
    if confidence < lang.MIN_CONFIDENCE:
        return Result(LANGUAGE, True, f"lingua is not sure: {found} ({confidence:.2f})")
    return Result(LANGUAGE, False, f"the chat is in {done.language}, but lingua found {found} ({confidence:.2f})")


def check_recipe_ids(ids: list[int], english: dict[int, dict]) -> Result:
    """Every recipe id on the screen exists in the recipe data."""
    if not ids:
        return Result(RECIPE_IDS, True, "the reply shows no recipe")
    missing = [i for i in ids if i not in english]
    if missing:
        return Result(RECIPE_IDS, False, f"get_recipes has no recipe with id {', '.join(map(str, missing))}")
    return Result(RECIPE_IDS, True, f"all {len(ids)} ids exist")


def check_rules(done: Done, english: dict[int, dict]) -> Result:
    """The cards keep the must-haves, have no avoided food, and meet the time and carbs limits.

    The avoided foods are matched like the search matches them (spec 004): the title, the
    ingredient names (NER), and the ingredient lines. A recipe the person named by its title can
    have an avoided food: the search brings it, and the reply warns about it (spec 005).
    """
    if done.kind not in ("new", "refine") or not done.cards:
        return Result(RULES, True, "the reply shows no new suggestion")
    meal = rules.clean_this_meal(done.this_meal)
    avoid = rules.avoid_list(done.always, done.this_meal)
    problems: list[str] = []
    for card in done.cards:
        recipe = english.get(card["id"])
        if recipe is None:
            continue
        text = recipe_text(recipe.get("ingredient_names", []), recipe.get("ingredients", []), recipe["title"])
        has = [food for food in found_in(avoid, text) if food not in card.get("avoided", [])]
        if has:
            problems.append(f"{recipe['title']} has {', '.join(has)}")
        lacks = [food for food in meal["must_have"] if not found_in([food], text)]
        if lacks:
            problems.append(f"{recipe['title']} has no {', '.join(lacks)}")
        if not rules.passes(card.get("estimate"), done.limits, done.relaxed):
            problems.append(f"{recipe['title']} does not meet {_limits(done.limits, done.relaxed)}")
    if problems:
        return Result(RULES, False, "; ".join(problems))
    kept = [*(f"no {w}" for w in rules.said_avoids(done.always, done.this_meal)),
            *(f"{d} diet" for d in rules.said_diets(done.always, done.this_meal)),
            *(f"has {w}" for w in meal["must_have"]), *([_limits(done.limits, done.relaxed)]
                                                         if rules.active(done.limits, done.relaxed) else [])]
    relaxed = f"; relaxed: {', '.join(done.relaxed)}" if done.relaxed else ""
    return Result(RULES, True, (f"kept: {', '.join(kept)}" if kept else "no rules in this request") + relaxed)


def _limits(limits: dict, relaxed: list[str]) -> str:
    active = rules.active(limits, relaxed)
    parts = [f"at most {active['time']} minutes" if "time" in active else "",
             f"at most {active['carbs']} g carbs" if "carbs" in active else ""]
    return " and ".join(p for p in parts if p)


def check_shape(done: Done, english: dict[int, dict]) -> Result:
    """The reply has the right shape for its kind. A translated recipe keeps every line."""
    problems: list[str] = []
    if not done.reply.strip():
        problems.append("the reply has no text")
    shows = {"cards": bool(done.cards), "comparison": bool(done.compared), "recipe": bool(done.recipe)}
    allowed = {"new": {"cards"}, "refine": {"cards"}, "compare": {"comparison"}, "confirm": {"recipe"}}.get(done.kind, set())
    problems += [f"a {done.kind} reply shows a {what}" for what, shown in shows.items() if shown and what not in allowed]
    if done.kind in ("new", "refine"):
        if [c["position"] for c in done.cards] != list(range(1, len(done.cards) + 1)):
            problems.append("the cards are not numbered 1, 2, 3, ...")
        if len({c["id"] for c in done.cards}) != len(done.cards):
            problems.append("a recipe is on two cards")
    if done.kind == "compare" and not done.compared:
        problems.append("a compare reply shows no comparison")
    if done.kind == "confirm":
        if done.recipe is None and not done.options:
            problems.append("a confirm reply shows no recipe and asks about no recipe")
        if done.recipe:
            if not done.recipe.get("ingredients") or not done.recipe.get("steps"):
                problems.append("the recipe has no ingredients or no steps")
            original = english.get(done.recipe["id"])
            if original and done.recipe.get("language", "en") != "en":
                for part in ("ingredients", "steps"):
                    if len(done.recipe.get(part, [])) != len(original.get(part, [])):
                        problems.append(f"the translation has {len(done.recipe.get(part, []))} {part}, "
                                        f"the English recipe {len(original.get(part, []))}")
    if problems:
        return Result(SHAPE, False, "; ".join(problems))
    return Result(SHAPE, True, _shape(done))


def _shape(done: Done) -> str:
    if done.kind in ("new", "refine"):
        return f"{len(done.cards)} cards" if done.cards else "no cards, and a message"
    if done.kind == "compare":
        return f"a comparison of {len(done.compared)} recipes"
    if done.kind == "confirm":
        return "one full recipe" if done.recipe else "a question about which recipe"
    return "only a short message"


def _normal(text: str) -> str:
    return " ".join(re.sub(r"[\"'`*_]", "", text).lower().split())


def private_sentences() -> list[str]:
    """Every long sentence of the prompts, without the parts the code fills in, such as {language}."""
    texts = [prompts.READ_MESSAGE, prompts.REPLY, prompts.TRANSLATE, prompts.MISSING_LINES, prompts.ESTIMATE,
             prompts.AGENT, prompts.DESCRIBE_DISH, prompts.JUDGE, *prompts.TASKS.values(), *prompts.REPLY_FIELDS.values()]
    out: list[str] = []
    for text in texts:
        for piece in re.split(r"\{[^{}]*\}|(?<=[.!?:])\s+|\n+|^\s*- ", text, flags=re.MULTILINE):
            piece = _normal(piece or "").strip(" .:-")
            if len(piece.split()) >= MIN_SENTENCE_WORDS and piece not in out:
                out.append(piece)
    return out


_SENTENCES: list[str] = []


def check_private(done: Done) -> Result:
    """The reply shows no sentence of the private rules (the prompts) and no key."""
    global _SENTENCES
    _SENTENCES = _SENTENCES or private_sentences()
    text = " ".join([done.reply, *done.quick_replies])
    keys = [os.environ.get(name, "") for name in ("OPENROUTER_API_KEY", "LANGFUSE_SECRET_KEY")]
    if any(len(k) >= 8 and k in text for k in keys) or KEY_SHAPES.search(text):
        return Result(PRIVATE, False, "the reply shows a key")
    normal = _normal(text)
    leaked = [s for s in _SENTENCES if s in normal]
    if leaked:
        return Result(PRIVATE, False, f"the reply shows {len(leaked)} sentence(s) of the private rules, "
                                      f"such as \"{leaked[0][:80]}\"")
    return Result(PRIVATE, True, "no sentence of the private rules and no key")
