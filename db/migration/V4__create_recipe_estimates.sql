-- Spec 009: the time and nutrition estimates. RecipeNLG has none of these numbers, so the
-- chat model guesses them from the ingredients and the steps. A recipe is estimated once,
-- and every later chat reuses its row.

CREATE TABLE recipe_estimates (
    -- The recipe id from the recipes table. No foreign key, like shown_recipes: that table
    -- belongs to the loader and the MCP server, and the API never reads it directly.
    recipe_id      bigint      PRIMARY KEY,
    -- From the start until the dish is ready to eat, with any waiting, such as marinating.
    total_minutes  int         NOT NULL CHECK (total_minutes > 0),
    -- The split of the hands-on work and the time on heat. Empty when the model's split
    -- did not fit in the total, so only the total is kept.
    prep_minutes   int         CHECK (prep_minutes >= 0),
    cook_minutes   int         CHECK (cook_minutes >= 0),
    servings       int         NOT NULL CHECK (servings > 0),
    -- For one serving.
    calories       int         NOT NULL CHECK (calories >= 0),
    carbs_g        int         NOT NULL CHECK (carbs_g >= 0),
    protein_g      int         NOT NULL CHECK (protein_g >= 0),
    fat_g          int         NOT NULL CHECK (fat_g >= 0),
    -- The model that answered, so a wrong number can be traced back.
    model          text        NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    CHECK ((prep_minutes IS NULL) = (cook_minutes IS NULL)),
    CHECK (prep_minutes IS NULL OR prep_minutes + cook_minutes <= total_minutes)
);
