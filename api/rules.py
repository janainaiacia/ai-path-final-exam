"""Spec 007: the code part of reading the message. The model suggests, and the code decides.

- The rules for always are only added, never removed by the model. They are saved in long-term
  memory (spec 012), so a person can have more than one diet, such as vegetarian and gluten-free.
- A "new" message starts the rules of this meal again; a "refine" takes the model's full new list.
- Word flags become numbers, so the code can compare numbers.
"""

import re

from diets import DIETS, groups_of, words_of_groups

LOW_CARB_MAX_G = 20  # one serving
QUICK_MAX_MINUTES = 30
FLAGS = ("quick", "low_carb", "faster", "less_carbs")


def words(values) -> list[str]:
    """Small letters, no empty words, no repeats, same order."""
    out = []
    for value in values if isinstance(values, list) else []:
        if isinstance(value, str) and value.strip() and value.strip().lower() not in out:
            out.append(value.strip().lower())
    return out


def number(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return int(value)


def diet_name(value) -> str | None:
    """Only a diet from my list (spec 008). For any other diet, the model writes avoid words."""
    name = value.strip().lower() if isinstance(value, str) else ""
    return name if name in DIETS else None


def other_names(raw, avoid: list[str]) -> dict[str, list[str]]:
    """The other names of one avoided food, such as {"shrimp": ["prawn", "scampi"]}.

    Kept only for an avoid word that is still in the list, and not for a group name,
    because a group name already has its fixed words.
    """
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for word in avoid:
        names = [n for n in words(raw.get(word)) if n != word]
        if names and not groups_of(word):
            out[word] = names
    return out


def clean_always(raw) -> dict:
    """The rules for always. The model writes one "diet"; the saved rules have a list of "diets"."""
    raw = raw if isinstance(raw, dict) else {}
    avoid = words(raw.get("avoid"))
    saved_diets = raw.get("diets") if isinstance(raw.get("diets"), list) else []
    diets = [d for d in (diet_name(v) for v in [*saved_diets, raw.get("diet")]) if d]
    return {
        "prefer": words(raw.get("prefer")),
        "avoid": avoid,
        "other_names": other_names(raw.get("other_names"), avoid),
        "diets": words(diets),
    }


def clean_this_meal(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    diet = raw.get("diet")
    avoid = words(raw.get("avoid"))
    return {
        "must_have": words(raw.get("must_have")),
        "prefer": words(raw.get("prefer")),
        "avoid": avoid,
        "other_names": other_names(raw.get("other_names"), avoid),
        "diet": diet_name(diet),
        "max_minutes": number(raw.get("max_minutes")),
        "max_carbs_g": number(raw.get("max_carbs_g")),
        "flags": [f for f in words(raw.get("flags")) if f in FLAGS],
        **({"beat_ids": [i for i in raw["beat_ids"] if isinstance(i, int)]} if isinstance(raw.get("beat_ids"), list) else {}),
    }


def merge_always(saved: dict, from_model: dict) -> dict:
    """The model can add a rule for always, but never remove one. A new diet is added, so
    "I'm celiac" after "I'm vegetarian" keeps both."""
    saved, from_model = clean_always(saved), clean_always(from_model)
    avoid = words(saved["avoid"] + from_model["avoid"])
    # The other names are written once. A saved list wins, so it cannot change later.
    names = {**from_model["other_names"], **saved["other_names"]}
    return {
        "prefer": words(saved["prefer"] + from_model["prefer"]),
        "avoid": avoid,
        "other_names": {w: names[w] for w in avoid if w in names},
        "diets": words(saved["diets"] + from_model["diets"]),
    }


def next_this_meal(kind: str, saved: dict, from_model: dict, refers_to: list[int], latest_ids: list[int]) -> dict:
    """The rules of this meal after this message.

    new: only the rules of this message. refine: the model's full new list, so "actually,
    mushrooms are fine" can remove a rule. Any other kind does not change the meal.
    """
    if kind not in ("new", "refine"):
        return clean_this_meal(saved)
    meal = clean_this_meal(from_model)
    if kind == "refine":
        # The other names already saved for a word win, so a later message uses the same list.
        meal["other_names"].update({w: n for w, n in clean_this_meal(saved)["other_names"].items() if w in meal["avoid"]})
    # Word flags become numbers. A number the person gave is kept when it is stricter.
    if "low_carb" in meal["flags"]:
        meal["max_carbs_g"] = min(meal["max_carbs_g"] or LOW_CARB_MAX_G, LOW_CARB_MAX_G)
    if "quick" in meal["flags"]:
        meal["max_minutes"] = min(meal["max_minutes"] or QUICK_MAX_MINUTES, QUICK_MAX_MINUTES)
    # "faster" and "less carbs" need the estimated minutes and carbs of the recipes to beat.
    # The estimates do not exist yet, so the code keeps which recipes to beat.
    if {"faster", "less_carbs"} & set(meal["flags"]):
        meal["beat_ids"] = refers_to or latest_ids
    return meal


def avoid_list(always: dict, this_meal: dict) -> list[str]:
    """Every word the search must avoid: the avoids for always and of this meal, joined.

    A group name, such as "seafood", becomes all the words of its groups. Another word comes
    with its other names, such as shrimp with prawn and scampi. A diet becomes the words of its groups.
    """
    always, meal = clean_always(always), clean_this_meal(this_meal)
    names = {**meal["other_names"], **always["other_names"]}
    out: list[str] = []
    for word in always["avoid"] + meal["avoid"]:
        out += words_of_groups(groups_of(word)) or [word, *names.get(word, [])]
    for diet in [*always["diets"], meal["diet"]]:
        if diet:
            out += words_of_groups(DIETS[diet])
    return words(out)


def left_out_of_request(always: dict, this_meal: dict, request: list[str]) -> list[dict]:
    """The foods the request names that a diet or an avoid leaves out (spec 008).

    "chicken milanesa" for a vegetarian gives [{"food": "chicken", "rule": "vegetarian diet"}].
    The search still leaves the food out. This only lets the reply say why, instead of saying
    that the dish is not in the collection. A food counts only as a whole word, with its plural,
    so "graham crackers" does not name ham, and "eggplant" does not name egg.
    """
    always, meal = clean_always(always), clean_this_meal(this_meal)
    text = " ".join(r for r in request if isinstance(r, str)).lower()
    names = {**meal["other_names"], **always["other_names"]}
    rules: list[tuple[str, list[str]]] = []
    for word in always["avoid"] + meal["avoid"]:
        rules.append((f"avoid {word}", words_of_groups(groups_of(word)) or [word, *names.get(word, [])]))
    for diet in [*always["diets"], meal["diet"]]:
        if diet:
            rules.append((f"{diet} diet", words_of_groups(DIETS[diet])))
    out: list[dict] = []
    for rule, foods in rules:
        for food in foods:
            if _names_food(text, food) and food not in [o["food"] for o in out]:
                out.append({"food": food, "rule": rule})
    return out


def _names_food(text: str, food: str) -> bool:
    stem = food.lower().strip()
    if not stem:
        return False
    if stem.endswith("y") and len(stem) > 2 and stem[-2] not in "aeiou":
        pattern = re.escape(stem[:-1]) + r"(y|ies)"
    else:
        pattern = re.escape(stem) + r"(s|es)?"
    return re.search(r"\b" + pattern + r"\b", text) is not None


def said_avoids(always: dict, this_meal: dict) -> list[str]:
    """The foods the person said to avoid, not every word: "peanuts", "seafood"."""
    always, meal = clean_always(always), clean_this_meal(this_meal)
    return words(always["avoid"] + meal["avoid"])


def said_diets(always: dict, this_meal: dict) -> list[str]:
    """The diets the person follows, such as "vegetarian". Kept apart from the foods, so the reply
    does not read a diet as an ingredient, or as a tag on the recipe."""
    always, meal = clean_always(always), clean_this_meal(this_meal)
    return words([d for d in [*always["diets"], meal["diet"]] if d])


def new_avoids(before_always: dict, before_meal: dict, after_always: dict, after_meal: dict) -> dict:
    """The avoids that this message added, for the reply to show (spec 008).

    words: the words the model wrote, with their other names, so the person can fix them.
    groups: the groups of a group name or a diet, because their fixed list is long.
    """
    before_always, before_meal = clean_always(before_always), clean_this_meal(before_meal)
    after_always, after_meal = clean_always(after_always), clean_this_meal(after_meal)
    old = set(before_always["avoid"] + before_meal["avoid"])
    names = {**after_meal["other_names"], **after_always["other_names"]}
    out_words: list[str] = []
    out_groups: list[str] = []
    for word in after_always["avoid"] + after_meal["avoid"]:
        if word in old:
            continue
        if groups_of(word):
            out_groups += groups_of(word)
        else:
            out_words += [word, *names.get(word, [])]
    old_diets = {*before_always["diets"], before_meal["diet"]}
    for diet in [*after_always["diets"], after_meal["diet"]]:
        if diet and diet not in old_diets:
            out_groups += DIETS[diet]
    result = {}
    if out_words:
        result["words"] = words(out_words)
    if out_groups:
        result["groups"] = words(out_groups)
    return result


# Spec 009: the time and nutrition rules, checked against the estimates.
# "time" is the most total minutes, "carbs" the most grams of carbs in one serving.
RULES = ("time", "carbs")


def limits(this_meal: dict, beat: dict[int, dict]) -> dict:
    """The limits of this meal, as numbers. A limit that does not apply is None.

    "faster" and "less carbs" must beat the recipes in beat_ids, so the limit is one
    less than the best of them. When none of them has an estimate, there is nothing to beat.
    """
    meal = clean_this_meal(this_meal)
    out = {"time": meal["max_minutes"], "carbs": meal["max_carbs_g"]}
    for flag, rule, number_field in (("faster", "time", "total_minutes"), ("less_carbs", "carbs", "carbs_g")):
        known = [beat[i][number_field] for i in meal.get("beat_ids", []) if i in beat]
        if flag in meal["flags"] and known:
            best = min(known) - 1
            out[rule] = best if out[rule] is None else min(out[rule], best)
    return out


def active(limits_: dict, relaxed=()) -> dict:
    return {rule: value for rule, value in limits_.items() if value is not None and rule not in relaxed}


def passes(estimate: dict | None, limits_: dict, relaxed=()) -> bool:
    """A recipe with no estimate never passes a time or nutrition rule, because I cannot check it."""
    rules_ = active(limits_, relaxed)
    if not rules_:
        return True
    if estimate is None:
        return False
    if "time" in rules_ and estimate["total_minutes"] > rules_["time"]:
        return False
    return not ("carbs" in rules_ and estimate["carbs_g"] > rules_["carbs"])


def newest_rules(before: dict, after: dict) -> list[str]:
    """The time or nutrition rules that this message added. They win when a rule must be relaxed (spec 007)."""
    old, new = limits(before, {}), limits(after, {})
    old_flags, new_flags = set(clean_this_meal(before)["flags"]), set(clean_this_meal(after)["flags"])
    out = []
    for rule, flag in (("time", "faster"), ("carbs", "less_carbs")):
        if (new[rule] is not None and new[rule] != old[rule]) or (flag in new_flags - old_flags):
            out.append(rule)
    return out


NUMBER_OF_RULE = {"time": "total_minutes", "carbs": "carbs_g"}


def order_by_newest(recipes: list[dict], newest: list[str]) -> list[dict]:
    """The recipes with the best number of the newest rule first, such as the fastest for "faster".

    The order has one right answer, so the code does it, not the agent. A tie keeps the agent's order.
    A recipe with no estimate goes last.
    """
    fields = [NUMBER_OF_RULE[rule] for rule in newest if rule in NUMBER_OF_RULE]
    if not fields:
        return recipes

    def key(recipe: dict):
        estimate = recipe.get("estimate")
        return (0, *(estimate[f] for f in fields)) if estimate else (1,)

    return sorted(recipes, key=key)


def prefer_words(always: dict, this_meal: dict) -> list[str]:
    """The saved prefers and the prefers of this meal. They push the search, they do not filter."""
    return words(clean_always(always)["prefer"] + clean_this_meal(this_meal)["prefer"])


def describe_always(always: dict) -> list[str]:
    """The rules for always in short words, like describe_meal, so a compare reply knows what "best" means."""
    always = clean_always(always)
    out = [f"No {w}" for w in always["avoid"]] + list(always["diets"]) + [f"Prefer {w}" for w in always["prefer"]]
    return [text[0].upper() + text[1:] for text in out]


def describe_meal(this_meal: dict) -> list[str]:
    """The rules of this meal in short words, for the Context part of Insights (spec 012).

    "Faster" and "fewer carbs" are said without a number, because the number depends on the
    estimates of the recipes to beat.
    """
    meal = clean_this_meal(this_meal)
    out = [f"With {w}" for w in meal["must_have"]]
    out += [f"No {w}" for w in meal["avoid"]]
    if meal["diet"]:
        out.append(meal["diet"].capitalize())
    if meal["max_minutes"]:
        out.append(f"{'Quick · ' if 'quick' in meal['flags'] else ''}max {meal['max_minutes']} min")
    if meal["max_carbs_g"]:
        out.append(f"{'Low carb · ' if 'low_carb' in meal['flags'] else ''}max {meal['max_carbs_g']} g carbs")
    if "faster" in meal["flags"]:
        out.append("Faster than the earlier list")
    if "less_carbs" in meal["flags"]:
        out.append("Fewer carbs than the earlier list")
    out += [f"Prefer {w}" for w in meal["prefer"]]
    return [text[0].upper() + text[1:] for text in out]
