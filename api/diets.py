"""Spec 008: ingredient groups and diets, as fixed word lists.

A diet is a list of groups. A group name used as an avoid word ("I'm allergic to seafood")
also becomes all the words of its groups. The words are matched by the avoid filter from
spec 004: in small letters, singular or plural, and also inside a longer word, so "nut"
finds "walnuts". To fix a missing word, add it to its group: every diet with that group gets it.
"""

GROUPS: dict[str, list[str]] = {
    "meat": [
        "beef", "pork", "bacon", "ham", "sausage", "lamb", "veal", "mutton", "venison", "rabbit",
        "steak", "prosciutto", "salami", "pepperoni", "chorizo", "pastrami", "bologna", "frankfurter",
        "hot dog", "hamburger", "meatball", "lard", "gelatin",
        # Added after the regression run (spec 017): game meats and cured meats the list missed.
        "bison", "elk", "boar", "moose", "pancetta", "guanciale", "mortadella", "brisket", "oxtail", "jerky",
    ],
    "poultry": [
        "chicken", "turkey", "duck", "goose", "quail", "cornish hen",
        # Added after the regression run (spec 017): a vegetarian got "Pheasant Nuggets".
        "pheasant", "partridge", "grouse", "guinea fowl", "squab", "ostrich",
    ],
    "fish": [
        "fish", "salmon", "tuna", "cod", "tilapia", "trout", "halibut", "haddock", "anchovy", "sardine",
        "mackerel", "catfish", "bass", "snapper", "swordfish", "herring", "pollock", "flounder", "roe",
        "caviar", "worcestershire",  # Worcestershire sauce has anchovies.
    ],
    "shellfish": [
        "shrimp", "prawn", "scampi", "langostino", "crab", "lobster", "crawfish", "crayfish", "clam",
        "mussel", "oyster", "scallop", "squid", "calamari", "octopus",
    ],
    "dairy": [
        "milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "whey", "casein", "ghee",
        "half-and-half", "cheddar", "mozzarella", "parmesan", "ricotta", "feta", "provolone", "gouda",
        "brie", "velveeta", "romano", "pecorino", "asiago", "gruyere", "colby", "monterey jack",
        "mascarpone", "queso",  # cheese names that do not have the word "cheese"
    ],
    "egg": ["egg", "mayonnaise", "meringue"],
    "gluten": [
        "flour", "wheat", "bread", "pasta", "noodle", "spaghetti", "macaroni", "barley", "rye",
        "couscous", "semolina", "cracker", "biscuit", "soy sauce", "malt", "beer", "seitan",
    ],
    "nuts": [
        "nut", "almond", "pecan", "cashew", "pistachio", "macadamia", "praline", "marzipan",
    ],
    "honey": ["honey"],
}

# A word the person can use for a family of foods, and the groups it means.
GROUP_NAMES: dict[str, list[str]] = {
    "meat": ["meat"],
    "poultry": ["poultry"],
    "fish": ["fish"],
    "shellfish": ["shellfish"],
    "seafood": ["fish", "shellfish"],
    "dairy": ["dairy"],
    "egg": ["egg"],
    "eggs": ["egg"],
    "gluten": ["gluten"],
    "nuts": ["nuts"],
    "nut": ["nuts"],
    "tree nuts": ["nuts"],
}

DIETS: dict[str, list[str]] = {
    "vegetarian": ["meat", "poultry", "fish", "shellfish"],
    "vegan": ["meat", "poultry", "fish", "shellfish", "dairy", "egg", "honey"],
    "pescatarian": ["meat", "poultry"],
    "dairy-free": ["dairy"],
    "gluten-free": ["gluten"],
    "nut-free": ["nuts"],
}


def groups_of(word: str) -> list[str]:
    """The groups that a word names, or [] when it is one food, such as "shrimp"."""
    return GROUP_NAMES.get(word.strip().lower(), [])


def words_of_groups(groups: list[str]) -> list[str]:
    out: list[str] = []
    for group in groups:
        out += [w for w in GROUPS[group] if w not in out]
    return out
