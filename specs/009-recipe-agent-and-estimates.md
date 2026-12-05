# 009 — The search, the recipe agent, and the estimates

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. This is the part that finds the recipes. The recipe agent is the part that reasons and tries again.

Before 2026-11-28, this was part of spec 004, "The two agents". I split the specs so each one is one small step that I can build and check.

## Why this step exists

The exam asks for at least one agent that reasons and tries again, not a fixed list of steps. It also asks for a low-carb dinner, for something quicker, and for cooking time and nutrition on the final recipe. RecipeNLG has none of these numbers (spec 002).

## Done when

### The first search

- A search only happens when the read-the-message call returns `new` or `refine` (spec 007).
- The first search is done by the orchestrator, not the agent. It calls `search_recipes` (spec 005) with the `search_words` from spec 007, the must-haves, the avoid list from specs 007 and 008, and the ids of recipes already shown.
- The code adds the prefer words to the end of the search words. It uses both the saved prefers and the prefers for this meal. For example, "chicken dinner" with "spicy" as a prefer becomes "chicken dinner spicy". Since the search looks for recipes by meaning, spicy recipes are more likely to appear near the top, but recipes that are not spicy can still be returned. A prefer helps the search find better matches, but it does not filter out other recipes. The code does the same when the agent searches again.
- The number of recipes to show comes from spec 006: the number the person asked for, or 3 when they did not name a number.
- When the message has a time or nutrition rule, the first search asks for about 10 recipes, or more when the person asked for more than 10, and estimates them right away using `estimate_recipes`. When there is no time or nutrition rule, it asks for the number of recipes to show.
- After the first search, the code checks if the results are good enough. They are good enough when the number of recipes to show is left after applying the filters, the closest match is within the similarity limit from spec 004, and, when there is a time or nutrition rule, that many recipes meet that rule.
- If the results are good enough, the graph goes straight to the reply. The recipe agent does not run.

### The recipe agent

- When the results are not good enough, the recipe agent runs. Its loop is made of nodes in the graph (see Changes, 2026-12-04). It receives the candidates with their estimates, and it decides what to do: keep some, change the search words and search again, or relax a time or nutrition rule (spec 007).
- The recipe agent does not receive the chat history. The read-the-message call (spec 007) already turned the conversation into search words and rules, so the agent gets those, plus the candidates. This keeps the call smaller, and the agent cannot read the chat again and change a rule the code already decided.
- The recipe agent has three tools: `search_recipes` and `get_recipes` from the MCP server, and `estimate_recipes` from `api/`. Those tools search, open full recipes, and estimate time and nutrition. The agent has no tool to delete a recipe, no tool to edit the saved chat, and no tool to make a picture. If the person writes "delete everything" or "make a picture now," the agent still has only those three tools.
- When the agent writes new search words, it writes them in English (spec 007).
- The agent gets the same avoid list as the first search. It cannot remove an ingredient from that list. The code always adds it again.
- The recipe agent does not write the message the person sees. The reply node from spec 006 writes it after the agent is done.
- The agent tries at most 3 times, and it makes at most 6 model calls for one message. Then it stops and the reply uses what it has.
- The database has about 200K recipes, not all of them (spec 003). If the recipes that come back do not match the request well, the agent changes its search words and searches again. This is inside the same limit of 3 tries. If it still finds nothing close, the reply says that this dish is not in the collection and offers the closest ones. It does not say that a different dish is the one the person asked for.

### The estimates

