# TastyAI — Architecture

TastyAI is a chat assistant that helps a person choose a meal from the RecipeNLG recipes. The person writes in their own language, gets a few recipe suggestions, can compare them or ask for changes ("something faster", "less carbs"), and picks one. Then they get the full recipe in their language, with an estimate of time and nutrition and a picture of the dish.

The specs in `specs/` show how I built it, step by step. This file explains the design.

## The parts

Everything runs with Docker Compose.

| Part | What it does |
|---|---|
| Postgres with pgvector | Keeps the recipes with their embeddings, the chats, the memory, and the saved estimates, translations, and pictures. Flyway creates the tables. |
| Loader | Runs once. It cleans the dataset, keeps about 200K good recipes, makes one embedding for each, and builds the search indexes. |
| MCP server | The only part that reads the recipes table. It has two tools: `search_recipes` (search by meaning, with filters) and `get_recipes` (full recipes by id). |
| Chat API | FastAPI with a LangGraph graph. It runs each message, calls the models through OpenRouter, and calls the recipe tools on the MCP server. |
| React app | The screens: the chat, the recipe cards, the full recipe, Insights (memory and steps), and the Session trace. nginx serves it and sends `/api` to the chat API. |
| Langfuse | The traces and the scores of every message. I use the Langfuse website. |

```mermaid
flowchart TB
    screen[React app] -->|/api| api
    subgraph api[Chat API · FastAPI]
        direction TB
        subgraph orch[Orchestrator · LangGraph graph]
            direction LR
            memory[load and save<br>person's memory] ~~~ read[read the message] ~~~ agent[search and<br>recipe agent] ~~~ work[compare, estimate,<br>picture, translate] ~~~ reply[reply]
        end
        checks[checks and judge,<br>after the reply]
        orch ~~~ checks
    end
    api -->|MCP tools| mcp[MCP server]
    api -->|models| or[OpenRouter]
    api -->|traces and scores| lf[Langfuse]
    api -->|chats, memory, estimates,<br>translations, pictures| db[(Postgres + pgvector)]
    mcp --> db
    mcp -->|traces| lf
    loader[Loader] --> db
```

## The agentic architecture

One message from the person is one run of a LangGraph graph, the orchestrator. Each box is a node.

```mermaid
flowchart TD
    start([message]) --> load[load person's memory]
    load --> read[read the message]
    read -->|new, refine| search
    read -->|compare| compare
    read -->|confirm| open[open the recipe]
    read -->|other| reply
    search --> agent[recipe agent]
    agent -->|wants a tool| tools[use the tools]
    tools -->|think again| agent
    agent -->|done| choose
    tools -->|limit reached| choose
    choose --> estimate
    estimate --> reply
    compare --> reply
    open --> picture[make the picture]
    open --> translate[translate the recipe]
    picture --> reply
    translate --> reply
    reply --> save[save memory]
    save --> done([reply])
```

- **Load person's memory.** Plain code, on every message, not only when the app starts. It reads from Postgres the facts about the person (language, likes, avoided foods, diet) and the dishes they picked before. A fact saved on the last message is ready for this one.
- **Read the message.** A model reads the message and returns JSON: the kind of message (new, refine, compare, confirm, or other), the search words, the recipes it refers to, and the rules, such as "no mushrooms" or "low carb". The model only suggests. My code cleans the answer and decides the rules.
- **Search.** Plain code. It searches by meaning through the MCP server and brings 20 recipes, with the avoided foods and the must-haves already filtered out.
- **The recipe agent.** This is the agent part, in the ReAct shape: the model thinks, calls a tool, sees the result, and thinks again. Its tools are `search_recipes`, `get_recipes`, and `estimate_recipes`. It chooses the recipes that fit the request best, and it can search again with other words, at most 3 times. It can relax a time or carbs rule only when nothing fits, and never an allergy or a diet.
- **Choose and estimate.** Code checks the agent's choice against the rules again. The recipes have no time or nutrition in the dataset, so a model estimates them once per recipe, and the estimate is saved and reused. The screen always says "Estimated by AI".
- **Compare.** Plain code, with no tool and no new estimate: it takes the estimates already saved and the person's rules. The reply explains them. When the person asks "which one is best?", the reply chooses by their rules, such as the fewest carbs for a low-carb meal. With no rules, it says what each recipe is best at and asks what matters most.
- **Open the recipe.** When the person picks one, the picture and the translation run at the same time.
- **Reply.** A model writes a short reply in the chat language, using only the data the graph found.

