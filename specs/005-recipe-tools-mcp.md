# 005 — Recipe tools (MCP server)

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. These tools are the door to the recipes. They are not agents.

Before 2026-11-28, this was spec 003. I split the specs into smaller steps, so the numbers changed.

## Why this step exists

The exam asks for an MCP server where it helps. I put it on the recipe data. The chat API calls these tools instead of touching Postgres itself. The React app does not call them. The app calls the chat API, and the agent calls this MCP server.

## Done when

- An MCP server offers two tools: `search_recipes` and `get_recipes`. They only read the `recipes` table. Only the loader writes to it.
- `search_recipes` uses the search from spec 004. It tries a title lookup first, then the semantic search. It returns short results: the id, the title, and the ingredient names (the NER column). It does not return the steps.
- Each short result also carries what the search from spec 004 found out about it: the similarity score, if it is close enough, if it was named by its title, and which avoided ingredients a named recipe has. Without these, the caller could not say that nothing matches well, or warn the person about an avoided food. Short results keep the answer small, so the agent can look at about 10 recipes without reading every full recipe. It returns the 3 best matches unless the caller asks for another count.
- The search words must come in English, because the recipes are in English and also this is how the data was embedded. The caller writes the words in English, even when the person writes in Spanish or Portuguese.
- `search_recipes` passes the must-haves, the avoided ingredients, the ids to leave out, and `title_lookup` to the search from spec 004. `title_lookup` is true unless the caller turns it off. The ids to leave out are how the same chat does not get the same recipe twice. The tool does not remember what it returned before. The caller keeps the list of recipes already shown and passes their ids in.
- `get_recipes` receives one or more recipe ids and returns each full recipe: title, ingredients, the ingredient names, steps, and notes (spec 002). The ingredient names are the short names from the NER column, such as "rice" or "butter", without amounts. The notes list can be empty. A time such as "30 minutes" stays inside the steps. The caller can pass one id or many in one call, so reading several recipes does not need one call for each. The recipes come back in the same order as the ids. This tool does not remember a chat. It does not know which recipe was "the second one." The caller passes the ids in.
- An id that does not exist is left out of the result. It is not an error.
- `search_recipes` never returns more than 20 results, even if the caller asks for more.
- The tools return only recipe data. They do not know about estimates, translations, or pictures. Those live in tables that the API owns, and the API adds them after the tool returns.
- The server is written in Python with the official MCP SDK. Each tool is a Python function marked with `@mcp.tool()`. It runs in its own Docker container, `mcp`, and it talks over HTTP at `http://mcp:8000/mcp`. It needs `DATABASE_URL` to read Postgres, and the OpenRouter key to embed the search words. It starts only after the loader has finished.
- I can open the server with MCP Inspector (`npx @modelcontextprotocol/inspector`). It is like Swagger, but for MCP: it lists the two tools and their inputs, and I can run one and see what it returns.
- Before the chat exists, I run a small check that calls the two tools directly. `search_recipes` returns short results, and `get_recipes` returns the full recipes for the ids I pass in. No agent and no screen are involved.

## Decisions

- These are tools, not agents, and they are not the chat API that the screen calls. They do not decide to search again.
- The MCP server owns the recipe data, and it only reads it. The API owns the state of the app: chats, memory, estimates, translations, and pictures. The API never reads or writes the `recipes` table directly. It always goes through the MCP server. This is what MCP gives me: one door to the recipe data, with a clear contract, that my agent and any other agent can use.
- The code is split into three folders. `react/` is the screen. `api/` is the chat API, where the orchestrator and the recipe agent run. `mcp/` is this server. The screen calls `api/`. The code inside `api/` calls `mcp/`. `mcp/` reads Postgres.
- MCP messages can travel in two ways: stdio, where `api/` starts the server inside its own container, or HTTP, where the server runs alone. I chose HTTP. The recipe data is then a separate service that any agent can use, not a hidden part of the API. MCP Inspector connects to the same running container that the API uses. An HTTP call can also carry a trace id, so a trace can follow a message into this server. The cost is one more container to run.
- Image generation, session memory, and the time and nutrition estimate are not MCP tools. A tool here only reads recipes that are already saved. Those three do more: they call an AI model, save new data, or both. For example, the estimate asks a chat model to guess the time and nutrition of a recipe, and then saves that guess in its own table. Saving app data is the API's job, so they belong in `api/`.

## Changes

### 2026-11-27 — avoid

Before this change, the tool could only require an ingredient. Now it can also leave one out. A person can say what they do not eat, such as mushrooms, and those recipes must not come back.

### 2026-11-27 — two tools, and a clear owner for each table

Before this change, the server had three tools: `search_recipes`, `get_recipe`, and `compare_recipes`. `get_recipe` and `compare_recipes` also read the saved estimates, a table the API writes. And the API wrote the picture into the `recipes` table. So two services wrote the same table, and the MCP server depended on the API's data. It was not clear what MCP gave me.

Now the MCP server only reads the `recipes` table, and the API owns everything else. `get_recipe` and `compare_recipes` became one tool, `get_recipes`, for one or many ids. Compare is now ordinary code in the API, because the titles and the estimates are already there. `search_recipes` returns short results, so the agent spends fewer tokens. The picture moves to its own table, owned by the API.

## Not in this step

- No orchestrator and no recipe agent. They come in later steps.
- No traces yet.
- No React screens.

## After I build it

Built on 2026-12-01.

- The server is `mcp/recipe_server.py`. It uses the official MCP SDK, version 2. In version 2, the class that was called `FastMCP` is now called `MCPServer`, but the tools are still Python functions marked with `@mcp.tool()`.
- `docker compose up` starts Postgres, Flyway, the loader, and then the `mcp` container. The loader finds the row in `load_state`, so it stops quickly, and the MCP server starts after it.
- `scripts/check_mcp.py` calls the two tools over HTTP, with no agent and no screen:
  - `search_recipes("chicken cacciatore", avoid=["onions"])` returned "Chicken Cacciatore" first, named by its title, with "onions" in its avoided list. Then "Surprisingly Simple Chicken Cacciatore" and "Carl'S Chicken Cacciatore", by meaning. All three are close.
  - `get_recipes` with those two ids and one id that does not exist returned the two full recipes, in the same order, and left out the unknown id without an error.
- The same check works from inside Docker, at `http://mcp:8000/mcp`.
- MCP Inspector lists the two tools and their inputs: `search_recipes` takes query, count, must_have, avoid, and leave_out_ids, and `get_recipes` takes ids. To open it in the browser: `npx @modelcontextprotocol/inspector`, then choose "Streamable HTTP" and the address `http://localhost:8000/mcp`.
- 51 tests pass, 6 of them new. The new tests call the tools through the MCP protocol, with the server in the same process and the test database: the two tools are listed, the short results and their fields, the filters and the ids to leave out, the limit of 20, the full recipes in the same order, and an unknown id.