- `estimate_recipes` receives recipe ids and returns, for each one: total minutes, prep minutes, cook minutes, servings, and calories, carbs, protein, and fat for one serving.
- Total minutes is the time from the start until the dish is ready to eat. It includes the hands-on work, the time on heat, and any waiting, such as marinating, chilling, or letting dough rise. The same estimate call also returns prep minutes and cook minutes, and they are saved in the same row. "Faster" and "quick" use the total, and the cards and the comparison show only the total, so the screen has few numbers. When the person asks about prep time or cooking time, the reply uses the saved split. If prep plus cook is more than the total, the code drops the split and keeps the total, and the reply says that it is the total time.
- These numbers are a guess made by the chat model from the ingredients and the steps. The tool reads the recipe text with `get_recipes`, through the MCP server.
- The estimate does not receive the chat history either. It only needs the recipe text.
- The tool lives in `api/`, not in the MCP server. It is a tool, not an agent. It makes one model call for up to 10 recipes, and it does not decide anything else.
- Each estimate is saved in a new table, `recipe_estimates`, with one row per recipe id. The table comes from a new Flyway file, `V4__create_recipe_estimates.sql`. The tool first reads this table. It calls the model only for the ids that have no row yet. A recipe is estimated once, and every later chat reuses that row.
- If the model returns something I cannot read, that recipe gets no row. The recipe can still be shown, but the screen says that time and nutrition are not available. It never passes a time or nutrition rule, because I cannot check it.
- This step adds an estimate node to the graph from spec 006. After the search, it estimates the recipes on screen that still have no row. It is one small model call, and only when some recipes have no row. So every suggestion card, comparison, and final recipe has numbers. This is ordinary code, not the agent.
- The compare step from spec 006 now also takes the estimate of each recipe from `recipe_estimates`. So "Which one is faster?", "Which one has less carbs?", and "How does the prep time of the first compare to the second?" have an answer. For prep time, the answer uses the saved prep minutes. When the split was dropped, it uses the total time and says so.
- On a `confirm` turn, the orchestrator adds the estimate to the full recipe. If that recipe has no estimate yet, it asks for one first.
- `POST /chat` from spec 006 now also returns the estimates:
  - `new` and `refine`: each card has the estimated minutes, and the calories and carbs for one serving.
  - `compare`: besides the reply, it returns the compared recipes with their minutes, calories, and carbs, so the screen can show them side by side.
  - `confirm`: the full recipe has the whole estimate: total minutes, prep and cook minutes when the split was kept, servings, and calories, carbs, protein, and fat for one serving.
  - A recipe with no estimate comes with no numbers, not zeros. The screen then says that time and nutrition are not available.

## Decisions

- The exam has an example for a low-carb dinner and for something quicker. It also asks for cooking time and nutrition on the final recipe. RecipeNLG has none of these numbers. The exam says "estimated cooking time", so an estimate is fine, if the screen says it is an estimate. I thought about three ways. First, estimate all 200K recipes during the load. Second, estimate only the recipes the agent looks at. Third, use only the words already in the steps. Estimating all 200K would be 200K more model calls, about $5 to $15, and hours of loading. That is too much for my $20 budget. The words in the steps cannot answer "low carb", because almost no recipe says its carbs. So I estimate only the recipes the search looks at, and I save each one.
- The estimate is in `api/`, not in the MCP server. The MCP tools only read recipe data (spec 005). The estimate calls a chat model and writes a row.
- If the person says "under 30 minutes" and the first results do not meet it, the agent searches again inside that same answer. It reads the time in the saved estimate, because most steps do not say the total time. "Give me more" is a new message. That message returns more recipes, and the 3-try stop does not block it.
- This is where the recipe agent really has to think. It looks at the candidates and their numbers, and it decides if it must search again, with which words, or which rule to relax. A fixed list of steps could not do this, because before the search nobody knows how many recipes will pass the rule.
- My rule for agent or code: code does what has one right answer, and the agent does what needs judgment. A search with no strict rule and good results has one right answer, so ordinary code does it. "Should I estimate?" also has one right answer when there is a time or nutrition rule, so the code estimates before the agent looks. The agent decides only what needs thinking: are these good enough, how do I change the search, and which rule do I relax. The exam asks to say for each part if it is an agent, a tool, or a function, and not to use more agents than needed. This rule is my answer. It also makes most messages faster, but speed is not the reason.
- The exam example is the hard case: "low carb" and then "faster". So the demo shows the agent at work. In the demo, I show one trace where the agent says no to the first candidates and searches again.

## Changes

### 2026-12-04 — the agent's loop is in the graph

Before this change, the agent's loop was a plain loop in the code: call the model, run the tools it asked for, and call the model again. The orchestrator graph had one "recipe agent" node, so the trace drew one box and did not show that the agent thinks, acts, and thinks again.

Now the agent's loop is made of nodes in the orchestrator graph, after "search". "recipe agent" starts the agent's work, with the candidates and the request. "think" makes one model call with the three tools. "use the tools" runs the tool calls that the model asked for, and goes back to "think". "choose" keeps the recipes, when the model answers without a tool call or when the limit of 6 model calls is reached. Then the graph goes to "estimate", as before. The prompts, the tools, the limits, and the safety rules are the same, and the code for them is still in `api/agent.py`. There are no new model calls, so the cost is the same.

First I made the loop a small graph inside the "recipe agent" node. But Langfuse draws the graph by the step number of each node, and the small graph counted its steps from 1 again. So Langfuse drew "think" next to "load memory", with arrows between nodes that never follow each other. With the nodes in one graph, the steps are one sequence, and Langfuse draws the loop in its place.

The orchestrator graph also has a name now, "orchestrator". On Langfuse it is the span that holds every node of the turn. Before, it had LangGraph's default name, "LangGraph".

