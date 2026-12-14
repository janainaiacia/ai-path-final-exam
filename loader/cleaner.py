"""Spec 002: turn one RecipeNLG row into one clean recipe, or None.

The cleaner does not read the dataset, write to the database, or call a model.
It only receives one row and decides if the row is a real recipe.
"""

import ast
import json
import re
from dataclasses import dataclass

# The steps must contain at least one of these words, so a row such as
# "Double recipe for more chicken." is not kept as a recipe.
COOKING_WORDS = """
    add arrange bake baste beat blend boil braise bring broil brown brush chill chop coat
    combine cook cool cover cream crumble crush cut dice dip dissolve divide drain drizzle drop
    dust fill fold freeze fry garnish glaze grate grease grill heat knead layer line marinate
    mash melt microwave mince mix peel place pour preheat press process puree put reduce
    refrigerate remove roast roll rub saute sauté scramble season serve shake shape shred sift
    simmer slice soak spoon spread sprinkle steam stir strain stuff toast top toss transfer trim
    wash whip whisk wrap
""".split()

_COOKING_RE = re.compile(
    r"\b(" + "|".join(map(re.escape, COOKING_WORDS)) + r")(s|es|d|ed|ing)?\b",
    re.IGNORECASE,
)

# A note starts with a label, such as "Note:", "(note)", "TIP:", or "Variation:".
# The label must end with ":", ")", "-", or ".", or be the whole line, so a step
# such as "Tip the cake onto a rack." is not a note.
_LABEL_RE = re.compile(
    r"^[\s*(\[-]*(notes?|tips?|hints?|variations?)\s*([:)\].-]+\s*|$)",
    re.IGNORECASE,
)

# A note can also be a suggestion, such as "You can add onions as well if desired."
# or "*Can also use blueberries or cherries."
_SUGGESTION_RE = re.compile(
    r"^[\s*(\[-]*(you (can|may|could)|(can|may) also)\b",
    re.IGNORECASE,
)


# A line with no letter, such as "1.", ").", or "!", tells nothing about how to cook. The dataset
# split some recipes into sentences, so the numbers of the old paragraphs became lines of their own.
_HAS_LETTER_RE = re.compile(r"[A-Za-z]")


@dataclass(frozen=True)
class CleanRecipe:
    id: int
    title: str
    ingredients: list[str]
    steps: list[str]
    notes: list[str]
    ner: list[str]
    link: str | None
    source: str | None


def _read_list(raw) -> list[str] | None:
    """Read text that looks like a list, such as '["1 egg", "1 c. sugar"]'.

    Returns the non-empty items, or None when the text is not a list of strings.
    """
    if not isinstance(raw, str):
        return None
    value = None
    for parse in (json.loads, ast.literal_eval):
        try:
            value = parse(raw)
            break
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            continue
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return [_one_line(item) for item in value if item.strip()]


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _text_or_none(raw) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw.strip()


def split_steps_and_notes(directions: list[str]) -> tuple[list[str], list[str]]:
    """Split the directions into steps (how to cook) and notes (suggestions).

    A label alone, such as "Variation:" or "NOTES :", is not kept. It means
    that every line after it is a note too. A line with no letter, such as "2.", is not kept.
    """
    steps: list[str] = []
    notes: list[str] = []
    in_notes = False
    for line in directions:
        if not _HAS_LETTER_RE.search(line):
            continue
        label = _LABEL_RE.match(line)
        if label:
            text = line[label.end():].strip()
            if text:
                notes.append(text)
            else:
                in_notes = True
        elif in_notes or _SUGGESTION_RE.match(line):
            notes.append(line.lstrip("*- "))
        else:
            steps.append(line)
    return steps, notes


def explains_what_to_do(steps: list[str]) -> bool:
    return any(_COOKING_RE.search(step) for step in steps)


def clean_row(row: dict) -> CleanRecipe | None:
    """Return a clean recipe, or None when the row must be dropped."""
    recipe_id = row.get("Unnamed: 0")
    if not isinstance(recipe_id, int) or isinstance(recipe_id, bool):
        return None

    title = _one_line(row.get("title") or "")
    if not re.search(r"[A-Za-z]", title):
        return None

    ingredients = _read_list(row.get("ingredients"))
    directions = _read_list(row.get("directions"))
    ner = _read_list(row.get("NER"))
    if not ingredients or not directions or ner is None:
        return None
    steps, notes = split_steps_and_notes(directions)
    # A recipe with only notes, or with steps that do not say how to cook, is dropped.
    if not explains_what_to_do(steps):
        return None

    return CleanRecipe(
        id=recipe_id,
        title=title,
        ingredients=ingredients,
        steps=steps,
        notes=notes,
        ner=[name.lower() for name in ner],
        link=_text_or_none(row.get("link")),
        source=_text_or_none(row.get("source")),
    )
