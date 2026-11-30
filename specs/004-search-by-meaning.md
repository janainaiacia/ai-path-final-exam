# 004 — Search by meaning

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. The embeddings already come from spec 003. This spec only proves the search.

Before 2026-11-28, this was spec 002. I split the specs into smaller steps, so the numbers changed.

## Why this step exists

The exam asks for semantic search. A person can ask for "quick Italian chicken" and get a skillet chicken recipe even when those exact words are not in the title. The embeddings, the numbers that stand for each recipe's meaning, are already stored in Postgres.

## Done when

- I can run one query, "quick Italian chicken", against the embeddings from spec 003.
- I also run a title, "Chicken Cacciatore", and check that this recipe comes first. I run "chicken enchilada" and check that "Chicken Enchiladas" comes first. And I run "chicken dinner" with the avoid word "mushrooms", and check that 3 recipes come back and none has mushrooms.
- Before the search by meaning, I look for a title. The lookup cleans the search words the same way as spec 003, and compares them with the cleaned titles (`title_key`) using `pg_trgm`. `pg_trgm` is a Postgres extension that scores how similar two texts are, by the small groups of letters they share. So "chicken enchilada" finds "Chicken Enchiladas", and "chiken cacciatore" finds "Chicken Cacciatore".
- A title counts as named only when its score is very high, above a limit I choose when I build, such as 0.8. Then that recipe comes first, and the search by meaning fills the other places, so I still return 3. When no title is that close, the search by meaning does all the work.
- When the search words have more than 8 words, I skip the title lookup. A recipe title is short, and a long text is a description of a meal, not a title. When I build, I check the real title lengths in the 200K recipes, and I change the 8 if needed.
- If no title matches, I retrieve the 3 recipes with the best similarity scores. The score is how close the recipe's meaning is to the query. If the request asks for a different number, I retrieve that many instead.
- The search can take filters: must-have ingredients, avoided ingredients, and recipe ids to leave out. When the filters remove many recipes, the search looks further, so it still returns the number asked for, if enough recipes exist.
- An avoided ingredient, such as `mushrooms`, leaves out every recipe that has it. The search looks in the ingredient names (the NER column) and in the ingredient lines, in small letters, and it finds singular and plural: "mushroom" and "mushrooms". If an avoided word is inside a longer name, such as "cream of mushroom soup", the recipe is also left out. When the search is not sure, it leaves the recipe out. This filter is in code. It is not in the search words, because the meaning of "no mushrooms" is very close to "mushrooms".
- Unit tests check the avoid filter: singular and plural.
- The recipes I retrieve are real rows from the database, with title, ingredients, and steps.
- The query is embedded with the same model, `openai/text-embedding-3-small`.
- I do not compute the recipe embeddings again.
- I look at the similarity scores of good matches and bad matches, and I choose the limit for "close enough". A result below this limit is not a good match.

## Decisions

- I search in Postgres with pgvector.
- The default count is 3. A request for another count replaces that default.
- First I look for the title. When the person names a dish, such as "Chicken Cacciatore", the search by meaning usually finds it, but not always: a dish with a very close meaning can come first. The title lookup makes sure the named recipe comes first.
- The title lookup uses similar text, not an exact match. An exact match fails on small differences: "chicken enchilada" and "Chicken Enchiladas" (singular and plural), "cacciatore chicken" (word order), and "chiken" (a typo). `pg_trgm` handles these, it is a common Postgres tool, and it needs only one extension and one index.
- A few queries are enough to prove the search.

## Not in this step

- No MCP server. That comes in the next step.
- No conversation and no extra OpenRouter chat calls.

## After I build it

Leave this blank until the query has run. Then I write which recipes came back, whether they made sense, and which similarity limit I chose.
