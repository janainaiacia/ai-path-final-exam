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

This spec covers the cleaner script, and one new column for the notes. The cleaner receives one dataset row at a time and returns one clean recipe or nothing. It does not read the dataset, save anything in the database, or call any AI model. Those responsibilities belong to the loader, in the next step.

## Done when

- The recipe ID comes from the dataset row, in the `Unnamed: 0` column. I do not generate a new ID. If that number is missing, the row is dropped.
- The script keeps a recipe only when it has enough meaningful data for someone to cook from it: a real title, a list of ingredients, and directions that explain what to do. Rows missing any of these parts, or that are too broken to follow, are dropped.
- In the raw dataset, ingredients and directions are stored as one long string that only looks like a list. For example, `["1 c. sugar", "1/2 c. butter", "1 egg"]`. The script reads this string and splits it into separate items. The ingredients become a list of ingredients. The directions become two lists: the steps and the notes.
- The ingredient names (NER) are split the same way, into a list, in small letters. If they cannot be read as a list, the row is dropped.
- Steps and notes are different things. A step says how to cook the recipe, such as "Bake uncovered for 40 minutes." A note is a suggestion or an extra comment, such as "Can also use blueberries or cherries." The cleaner keeps the notes in their own list, so they are not shown as steps.
- A recipe with only notes, and no real steps, is dropped. Nobody can cook from it.
- A time such as "30 minutes" stays inside the steps after cleaning.
- A clean recipe contains the following fields: id, title, ingredients, steps, notes, ingredient names (NER), link, and source. A recipe without notes has an empty notes list.
- The `recipes` table from the previous step gets a `notes` column. V1 already ran, so the column comes from a new Flyway file, `V1_1__add_recipe_notes.sql`. Flyway runs V1_1 after V1 and before V2, so the next Flyway files keep their numbers.
- Unit tests cover real examples: a good recipe, a broken list, a missing title, a note instead of directions, a note next to real steps, and a one-line recipe that still explains what to do.

## Decisions

- The rule is whether the recipe has meaningful content. I keep a recipe when it has a title, at least one ingredient, and directions that explain what to do. I drop it when the title is missing, the ingredients or directions cannot be read, or the directions are only notes.

  Some notes I found were: "Double recipe for more chicken." and "*Can also use blueberries or cherries."

  I still keep a one-line recipe when it explains what to do, such as "Mix and bake for 1 hour at 350°."

- The cleaner finds a note by how the line starts:
  - a label, such as "Note:", "(note)", "TIP:", "Hint:", or "Variation:". The label must end with ":", ")", "-", or ".", so a step such as "Tip the cake onto a rack." stays a step. The cleaner removes the label, so "TIP: Save a little prep time…" is saved as "Save a little prep time…".
  - a suggestion, such as "You can…", "You may…", "You could…", "Can also…", or "May also…". A "*" at the start is removed, so "*Can also use blueberries or cherries." is saved as "Can also use blueberries or cherries."

  A label alone on its line, such as "Variation:" or "NOTES :", means that the lines after it are notes too. In one recipe, "Variation:" is followed by "Omit the lavender and keep everything else the same." That line is a note, not a step.

  Every other line is a step. A "*" alone does not make a note, because some recipes start every real step with "*", such as "*Cook the mixture, stirring occasionally."

- I do not use the cooking words to decide, line by line, if a line is a step or a note. In the sample rows, 463 lines have no cooking word, and most of them are real steps, such as "Let stand until firm, about 30 minutes." and "Discard shells." They would become notes by mistake.

- After the split, the cleaner checks that the steps explain what to do. It looks for at least one cooking word in the steps, such as mix, bake, stir, combine, or cook. The words are a fixed list in the code. "Double recipe for more chicken." has no cooking word, so the row has no real steps and is dropped. "Mix vanilla wafer crumbs with butter." has one, so it is a recipe. A word list and a few start rules are simple, they give the same answer every time, and they need no AI model.

- The notes are saved, not thrown away. They are often useful, such as "You can add onions as well if desired." They are kept apart from the steps, so the final recipe can show them under "Notes".

- The cleaner does not extract time, carbs, or calories into separate columns. Those values stay in the steps. Removing a phrase from the steps would often require guessing, and most recipes do not include their cooking time or carb information in this dataset.

## Changes

### 2026-12-14 — a line with no letter is not a step

In a test chat, a picked recipe showed "1." and "2." as steps. The dataset split some recipes into sentences, so the numbers of the old paragraphs became lines of their own. About 3,200 recipes had lines like "1.", ").", ".", "!", or "*". Now the cleaner drops every line with no letter, in the steps and in the notes. A new load gets clean recipes from the start. I cleaned my own database once, by hand, with the same rule in SQL, and deleted the saved translations of those recipes, because a translation keeps the lines by number. The embeddings stay as they are: a few "1." pieces do not change the meaning of a recipe.

## Not in this step

- No reading of the entire dataset, database inserts, or embeddings. That comes in the next step.

## After I build it

Before the paid load, I looked at 500 rows from different parts of RecipeNLG. 490 had a title, ingredients, and directions that explain what to do. The other 10 had only one short line of directions. Some of those 10 are still real recipes, such as "Mix and bake for 1 hour at 350°." The ones that are not recipes are notes, such as "Double recipe for more chicken."

Built on 2026-11-30.

- The cleaner is `loader/cleaner.py`. It receives one row and returns a clean recipe or nothing.
- I ran it on 800 sample rows, 100 from each of 8 different parts of the dataset. It kept 796 and dropped 4:
  - "Double recipe for more chicken." and "*Can also use blueberries or cherries.": only notes, no steps.
  - "Any fresh fruit can be used.": only a note, no steps.
  - "Thicken again with meal and let stand overnight.": one line that does not say how to make the dish.

  Every one-line recipe that explains what to do was kept.
- 22 of the 796 recipes have notes, 24 notes in total. For example: "You can add onions as well if desired.", "Product may turn a light pink hue." (from "Note: Product may turn a light pink hue."), and "Can also be cooked on top of stove."
- The recipe that starts every step with "*" kept all its steps, and no notes.
- 17 unit tests pass, with real rows: a good recipe, a broken list, a missing title, a missing id, a row with only notes, a note next to real steps, a label alone followed by notes, a step that starts with "*", a step that starts with "Tip" as a verb, and one-line recipes that are still kept.
- Flyway applied `V1_1__add_recipe_notes.sql` on the running database. The `notes` column is a list of text, empty by default.
- Some titles have extra spaces at the end, such as "Creamy Coleslaw(Better Homes And Gardens)  ". The cleaner removes them.