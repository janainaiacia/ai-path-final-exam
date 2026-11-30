# 001 — Docker, Postgres, and Flyway

Status: ready to build  
Date: 2026-11-21

This is the first spec. The other specs will follow it. The architecture write-up is a separate document that I will write after the system is working.

Before 2026-11-28, this was part of spec 001, "Postgres and clean recipes". I split it so each spec is one small step.

## Why this step exists

The exam requires loading the provided recipe dataset into a database. Before I can load anything, I need the database, the tables, and one command that starts everything.

## Done when

- Postgres is running in one Docker container, with the pgvector extension available. The Postgres container starts with an empty database.
- Starting Docker runs Postgres, then Flyway. Nobody needs to run a second command. Flyway applies the SQL files in `db/migration`. Flyway keeps a list of the migrations it already applied in the `flyway_schema_history` table, so it only applies new migrations.
- The first Flyway file, `V1__create_recipe_tables.sql`, creates the `recipes` table with all the required columns: id, title, the cleaned title (`title_key`), ingredients, steps, link, source, ingredient names (the NER column), and embedding. V1 also turns on two Postgres extensions: pgvector (`vector`), for the search by meaning, and `pg_trgm`, for finding a title with a very similar text.
- Postgres stores its data in a Docker volume, so the data is still there after restarting the containers.
- The OpenRouter key, database user, and database password are stored in `.env`. This file stays on my machine and is not committed to Git. Docker Compose reads these values and builds `DATABASE_URL`. I do not need to type the URL manually.

## Decisions

- One Postgres database running in Docker, using the `pgvector/pgvector` image.
- The exam suggests a vector database, such as Qdrant. I use Postgres with pgvector instead, because it does the same semantic search, and I can keep the recipe data and the vectors in the same database.
- Ingredients and steps use the Postgres type `text[]`. A `text[]` column holds multiple text values in order. It is not one long string.
- I chose Flyway, running in its own container, because the application is written in Python and I do not want to use a second programming language just to create tables. Each database change gets a new SQL file, such as `V1__create_recipe_tables.sql`. I do not edit a migration that has already run. The loader and the API do not create tables. Each spec adds the tables it needs in a new migration file.
- The same Docker Compose file starts all the services in the required order: Postgres, Flyway, loader, MCP server, API, and UI. The MCP server and API wait until the loader has finished, so searches do not run before all recipes are loaded. The first start takes longer, about 15 to 30 minutes. On later starts, the recipes are already there, so the loader finishes quickly.

## Not in this step

- No data cleaning or loading. They come in the next steps.
- No search, chat, or React screens.

## After I build it

Built on 2026-11-30.

- `docker compose up -d` started Postgres, and Flyway ran only after Postgres was healthy. Flyway applied V1 and wrote it in `flyway_schema_history`.
- The `recipes` table has all the columns, and the `vector` and `pg_trgm` extensions are on.
- I added a test row, stopped everything with `docker compose down`, and started it again. The row was still there, and Flyway said "Schema is up to date. No migration necessary." So it does not apply V1 again.
- The first start failed: port 5432 was already used by another Postgres on my machine, from another project. Now the port on my machine is 5433, and it can be changed in `.env`. Inside Docker, the services still use 5432.
- I made `embedding` required (`NOT NULL`). Every recipe I store must have an embedding, so a recipe without one cannot be saved by mistake.