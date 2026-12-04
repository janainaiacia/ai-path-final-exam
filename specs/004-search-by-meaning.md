# 004 — Search by meaning

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. The embeddings already come from spec 003. This spec only proves the search.

Before 2026-11-28, this was spec 002. I split the specs into smaller steps, so the numbers changed.

## Why this step exists

The exam asks for semantic search. A person can ask for "quick Italian chicken" and get a skillet chicken recipe even when those exact words are not in the title. The embeddings, the numbers that stand for each recipe's meaning, are already stored in Postgres.

## Done when

- I can run one query, "quick Italian chicken", against the embeddings from spec 003.
- I also run a title, "Chicken Cacciatore", and check that this recipe comes first. I run "chicken enchilada" and check that "Chicken Enchilada" comes first. And I run "chicken dinner" with the avoid word "mushrooms", and check that 3 recipes come back and none has mushrooms.
- Before the search by meaning, I look for a title. The lookup cleans the search words the same way as spec 003, and compares them with the cleaned titles (`title_key`) using `pg_trgm`. `pg_trgm` is a Postgres extension that scores how similar two texts are, by the small groups of letters they share. So "chicken enchilada" finds "Chicken Enchiladas", and "chiken cacciatore" finds "Chicken Cacciatore".
- A title counts as named only when two checks pass:
  - its `pg_trgm` score is at least 0.6;
  - the words are the same both ways: every search word is in the title, and every title word is in the search words. The order does not matter, and a typo or a plural still counts as the same word.

  Then that recipe comes first, and the search by meaning fills the other places, so I still return 3. When no title passes, the search by meaning does all the work.
- The word check is needed because a score alone cannot tell a typo from a description. "chiken cacciatore" scores 0.75 against "Chicken Cacciatore", and it is the same dish. "quick italian chicken" scores 0.76 against "Italian Chicken", but it describes a meal: "quick" is not in that title. In the same way, "dinner" does not name "Pot Dinner".
- When more than one title is above the limit, only the one with the highest score comes first. For example, "chicken enchilada" can be close to both "Chicken Enchilada" and "Chicken Enchiladas", because they are two different titles.
- The named recipe is not repeated in the other places. The search by meaning usually finds it too, so it is left out there.
- The caller can turn the title lookup off. Then only the search by meaning runs, with every filter. A caller that knows the person did not name a dish turns it off, so general search words such as "chicken" do not name a recipe whose title is only "Chicken". A named recipe skips the filters, so without this, a recipe with an avoided ingredient could come first when the person never asked for it. By default the title lookup is on.
- When the search words have more than 10 words, I skip the title lookup. A recipe title is short, and a long text is a description of a meal, not a title. In the 196K recipes, half of the titles have 4 words or fewer, and 99% have 10 words or fewer.
- The search by meaning returns the recipes with the best similarity scores, 3 by default, or the number the request asks for. The score is how close the recipe's meaning is to the query. When a title was found, these recipes fill the places after it.
- The search can take filters: must-have ingredients, avoided ingredients, and recipe ids to leave out. When the filters remove many recipes, the search looks further, so it still returns the number asked for, if enough recipes exist.
- The filters do not apply to the title lookup. When the person names a recipe, they are asking for it, so it comes first, even when it has an avoided ingredient, does not have a must-have ingredient, or was already shown. For example, "show me the Chicken Cacciatore again" returns it, even if it has mushrooms and the person avoids mushrooms.
- When the named recipe has an avoided ingredient, the result says which one, such as "mushrooms". Then the caller can tell the person, instead of giving them that food without a word.
- The other places still use all the filters.
- An avoided ingredient, such as `mushrooms`, leaves out every recipe that has it. The search looks in the title, the ingredient names (the NER column), and the ingredient lines, in small letters, and it finds singular and plural: "mushroom" and "mushrooms". If an avoided word is inside a longer name, such as "cream of mushroom soup", the recipe is also left out. The word also counts when it is inside a longer word: `nuts` leaves out "walnuts" and "peanuts", and `milk` leaves out "buttermilk". The cost is that `egg` also leaves out "eggplant". I accept that: the person can lose a recipe, but never gets the food they avoid. A plural avoided word is changed to the singular first, so "berries" looks for "berry", and "tomatoes" looks for "tomato". Then "tomato" also finds "tomatoes". This filter is in code. It is not in the search words, because the meaning of "no mushrooms" is very close to "mushrooms".
- A must-have ingredient uses the same matching as an avoided ingredient: the title, the ingredient names, and the ingredient lines, singular and plural, and inside a longer name.
- Unit tests check the avoid filter: singular, plural, a longer name ("cream of mushroom soup"), a word inside a word ("walnuts"), and a food that is only in the title ("Chicken For 6").
- The recipes I retrieve are real rows from the database, with title, ingredients, and steps.
- The query is embedded with the same model, `openai/text-embedding-3-small`.
- I do not compute the recipe embeddings again.
- I looked at the similarity scores of good matches and bad matches, and I chose 0.4 as the limit for "close enough". A result below this limit is not a good match. A named recipe is always close enough, because the person asked for it by name.
- Each result comes with its similarity score, and says if it is close enough. A result below the limit is still returned, marked as not close. Then the caller can say that nothing matches well, and still offer these recipes as similar dishes, as spec 003 asks.

