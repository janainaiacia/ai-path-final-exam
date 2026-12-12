# 006 — The chat API and the graph

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. This is the frame of the conversation: the API, the orchestrator, and the chat tables. The screen comes later.

Before 2026-11-28, this was part of spec 004, "The two agents". That spec had too many topics to build in one step, so I split it into this spec and specs 007, 008, 009, 010, and 015.

## Why this step exists

The exam asks for one orchestrator that owns the conversation and gives work to other parts. The orchestrator controls each turn: one message from the person and one reply. The recipe agent, the one that tries again, comes in a later step.

## Done when

- `POST /sessions` starts a new chat. It inserts a row in the sessions table, and Postgres generates the id, a random UUID (the column default `gen_random_uuid()`). The API returns that id.
- `POST /chat` accepts the session id and a message. Every message of that chat sends the same id. It always returns the reply and the list of steps that ran. The rest depends on the `kind`:
  - `new` and `refine` return short recipe cards: the id and the title of each suggestion. No ingredients and no steps.
  - `confirm` returns the full recipe that was picked: title, ingredients, steps, and notes.
  - `compare` and `other` return only the reply.
- `GET /sessions` returns the chats that have at least one message, newest first. Each one has the id, the title, and the time of its last message. A chat with no messages is not in the list, so clicking "New session" and leaving does not add an empty chat.
- `GET /sessions/{id}/messages` returns the messages of that chat in order. Each reply also brings the recipe cards it showed, from the shown recipes table, so an old chat shows the same cards again.
- The API is Python with FastAPI, in `api/`. FastAPI also shows a Swagger page at `/docs`, where I can call `POST /sessions` and then `POST /chat`. The API starts only after the loader has finished.
- The orchestrator is a LangGraph graph. Each step below is one node.
- The orchestrator runs the steps in this order: read the message, the work for that `kind`, and the reply. Later steps add more nodes to this graph.
- Reading the message is one call to the chat model. In this step it returns three fields: `kind`, which is `new`, `refine`, `compare`, `confirm`, or `other`; `refers_to`, the ids of the shown recipes the person means; and `count`, the number of recipes the person asked for, such as 5 in "give me 5 options", or empty when they did not name a number. A later step adds the other fields and the rules for each kind.
- After reading the message, the graph takes a different path for each `kind`: a search for `new` and `refine`, a compare step for `compare`, `get_recipes` for `confirm`, and straight to the reply for `other`. Then all paths go to the same last node. In this step, the search is one plain call to `search_recipes` (spec 005).
- The graph has a state: one object that holds the turn, such as the session id, the messages, the `kind`, the rules, and the recipes. Each node reads it and adds to it. I build this state new for each message, from Postgres.
- The API talks to the MCP server over HTTP (spec 005). All model calls go to OpenRouter with the same OpenAI-style client.
- The chat model is `deepseek/deepseek-v4.1-flash`. Every chat call uses it, such as reading the message and the reply. The fallback is `google/gemini-3.1-flash-lite`.
- Calls that decide something use temperature 0, the setting with the least randomness, such as reading the message. The same message then gets the same answer almost every time. Only the reply uses 0.5, so the text sounds natural and not always the same.
- Postgres has three tables for the chat. They come from a new Flyway file, `V3__create_chat_tables.sql`.
  - The sessions table has one row per chat. It also has `language`, the language of the session, `this_meal`, the rules of this meal as JSON, and `part_start`, the id of the latest `new` message. The code uses `part_start` to know where "since the latest `new`" begins.
  - The sessions table also has `title`, empty when the chat starts. The first message of the chat sets it: the message text, cut at 60 characters, with "…" at the end when it was cut. No model call is needed, and the title is in the person's language. The session list shows this title.
  - The messages table has one row per user message and one row per reply, with the session id and the order. The reply row also has a column for the trace id of that turn. It stays empty until traces exist.
  - The shown recipes table has one row per recipe the chat displayed, with the session id, the recipe id, the order on screen, such as 1, 2, 3, and the title as it was shown. "The second one" is order 2 in the latest list. When I open an old session, the cards show the same titles again.