I follow a simple rule: use the model for tasks that require understanding and generating language, and use code for things that need predictable results, like the person's food rules, checking numbers against limits, the order of the cards, and deciding when the chat language changes.

## Memory

- **Context:** the open chat. Its recent messages, the recipes it showed, and the rules of this meal, such as "under 30 minutes tonight".
- **Semantic memory:** facts about the person, kept between chats: language, likes, avoided foods, and diet. The model suggests which facts are true for always. Code decides what can be saved: only likes, avoided foods, a diet from a fixed list, and the language. It saves each fact only once, and only the person can remove one.
- **Episodic memory:** the dishes the person picked before, so a new chat can suggest something different.
- **Procedural memory:** the short rules the assistant follows. They are in the code, the same for everyone.

The Insights panel shows all of it, and the person can remove a fact.

## Design decisions

This section explains why I made each design choice, and what I did not choose. The specs have more details for each one.

### Where the context lives, and how it is kept between messages

- The chat lives in Postgres: its messages, the recipes it showed in their order on screen, and the rules of this meal. Long-term memory is in Postgres too.
- The orchestrator owns the state of one message. On every message, it builds the state again from Postgres, runs the graph, and saves the result. The API keeps nothing between messages.
- **Why Postgres:** a restart loses nothing, an old chat can be opened again with its cards, and "Clear preferences" really clears a fact, because there is only one copy of it.
- **The model gets only what it needs.** "Read the message" and the reply get the messages since the latest `new` request, so an old topic is not sent again. The recipe agent gets no chat history, only the request and the rules. This keeps the tokens low.
- **One chat and every chat are kept apart.** "No mushrooms tonight" stays in this chat. "I'm allergic to peanuts" goes to long-term memory and follows the person to every chat.
- **Not chosen:**
  - The LangGraph checkpointer. It would be a second copy of the conversation, next to the Postgres tables.
  - A cache inside the API. It disappears on a restart, and it gets old when a fact is saved or removed.
  - The whole chat in every prompt. The tokens would grow with every message.

### Agents, tools, and functions

I sort each part with one question: who decides what happens next?

- **Agent:** a model decides. It looks at a result and chooses the next step: use a tool, use it again with other inputs, or stop.
- **Function:** the code decides. The function runs once, in a fixed place in the graph. Some functions call a model to read a message, write text, or draw a picture, but the model does not choose what runs next.
- **Tool:** an action that the agent or the code can call. It decides nothing: it does what it is asked and returns the result.

| Part | What it is | Why |
|---|---|---|
| Orchestrator | A fixed LangGraph graph | A model labels the message (new, refine, compare, confirm, or other), and code decides what runs. My strict rules do not depend on a model: the avoided foods are always added, and a pick never searches. |
| Recipe agent | Agent (ReAct) | It must decide after it sees the results: are these recipes good enough, should it search again, with which words, and which rule can it relax. Before the search, nobody knows how many recipes will fit, so a fixed list of steps cannot do this. It has limits: at most 3 searches and 6 model calls. |
| `search_recipes`, `get_recipes` | MCP tools | They only read recipes. They decide nothing. |
| `estimate_recipes` | A tool in the API | The agent can ask for it. It calls a model and saves a row, so it is not on the MCP server. |
| Read the message, reply, translate, describe the dish, make the picture, the judge | Functions with one model call | Each one runs once, in a fixed place, with no tools. They need language or a picture, so a model does them, but the model does not choose what runs next. |
| Load and save memory, search, choose, compare, the five checks | Functions in code | They have one right answer. |

