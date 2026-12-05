"""Spec 004: the title lookup and the search by meaning, on a throwaway schema.

The embeddings are made by hand, so the order is known: a recipe at angle 0 has the
same meaning as the query, and a bigger angle is further away.
"""

import math

from common.embedder import as_vector
from common.search import CLOSE_LIMIT, search
from common.text import title_key

QUERY = [1.0, 0.0]


def embedding(angle_degrees: float) -> list[float]:
    """A 1536-number embedding whose similarity to the query is cos(angle)."""
    angle = math.radians(angle_degrees)
    return [math.cos(angle), math.sin(angle)] + [0.0] * 1534


def fake_embed(texts):
    return [QUERY + [0.0] * 1534 for _ in texts]


def add(db, recipe_id, title, angle, ner=("chicken",)):
    db.execute(
        "INSERT INTO recipes (id, title, title_key, ingredients, steps, notes, ner, embedding) "
        "VALUES (%s, %s, %s, %s, %s, '{}', %s, %s::vector)",
        (recipe_id, title, title_key(title), [f"1 c. {n}" for n in ner], ["Mix and bake."], list(ner),
         as_vector(embedding(angle))),
    )


def ids(results):
    return [r.id for r in results]


def test_by_meaning_returns_the_closest_three(db):
    for recipe_id, angle in [(1, 30), (2, 10), (3, 50), (4, 20)]:
        add(db, recipe_id, f"Dish {recipe_id}", angle)
    results = search(db, fake_embed, "a warm dinner")
    assert ids(results) == [2, 4, 1]
    assert not any(r.named for r in results)


def test_a_named_title_comes_first_and_is_not_repeated(db):
    add(db, 1, "Chicken Cacciatore", 40)
    add(db, 2, "Skillet Chicken", 5)
    add(db, 3, "Chicken Stew", 10)
    results = search(db, fake_embed, "chicken cacciatore")
    assert ids(results) == [1, 2, 3]
    assert results[0].named


def test_a_typo_still_names_the_title(db):
    add(db, 1, "Chicken Cacciatore", 40)
    add(db, 2, "Skillet Chicken", 5)
    assert search(db, fake_embed, "chiken cacciatore", count=1)[0].id == 1


def test_a_description_does_not_name_a_shorter_title(db):
    add(db, 1, "Italian Chicken", 40)
    add(db, 2, "Skillet Chicken", 5)
    results = search(db, fake_embed, "quick italian chicken", count=1)
    assert ids(results) == [2]
    assert not results[0].named


def test_the_filters_leave_out_recipes_found_by_meaning(db):
    add(db, 1, "Mushroom Chicken", 5, ner=("chicken", "mushrooms"))
    add(db, 2, "Walnut Chicken", 10, ner=("chicken", "walnuts"))
    add(db, 3, "Lemon Chicken", 15, ner=("chicken", "lemon"))
    add(db, 4, "Rice Chicken", 20, ner=("chicken", "rice"))
    add(db, 5, "Plain Chicken", 25, ner=("chicken",))
    results = search(db, fake_embed, "chicken dinner", avoid=["mushroom", "nuts"], must_have=["chicken"])
    assert ids(results) == [3, 4, 5]
    results = search(db, fake_embed, "chicken dinner", must_have=["lemons"])
    assert ids(results) == [3]


def test_a_food_only_in_the_title_is_avoided_and_counts_as_a_must_have(db):
    add(db, 1, "Chicken For 6", 5, ner=("boneless breasts", "butter"))
    add(db, 2, "Veggie Bake", 10, ner=("zucchini", "butter"))
    assert ids(search(db, fake_embed, "a dinner for six", avoid=["chicken"], title_lookup=False)) == [2]
    assert ids(search(db, fake_embed, "a dinner for six", must_have=["chicken"], title_lookup=False)) == [1]


def test_a_named_recipe_comes_back_even_with_the_filters_and_says_what_it_avoids(db):
    add(db, 1, "Chicken Cacciatore", 40, ner=("chicken", "mushrooms"))
    add(db, 2, "Skillet Chicken", 5)
    add(db, 3, "Chicken Stew", 10)
    results = search(db, fake_embed, "chicken cacciatore", avoid=["mushrooms"], leave_out_ids=[1, 2])
    assert ids(results) == [1, 3]
    assert results[0].named
    assert results[0].avoided == ["mushrooms"]


def test_ids_to_leave_out_are_not_suggested_again(db):
    for recipe_id, angle in [(1, 5), (2, 10), (3, 15), (4, 20)]:
        add(db, recipe_id, f"Dish {recipe_id}", angle)
    assert ids(search(db, fake_embed, "a warm dinner", leave_out_ids=[1, 3])) == [2, 4]


def test_the_search_looks_further_when_the_filters_remove_many(db):
    for recipe_id in range(1, 101):
        add(db, recipe_id, f"Mushroom Dish {recipe_id}", recipe_id * 0.1, ner=("mushrooms",))
    add(db, 200, "Far Dish A", 60)
    add(db, 201, "Far Dish B", 61)
    add(db, 202, "Far Dish C", 62)
    assert ids(search(db, fake_embed, "a warm dinner", avoid=["mushrooms"])) == [200, 201, 202]


def test_a_far_result_is_marked_not_close(db):
    add(db, 1, "Near Dish", 10)
    add(db, 2, "Far Dish", 85)
    near, far = search(db, fake_embed, "a warm dinner", count=2)
    assert near.close and near.score > CLOSE_LIMIT
    assert not far.close and far.score < CLOSE_LIMIT


def test_without_the_title_lookup_a_title_match_gets_every_filter(db):
    add(db, 1, "Chicken", 40, ner=("chicken", "mushrooms"))
    add(db, 2, "Lemon Chicken", 5)
    add(db, 3, "Rice Chicken", 10)
    assert search(db, fake_embed, "chicken", count=1, avoid=["mushrooms"])[0].id == 1  # named, with the warning
    results = search(db, fake_embed, "chicken", avoid=["mushrooms"], title_lookup=False)
    assert ids(results) == [2, 3]
    assert not any(r.named for r in results)