- The screen loads one session and then its messages, so the person sees that chat again later.
- The sessions table and the messages table save the time each row was created, so the list can show the newest chat first.
- After a search, I save those recipes in the shown recipes table, in the order I showed them. I also keep every recipe already shown since the latest `new`. The next message loads that list from Postgres. It does not search again just to remember what was on screen. When a `new` message comes in the middle of the chat, this list starts again, empty.
- When the person does not name a number, I show 3 recipes. "Give me more" is a `refine` and returns more recipes. The search passes every recipe id already shown since the latest `new`, so the tool leaves them out and the next ones come back. If the person names a number, I return that many, and those already shown stay out.
- A `compare` turn answers a question about recipes already on screen, such as "Which one is faster, the first or the second?". It does not search again, and it calls no tool. The compare step is plain code. It finds which recipes the person means: the ids in `refers_to`, or every recipe in the latest list when `refers_to` is empty. It reads what the chat already saved about them in the shown recipes table. Then the reply call writes the answer from that data. In this step, the saved data is only the titles, so the answer is simple. The dataset has no time and no nutrition. A later step estimates them, and then the comparison can say which recipe is faster or has fewer carbs.
- A `confirm` turn does not search. The orchestrator calls `get_recipes` for the one id in `refers_to`, so the full recipe is available.
- An `other` turn does not search and does not call any tool. The reply is short and it brings the chat back to food.
- Only the reply node writes the message the person sees. No other node writes it.
- Each step has a kind (agent, model call, MCP tool, API tool, or function), the time it took (latency), and a token count. `POST /chat` returns those steps for the turn that just ran. I do not add a steps table in Postgres.
- Unit tests check that the graph takes the right path for each `kind`. Here the model is fake: the test gives the `kind`, and no real model is called.
- I can try the Spanish dinner in the terminal: "Hola, busco una cena italiana que sea baja en carbohidratos."

## Decisions

- The orchestrator is a fixed graph, and the model chooses the path. I thought about a second way: a supervisor. That is a model that gets tools such as "call the recipe agent" or "open the recipe", and it chooses freely on each turn. It looks more like an agent. But it costs more tokens, it can choose the wrong path, and my strict rules would depend on the model. So the model decides what the person wants (the `kind`), and the code decides what runs. The code always adds the avoid list, a pick never searches, and only a pick makes a picture. The orchestrator still owns the state, and it gives the search work to the recipe agent. The recipe agent is the part that reasons and tries again.
- I chose LangGraph for the orchestrator. The order of the steps is a graph in the code, and Langfuse can draw that graph from each trace. The exam asks to see the orchestration graph in the demo.
- I chose `deepseek/deepseek-v4.1-flash` because it is cheap, it can call tools, and it writes well in Spanish and Portuguese. The fallback is `google/gemini-3.1-flash-lite`, from another company, so a problem at DeepSeek does not stop the chat.
- Context lives in Postgres, not inside the model, and not in a memory cache that disappears when the server restarts. The screen shows the whole session. The model receives only the messages since the latest `new`, so a long chat does not send the old topic again. The session keeps the recipes shown since that `new`, and the last list in the order I showed it.
- The reply stays short, so one answer does not spend a lot of tokens.
- I do not use the LangGraph memory (its checkpointer), because the conversation already lives in Postgres.

## Changes

### 2026-11-27 — the chat tables come from Flyway

Before this change, the spec said what the three chat tables hold, but not who creates them. Now it names the Flyway file. Each spec adds the tables it needs, in a new file. I do not put every table in spec 001, because I do not know all of them on the first day. For example, I added avoid later, when I saw that "no mushrooms" had no field. The architecture document shows all the tables together.

