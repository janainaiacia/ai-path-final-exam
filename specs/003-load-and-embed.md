# 003 — Load and embed the recipes

Status: ready to build  
Date: 2026-11-21

Before 2026-11-28, this was part of spec 001, "Postgres and clean recipes". I split the specs so each one is one small step that I can build and check.

## Why this step exists

The exam says not to embed the whole dataset at once, because it is huge and contains a lot of bad data. This step selects about 200K clean recipes using spec 002, stores them in the `recipes` table from spec 001, and generates an embedding for each one: a list of numbers that represents its meaning.

## Done when

- The loader reads RecipeNLG from Hugging Face row by row. It does not add the full dataset to Postgres. Each row goes through the cleaner from spec 002.
- I store about 200K recipes, not the whole dataset. The loader selects one row in every 8, using the dataset ID (`id % 8 == 0`). This way, the recipes come from different parts of the dataset. The dataset is grouped by website, so taking the first 200K rows would give me recipes from only a few websites.
- I keep one recipe per title. Before comparing two titles, I convert them to lowercase and remove punctuation and extra spaces. So "Chicken Casserole!" and "chicken casserole" count as the same title. The loader saves this cleaned title in its own column, `title_key`. The loader keeps the first one and skips the others. It also reads the titles already stored in the database, so a restart does not add the same title again.
- Each recipe that passes the cleaner and the duplicate-title check gets an embedding before being inserted into Postgres. The embedding is stored in a pgvector column. I do this while the recipe is already in memory, so I do not need to read the recipes again later to generate their embeddings.
- The embedding requests go to OpenRouter. The loader reads `DATABASE_URL` and does not keep a separate database password.
- Each time the application starts, until the loader has 200K recipes, it reads the dataset and checks each selected ID. If the ID is already in the recipes table, it moves on without generating another embedding. It calls OpenRouter only for IDs that are not stored yet. If a load stops halfway, the next start continues with the missing IDs.
- The first start stores the recipes and generates their embeddings. When a later start finds 200K recipes already stored, it does not read the dataset again. When it finds fewer, it reads the dataset and processes only the missing IDs.
- The loader may reach the end of the dataset before it stores 200K recipes. One row in every 8 gives about 279K rows to start with. After dropping broken recipes and repeated titles, fewer than 200K may be left. When the loader reaches the actual end of the dataset, it writes one row in a small table called `load_state`, created by a new Flyway file, `V2__create_load_state.sql`. The row keeps the time and these counts, from the first step to the last:
  - **read:** every row the loader looked at in the dataset.
  - **in the sample:** the rows with an id that can be divided by 8. The loader cleans only these rows.
  - **dropped by the cleaner:** rows from the sample that spec 002 found broken, or not a real recipe.
  - **repeated title:** clean recipes with a title that was already stored.
  - **stored:** all the recipes in the table at the end, with their embedding.

- On the next start, the loader does not read the dataset if it finds 200K recipes or if it finds a row in `load_state`. Without this row, every `docker compose up` would read the full dataset again, find nothing new, and make the API wait for the loader.
- The row in `load_state` is written only when the loader reaches the actual end of the dataset. A load that stops halfway does not write this row, so the next start can continue with the missing IDs.
- When the loader has 200K recipes, or reaches the end of the dataset, it stops reading and processing more rows.
- If the total number of recipes is too small, I can change `SAMPLE_EVERY` in `.env`, for example, from 8 to 6, and delete the row in `load_state`. The next start reads the dataset again and generates embeddings only for new IDs.
- Sometimes OpenRouter responds with "too many requests" or has a problem on its side. These temporary errors do not stop the load. The loader waits a little and retries the same group of recipes, up to 6 times. A wrong API key is an authentication error and stops the load.
- After the load finishes, the loader builds two indexes: an HNSW index on the embedding column, with cosine distance, and a `pg_trgm` index on `title_key`. A search must use the same cosine distance, or Postgres does not use the index.
- I can open the database and read a few real recipes: title, ingredients, steps, and notes.
- A test runs the loader with a tiny fake dataset that ends before the limit. The row in `load_state` is written, and the next run does not read the dataset again.

## Decisions

