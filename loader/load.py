"""Spec 003: select about 200K clean recipes, embed them, and store them in Postgres.

The loader runs on every start. It only does work when recipes are missing:
- If the table has RECIPE_LIMIT recipes, or load_state has a row, it does not read the dataset.
- Otherwise it reads the dataset and embeds only the ids that are not stored yet.
"""

import logging
import re
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass

import psycopg

from cleaner import CleanRecipe, clean_row

BATCH_SIZE = 32
MAX_EMBED_CHARS = 8000

log = logging.getLogger(__name__)

Embed = Callable[[list[str]], list[list[float]]]


@dataclass(frozen=True)
class Settings:
    recipe_limit: int = 200_000
    sample_every: int = 8
    embed_concurrency: int = 6


@dataclass
class Counts:
    rows_read: int = 0
    in_sample: int = 0
    dropped_by_cleaner: int = 0
    repeated_title: int = 0


def title_key(title: str) -> str:
    """"Chicken Casserole!" and "chicken casserole" give the same key.

    Small letters, no apostrophes, other punctuation becomes a space, no extra spaces.
    """
    text = title.lower().replace("'", "").replace("’", "")
    text = re.sub(r"[\W_]+", " ", text)
    return " ".join(text.split())


def embedding_text(recipe: CleanRecipe) -> str:
    """The text that the embedding model reads: title, ingredients, and steps.

    The notes are not sent: "Can also use blueberries" would make a strawberry pie
    look like a blueberry pie. The title and ingredients come first, so the 8,000
    character limit only cuts the end of very long steps.
    """
    text = (
        f"{recipe.title}\n"
        f"Ingredients: {'; '.join(recipe.ingredients)}\n"
        f"Steps: {' '.join(recipe.steps)}"
    )
    return text[:MAX_EMBED_CHARS]


def run(conn: psycopg.Connection, rows: Callable[[], Iterable[dict]], embed: Embed, settings: Settings) -> None:
    stored = _count_recipes(conn)
    if stored >= settings.recipe_limit:
        log.info("The table already has %d recipes. The dataset is not read.", stored)
    elif _load_state_exists(conn):
        log.info("load_state has a row: the dataset was read to the end before. %d recipes.", stored)
    else:
        _load(conn, rows(), embed, settings, stored)
    build_indexes(conn)


def build_indexes(conn: psycopg.Connection) -> None:
    """Built after the load, so they do not slow down every insert.

    The search must use the same cosine distance, or Postgres does not use the HNSW index.
    """
    log.info("Building the indexes, if they do not exist yet.")
    with conn.transaction():
        conn.execute("SET LOCAL maintenance_work_mem = '1GB'")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS recipes_embedding_hnsw ON recipes "
            "USING hnsw (embedding vector_cosine_ops)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS recipes_title_key_trgm ON recipes "
            "USING gin (title_key gin_trgm_ops)"
        )


def _load(conn, rows: Iterable[dict], embed: Embed, settings: Settings, stored: int) -> None:
    stored_ids = {row[0] for row in conn.execute("SELECT id FROM recipes")}
    seen_titles = {row[0] for row in conn.execute("SELECT title_key FROM recipes")}
    counts = Counts()
    planned = stored  # stored, plus recipes already sent to the embedding model
    batch: list[tuple[CleanRecipe, str]] = []
    pending: set[Future] = set()
    reached_end = True
    indexes_dropped = False

    with ThreadPoolExecutor(max_workers=settings.embed_concurrency) as pool:

        def send(group):
            pending.add(pool.submit(_embed_group, embed, group))

        def finish(done: set[Future]):
            nonlocal stored, indexes_dropped
            for future in done:
                pending.discard(future)
                group, embeddings = future.result()  # an AuthError or EmbeddingError stops the load here
                if not indexes_dropped:
                    # An earlier load may have built the indexes. Inserting into an indexed
                    # table is slower, so they are dropped and built again at the end.
                    _drop_indexes(conn)
                    indexes_dropped = True
                stored += _insert(conn, group, embeddings)

        for row in rows:
            counts.rows_read += 1
            if counts.rows_read % 100_000 == 0:
                log.info("Read %d rows, %d recipes stored. %s", counts.rows_read, stored, counts)
            recipe_id = row.get("Unnamed: 0")
            if not isinstance(recipe_id, int) or recipe_id % settings.sample_every != 0:
                continue
            counts.in_sample += 1

            recipe = clean_row(row)
            if recipe is None:
                counts.dropped_by_cleaner += 1
                continue
            if recipe.id in stored_ids:
                continue  # stored on an earlier start, no new embedding
            key = title_key(recipe.title)
            if key in seen_titles:
                counts.repeated_title += 1
                continue

            seen_titles.add(key)
            batch.append((recipe, key))
            planned += 1
            if len(batch) == BATCH_SIZE or planned >= settings.recipe_limit:
                send(batch)
                batch = []
                # Keep a few groups waiting, not the whole dataset in memory.
                while len(pending) >= settings.embed_concurrency * 2:
                    finished, _ = wait(pending, return_when=FIRST_COMPLETED)
                    finish(finished)
            if planned >= settings.recipe_limit:
                reached_end = False
                break

        if batch:
            send(batch)
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            finish(finished)

    stored = _count_recipes(conn)
    log.info("Load finished. %d recipes stored. %s", stored, counts)
    if reached_end:
        _write_load_state(conn, counts, stored)


def _drop_indexes(conn) -> None:
    conn.execute("DROP INDEX IF EXISTS recipes_embedding_hnsw")
    conn.execute("DROP INDEX IF EXISTS recipes_title_key_trgm")


def _embed_group(embed: Embed, group: list[tuple[CleanRecipe, str]]):
    return group, embed([embedding_text(recipe) for recipe, _ in group])


def _insert(conn, group: list[tuple[CleanRecipe, str]], embeddings: list[list[float]]) -> int:
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO recipes (id, title, title_key, ingredients, steps, notes, link, source, ner, embedding) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector) ON CONFLICT (id) DO NOTHING",
            [
                (r.id, r.title, key, r.ingredients, r.steps, r.notes, r.link, r.source, r.ner, _vector(e))
                for (r, key), e in zip(group, embeddings)
            ],
        )
    return len(group)


def _vector(numbers: list[float]) -> str:
    return "[" + ",".join(repr(float(n)) for n in numbers) + "]"


def _count_recipes(conn) -> int:
    return conn.execute("SELECT count(*) FROM recipes").fetchone()[0]


def _load_state_exists(conn) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM load_state)").fetchone()[0]


def _write_load_state(conn, counts: Counts, stored: int) -> None:
    with conn.transaction():
        conn.execute(
            "INSERT INTO load_state (rows_read, in_sample, dropped_by_cleaner, repeated_title, stored) "
            "VALUES (%s, %s, %s, %s, %s)",
            (counts.rows_read, counts.in_sample, counts.dropped_by_cleaner, counts.repeated_title, stored),
        )
    log.info("Reached the end of the dataset. Wrote the row in load_state.")