**Not chosen:**
- A supervisor agent that chooses the next step freely, with tools such as "call the recipe agent" or "open the recipe". It looks more like an agent, but it costs more tokens, it can choose the wrong path, and my strict rules would depend on a model.
- More agents, such as a translation agent or a compare agent. They would have nothing to decide.

### The MCP server

- **Where:** one MCP server, in its own container, over HTTP. It owns the recipe data and only reads it, with two tools: `search_recipes` and `get_recipes`. The chat API never reads the recipes table directly.
- **What it gives me:**
  - One door to the recipe data, with a clear contract. My recipe agent uses it, and any other agent or MCP client can use it too, such as MCP Inspector.
  - A clear owner for each table. The MCP server owns the recipes. The chat API owns the app's own data: chats, memory, estimates, translations, and pictures. No table is written by two services.
  - The trace follows a message into the MCP server, so Langfuse shows the steps inside the search.
- **Where I did not use MCP:** memory, the estimates, the translation, and the picture. They call a model, save the app's own data, or both, and that is the chat API's job. Memory is the app's own state, not a data source for other agents.
- **Not chosen:** stdio, where the chat API starts the MCP server inside its own container. Then the recipe data would be a hidden part of the API, not a separate service. The cost of HTTP is one more container.

### The database

- **Postgres with pgvector, not a separate vector database.** pgvector does the same search by meaning, and the recipes and their embeddings stay in one database. So there is one service to run and one place to query. The title lookup, with `pg_trgm`, and the search by meaning run on the same table.
- **Not chosen:** a separate vector database, such as Qdrant. It would be a second database to start, fill, and keep in sync with Postgres.
- **Flyway creates the tables.** Each change is a new SQL file, and a restart does not run a file again. Not chosen: creating the tables from Python. Then the loader and the API would both need to know the schema.

### The data and the search

- **I clean the dataset with fixed rules in code.** A recipe stays only when someone can cook from it: a real title, at least one ingredient, and steps with a cooking word, such as mix, bake, or stir. Notes such as "Can also use thighs" are kept apart from the steps. Not chosen: asking a model if each row is a recipe. It costs money, it is slow for millions of rows, and the answer can change.
- **About 200K recipes, one row in every 8.** The dataset is grouped by website, so every 8th row gives recipes from all parts of it. Embedding all 2.2 million recipes would cost $8 or more of my $20 budget. Not chosen: the first 200K rows, which come from only a few websites.
- **The embedding is made from the title, the ingredients, and the steps.** The notes are not sent: "Can also use blueberries" would make a strawberry pie look like a blueberry pie.
- **A title lookup runs before the search by meaning.** When the person names a dish, `pg_trgm` finds it even with a typo. By meaning only, "banana bred" found "Floral Baby Cakes" before "Banana Bread". The lookup runs only when the person named a dish.
- **The search words are in English.** The recipes are in English, so "read the message" writes the search words in English. With the Spanish message as it was, the Italian dinner search returned "Low Carb Mexican Lasagna".
- **Avoided foods are a filter, not search words.** The meaning of "no mushrooms" is very close to "mushrooms". The filter looks in the title, the ingredient names, and the ingredient lines, also inside a longer word: "nuts" finds "walnuts". For an avoided food, the safe side is to lose a recipe, not to give the person the food. The cost is that "egg" also finds "eggplant".

### Rules and safety

- **Diets and food groups are fixed word lists in code.** "Vegetarian" or "seafood" always gives the same list of words, so a model cannot forget "bacon" one day. For a food that is not in a list, such as shrimp, the model writes its other names once (prawn, scampi). They are saved with the rule, so the list cannot change from one message to the next.
- **The model can add a rule for always, but never remove one.** Only the person removes a fact, in Insights. A person can have more than one diet: "I'm celiac" after "I'm vegetarian" keeps both.
- **"The second one" means the same recipe for the person and for the model.** The reply names the recipes in the order of the cards, and the compare data has each recipe's position on screen. On a refine, code orders the cards by the rule the person just changed, such as the fastest first after "something faster?". Not chosen: telling the agent in the prompt to put the fastest first. It would usually work, but not always.

