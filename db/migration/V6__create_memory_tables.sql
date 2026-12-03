-- Spec 012: long-term memory. Both tables start empty. This app has one person, so there is
-- no users table and no person id. Procedural memory is not here: it stays in the code.

-- Semantic memory: facts about the person, one row per fact, such as (avoid, peanuts) or
-- (diet, vegetarian). The same fact is never stored twice.
CREATE TABLE semantic_memory (
    id           bigserial   PRIMARY KEY,
    kind         text        NOT NULL CHECK (kind IN ('language', 'prefer', 'avoid', 'diet')),
    value        text        NOT NULL,
    -- Only for an avoid of one food: its other names, such as prawn and scampi for shrimp
    -- (spec 008). They are written once, so a new chat uses the same words.
    other_names  text[]      NOT NULL DEFAULT '{}',
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kind, value)
);

-- Episodic memory: the dishes the person picked, in order. Picking the same dish again is a new row.
CREATE TABLE episodic_memory (
    id           bigserial   PRIMARY KEY,
    -- No foreign key, like shown_recipes: the recipes table belongs to the loader and the MCP server.
    recipe_id    bigint      NOT NULL,
    -- The English title, from the recipes table.
    title        text        NOT NULL,
    -- The chat of the pick. A deleted chat keeps its picks in the history.
    session_id   uuid        REFERENCES sessions (id) ON DELETE SET NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX episodic_memory_newest ON episodic_memory (created_at DESC);

-- The rules for always now live in semantic memory, for every chat. Before this step, each chat
-- kept its own copy in this column (spec 007). If the column stayed, "Clear preferences" could not
-- clear them.
ALTER TABLE sessions DROP COLUMN always;
