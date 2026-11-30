# 002 — Clean recipes

Status: ready to build  
Date: 2026-11-21

Before 2026-11-28, this was part of spec 001, "Postgres and clean recipes". I split the specs so each one is one small step that I can build and check.

## Why this step exists

The exam requires using the provided recipe dataset, cleaning it, and loading it into a database. It also says that the dataset is huge and contains a lot of bad data.

The dataset is RecipeNLG on Hugging Face: https://huggingface.co/datasets/Mahimas/recipenlg

- Each row has a title, ingredients, directions, a link, a source, and a list of ingredient names (NER), without amounts.
- There is no cook-time column, carb column, or calorie column. A time such as "30 minutes" stays inside the directions.
- Ingredients and directions come as text that looks like a list, and many rows are broken.

This spec only covers the cleaner script. It receives one dataset row at a time and returns one clean recipe or nothing. It does not read the dataset, save anything in the database, or call any AI model. Those responsibilities belong to the loader, in the next step.

## Done when

- The recipe ID comes from the dataset row, in the `Unnamed: 0` column. I do not generate a new ID. If that number is missing, the row is dropped.
- The script keeps a recipe only when it has enough meaningful data for someone to cook from it: a real title, a list of ingredients, and directions that explain what to do. Rows missing any of these parts, or that are too broken to follow, are dropped.
- In the raw dataset, ingredients and directions are stored as one long string that only looks like a list. For example, `["1 c. sugar", "1/2 c. butter", "1 egg"]`. The script reads this string and splits it into separate items. The ingredients become a list of ingredients, and the directions become a list of steps.
- The ingredient names (NER) are split the same way, into a list, in small letters. If they cannot be read as a list, the row is dropped.
- A time such as "30 minutes" stays inside the steps after cleaning.
- A clean recipe contains the following fields: id, title, ingredients, steps, ingredient names (NER), link, and source.
- Unit tests cover real examples: a good recipe, a broken list, a missing title, a note instead of directions, and a one-line recipe that still explains what to do.

## Decisions

- The rule is whether the recipe has meaningful content. I keep a recipe when it has a title, at least one ingredient, and directions that explain what to do. I drop it when the title is missing, the ingredients or directions cannot be read, or the directions are only a note.

  Some notes I found were: "Double recipe for more chicken." and "*Can also use blueberries or cherries."

  I still keep a one-line recipe when it explains what to do, such as "Mix and bake for 1 hour at 350°."

- The cleaner does not extract time, carbs, or calories into separate columns. Those values stay in the steps. Removing a phrase from the steps would often require guessing, and most recipes do not include their cooking time or carb information in this dataset.

## Not in this step

- No reading of the entire dataset, database inserts, or embeddings. That comes in the next step.

## After I build it

Before the paid load, I looked at 500 rows from different parts of RecipeNLG. 490 had a title, ingredients, and directions that explain what to do. The other 10 had only one short line of directions. Some of those 10 are still real recipes, such as "Mix and bake for 1 hour at 350°." The ones that are not recipes are notes, such as "Double recipe for more chicken."