## Decisions

- I search in Postgres with pgvector.
- The default count is 3. A request for another count replaces that default.
- First I look for the title. When the person names a dish, such as "Chicken Cacciatore", the search by meaning usually finds it, but not always: a dish with a very close meaning can come first. The title lookup makes sure the named recipe comes first.
- The title lookup uses similar text, not an exact match. An exact match fails on small differences: "chicken enchilada" and "Chicken Enchiladas" (singular and plural), "cacciatore chicken" (word order), and "chiken" (a typo). `pg_trgm` handles these, it is a common Postgres tool, and it needs only one extension and one index.
- A few queries are enough to prove the search.

## Changes

### 2026-12-03 — the filters also read the title

Before this change, the avoid and must-have filters looked only in the ingredient names and the ingredient lines. Some recipes do not list their main food there. "Chicken For 6" lists "6 boneless breasts", and "Chicken Magnifico" lists no chicken at all. So a vegetarian search still returned them. Now the filters also read the title. A title can leave out a good recipe, such as a vegetarian "Mock Chicken", but that is the safe side, like "eggplant" for `egg`.

## Not in this step

- No MCP server. That comes in the next step.
- No conversation and no extra OpenRouter chat calls.

## After I build it

Built on 2026-12-01.

- The search is in `common/search.py`, and the ingredient matching is in `common/ingredients.py`. `common/` is a folder shared by the loader and the next steps, like a class library that two .NET projects reference. The title cleaning (`title_key`) and the OpenRouter caller moved there from the loader, so the search uses the same code as the loader.
- I can run one search from my machine: `scripts/search.sh "quick Italian chicken" --avoid mushrooms --count 3`.
- "quick Italian chicken" returned "Bravo Italian Chicken For Two" and "Easy Italian Chicken". None of them has the word "quick" in the title, but the meaning is right.
- "Chicken Cacciatore" came first for "chicken cacciatore", "chiken cacciatore", and "cacciatore chicken".
- "chicken enchilada" returned "Chicken Enchilada" first, not "Chicken Enchiladas". Both titles exist, and the singular one is the same text.
- "chicken dinner" with the avoid word "mushrooms" returned 3 recipes, and none has mushrooms.
- "banana bred" shows why the title lookup matters. The typo breaks the search by meaning: "Banana Bread" scores only 0.27 by meaning, and the best result by meaning was "Floral Baby Cakes". The title lookup still finds "Banana Bread".
- The similarity scores:

  | Kind of search | Example | Scores |
  |---|---|---|
  | clear request | "vegan high protein breakfast", "kangaroo steak" | 0.6 to 0.75 |
  | vague request | "something light for a hot summer evening" | 0.45 to 0.5 |
  | not food | "car engine oil change", "the history of the roman empire" | below 0.36 |

  I chose 0.4 as the limit for "close enough", so a vague request still gets its recipes, and something that is not food is marked as not close.
- A must-have ingredient is often only in the ingredient lines. "Pan Cookie" has "chocolate morsels" in its lines, but not in the ingredient names. Looking at both lists finds it.
- Word matching cannot find a family of foods. Avoiding "nuts" leaves out "walnuts" and "peanuts", but not "pecans" or "almonds", because the word "nut" is not in them.
- 45 tests pass, 15 of them new: the avoid and must-have matching (singular, plural, a longer name, a word inside a word), and the search on hand-made embeddings (title first and not repeated, typo, description, filters, a named recipe with an avoided ingredient, ids to leave out, looking further, and close or not close).
- While building, I found a bug in my tests: a test that drops the indexes dropped the real indexes, not the test ones. The recipes were safe, and the indexes were built again. Now the tests run in their own database, created at the start and deleted at the end, so a test cannot touch the real recipes.
