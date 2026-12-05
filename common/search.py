"""Spec 004: search the recipes by title and by meaning.

1. Title lookup: when the search words are close to a stored title, that recipe comes
   first. It is returned even when the filters would leave it out, because the person
   asked for it by name.
2. Search by meaning: the closest embeddings fill the other places, with all the filters.

Run one search from the terminal: scripts/search.sh "quick Italian chicken" --avoid mushrooms
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import psycopg

from common.embedder import as_vector
from common.ingredients import found_in, recipe_text
from common.text import title_key

DEFAULT_COUNT = 3
# First filter for the title lookup: the pg_trgm score (0 to 1) of the whole title.
# "banana bred" scores 0.62 against "Banana Bread".
TITLE_LIMIT = 0.6
# Then the words must match both ways: every search word is in the title, and every
# title word is in the search words. A word counts when it is this close (0 to 1), so a
# typo or a plural still counts: "chiken" and "chicken" score 0.92.
# So "quick italian chicken" does not name "Italian Chicken" (0.76 for the whole title),
# and "dinner" does not name "Pot Dinner".
WORD_LIMIT = 0.8
# Longer search words describe a meal, they are not a title. 99% of the titles have 10 words or fewer.
TITLE_MAX_WORDS = 10
# A result with a similarity score below this limit is not a close match.
# Clear requests score 0.6 to 0.75, vague ones ("something light for a hot summer
# evening") 0.45 to 0.5, and things that are not food ("car engine oil change") below 0.36.
CLOSE_LIMIT = 0.4
# The search by meaning looks at more recipes when the filters leave too few, up to this many.
MAX_CANDIDATES = 5000

Embed = Callable[[list[str]], list[list[float]]]

COLUMNS = "id, title, ingredients, steps, notes, ner, 1 - (embedding <=> %(q)s::vector) AS score"


@dataclass
class Found:
    id: int
    title: str
    ingredients: list[str]
    steps: list[str]
    notes: list[str]
    ner: list[str]
    # How close the recipe's meaning is to the search words, from 0 to 1.
    score: float
    # The score is at least CLOSE_LIMIT.
    close: bool
    # Found by the title lookup.
    named: bool = False
    # Only for a named recipe: the avoided ingredients it has, such as ["mushrooms"].
    avoided: list[str] = field(default_factory=list)


def search(
    conn: psycopg.Connection,
    embed: Embed,
    query: str,
    count: int = DEFAULT_COUNT,
    must_have: Sequence[str] = (),
    avoid: Sequence[str] = (),
    leave_out_ids: Sequence[int] = (),
    title_lookup: bool = True,
) -> list[Found]:
    """With title_lookup=False, only the search by meaning runs, with every filter.

    A caller that knows the person did not name a dish turns it off, so search words such as
    "chicken" do not "name" a recipe whose title is only "Chicken".
    """
    vector = as_vector(embed([query])[0])
    results: list[Found] = []

    named = _title_lookup(conn, query, vector) if title_lookup else None
    if named:
        named.avoided = found_in(avoid, recipe_text(named.ner, named.ingredients, named.title))
        results.append(named)

    skip = [*leave_out_ids, *(r.id for r in results)]
    results += _by_meaning(conn, vector, count - len(results), must_have, avoid, skip)
    return results


def _title_lookup(conn, query: str, vector: str) -> Found | None:
    key = title_key(query)
    if not key or len(key.split()) > TITLE_MAX_WORDS:
        return None
    # "%%" is the pg_trgm "similar" operator. It lets Postgres use the title index.
    rows = conn.execute(
        f"SELECT {COLUMNS}, title_key FROM recipes "
        "WHERE title_key %% %(key)s AND similarity(title_key, %(key)s) >= %(limit)s "
        "ORDER BY similarity(title_key, %(key)s) DESC, id LIMIT 5",
        {"q": vector, "key": key, "limit": TITLE_LIMIT},
    ).fetchall()
    for row in rows:
        if _same_words(key, row[-1]):
            return _found(row[:-1], named=True)
    return None


def _same_words(key: str, stored_title_key: str) -> bool:
    """The search words and the title words are the same, in any order, allowing typos and plurals."""
    search_words, title_words = key.split(), stored_title_key.split()
    return _all_close(search_words, title_words) and _all_close(title_words, search_words)


def _all_close(words: list[str], other_words: list[str]) -> bool:
    return all(any(SequenceMatcher(None, w, o).ratio() >= WORD_LIMIT for o in other_words) for w in words)


def _by_meaning(conn, vector: str, count: int, must_have, avoid, skip: list[int]) -> list[Found]:
    if count <= 0:
        return []
    size = max(count * 10, 40)
    while True:
        with conn.transaction():
            # Keep walking the HNSW index when the WHERE removes recipes, in the right order.
            conn.execute("SET LOCAL hnsw.iterative_scan = strict_order")
            conn.execute(f"SET LOCAL hnsw.ef_search = {min(size, 1000)}")
            conn.execute(f"SET LOCAL hnsw.max_scan_tuples = {MAX_CANDIDATES * 4}")
            rows = conn.execute(
                f"SELECT {COLUMNS} FROM recipes WHERE id <> ALL(%(skip)s::bigint[]) "
                "ORDER BY embedding <=> %(q)s::vector LIMIT %(size)s",
                {"q": vector, "skip": skip, "size": size},
            ).fetchall()

        picked = [_found(row) for row in rows if _passes(row, must_have, avoid)]
        if len(picked) >= count or len(rows) < size or size >= MAX_CANDIDATES:
            return picked[:count]
        size = min(size * 4, MAX_CANDIDATES)


def _passes(row, must_have, avoid) -> bool:
    text = recipe_text(row[5], row[2], row[1])
    return not found_in(avoid, text) and len(found_in(must_have, text)) == len([m for m in must_have if m.strip()])


def _found(row, named: bool = False) -> Found:
    recipe_id, title, ingredients, steps, notes, ner, score = row
    # A named recipe is always close: the person asked for it. With a typo, such as
    # "banana bred", the score by meaning can be low even though the title matches.
    close = named or score >= CLOSE_LIMIT
    return Found(recipe_id, title, ingredients, steps, notes, ner, float(score), close, named)


def main() -> None:
    """Run one search from the terminal and print the results."""
    import argparse
    import os

    from common.embedder import OpenRouterEmbedder

    parser = argparse.ArgumentParser(description="Search the recipes by title and by meaning.")
    parser.add_argument("query")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT)
    parser.add_argument("--must", action="append", default=[], help="a must-have ingredient (repeat for more)")
    parser.add_argument("--avoid", action="append", default=[], help="an avoided ingredient (repeat for more)")
    parser.add_argument("--leave-out", type=int, action="append", default=[], help="a recipe id to leave out")
    args = parser.parse_args()

    embedder = OpenRouterEmbedder(os.environ["OPENROUTER_API_KEY"])
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        results = search(conn, embedder.embed, args.query, args.count, args.must, args.avoid, args.leave_out)
    for place, r in enumerate(results, 1):
        flags = ["title" if r.named else "meaning", "close" if r.close else "NOT close"]
        if r.avoided:
            flags.append("has avoided: " + ", ".join(r.avoided))
        print(f"{place}. [{r.id}] {r.title}  score={r.score:.3f}  ({'; '.join(flags)})")
        print(f"   {', '.join(r.ner)}")


if __name__ == "__main__":
    main()
