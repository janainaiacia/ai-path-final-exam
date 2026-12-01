"""Spec 003: the loader stores clean recipes with embeddings, once."""

import json

from cleaner import clean_row
from load import MAX_EMBED_CHARS, Settings, embedding_text, run, title_key


def dataset_row(recipe_id, title, steps=("Mix and bake for 1 hour at 350°.",), **changes):
    row = {
        "Unnamed: 0": recipe_id,
        "title": title,
        "ingredients": json.dumps(["1 c. sugar", "1/2 c. butter"]),
        "directions": json.dumps(list(steps)),
        "link": f"www.example.com/{recipe_id}",
        "source": "Gathered",
        "NER": json.dumps(["sugar", "butter"]),
    }
    row.update(changes)
    return row


class FakeEmbedder:
    def __init__(self):
        self.texts = []

    def __call__(self, texts):
        self.texts.extend(texts)
        return [[0.1] * 1536 for _ in texts]


class FakeDataset:
    def __init__(self, rows):
        self.rows = rows
        self.reads = 0

    def __call__(self):
        self.reads += 1
        return iter(self.rows)


# --- no database ---


def test_title_key_ignores_case_punctuation_and_spaces():
    assert title_key("Chicken Casserole!") == title_key("chicken   casserole") == "chicken casserole"
    assert title_key("Mom's Apple-Pie") == "moms apple pie"


def test_embedding_text_has_title_ingredients_and_steps_but_not_notes():
    recipe = clean_row(dataset_row(8, "Strawberry Pie", steps=["Mix the filling.", "*Can also use blueberries."]))
    text = embedding_text(recipe)
    assert text.startswith("Strawberry Pie\nIngredients: 1 c. sugar; 1/2 c. butter\nSteps: Mix the filling.")
    assert "blueberries" not in text


def test_embedding_text_is_cut_at_the_end_of_the_steps():
    recipe = clean_row(dataset_row(8, "Long Stew", steps=["Stir the stew. " * 2000]))
    text = embedding_text(recipe)
    assert len(text) == MAX_EMBED_CHARS
    assert text.startswith("Long Stew\nIngredients:")


# --- with the local Postgres ---


def test_loads_the_sample_once_and_writes_load_state(db):
    rows = [
        dataset_row(0, "Chicken Casserole"),
        dataset_row(1, "Not In The Sample"),  # 1 % 8 != 0
        dataset_row(8, "Broken", ingredients="[not a list"),
        dataset_row(16, "chicken casserole!"),  # same title as id 0
        dataset_row(24, "Strawberry Pie", steps=["Mix the filling.", "*Can also use blueberries."]),
    ]
    dataset, embed = FakeDataset(rows), FakeEmbedder()

    run(db, dataset, embed, Settings(recipe_limit=100, sample_every=8, embed_concurrency=2))

    stored = db.execute("SELECT id, title_key, notes FROM recipes ORDER BY id").fetchall()
    assert stored == [(0, "chicken casserole", []), (24, "strawberry pie", ["Can also use blueberries."])]
    state = db.execute(
        "SELECT rows_read, in_sample, dropped_by_cleaner, repeated_title, stored FROM load_state"
    ).fetchone()
    assert state == (5, 4, 1, 1, 2)
    assert len(embed.texts) == 2

    # The next start does not read the dataset again.
    run(db, dataset, embed, Settings(recipe_limit=100, sample_every=8, embed_concurrency=2))
    assert dataset.reads == 1
    assert len(embed.texts) == 2


def test_a_stopped_load_continues_with_the_missing_ids(db):
    rows = [dataset_row(i * 8, f"Recipe {i}") for i in range(5)]
    embed = FakeEmbedder()

    def stops_halfway():
        yield from rows[:2]
        raise ConnectionError("the network went down")

    try:
        run(db, stops_halfway, embed, Settings(recipe_limit=100, embed_concurrency=1))
    except ConnectionError:
        pass
    assert db.execute("SELECT EXISTS (SELECT 1 FROM load_state)").fetchone()[0] is False

    run(db, FakeDataset(rows), embed, Settings(recipe_limit=100, embed_concurrency=1))
    assert db.execute("SELECT count(*) FROM recipes").fetchone()[0] == 5
    # Recipes 0 and 8 were embedded only once.
    assert len(embed.texts) == 5


def test_stops_at_the_limit_without_load_state(db):
    rows = [dataset_row(i * 8, f"Recipe {i}") for i in range(100)]
    dataset = FakeDataset(rows)

    run(db, dataset, FakeEmbedder(), Settings(recipe_limit=40, embed_concurrency=3))

    assert db.execute("SELECT count(*) FROM recipes").fetchone()[0] == 40
    assert db.execute("SELECT EXISTS (SELECT 1 FROM load_state)").fetchone()[0] is False
    run(db, dataset, FakeEmbedder(), Settings(recipe_limit=40))
    assert dataset.reads == 1


def test_builds_the_two_indexes(db):
    run(db, FakeDataset([dataset_row(0, "Chicken Casserole")]), FakeEmbedder(), Settings(recipe_limit=10))
    names = {row[0] for row in db.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'recipes' AND schemaname = current_schema()")}
    assert {"recipes_embedding_hnsw", "recipes_title_key_trgm"} <= names


def test_a_bigger_limit_adds_recipes_and_builds_the_indexes_again(db):
    rows = [dataset_row(i * 8, f"Recipe {i}") for i in range(30)]
    run(db, FakeDataset(rows), FakeEmbedder(), Settings(recipe_limit=10))
    run(db, FakeDataset(rows), FakeEmbedder(), Settings(recipe_limit=25))

    assert db.execute("SELECT count(*) FROM recipes").fetchone()[0] == 25
    names = {row[0] for row in db.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'recipes' AND schemaname = current_schema()")}
    assert {"recipes_embedding_hnsw", "recipes_title_key_trgm"} <= names
