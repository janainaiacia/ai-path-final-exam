"""Spec 002: the cleaner keeps real recipes, splits steps from notes, and drops broken rows.

The rows are real RecipeNLG rows, shortened.
"""

from cleaner import clean_row


def row(**changes):
    base = {
        "Unnamed: 0": 0,
        "title": "No-Bake Nut Cookies",
        "ingredients": '["1 c. firmly packed brown sugar", "1/2 c. evaporated milk", "2 Tbsp. butter or margarine"]',
        "directions": '["In a heavy 2-quart saucepan, mix brown sugar, nuts, evaporated milk and butter or margarine.", '
        '"Boil and stir 5 minutes more. Take off heat.", "Let stand until firm, about 30 minutes."]',
        "link": "www.cookbooks.com/Recipe-Details.aspx?id=44874",
        "source": "Gathered",
        "NER": '["brown sugar", "milk", "Butter"]',
    }
    base.update(changes)
    return base


def test_good_recipe_is_kept_with_lists():
    recipe = clean_row(row())
    assert recipe is not None
    assert recipe.id == 0
    assert recipe.title == "No-Bake Nut Cookies"
    assert recipe.ingredients == [
        "1 c. firmly packed brown sugar",
        "1/2 c. evaporated milk",
        "2 Tbsp. butter or margarine",
    ]
    assert len(recipe.steps) == 3
    assert recipe.link == "www.cookbooks.com/Recipe-Details.aspx?id=44874"
    assert recipe.source == "Gathered"


def test_ingredient_names_are_in_small_letters():
    assert clean_row(row()).ner == ["brown sugar", "milk", "butter"]


def test_time_stays_inside_the_steps():
    assert clean_row(row()).steps[-1] == "Let stand until firm, about 30 minutes."


def test_extra_spaces_in_the_title_are_removed():
    recipe = clean_row(row(title="Creamy Coleslaw(Better Homes And Gardens)  "))
    assert recipe.title == "Creamy Coleslaw(Better Homes And Gardens)"


def test_broken_list_is_dropped():
    assert clean_row(row(ingredients='["1 c. sugar", "1/2 c. butter"')) is None
    assert clean_row(row(directions="Mix and bake.")) is None


def test_unreadable_ingredient_names_are_dropped():
    assert clean_row(row(NER="brown sugar, milk")) is None


def test_missing_title_is_dropped():
    assert clean_row(row(title="")) is None
    assert clean_row(row(title=None)) is None
    assert clean_row(row(title="  ...  ")) is None


def test_missing_id_is_dropped():
    assert clean_row(row(**{"Unnamed: 0": None})) is None


def test_empty_ingredients_or_steps_are_dropped():
    assert clean_row(row(ingredients="[]")) is None
    assert clean_row(row(directions='["", "  "]')) is None


def test_a_row_with_only_notes_is_dropped():
    assert clean_row(row(directions='["Double recipe for more chicken."]')) is None
    assert clean_row(row(directions='["*Can also use blueberries or cherries."]')) is None
    assert clean_row(row(directions='["Note: Any fresh fruit can be used."]')) is None


def test_a_suggestion_goes_to_the_notes():
    recipe = clean_row(row(directions='["Mix the filling and pour into the crust.", "*Can also use blueberries or cherries."]'))
    assert recipe.steps == ["Mix the filling and pour into the crust."]
    assert recipe.notes == ["Can also use blueberries or cherries."]


def test_a_note_label_is_removed_from_the_note():
    recipe = clean_row(row(directions='["Bake uncovered for 40 minutes.", "TIP: Save a little prep time by using nonstick foil.", "(note) If desired, you can use an electric fry pan."]'))
    assert recipe.steps == ["Bake uncovered for 40 minutes."]
    assert recipe.notes == ["Save a little prep time by using nonstick foil.", "If desired, you can use an electric fry pan."]


def test_the_lines_after_a_label_alone_are_notes():
    recipe = clean_row(row(directions='["Broil the figs and serve right away.", "Variation:", "Old-fashioned French Vanilla Ice Cream", "Omit the lavender and keep everything else the same."]'))
    assert recipe.steps == ["Broil the figs and serve right away."]
    assert recipe.notes == ["Old-fashioned French Vanilla Ice Cream", "Omit the lavender and keep everything else the same."]


def test_a_recipe_without_notes_has_an_empty_notes_list():
    assert clean_row(row()).notes == []


def test_a_step_that_starts_with_a_star_stays_a_step():
    recipe = clean_row(row(directions='["*Combine lemonade concentrate and sugar.", "*Cook the mixture, stirring occasionally."]'))
    assert recipe.steps == ["*Combine lemonade concentrate and sugar.", "*Cook the mixture, stirring occasionally."]
    assert recipe.notes == []


def test_a_step_that_starts_with_tip_as_a_verb_stays_a_step():
    recipe = clean_row(row(directions='["Bake for 30 minutes.", "Tip the cake onto a rack to cool."]'))
    assert recipe.steps[-1] == "Tip the cake onto a rack to cool."
    assert recipe.notes == []


def test_one_line_recipe_that_explains_what_to_do_is_kept():
    assert clean_row(row(directions='["Mix and bake for 1 hour at 350\\u00b0."]')) is not None
    assert clean_row(row(directions='["Mix vanilla wafer crumbs with butter."]')) is not None


def test_a_line_with_no_letter_is_not_a_step():
    # A real Recipes1M row: the dataset split numbered paragraphs into sentences, so "1." became a step.
    recipe = clean_row(row(directions='["1.", "In a nonstick pan, heat oil of choice.", "Add in zucchini spirals.", '
                                      '"2.", "Remove zucchini from pan, leaving heat on.", ").", "!"]'))
    assert recipe.steps == ["In a nonstick pan, heat oil of choice.", "Add in zucchini spirals.",
                            "Remove zucchini from pan, leaving heat on."]
