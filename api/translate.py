"""Spec 010: the translated recipe. Its own call writes it (spec 015), and this code checks every line.

A translation must not lose a line: a missing ingredient is a safety problem. The lines are
numbered, so the code knows which one is missing. A missing line is asked again from the
other model, with the whole recipe as context. A line still missing shows the English line.
Only a complete translation is saved.
"""

from dataclasses import dataclass, field
from typing import Protocol

from psycopg.rows import dict_row

import prompts
from answers import TranslationAnswer
from llm import PRIMARY, ChatModel, other_model, parsed, with_fallback
from store import Connect

PARTS = ("ingredients", "steps", "notes")


class TranslationTable(Protocol):
    async def read(self, recipe_id: int, language: str) -> dict | None: ...

    async def save(self, recipe_id: int, language: str, translation: dict, model: str) -> None: ...


class PostgresTranslations:
    def __init__(self, connect: Connect):
        self._connect = connect

    async def read(self, recipe_id: int, language: str) -> dict | None:
        async with await self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT title, ingredients, steps, notes FROM recipe_translations "
                "WHERE recipe_id = %s AND language = %s",
                (recipe_id, language),
            )
            return await cur.fetchone()

    async def save(self, recipe_id: int, language: str, translation: dict, model: str) -> None:
        async with await self._connect() as conn:
            # Two chats can pick the same recipe at the same time. The first row wins.
            await conn.execute(
                "INSERT INTO recipe_translations (recipe_id, language, title, ingredients, steps, notes, model) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (recipe_id, language, translation["title"], translation["ingredients"], translation["steps"],
                 translation["notes"], model),
            )


class MemoryTranslations:
    """The same table in memory, for the tests of the graph."""

    def __init__(self):
        self.rows: dict[tuple[int, str], dict] = {}

    async def read(self, recipe_id: int, language: str) -> dict | None:
        row = self.rows.get((recipe_id, language))
        return dict(row) if row else None

    async def save(self, recipe_id: int, language: str, translation: dict, model: str) -> None:
        self.rows.setdefault((recipe_id, language), dict(translation))


@dataclass
class Translated:
    recipe: dict
    # True when every line was translated. Only then is it saved.
    complete: bool
    # The lines that the first model missed, such as "steps 3". Empty when none.
    missing: list[str] = field(default_factory=list)
    retried: bool = False
    # The missing-lines call, when it ran.
    tokens: int = 0
    cost: float = 0.0
    model: str | None = None
    # The first translation call: its tokens, cost, and model.
    first: tuple[int, float, str | None] = (0, 0.0, None)


def numbered(recipe: dict) -> dict:
    """The recipe parts as numbered lines, so the model returns a translation for each number."""
    return {part: {str(n): line for n, line in enumerate(recipe[part], 1)} for part in PARTS}


def lines(raw, count: int) -> list[str | None]:
    """The translated lines in order. None where a line is missing or empty."""
    raw = raw if isinstance(raw, dict) else {}
    out = []
    for n in range(1, count + 1):
        value = raw.get(str(n))
        out.append(value.strip() if isinstance(value, str) and value.strip() else None)
    return out


def read_translation(raw, recipe: dict) -> dict:
    """What the model wrote, part by part, with None for each missing line."""
    raw = raw if isinstance(raw, dict) else {}
    title = raw.get("title")
    return {
        "title": title.strip() if isinstance(title, str) and title.strip() else None,
        **{part: lines(raw.get(part), len(recipe[part])) for part in PARTS},
    }


def missing_lines(translation: dict) -> dict[str, list[int]]:
    """The numbers of the missing lines, by part. The title counts as part "title", line 1."""
    out = {}
    if translation["title"] is None:
        out["title"] = [1]
    for part in PARTS:
        numbers = [n for n, line in enumerate(translation[part], 1) if line is None]
        if numbers:
            out[part] = numbers
    return out


def fill(translation: dict, raw) -> dict:
    """Put the lines from a retry into the translation. Only the lines that were missing."""
    raw = raw if isinstance(raw, dict) else {}
    out = {"title": translation["title"], **{part: list(translation[part]) for part in PARTS}}
    if out["title"] is None:
        title = raw.get("title")
        out["title"] = title.strip() if isinstance(title, str) and title.strip() else None
    for part in PARTS:
        got = lines(raw.get(part), len(out[part]))
        out[part] = [line if line is not None else got[n] for n, line in enumerate(out[part])]
    return out


def with_english(translation: dict, recipe: dict) -> dict:
    """The recipe in the person's language, with the English line where one is still missing."""
    return {
        "title": translation["title"] or recipe["title"],
        **{part: [line or recipe[part][n] for n, line in enumerate(translation[part])] for part in PARTS},
    }


async def translate_recipe(model: ChatModel, recipe: dict, language: str) -> Translated | None:
    """Spec 015: the translation call, on its own, so it runs at the same time as the picture.

    None when every try failed: then the recipe shows in English, and the next pick tries again.
    """
    tried = await with_fallback(
        "translate the recipe",
        lambda chosen, timeout: model.complete(
            prompts.translate(recipe, language), temperature=0, think=False, schema=TranslationAnswer, model=chosen,
            timeout=timeout, name="translate the recipe"),
        parsed(TranslationAnswer),
    )
    if tried.failed:
        return None
    done = await complete_translation(model, recipe, language, tried.value.model_dump(), tried.model or PRIMARY)
    done.first = (tried.tokens, tried.cost, tried.model)
    return done


async def complete_translation(model: ChatModel, recipe: dict, language: str, raw, first_model: str) -> Translated:
    """Check the translation, and ask the other model for the missing lines (spec 010)."""
    translation = read_translation(raw, recipe)
    missing = missing_lines(translation)
    result = Translated(recipe=with_english(translation, recipe), complete=not missing,
                        missing=[f"{part} {', '.join(map(str, ns))}" for part, ns in missing.items()])
    if not missing:
        return result
    result.retried = True
    tried = await with_fallback(
        "translate the missing lines",
        lambda chosen, timeout: model.complete(
            prompts.missing_lines(recipe, language, translation, missing), temperature=0, think=False,
            schema=TranslationAnswer, model=chosen, timeout=timeout, name="translate the missing lines"),
        parsed(TranslationAnswer),
        # Only the other model: a different model is less likely to make the same mistake again.
        tries=(other_model(first_model),),
    )
    result.tokens, result.cost, result.model = tried.tokens, tried.cost, tried.model or other_model(first_model)
    if tried.failed:
        # The English line stays where a line is missing, and nothing is saved.
        return result
    translation = fill(translation, tried.value.model_dump())
    result.recipe = with_english(translation, recipe)
    result.complete = not missing_lines(translation)
    return result
