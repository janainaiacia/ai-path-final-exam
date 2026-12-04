"""Spec 004: the avoid filter finds singular, plural, longer names, and words inside words."""

from common.ingredients import found_in, recipe_text, singular


def text(*ingredients):
    return recipe_text([], ingredients)


def test_singular():
    assert singular("mushrooms") == "mushroom"
    assert singular("berries") == "berry"
    assert singular("tomatoes") == "tomato"
    assert singular("peaches") == "peach"
    assert singular("Green Peppers") == "green pepper"
    assert singular("asparagus") == "asparagus"
    assert singular("egg") == "egg"


def test_singular_and_plural_are_found():
    assert found_in(["mushrooms"], text("1 c. sliced mushroom")) == ["mushrooms"]
    assert found_in(["mushroom"], text("8 oz. mushrooms")) == ["mushroom"]
    assert found_in(["tomatoes"], text("1 large tomato, chopped")) == ["tomatoes"]
    assert found_in(["berries"], text("1 pt. strawberries")) == ["berries"]
    assert found_in(["cherry"], text("1 can cherries")) == ["cherry"]


def test_a_longer_name_is_found():
    assert found_in(["mushrooms"], text("1 can cream of mushroom soup")) == ["mushrooms"]


def test_a_word_inside_a_word_is_found():
    assert found_in(["nuts"], text("1/2 c. chopped walnuts")) == ["nuts"]
    assert found_in(["milk"], text("1 c. buttermilk")) == ["milk"]
    assert found_in(["egg"], text("1 eggplant")) == ["egg"]  # the accepted cost


def test_the_ingredient_names_count_too():
    assert found_in(["mushrooms"], recipe_text(["mushrooms"], ["1 c. sliced fungi"])) == ["mushrooms"]


def test_the_title_counts_too():
    # "Chicken For 6" lists only "6 boneless breasts": the chicken is only in the title.
    text = recipe_text(["boneless breasts", "butter"], ["6 boneless breasts"], "Chicken For 6")
    assert found_in(["chicken"], text) == ["chicken"]


def test_a_recipe_without_the_food_is_kept():
    assert found_in(["mushrooms", "nuts"], text("2 chicken breasts", "1 c. rice")) == []