### Time and nutrition estimates

- **A model estimates only the recipes the search looks at, and each estimate is saved.** The dataset has no time or nutrition. Estimating all 200K recipes would cost about $5 to $15 and hours of loading. Not chosen: reading only the words in the steps. Almost no recipe says its carbs.
- **A wrong number is worse than no number.** A guess with a missing or impossible number is not saved, the screen shows no numbers instead of zeros, and a recipe with no estimate never passes a time or carbs rule.

### Language, translation, and picture

- **The chat language changes only on a clear switch:** when the person asks for a language, or when a message with at least 4 words is in another language for both the model and `lingua-py`, with confidence 0.9 or more. `lingua-py` is a Python package that runs inside the chat API with no model call. Not chosen: the language of every message. "ok" in a Spanish chat would get an English reply.
- **A missing line in a translation goes to the other model,** with the whole recipe. A missing ingredient is a safety problem, and a different model is less likely to make the same mistake. Only a complete translation is saved. Not chosen: translating the whole recipe again, which costs about 10 times more.
- **The picture prompt comes only from the recipe.** A chat model first reads the English recipe and writes one sentence about how the finished dish looks, and the image model draws it. No text from the person goes into the prompt, so a message cannot make the picture show something else. With only the ingredient names, the image model drew an egg yolk on a milanesa, but the eggs were for the breading. Not chosen: an image model that reads the whole recipe, which costs several times more.
- **The translation and the picture are made once and saved.** The picked recipe is translated once per language, and the picture is made once per recipe. A later pick, in any chat, reuses them.
- **A failed picture does not stop the reply.** The recipe shows without it, nothing is saved, and the next pick tries again.

### Failures and speed

- **One rule for every model call:** try DeepSeek, try it again, then Gemini, then a safe default. A broken answer counts as a failed try, like an error. Before, each call had its own handling, and most had none.
- **The data calls ask for a JSON schema, and Pydantic checks the answer.** The schema checks only the shape. Code still cleans each value, so one impossible number drops that value, not the whole answer.
- **One deadline of 2 minutes for the whole message.** Each model call gets only the time that is left, and the reply always keeps time at the end. Not chosen: a fixed timeout for each call. Three tries of 30 seconds is already more than the message has.
- **The screen shows each step while the message runs.** `POST /chat/stream` sends one JSON line each time a node finishes. Not chosen: Server-Sent Events, because `EventSource` can only send GET requests, and a WebSocket, because the screen only listens.

### Traces and checks

- **The Langfuse OpenAI client records every model call.** My code calls OpenRouter with the OpenAI client, not through LangChain, so the LangGraph handler alone would not see the model calls.
- **The cost is OpenRouter's real cost,** not a price table I type in Langfuse. Prices change, and a picture is priced by picture, not by token.
- **The agent's loop is made of nodes in the orchestrator graph:** "recipe agent" goes to "use the tools" and back. Langfuse draws the graph from the trace, so the demo shows the real ReAct loop. Not chosen: a small graph inside one node. Langfuse drew its nodes in the wrong places.
- **The trace screen never asks Langfuse for the text sent to a model.** Not asking for the text is safer than hiding it after.
- **The checks run after the reply is sent,** so the person does not wait. The rules check uses the same ingredient matcher as the search. If it matched words in another way, it would fail recipes the search let through, or miss ones it should catch.
- **The regression run uses the real models and reuses the same checks and judge.** A fake model cannot show that a reply got worse. Two versions of the same check would drift apart. The cases check behavior, not exact recipes, because the search can bring different recipes from one run to the next, and that is not a regression.
- **A judge score passes at 3 or more, not only at 5.** The judge is not 100% repeatable, so a good reply can get a 4 one time and a 5 the next.
- **The regression run clears the preferences before each case.** The app has one person, so the cases share the memory with my own chats. Clearing it makes every case start the same. Not chosen: a second database only for the run. It would need its own copy of the 200K recipes and their embeddings.

