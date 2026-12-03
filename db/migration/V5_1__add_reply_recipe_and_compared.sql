-- Spec 011 (Changes, 2026-12-03): when an old chat is opened again, a pick shows its full recipe
-- and a compare shows its table again. The reply row keeps only the ids. The recipe text, the
-- estimate, and the translation are read again from where they are already saved.

-- The recipe the person picked on a confirm turn. No foreign key, like shown_recipes.
ALTER TABLE messages ADD COLUMN recipe_id bigint;

-- The recipes of a compare turn, in the order they were compared.
ALTER TABLE messages ADD COLUMN compared_ids bigint[];
