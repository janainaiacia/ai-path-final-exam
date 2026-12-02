-- Spec 007: the rules for always that the person said in this chat, such as
-- "I'm allergic to peanuts", as JSON: {"prefer": [], "avoid": [], "diet": null}.
-- The code adds them again on every message, so the model cannot remove them.
ALTER TABLE sessions ADD COLUMN always jsonb NOT NULL DEFAULT '{}';