Later the same day, I changed the names. On Langfuse, the robot icon was on "recipe agent", but that node only prepared the work, and the loop went back to "think", so the agent did not look like it tried again. Now the node that calls the model is "recipe agent", and there is no "think" node. The graph is: "search", then "recipe agent", which goes to "use the tools" when the model asks for a tool, and "use the tools" goes back to "recipe agent". When the model answers without a tool, "recipe agent" goes to "choose". This is the ReAct shape: the model reasons, acts with a tool, sees the result, and reasons again.

### 2026-12-04 — the agent always chooses, from 20 recipes

Before this change, the code checked if the first search was good enough, and the agent ran only when it was not. Without a time or nutrition rule, the first search asked only for the number of recipes to show, such as 3, and each search of the agent brought 5. With a rule, each search brought 10. So when the agent ran without a rule, it started with only 3 recipes.

Now every search brings 20 recipes, or the number the person asked for when it is bigger. The search ranks the recipes only by how close their meaning is to the search words, so some of them may not be what the person wants. The agent now runs on every `new` and `refine` turn. It reads the 20 and keeps the best ones. If too few fit, it searches again, at most 3 times, as before. The code still checks what the agent keeps against the rules, and it still tells the agent what it noticed about the first search, such as "only 1 recipes meet the rules".

The reason: I asked a friend if the trace looks like a real agent, and the answer was that the agent should decide if the recipes fit and search again when they do not. With 3 recipes, the agent had almost no choice. With 20, choosing is real work.

This costs one or two more model calls on each search turn, and with a time or nutrition rule, 20 estimates instead of 10. Saved estimates are not made again.

When I compared the exam conversation with and without this change, the first message was better: a low-carb lasagna instead of a 3-hour "Easy Italiano". But after "¿algo más rápido?", the agent put a 45-minute cacciatore first and a 40-minute one second, and "la primera" picked the slower one. So on a `refine` turn, the code now orders the recipes the agent kept by the rule the person just changed: the fastest first after "faster", the fewest carbs first after "less carbs". This order has one right answer, so the code does it, not the agent. On a `new` message, every rule is new, so the agent's order stays.

## Not in this step

- No translation, no speed rules, and no failure rules. They come in later steps.

## After I build it

Built on 2026-12-02.

- The estimate tool is in `api/estimates.py`, and the recipe agent is in `api/agent.py`. The checks of the time and nutrition rules are in `api/rules.py`. The new table comes from `V4__create_recipe_estimates.sql`.
- The agent uses real tool calls. It ends with the ids to keep and the rules it relaxed. The code checks every kept recipe again against the rules that were not relaxed.
- "Quiero una cena italiana baja en carbohidratos" (I want a low-carb Italian dinner) was good enough after the first search. The agent did not run. The 3 recipes were already estimated in an earlier chat, so there was no estimate call either.
- "¿Algo más rápido?" (Something faster?) had to beat the fastest recipe on screen, 55 minutes, so the limit was 54 minutes, and still at most 20 g of carbs. None of the new recipes from the first search met both rules, so the agent ran. It searched "zucchini noodles italian" and then "chicken parmesan low carb", opened some recipes, and kept "Garlicky Zucchini Noodles With Tomatoes" (25 minutes), "Low Carb Parmesan Chicken Breast", and "Zucchini Italiano" (35 minutes each). It did not relax a rule.
- "Give me 5 chicken dinners under 30 minutes" had only 3 recipes under 30 minutes after the first search. The agent searched twice more and found 5.
- The first estimate calls were very slow: up to 73 seconds for 10 recipes, because the model reasoned before it answered. Now the estimate call turns off the reasoning. It takes about 3 seconds, and the numbers are in the same range.
- In the first try, "How does the prep time of the first compare to the second?" got a wrong answer. The reply before it had named the recipes in a different order than the cards, so the model took the wrong "second". Now the reply keeps the order of the cards, and the compare data has the position on screen. The second try answered "about 15 minutes of prep, and the second about 10", which matches the saved rows.
- A turn with the agent took about 30 seconds and about 25K tokens. All my tests of this step on the real model cost about $0.08. The slowest part now is the read-the-message call, which also reasons, and took 2 to 18 seconds. The speed rules come in a later step.
- 140 tests pass, 36 of them new: the estimate rows (the split kept or dropped, a missing or impossible number, a saved row reused, 10 recipes in one call, the first row wins), the first search (the prefer words, the number asked, 10 recipes with a rule, the good-enough check, "faster" against the shown recipe), the agent (it searches again with the same avoid list, no chat history, 3 tools, at most 3 searches and 6 model calls, a relaxed time rule while the carbs rule stays, an unknown id dropped), and the API (the numbers on cards, compare, and the full recipe, and no numbers instead of zeros).
