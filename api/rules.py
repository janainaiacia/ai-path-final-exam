"""Spec 007: the code part of reading the message. The model suggests, and the code decides.

- The rules for always are only added, never removed by the model.
- A "new" message starts the rules of this meal again; a "refine" takes the model's full new list.
- Word flags become numbers, so the code can compare numbers.
"""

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
    raw = raw if isinstance(raw, dict) else {}
    avoid = words(raw.get("avoid"))
    return {
        "prefer": words(raw.get("prefer")),
        "avoid": avoid,
        "other_names": other_names(raw.get("other_names"), avoid),
        "diet": diet_name(raw.get("diet")),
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
    """The model can add a rule for always, but never remove one."""
    saved, from_model = clean_always(saved), clean_always(from_model)
    avoid = words(saved["avoid"] + from_model["avoid"])
    # The other names are written once. A saved list wins, so it cannot change later.
    names = {**from_model["other_names"], **saved["other_names"]}
    return {
        "prefer": words(saved["prefer"] + from_model["prefer"]),
        "avoid": avoid,
        "other_names": {w: names[w] for w in avoid if w in names},
        "diet": from_model["diet"] or saved["diet"],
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
    for diet in (always["diet"], meal["diet"]):
        if diet:
            out += words_of_groups(DIETS[diet])
    return words(out)


def said_avoids(always: dict, this_meal: dict) -> list[str]:
    """What the person said, not every word: "peanuts", "seafood", "vegetarian diet"."""
    always, meal = clean_always(always), clean_this_meal(this_meal)
    diets = [f"{d} diet" for d in (always["diet"], meal["diet"]) if d]
    return words(always["avoid"] + meal["avoid"] + diets)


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
    for diet, old_diets in ((after_always["diet"], (before_always["diet"], before_meal["diet"])),
                            (after_meal["diet"], (before_always["diet"], before_meal["diet"]))):
        if diet and diet not in old_diets:
            out_groups += DIETS[diet]
    result = {}
    if out_words:
        result["words"] = words(out_words)
    if out_groups:
        result["groups"] = words(out_groups)
    return result
