-- Spec 001: the recipes table.
-- pgvector stores the embeddings for the search by meaning.
-- pg_trgm finds a title with a very similar text.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE recipes (
    -- The id from the RecipeNLG dataset, so the loader can skip a recipe it already stored.
    id          bigint       PRIMARY KEY,
    title       text         NOT NULL,
    -- The cleaned title, used to keep one recipe per title and for the title lookup.
    title_key   text         NOT NULL,
    ingredients text[]       NOT NULL,
    steps       text[]       NOT NULL,
    link        text,
    source      text,
    -- The ingredient names (the NER column of the dataset), in small letters.
    ner         text[]       NOT NULL,
    -- openai/text-embedding-3-small returns 1536 numbers.
    embedding   vector(1536) NOT NULL
);

-- The HNSW index and the pg_trgm index are built by the loader after the load
-- finishes, so they do not slow down every insert.
