# 012 — Memory

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. The chat already exists (spec 006). In these specs, a session is one chat. This spec adds memory that is still there when the person starts a new chat.

In this spec, "this meal" means the current request inside a chat. It starts with a `new` request, such as "something with chicken", and it ends at the next `new` request in the same chat (spec 007). The rules of this meal, such as "under 30 minutes tonight", are saved with the chat, and the next `new` request clears them. So one chat can have many meals, but a meal never moves to another chat.

Before 2026-11-28, this was part of spec 006, "Memory and the picture". I split the specs so each one is one small step that I can build and check.

## Why this step exists

The exam asks for an efficient way to save information from earlier sessions that captures what matters about the person.

## Done when

- The Insights panel from spec 011 now shows two parts: Context and Long-term memory.
  - Context belongs to the open chat only: its recent messages, the recipes it showed, and its rules for this meal, such as "under 30 minutes tonight" or "no mushrooms tonight".
  - Long-term memory is what a new chat can still see. It has the three kinds of memory from the course: semantic (facts about the person), episodic (what the person did before), and procedural (how the assistant must work). Each one is explained below.
- Each chat has its own Context. For example, in chat A the person wrote "no mushrooms tonight", and in chat B they wrote "under 30 minutes". When they open chat B, Context shows only what belongs to chat B: the rule "under 30 minutes", the recipes chat B showed, and chat B's recent messages. It does not show chat A's rule. Long-term memory is the same in every chat.
- If the person asks something in chat A and opens chat B before the reply arrives, the reply is saved in chat A. It is not shown in chat B.
- `GET /sessions/{id}` (spec 011) also returns the meal rules of that chat, such as "under 30 minutes", so the screen can show them when the chat opens.
- Semantic memory stores facts about the person in Postgres: language, prefers, avoids, and diet. Each fact is one row with a kind and a value, such as `avoid` and `peanuts`, or `diet` and `vegetarian`. The kinds are `language`, `prefer`, `avoid`, and `diet`. Insights shows each fact as a badge.
  - A diet from my fixed list in spec 008, such as `vegetarian` or `gluten-free`, is one row and one badge. It is not one row for each food that the diet leaves out. A diet that is not on that list, such as keto, has no fixed foods, so the model writes the words to avoid (spec 008). Each word is saved as its own `avoid` row, so the person can see and remove each one.
  - The same fact is never stored twice. For example, there is only one `avoid` `peanuts` row, even when the person says it in three chats.
  - Avoid badges and diet badges are strict filters. Prefer badges only change the order of the results. The code adds the prefer words to the search words, so the search moves those recipes up, but it does not hide the others (spec 009).
  - The saved `language` is only information for Insights. A new session uses the language of its own first message (spec 010).
  - There is no must-have in long-term memory. A must-have, such as "something with chicken", is only for this meal (spec 007).
  - When a fact was learned from the last message, its badge is marked "new".
- Episodic memory stores past actions in Postgres, such as a dish the person picked. A picked dish is saved only here, not also as a semantic fact. Insights can show that history in a later session.
- This step adds two nodes to the graph from spec 006. For each message, the first node loads memory, and the last node saves memory.
- The read-the-message call (spec 007) now also receives the saved prefers, avoids, and diet. The avoids and the diet are added to the avoid list before every search, in every session.
- The read-the-message call and the reply call receive a short summary of the last 3 dishes the person picked, such as "Chicken Cacciatore, 2026-11-20". So the reply can say "Something different from the Cacciatore you had last week?". When the message is a `new` request, the search also leaves out the last 3 picked recipes, so the person gets something new. But when the person asks for one of those dishes by name, the title lookup (spec 007) still finds it.
- "Give me more" does not read the episodic table. It reads the recipes already shown in the open chat, which spec 006 saves with that chat. Recipes shown in an older chat can appear again in a new chat.
- Procedural memory is the instructions in the code, such as reply in the person's language, show 3 recipes when they do not name a number, and return more when they ask for more. These instructions are the same for every person. I do not put them in Postgres. Insights shows the short rules, not the whole prompt.
- The model does not choose the memory kind (spec 007). The orchestrator in `api/` does it, with ordinary code, after the read-the-message call returns. It looks at the fields of that call:
  - `language`, and the `prefer`, `avoid`, and `diet` inside `always`, are saved as semantic rows.
  - `this_meal` is saved with the open chat only. Nothing in `this_meal` goes to long-term memory.
  - When `kind` is `confirm`, the picked dish is saved as an episodic row.
  - `refers_to` is not memory. It only tells which shown recipes the person means in this message.
  - "Give me more" adds no memory row.
  - A message never creates procedural instructions.
  - An `other` message, such as "thanks!", can still have a fact, such as "Thanks! By the way, I'm allergic to mushrooms". That fact is still saved.
- This app has one person. There is no login and no users table. The empty semantic table and the empty episodic table come from a new Flyway file, `V6__create_memory_tables.sql`. The API does not create them, and it does not create them again for each chat. The tables start empty: no file fills them. A chat message inserts a semantic row only when that fact is not already stored: a new prefer, a new avoid, or a new diet. A pick inserts an episodic row. The recipes shown in a chat stay saved with that chat, as in spec 006.
- An avoid saved as a semantic row also keeps the other names of the same food (spec 008). For example, the avoid `shrimp` also keeps "prawn" and "scampi". A new chat uses the same words, and it does not ask the model again, so the list cannot change from one chat to the next.
- A diet or a food family is saved only by its name, such as `vegetarian` or `seafood`. Each time the code loads memory, it turns the name into the words of the fixed groups in spec 008. So when I add a word to a group later, such as "prosciutto" to `meat`, it also reaches the diets that are already saved.
- Semantic facts and episodic history stay for a new chat. In a new chat, Context starts empty.
- "Clear preferences" deletes every semantic row: prefers, avoids, and diets. The history of picked dishes stays. The remove button on a badge deletes only that one row. Neither one deletes chats, messages, or the recipes shown in a chat, so "the second one" still works in the open chat.
- A screen test opens one chat, then another, and checks that Context shows the rules and the recipes of the second chat, and that long-term memory did not change.

