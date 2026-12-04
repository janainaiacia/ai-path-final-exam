-- Spec 013: the picture of the dish. One row for each recipe id, made the first time the
-- recipe is picked. Only picked recipes get a row, like the translations (spec 010).

CREATE TABLE recipe_images (
    -- The recipe id from the recipes table. No foreign key, like recipe_translations: that
    -- table belongs to the loader and the MCP server, and the API never reads it directly.
    recipe_id   bigint      PRIMARY KEY,
    -- The picture as WebP bytes, at most 512x512. The screen loads it from /recipes/{id}/image.
    image       bytea       NOT NULL,
    -- The image model that made it.
    model       text        NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
