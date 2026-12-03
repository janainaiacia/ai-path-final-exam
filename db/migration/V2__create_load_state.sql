-- Spec 003: the loader writes one row here when it reaches the actual end of the dataset.
-- With this row, the next start does not read the dataset again.
-- A load that stops halfway has no row, so the next start continues with the missing ids.
CREATE TABLE load_state (
    -- Only one row: the id is always 1.
    id                 int         PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    finished_at        timestamptz NOT NULL DEFAULT now(),
    -- Every row the loader looked at in the dataset.
    rows_read          bigint      NOT NULL,
    -- The rows with an id that can be divided by SAMPLE_EVERY.
    in_sample          bigint      NOT NULL,
    -- Rows from the sample that the cleaner (spec 002) dropped.
    dropped_by_cleaner bigint      NOT NULL,
    -- Clean recipes with a title that was already stored.
    repeated_title     bigint      NOT NULL,
    -- All the recipes in the table at the end, with their embedding.
    stored             bigint      NOT NULL
);
