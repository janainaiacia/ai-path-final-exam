"""Spec 013: the picture of the dish. One picture for each recipe id, made the first time it is picked.

First the chat model reads the recipe and writes one sentence about how the finished dish looks.
The image model only draws words: with "eggs" in them it draws an egg, even when the eggs are for
the breading. The prompt is a fixed English template that the code fills from the recipe data. No text from the
person goes into it. The image model answers with a picture, the API makes it smaller, and saves it
as WebP bytes in `recipe_images`. The screen loads it from /recipes/{id}/image.
"""

import base64
import io
from dataclasses import dataclass
from typing import Protocol

import httpx
from PIL import Image
from psycopg.rows import dict_row

import tracing
from store import Connect

IMAGE_MODEL = "black-forest-labs/flux.2-klein-4b"
# The saved picture is at most this many pixels wide and high.
MAX_SIZE = 512
INGREDIENT_NAMES = 5
# The description is one sentence. A longer answer is cut, so a strange answer cannot fill the prompt.
DESCRIPTION_MAX_CHARS = 400
TEMPLATE = "Food photography of {title}. {description} Served on a plate, natural light, no text, no people."
# When the description call fails or writes nothing, the picture is still made from the ingredient names.
BACKUP = "The finished, cooked dish, made with {ingredients}."


def backup_description(recipe: dict) -> str:
    """The first short ingredient names, from the recipe data. Not the lines: "1 can Fri chik" becomes a can."""
    names = list(dict.fromkeys(n.strip() for n in recipe.get("ingredient_names", []) if n.strip()))[:INGREDIENT_NAMES]
    return BACKUP.format(ingredients=", ".join(names))


def clean_description(text: str) -> str:
    """One line, at most DESCRIPTION_MAX_CHARS, ending with a period. "" when the model wrote nothing."""
    line = " ".join((text or "").split()).strip(' "')
    if len(line) > DESCRIPTION_MAX_CHARS:
        line = line[:DESCRIPTION_MAX_CHARS].rsplit(" ", 1)[0]
    if line and line[-1] not in ".!":
        line += "."
    return line


async def describe(model, recipe: dict):
    """The chat model reads the recipe and writes how the finished dish looks (spec 013).

    With the fallback rule of spec 015. "" when every try failed: then the ingredient names are used.
    """
    import prompts
    from llm import with_fallback

    def check(answer):
        line = clean_description(answer.text)
        if not line:
            raise ValueError("the description is empty")
        return line

    tried = await with_fallback(
        "describe the dish",
        lambda chosen, timeout: model.complete(prompts.describe_dish(recipe), temperature=0, think=False, model=chosen,
                                               timeout=timeout, name="describe the dish"),
        check,
    )
    return tried.value or "", tried


def prompt_for(recipe: dict, description: str = "") -> str:
    """The English title and the description. Only recipe data, never the person's message."""
    return TEMPLATE.format(title=recipe["title"].strip(), description=description or backup_description(recipe))


def address(recipe_id: int) -> str:
    """Where the screen loads the picture from."""
    return f"/recipes/{recipe_id}/image"


def shrink(raw: bytes) -> bytes:
    """At most MAX_SIZE x MAX_SIZE, compressed as WebP. A smaller picture is not made bigger."""
    with Image.open(io.BytesIO(raw)) as picture:
        picture = picture.convert("RGB")
        picture.thumbnail((MAX_SIZE, MAX_SIZE))
        out = io.BytesIO()
        picture.save(out, format="WEBP", quality=80)
        return out.getvalue()


@dataclass
class MadePicture:
    data: bytes
    model: str
    # The real cost of the call in US dollars, as OpenRouter reports it. 0 when it does not say.
    cost: float = 0.0


class ImageModel(Protocol):
    async def make(self, prompt: str) -> MadePicture: ...


class OpenRouterImages:
    """The OpenRouter Images API. This model is not served by chat completions.

    It takes an aspect ratio, not a size in pixels, so the API makes the picture smaller itself.
    The picture comes back inside the answer as base64, not as a link that stops working later.
    """

    URL = "https://openrouter.ai/api/v1/images"

    def __init__(self, api_key: str, timeout: float = 60):
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout

    async def make(self, prompt: str) -> MadePicture:
        # This call does not use the OpenAI client, so it is recorded on Langfuse by hand (spec 014).
        with tracing.generation("make the picture", IMAGE_MODEL, prompt) as recorded:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(self.URL, headers=self._headers, json={
                    "model": IMAGE_MODEL, "prompt": prompt, "n": 1, "aspect_ratio": "1:1",
                    "output_format": "png", "response_format": "b64_json",
                })
            response.raise_for_status()
            body = response.json()
            cost = (body.get("usage") or {}).get("cost")
            made = MadePicture(base64.b64decode(body["data"][0]["b64_json"]), IMAGE_MODEL,
                               float(cost) if isinstance(cost, (int, float)) else 0.0)
            # The image model is priced by picture, not by token, so the cost is the one OpenRouter reports.
            recorded.update(output=f"a picture of {len(made.data)} bytes", cost_details={"total": made.cost})
            return made


class PictureTable(Protocol):
    async def read(self, recipe_id: int) -> bytes | None: ...

    async def saved_ids(self, recipe_ids: list[int]) -> set[int]: ...

    async def save(self, recipe_id: int, data: bytes, model: str) -> None: ...


class PostgresPictures:
    def __init__(self, connect: Connect):
        self._connect = connect

    async def read(self, recipe_id: int) -> bytes | None:
        async with await self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT image FROM recipe_images WHERE recipe_id = %s", (recipe_id,))
            row = await cur.fetchone()
            return bytes(row["image"]) if row else None

    async def saved_ids(self, recipe_ids: list[int]) -> set[int]:
        if not recipe_ids:
            return set()
        async with await self._connect() as conn, conn.cursor() as cur:
            await cur.execute("SELECT recipe_id FROM recipe_images WHERE recipe_id = ANY(%s::bigint[])",
                              (list(recipe_ids),))
            return {row[0] for row in await cur.fetchall()}

    async def save(self, recipe_id: int, data: bytes, model: str) -> None:
        async with await self._connect() as conn:
            # Two chats can pick the same recipe at the same time. The first picture wins.
            await conn.execute(
                "INSERT INTO recipe_images (recipe_id, image, model) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (recipe_id, data, model),
            )


class MemoryPictures:
    """The same table in memory, for the tests of the graph."""

    def __init__(self):
        self.rows: dict[int, bytes] = {}

    async def read(self, recipe_id: int) -> bytes | None:
        return self.rows.get(recipe_id)

    async def saved_ids(self, recipe_ids: list[int]) -> set[int]:
        return {i for i in recipe_ids if i in self.rows}

    async def save(self, recipe_id: int, data: bytes, model: str) -> None:
        self.rows.setdefault(recipe_id, data)
