-- Spec 010: the translated recipes. One row for each recipe and language. Only a picked
-- recipe gets a row, and only when every line was translated. A new language is a new
-- row, not a new column.

CREATE TABLE recipe_translations (
    -- The recipe id from the recipes table. No foreign key, like shown_recipes: that table
    -- belongs to the loader and the MCP server, and the API never reads it directly.
    recipe_id    bigint      NOT NULL,
    -- The language of this translation, such as "es". Not the person's language: that is on the session.
    language     text        NOT NULL,
    title        text        NOT NULL,
    -- The same number of lines as the English recipe, in the same order.
    ingredients  text[]      NOT NULL,
    steps        text[]      NOT NULL,
    notes        text[]      NOT NULL,
    -- The model that wrote it, so a wrong line can be traced back.
    model        text        NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (recipe_id, language)
);
