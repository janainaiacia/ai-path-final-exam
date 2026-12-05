"""Spec 004: does a recipe have an ingredient? Used by the avoid and must-have filters.

The check looks in the title, the ingredient names (NER), and the ingredient lines, in small letters.
The title counts because some recipes do not list their main food: "Chicken For 6" lists only
"6 boneless breasts".
A word also counts inside a longer word: "nut" is found in "walnuts", "mushroom" in
"cream of mushroom soup". The cost is that "egg" is also found in "eggplant". For an
avoided food that is the safe side: the person can lose a recipe, but never gets the food.
"""

from collections.abc import Iterable


def singular(term: str) -> str:
    """"berries" -> "berry", "tomatoes" -> "tomato", "mushrooms" -> "mushroom".

    Only the last word changes: "green peppers" -> "green pepper".
    The singular is inside the plural ("tomato" in "tomatoes"), so one check finds both.
    """
    words = " ".join(term.lower().split()).split(" ")
    last = words[-1]
    if len(last) > 3 and not last.endswith(("ss", "us")):
        if last.endswith("ies"):
            last = last[:-3] + "y"
        elif last.endswith(("oes", "ches", "shes", "xes", "zes")):
            last = last[:-2]
        elif last.endswith("s"):
            last = last[:-1]
    words[-1] = last
    return " ".join(words)


def recipe_text(ner: Iterable[str], ingredients: Iterable[str], title: str = "") -> str:
    return " | ".join([title, *ner, *ingredients]).lower()


def forms(term: str) -> list[str]:
    """The texts to look for. Usually only the singular, because it is inside the plural.

    A word that ends in "y" changes in the plural ("berry" -> "strawberries"), so its
    "ies" form is checked too.
    """
    one = singular(term)
    if one.endswith("y") and len(one) > 2 and one[-2] not in "aeiou":
        return [one, one[:-1] + "ies"]
    return [one]


def found_in(terms: Iterable[str], text: str) -> list[str]:
    """The terms that the recipe text contains, as the person wrote them."""
    return [term for term in terms if term.strip() and any(form in text for form in forms(term))]
