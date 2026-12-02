"""Spec 007: the code part of reading the message. The model suggests, and the code decides.

- The rules for always are only added, never removed by the model.
- A "new" message starts the rules of this meal again; a "refine" takes the model's full new list.
- Word flags become numbers, so the code can compare numbers.
"""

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


def clean_always(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    diet = raw.get("diet")
    return {
        "prefer": words(raw.get("prefer")),
        "avoid": words(raw.get("avoid")),
        "diet": diet.strip().lower() if isinstance(diet, str) and diet.strip() else None,
    }


def clean_this_meal(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    diet = raw.get("diet")
    return {
        "must_have": words(raw.get("must_have")),
        "prefer": words(raw.get("prefer")),
        "avoid": words(raw.get("avoid")),
        "diet": diet.strip().lower() if isinstance(diet, str) and diet.strip() else None,
        "max_minutes": number(raw.get("max_minutes")),
        "max_carbs_g": number(raw.get("max_carbs_g")),
        "flags": [f for f in words(raw.get("flags")) if f in FLAGS],
        **({"beat_ids": [i for i in raw["beat_ids"] if isinstance(i, int)]} if isinstance(raw.get("beat_ids"), list) else {}),
    }


def merge_always(saved: dict, from_model: dict) -> dict:
    """The model can add a rule for always, but never remove one."""
    saved, from_model = clean_always(saved), clean_always(from_model)
    return {
        "prefer": words(saved["prefer"] + from_model["prefer"]),
        "avoid": words(saved["avoid"] + from_model["avoid"]),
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
    """The avoids for always and the avoids of this meal, joined."""
    return words(clean_always(always)["avoid"] + clean_this_meal(this_meal)["avoid"])