## Decisions

- I store sessions, messages, semantic facts, and episodic history in the same Postgres database. Procedural memory stays in the code.
- The API saves memory itself. Memory is not an MCP tool, because it is the app's own state (spec 005).

## Changes

### 2026-11-27 — avoid

Before this change, I had only must-have and prefer. "No mushrooms" is not a must-have. It is the opposite: the ingredient must not be in the recipe. If "mushrooms" went into must-have, the search would return only mushroom recipes. Semantic search cannot do this alone either, because the meaning of "no mushrooms" is very close to "mushrooms".

So I added a third kind: avoid. It is a strict filter, like must-have. It can be for always ("I'm allergic to mushrooms") or only for this meal ("no mushrooms tonight"). When it is not clear, it is only for this meal. A wrong avoid for always would hide recipes in every future chat, and the person might not notice why. A missed one only means the person says it again.

Avoid is not a new column. Semantic memory already has one row per fact. Avoid is a new value in the kind column. A person can avoid many things, and each one is its own row. The remove button on a badge deletes that one row.

### 2026-11-27 — only lasting facts go to memory

Before this change, the code saved every must-have and prefer from a message as long-term memory. Only avoid had the rule "for always, or only for this meal". So "Busco algo con pollo" ("I'm looking for something with chicken") saved chicken as a must-have forever. In the next session, a pasta dinner would return only chicken recipes.

Now every rule is for this meal, unless the person clearly says something about themselves that is true in every chat, such as "I'm allergic to peanuts" or "I love spicy food". Long-term memory keeps only prefer, avoid, and diet, plus the language. Picked dishes stay only in episodic memory, so I removed the `saved_dish` kind. There is no must-have in long-term memory. A must-have is a strict filter, and a wrong one would hide recipes in every future chat. People also almost never mean "always put chicken in my food". "I love chicken" becomes a prefer, which only changes the order of the results.

## Not in this step

- No picture and no evaluation suite. They come in later steps.

## After I build it

Built on 2026-12-03.

- Memory is in `api/memory.py`. The two tables come from `V6__create_memory_tables.sql`: `semantic_memory`, one row per fact, and `episodic_memory`, one row per pick. The graph has two new nodes, "load memory" first and "save memory" last. Both are ordinary code, and each one took less than 25 milliseconds in my test.
- The API has three new endpoints: `GET /memory` returns long-term memory, `DELETE /memory/facts/{id}` is the remove button on a badge, and `DELETE /memory/facts` is "Clear preferences". `POST /chat` also returns the rules of this meal and the ids of the facts learned from that message. `GET /sessions/{id}` returns the rules of this meal of that chat.
- Insights follows my design. "This chat" shows the rules for this meal, the recipes on screen, and the number of recent messages. "Long-term" shows the language, the avoid, diet, and prefer badges with their remove buttons, and the picked dishes. "Rules TastyAI always follows" shows the short procedural rules.
- I used two sessions with the real model:
  - Chat 1: "I'm allergic to peanuts and I'm vegetarian. I'd like a pasta dinner tonight, no mushrooms." It saved two facts, `avoid` `peanuts` and `diet` `vegetarian`, and both badges were "new". "No mushrooms" and "with pasta" stayed in chat 1 only. Then "The second one, please." saved "Vegetarian Pasta" in episodic memory.
  - Chat 2: "Hi! Can you suggest a pasta dinner?" I did not say anything about peanuts or meat. The search still avoided peanuts and every meat and fish word, and it left out "Vegetarian Pasta". The reply said: "Here are three vegetarian pasta dinners, all without peanuts … something different from the Vegetarian Pasta you had today?". Chat 2's Context had only "With pasta". Chat 1 still had "With pasta" and "No mushrooms".
  - The 3 messages cost about $0.012.
- What I changed from the plan:
  - Before this step, each chat had its own copy of the rules for always, in the `always` column from spec 007. `V6` drops that column, because "Clear preferences" could not really clear an allergy while an old chat still had a copy.
  - The rules for always now keep a list of diets, not one diet. Before, a new diet replaced the old one, so "I'm celiac" after "I'm vegetarian" would bring meat back.
  - Semantic memory keeps only one `language` row, the latest one. "Clear preferences" does not delete it, and it has no remove button, because it is not a preference.
  - "Clear preferences" asks before it deletes, because one click could delete an allergy.
  - The read call is now told to take the facts for always only from the last message. Without this rule, a fact the person removed could come back from an old message in the same chat.
- 192 Python tests pass, 24 of them new: a fact for always is saved and a rule of this meal is not, a new chat uses the saved facts and their other names, an allergy in an `other` message, "give me more" adds no row and does not read the picks, the same fact only once, a known diet and keto, a second diet, a group saved by its name, one language row, a pick with its English title, a click on a card, a confirm that picks nothing, the last 3 picks left out and sent to both calls, the rules of this meal in short words, and the endpoints on the test database: each chat keeps its own rules, remove one fact, "Clear preferences" keeps the picks and the chats, and the dropped column. 22 screen tests pass, 3 of them new, including the test that opens one chat, then another.