### 2026-11-27 — the chat model and the fallback

Before this change, the chat model was `deepseek/deepseek-v4.1-flash-1017`, and the fallback was `google/gemini-2.5-flash-lite`. I checked the OpenRouter list. The `-1017` name is a copy of the same model from October 17. It costs $0.15 for one million input tokens, and twice that at some hours on weekdays. `deepseek/deepseek-v4.1-flash` is the same model for $0.051, with no expensive hours. My messages send much more text to the model than they get back, so the input price matters most. Each message costs about half. The name without a date could be updated by DeepSeek later. My test runs would show it if the answers change.

For the fallback, I chose `google/gemini-3.1-flash-lite`. It is newer and better than 2.5 Flash Lite. It costs more, but the fallback runs only when DeepSeek fails, so the cost is small.

### 2026-12-11 — "which one is best?" uses the person's rules

Before this change, the compare step sent only the recipes and their estimates to the reply. When the person asked "which one is best?", the reply model chose by itself, with no rule, and it did not see the rules of this meal, such as "low carb". Now the compare step also sends the person's rules in short words: the rules for always (spec 012) and the rules of this meal. The reply chooses the recipe that fits them best and says why with one number from its estimate. When there are no rules, it does not choose: it says what each recipe is best at and asks what matters most. Code still does not choose a winner, because "best" has no single right answer. The compare step still calls no tool.

## Not in this step

- No full read-the-message call, no full search, and no recipe agent.
- No estimates, no memory, no translation, and no picture.
- No rules for when a call fails, and no speed rules.
- No React screens.

These come in later steps.

## After I build it

Built on 2026-12-01.

- The API is in `api/`: `chat_api.py` has the endpoints, `graph.py` the LangGraph graph, `store.py` the chat tables, `prompts.py` the text sent to the model, `llm.py` the OpenRouter calls, and `recipe_tools.py` the MCP calls. Flyway created the chat tables with `V3__create_chat_tables.sql`.
- `docker compose up` starts Postgres, Flyway, the loader, the MCP server, and the API. Swagger is at `http://localhost:8080/docs`.
- I ran the Spanish dinner in the terminal with `scripts/chat.py`. Each message took the right path:

  | Message | kind | Path |
  |---|---|---|
  | "Hola, busco una cena italiana que sea baja en carbohidratos." | new | read, search, reply: 3 cards |
  | "dame 2 opciones más" | refine | read, search, reply: 2 new cards, the first 3 left out |
  | "¿cuál es más rápida, la primera o la segunda?" | compare | read, compare, reply |
  | "me quedo con la segunda" | confirm | read, get_recipes, reply: the full recipe |
  | "¿qué tiempo hace hoy?" | other | read, reply |

- Every reply was in Spanish. The compare reply said that the collection has no cooking times yet, so it cannot say which one is faster. The other reply brought the chat back to food.
- The whole conversation cost less than one cent.
- `GET /sessions` showed the chat with its title, the first message. `GET /sessions/{id}/messages` returned the 10 messages in order, with the 3 cards and the 2 cards on the replies that showed them.
- What I saw, for later steps:
  - The search used the Spanish message as it was, and the cards were not very Italian: "Low Carb Mexican Lasagna" came first. The recipes are in English. Spec 007 writes the search words in English.
  - The first reply said that the lasagna has the fewest carbs. It guessed this from the titles, because there are no numbers yet.
  - Some replies use `**bold**` marks.
  - One message takes a few seconds: two model calls and one search.
- 70 tests pass, 19 of them new. The graph tests use a fake model and fake tools, and check the path for each kind, that an id that was never shown is dropped, the temperatures, and the steps. The API tests use the test database and check the endpoints: the session id, the cards, the leave-out list for refine, a new topic that starts again, the full recipe with notes, the titles, and the session list without empty chats.
- I added `count` to the read-the-message call while building. The spec said "If the person names a number, I return that many", but no field carried that number.