- The loader skips a recipe when its dataset ID is already stored and generates embeddings only for missing IDs. A person testing the project starts Docker once and does not run the load manually.
- The loader reads the Parquet copy of the dataset that Hugging Face makes automatically, not `RecipeNLG.csv`. It has the same rows, the same columns, and the same ids, but it is about half the size. The loader reads it in small groups of rows over the network and does not save the dataset on disk. Parquet is a file format that stores data by column and compresses it, a bit like a zipped table.
- I chose the OpenRouter model `openai/text-embedding-3-small` because of its cost, about $0.02 per million tokens. The recipes are in English, and the search words must also be in English, so the search compares English with English.
- I keep about 200K recipes with meaningful data, one per title, taken from different parts of the dataset.
- I do not embed every clean recipe. That would be about 2.18 million recipes, $8 or more, and many hours. I also did not store every recipe and embed only some, because then I would need two kinds of search. 50K recipes would cover common dishes, but not unusual ones, so I keep about 200K.
- A person can ask for any meal, not only the examples I wrote. So the recipes need to cover dishes I did not think of. Many rows repeat the same title. By keeping one recipe per title, I remove those copies and get more different dishes in the 200K recipes.
- If a search still finds nothing close, the assistant must tell the person and offer similar dishes. It must not invent a recipe.
- The loader sends 6 embedding requests at the same time. Sending 200K recipes one by one would take one to two hours. With 6 requests at the same time, it should take about 15 to 30 minutes.
- Some recipes are very long. I send at most 8,000 characters of each recipe to the embedding model. The title and ingredients come first, so only the end of very long steps gets cut. Without this limit, one very long recipe could be too big for the model and cause the whole group of 32 recipes to fail.
- The embedding text has the title, the ingredients, and the steps. The notes from spec 002 are saved, but not sent to the embedding model. A note such as "Can also use blueberries or cherries." would make a strawberry pie look like a blueberry pie in the search.
- I create the similarity index only after the loader finishes. Building it while recipes are still arriving would slow down every insert.
- I can change these numbers in `.env`: the limit of 200K, the sampling interval of 8, and the 6 requests at the same time. The numbers in this spec are the defaults.

## Changes

### 2026-11-27 — the loader remembers that it reached the end

Before this change, the spec said "I do not save a flag that says the load is done." The loader skipped the dataset only when it found 200K recipes. My reason was good: a load that stops halfway must continue with the missing IDs.

But one row in every 8 is about 279K rows. After dropping broken recipes and repeated titles, fewer than 200K may be left. Then the loader never reaches the limit, and every start reads the whole dataset again, finds nothing new, and makes the API wait for it. On the demo day, that could take ten minutes or more.

Now the loader writes one row in `load_state` when it reaches the actual end of the dataset. A load that stops halfway still has no row, so it can continue on the next start. The row also keeps the real counts, which I will write below in "After I build it". `load_state` is V2, so the later Flyway files moved up by one number. None of them existed yet.

## Not in this step

- No search query yet. That comes in the next step.
- No chat and no agents. The only OpenRouter calls in this step are for embeddings.

## After I build it

Built on 2026-12-01.

- The loader is in `loader/`: `load.py` does the load, `embedder.py` calls OpenRouter, and `dataset.py` reads the dataset. It runs in Docker after Flyway.
- First I ran a trial with a limit of 2,000 recipes. It took about 20 seconds, and OpenRouter showed less than one cent. That told me the full load would cost about $0.50, so it fit my $1 limit on the key.
- The full load read the whole dataset and stopped at the end, so it wrote the row in `load_state`:

  | Count | Number |
  |---|---|
  | read | 2,231,142 |
  | in the sample | 278,893 |
  | dropped by the cleaner | 1,376 |
  | repeated title | 81,485 |
  | stored | 196,032 |

- It stored 196,032 recipes, a bit under 200K, as I expected. What surprised me is the repeated titles: 29% of the clean recipes in the sample had a title that was already stored.
- 8,243 recipes have notes.
- The load stopped once in the middle, at 157K recipes, because my internet went down for a few minutes. The retries did not cover that long. I started it again, and it continued with the missing ids, without paying again for the recipes already stored. This is the case the spec planned for.
- The first index build after the load failed because of a Docker setting. I fixed it in `docker-compose.yml`. The next start found the row in `load_state`, did not read the dataset, and only built the two indexes.
- Before inserting new recipes, the loader drops the two indexes, and builds them again at the end. Inserting into a table that already has the HNSW index is slower.
- 30 tests pass: the cleaner, the retries and a wrong key, and the loader with a tiny fake dataset in a throwaway schema. They check the row in `load_state`, a load that stops halfway, the limit, and the indexes.
- I can make a backup of the database with `scripts/backup-db.sh` and put it back with `scripts/restore-db.sh`. Then I do not lose the embeddings, and do not pay for them again, if I delete the Docker volume.
