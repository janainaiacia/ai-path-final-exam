-- Spec 002: the notes of a recipe, such as "Can also use blueberries or cherries."
-- Notes are suggestions, not steps. They stay apart from the steps, so the screen
-- can show them under "Notes". A recipe without notes has an empty list.
-- V1 already ran, so the new column comes in a new file.
ALTER TABLE recipes ADD COLUMN notes text[] NOT NULL DEFAULT '{}';
