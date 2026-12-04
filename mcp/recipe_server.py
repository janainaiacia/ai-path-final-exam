"""Spec 005: the MCP server with the two recipe tools. It only reads the recipes table.

Start it with `python recipe_server.py`. It listens on http://0.0.0.0:8000/mcp.

Spec 014: each tool call is part of the trace of the message that called it. The MCP SDK reads the
trace id that the API sends inside the call and makes the span of the tool call. This server adds
its own steps inside that span, and sends them to Langfuse when the Langfuse keys are set.
"""

import logging
import os
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext

import psycopg
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from common.embedder import MODEL as EMBEDDING_MODEL
from common.embedder import OpenRouterEmbedder
from common.search import DEFAULT_COUNT, Embed, search

MAX_RESULTS = 20

Connect = Callable[[], AbstractContextManager[psycopg.Connection]]
# Records one step on Langfuse, such as trace(name="read the recipes table"). It does nothing when traces are off.
Trace = Callable[..., AbstractContextManager]


def no_trace(*, name: str, **details) -> AbstractContextManager:
    return nullcontext()


class RecipeSummary(BaseModel):
    """A short result: enough to choose, without the steps."""

    id: int
    title: str
    ingredient_names: list[str]
    score: float
    """How close the recipe's meaning is to the search words, from 0 to 1."""
    close: bool
    """The score is high enough to be a good match. A named recipe is always close."""
    named: bool
    """The search words named this recipe by its title."""
    avoided: list[str]
    """Only for a named recipe: the avoided ingredients it has."""


class Recipe(BaseModel):
    id: int
    title: str
    ingredients: list[str]
    ingredient_names: list[str]
    """The short names from the NER column, such as "rice", without amounts."""
    steps: list[str]
    notes: list[str]


def build_server(connect: Connect, embed: Embed, trace: Trace = no_trace) -> MCPServer:
    mcp = MCPServer(
        "tastyai-recipes",
        instructions="Read-only access to about 200K English recipes from RecipeNLG.",
    )

    @mcp.tool()
    def search_recipes(
        query: str,
        count: int = DEFAULT_COUNT,
        must_have: list[str] | None = None,
        avoid: list[str] | None = None,
        leave_out_ids: list[int] | None = None,
        title_lookup: bool = True,
    ) -> list[RecipeSummary]:
        """Find recipes by title and by meaning. Returns short results, without the steps.

        Args:
            query: The search words, in English, such as "quick Italian chicken" or a dish name.
            count: How many recipes to return. The default is 3, and the most is 20.
            must_have: Ingredients every recipe must have, such as ["chicken"].
            avoid: Ingredients no recipe may have, such as ["mushrooms"]. A recipe named by its
                title still comes back, and its "avoided" field says which ones it has.
            leave_out_ids: Recipe ids already shown in this chat, so they are not suggested again.
            title_lookup: Look for a recipe named by its title first. Turn it off when the person
                did not name a dish, so general words such as "chicken" do not match a title.
        """
        count = max(1, min(count, MAX_RESULTS))

        def traced_embed(texts: list[str]) -> list[list[float]]:
            with trace(name="embed the search words", as_type="embedding", model=EMBEDDING_MODEL, input=texts):
                return embed(texts)

        with trace(name="search the recipes table"), connect() as conn:
            found = search(conn, traced_embed, query, count, must_have or [], avoid or [], leave_out_ids or [],
                           title_lookup)
        return [
            RecipeSummary(
                id=r.id, title=r.title, ingredient_names=r.ner, score=round(r.score, 3),
                close=r.close, named=r.named, avoided=r.avoided,
            )
            for r in found
        ]

    @mcp.tool()
    def get_recipes(ids: list[int]) -> list[Recipe]:
        """Read full recipes: title, ingredients, ingredient names, steps, and notes.

        Args:
            ids: One or more recipe ids. The recipes come back in the same order.
                An id that does not exist is left out.
        """
        wanted = list(dict.fromkeys(ids))  # without repeated ids, in the same order
        with trace(name="read the recipes table"), connect() as conn:
            rows = conn.execute(
                "SELECT id, title, ingredients, ner, steps, notes FROM recipes WHERE id = ANY(%s::bigint[])",
                (wanted,),
            ).fetchall()
        by_id = {row[0]: Recipe(id=row[0], title=row[1], ingredients=row[2], ingredient_names=row[3], steps=row[4],
                                notes=row[5]) for row in rows}
        return [by_id[i] for i in wanted if i in by_id]

    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    database_url = os.environ["DATABASE_URL"]
    embedder = OpenRouterEmbedder(os.environ.get("OPENROUTER_API_KEY", ""))
    trace = no_trace
    if os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"):
        from langfuse import Langfuse

        # The default filter already sends the MCP SDK's span of each tool call: it has gen_ai attributes.
        trace = Langfuse().start_as_current_observation
    server = build_server(lambda: psycopg.connect(database_url, autocommit=True), embedder.embed, trace)
    server.run("streamable-http", host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
