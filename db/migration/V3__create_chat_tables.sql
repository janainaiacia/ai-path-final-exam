-- Spec 006: the chat tables. The API owns them. The whole conversation lives here,
-- so a restart of the API loses nothing, and an old chat can be opened again.

CREATE TABLE sessions (
    -- Postgres makes the id. The model never creates an id.
    id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at  timestamptz NOT NULL DEFAULT now(),
    -- The first message, cut at 60 characters. Empty until the first message.
    title       text,
    -- The language of the session, such as "es". A later step fills it.
    language    text,
    -- The rules of this meal, as JSON.
    this_meal   jsonb       NOT NULL DEFAULT '{}',
    -- The id of the latest "new" message. "Since the latest new" starts here.
    part_start  bigint
);

CREATE TABLE messages (
    -- The id also keeps the order of the messages in a chat.
    id          bigserial   PRIMARY KEY,
    session_id  uuid        NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    role        text        NOT NULL CHECK (role IN ('user', 'assistant')),
    content     text        NOT NULL,
    -- For a user message: what the person wanted (new, refine, compare, confirm, other).
    kind        text,
    -- For a reply: the trace of that turn. Empty until traces exist.
    trace_id    text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_session ON messages (session_id, id);

CREATE TABLE shown_recipes (
    id          bigserial   PRIMARY KEY,
    session_id  uuid        NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    -- The reply that showed this recipe.
    message_id  bigint      NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    -- The recipe id from the recipes table. No foreign key: that table belongs to the
    -- loader and the MCP server, and the API never reads it directly.
    recipe_id   bigint      NOT NULL,
    -- The order on screen: 1, 2, 3. "The second one" is position 2 in the latest list.
    position    int         NOT NULL,
    -- The title as it was shown.
    title       text        NOT NULL
);
CREATE INDEX shown_recipes_session ON shown_recipes (session_id, message_id);