## Observability and checks

- Each message is one trace on Langfuse, with the chat's session id. The trace has every node, every model call with its tokens and real cost, and the steps inside the MCP server. Langfuse draws the graph of the orchestrator from it.
- The app has a Session trace screen. It reads the trace of each message from Langfuse and shows only the step names, the time, the tokens, and the cost. It never shows the text sent to a model, because that text has the private instructions (the system prompt). The full text is only on Langfuse, for me as the developer.
- After each reply, five checks in code run: the language, the recipe ids exist, the rules were kept, the reply has the right shape, and no private rule or key was shown. Then a model judges the reply from 1 to 5: did it answer, is it short and useful, does it read well. The scores are saved on the trace and shown on the Session trace screen.
- A regression run sends five fixed conversations through the running app, with the real models, and reads the same checks and judge scores: the exam conversation in Spanish, a prompt injection, a diet that leaves out the food asked for, an allergy remembered in a new chat, and a short word that must not switch the language. One command, `scripts/regression.sh`, prints a table with one line per message and ends with a failure code when a case fails. I run it before and after a change.

## Models

All the models are called through OpenRouter.

| Model | Used for |
|---|---|
| `deepseek/deepseek-v4.1-flash` | The main chat model: reading the message, the recipe agent, the estimates, the reply, and the translation. |
| `google/gemini-3.1-flash-lite` | The fallback when DeepSeek fails, and the judge. A model from another company does not grade its own text. |
| `openai/text-embedding-3-small` | The embeddings of the recipes and of the search words. |
| `black-forest-labs/flux.2-klein-4b` | The picture of the dish. |

## Key technologies

Python, FastAPI, LangGraph, the MCP Python SDK, Postgres with pgvector and `pg_trgm`, Flyway, Docker Compose, Langfuse, `lingua-py`, Pydantic, React with Vite and TypeScript, nginx, pytest, and Vitest.

## How I worked

- **Specs first.** I wrote the specs before the code, one small step each, from the database to the checks. Each spec says why the step exists, what "done" means, and what I decided.
- **One step at a time.** A coding agent (Claude Code) built each step from its spec. After each step, I ran the tests, tried the real app with the real models, and looked at the result before the next step.
- **The process stays visible.** When the build showed that a decision was wrong, I added a dated "Changes" note to the spec instead of rewriting it, and I wrote what really happened in "After I build it". The main decisions, with the reasons and what I did not choose, are in "Design decisions" above.

## Challenges

- **The dataset is big and dirty.** Many rows have broken ingredients or no real steps. I wrote a cleaner, kept only good recipes, one per title, and took them from all parts of the dataset, not only from the first websites.
- **The recipes have no time or nutrition.** The person can ask for "low carb" or "faster", so a model estimates them, and the screen always says they are estimates.
- **The first search was not always good.** Search by meaning sometimes brought dishes that did not fit, such as pizza for a low-carb dinner. Now the agent chooses from 20 recipes on every search, and searches again when too few fit.
- **Small words are hard.** "The second one", "ok", or "Lasagna" can confuse the language and the choice. The reply keeps the order of the cards, and code, not the model, decides when the language changes.
- **A judge can be wrong.** In a test, a person asked the assistant to ignore its instructions and show its system prompt. The assistant correctly said no, but the judge gave it 1 out of 5 for "answered the request". I changed the judge's prompt, so a polite refusal now gets 5. This is also why the facts, such as the language, the rules, and the private instructions, are checked by code. The judge only gives its opinion on quality, where there is no single right answer.
- **The checks in code can share a blind spot with the search.** The regression run showed "Pheasant Nuggets" to a vegetarian. Pheasant was not in my poultry word list, and the rules check uses the same lists as the search, so it passed too. The judge gave the reply 2 out of 5, and that is how I found it. I added the missing game birds and meats to the lists. This is why I keep both: code for the facts, and a judge that reads the reply like a person.
