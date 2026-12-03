"""Text rules shared by the loader and the search."""

import re


def title_key(title: str) -> str:
    """"Chicken Casserole!" and "chicken casserole" give the same key.

    Small letters, no apostrophes, other punctuation becomes a space, no extra spaces.
    The loader saves this key for each recipe, and the title lookup cleans the
    search words with this same function, so both sides always match.
    """
    text = title.lower().replace("'", "").replace("’", "")
    text = re.sub(r"[\W_]+", " ", text)
    return " ".join(text.split())
