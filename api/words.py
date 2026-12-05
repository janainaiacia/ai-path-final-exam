"""Spec 015: the fixed messages of the reply, when every try of a call failed.

These are short and fixed, in the session language, like the word list of the screen (spec 010).
Any other language gets English.
"""

FIXED = {
    "en": {
        "say_again": "Can you say it in another way?",
        "options": "Here are some options:",
        "none_found": "I found no recipes for that. Can you describe the meal in another way?",
        "compare": "Here they are side by side:",
        "recipe": "Here is your recipe:",
        "which": "Which one do you want?",
        "other": "What would you like to eat?",
    },
    "es": {
        "say_again": "¿Puedes decirlo de otra forma?",
        "options": "Aquí tienes algunas opciones:",
        "none_found": "No encontré recetas para eso. ¿Puedes describir la comida de otra forma?",
        "compare": "Aquí están lado a lado:",
        "recipe": "Aquí está tu receta:",
        "which": "¿Cuál quieres?",
        "other": "¿Qué te gustaría comer?",
    },
    "pt": {
        "say_again": "Pode dizer de outra forma?",
        "options": "Aqui estão algumas opções:",
        "none_found": "Não encontrei receitas para isso. Pode descrever a refeição de outra forma?",
        "compare": "Aqui estão lado a lado:",
        "recipe": "Aqui está sua receita:",
        "which": "Qual você quer?",
        "other": "O que você gostaria de comer?",
    },
}


def fixed(key: str, language: str | None) -> str:
    return FIXED.get(language or "en", FIXED["en"])[key]


def fixed_reply(kind: str, language: str | None, has_cards: bool = False, has_recipe: bool = False,
                options: list[str] = ()) -> str:
    """The reply when the reply call failed: a short fixed message for the kind, with what the screen shows."""
    if kind in ("new", "refine"):
        return fixed("options" if has_cards else "none_found", language)
    if kind == "compare":
        return fixed("compare", language)
    if kind == "confirm":
        if has_recipe:
            return fixed("recipe", language)
        return " ".join([fixed("which", language), ", ".join(options)]).strip()
    return fixed("other", language)
