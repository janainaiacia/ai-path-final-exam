# 011 — The four screens

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. The screens follow my TastyAI design: https://claude.ai/artifact/Lq5S1GSi9yf6YoeiPsnB24. The design is the source for the look: the colors, the fonts, and the layout. This spec says what the screens do.

Before 2026-11-28, this was spec 005. I split the specs into smaller steps, so the numbers changed.

## Why this step exists

The product is a React app, not a terminal. The four screens in my design are New session, Chat with insights, Final recipe, and Session trace.

## Done when

- The React app lives in `react/`. It uses React, Vite, and TypeScript. One Vite app shows the same frame on every screen: a session list, the conversation, and an Insights panel. The colors and the fonts come from the design, and they live in one theme file in `react/`, not in each screen.
- New session shows "What would you like to eat today?" and starter prompts tagged en, es, and pt. The "New session" button calls `POST /sessions` (spec 006) and keeps the id it returns.
- The session list does not show a session with no messages. So clicking "New session" and leaving does not add an empty chat to the list.
- Chat shows the user's message, suggestion cards, a comparison when the person asks to compare (a `compare` turn, spec 009), and quick replies. A suggestion card is short: the title in the person's language, the estimated minutes, and the estimated carbs and calories for one serving. It does not show the ingredient list or the steps. The comparison shows minutes, calories, and carbs side by side. When I open an old session, the cards show the same titles again, from the shown recipes table (spec 006).
- Final recipe shows the full recipe after the person picks one: the title, ingredients, numbered steps, the notes under "Notes" without numbers (only when the recipe has notes), and the estimate from spec 009. The estimate shows everything that was estimated: total minutes, prep minutes and cook minutes when the split was kept (spec 009), servings, and calories, carbs, protein, and fat for one serving. The recipe text is in the person's language. It comes from the saved translation (spec 010), or from `get_recipes` when the language is English.
- The words around the recipe come from the fixed word list in spec 010.
- Every estimated number has the label "estimated by AI". When a recipe has no estimate, the screen says that time and nutrition are not available. It does not show an empty number or a zero.
- "View full trace" opens the Session trace screen. This step shows the screen. It does not load steps yet.
- Insights is on the screen and reads the API. It shows the language and the recipes already returned for this chat. The numbers are not fake. Recipe text is shown as text. The screen never shows the OpenRouter key or the system prompt.
- The "Last reply" box shows the time it took, tokens, estimated cost, and the model. It uses the steps that `POST /chat` returns (spec 006). It shows them only after a real model call.

## Decisions

- I keep my own text and layout from the design. I do not replace it with a generic chat.
- The UI talks only to the API. It does not call OpenRouter.

## Changes

### 2026-12-03 — pick a recipe by clicking its card

Before this change, the person could pick a recipe only by writing a message, such as "the second one", or with a quick reply. Now each card has a "Choose this recipe" button, in the language of the chat, such as "Elegir esta receta". A click anywhere on the card does the same.

The click adds a normal message to the chat, such as "I'll take Vegetarian Fusilli", so the history still reads well. `POST /chat` also gets the id of that recipe. When the id is a recipe shown in this chat since the latest `new`, the code knows the pick: it is a `confirm` of that recipe, and no model reads the message. The rules of this meal and the session language stay the same. The rest of the turn is the same as a written pick: the full recipe, its estimate, and its translation. When the id was not shown, the message is read as usual.

A click has one right answer, so ordinary code does it (spec 009). In my test, a click showed the full recipe in 1.3 seconds, and a written pick took about 17 seconds, because the read call reasons first.

### 2026-12-03 — an old chat shows its picks and compares again

Before this change, an old chat showed only the reply text and the cards. A pick said "the recipe is shown below", but nothing was below it. Now the reply row keeps the id of the picked recipe and the ids of the compared recipes, in two new columns from `V5_1__add_reply_recipe_and_compared.sql`. When the chat opens again, the API rebuilds them from what is already saved: the recipe text from `get_recipes`, the estimate from `recipe_estimates`, and the translation from `recipe_translations`, in the chat language. No model runs. A recipe with no saved translation shows in English.

### 2026-12-03 — a chat that no longer exists

When a chat was deleted, for example by a database restore, a message sent from its open tab failed with "Session not found". Now the screen starts a new chat with that message, and a short note says why. Opening a deleted chat goes to a new chat with the same kind of note.

### 2026-12-14 — Insights starts closed, and the text box follows the chat language

Insights is a view for the developer: the context, the memory, the rules, and the cost. A person who wants dinner does not need it, so now it starts closed on every screen, and the Insights button opens it. Before, it started open on a wide screen.

The text box under the chat ("Tell me what you'd like to eat…") was always in English, even under a Portuguese reply. It is part of the conversation, so now it follows the chat language, from `words.ts`. A new chat has no language yet, so it starts in English. Insights and the frame of the app stay in English.

## Not in this step

- No memory groups on Insights yet.
- No generated dish image yet.
- No step list on the trace screen yet.
- No progress steps while a message runs.

These come in later steps.

## After I build it

Built on 2026-12-03.

- The app is in `react/`. The colors and fonts are in `react/src/theme.css`, and the screens use only their names. The words around the recipe are in `react/src/words.ts`, in English, Spanish, and Portuguese. In Docker, nginx serves the app at http://localhost:3000 and sends `/api` to the chat API. In development, Vite does the same.
- The API needed three small changes for the screens:
  - Each step now has its model and its cost. The cost is the real one that OpenRouter returns for each call, so the "Last reply" box shows real money, not my own estimate.
  - `GET /sessions/{id}` returns the title and the language, so an old chat shows its language.
  - A chat title is still the first message (spec 006). The header shows it.
- I clicked through the four screens in Chrome, with the real API and the real model:
  - New session: the empty chat did not appear in the list. After the first message, the list grew by one.
  - "Una cena vegana en 20 minutos" (A vegan dinner in 20 minutes) from a starter prompt: the reply was in Spanish, with 3 cards, such as "Salteado de tofu y verduras", 20 minutes, 25 g of carbs, and 300 kcal, and the quick replies "¿Algo más rápido?", "La segunda", and "¿Sin soja?". The first search was not good enough, so the recipe agent ran. Insights showed 30.1 seconds, 25,524 tokens, and $0.005.
  - "¿Cuál tiene menos carbohidratos?" (Which one has fewer carbs?) showed the comparison with minutes, carbs, and calories side by side.
  - "Me quedo con la primera." (I'll take the first one.) showed the full recipe in Spanish, with the total, prep, and cook minutes, the servings, the four nutrition numbers, and "Estimado por IA".
  - "View full trace" opened the trace screen with the 3 turns. Opening the chat again from the list showed the same cards and titles.
  - At phone width, there is no sideways scroll. The browser console had no errors.
- What I changed from the design:
  - On a narrow screen, Insights starts closed, because it covers the chat, and it has a close button.
  - "Last reply" lists each step with its time, and the models once below, because the long model names did not fit next to each step.
  - The headline is the chat title, not a short summary such as "Cena italiana, baja en carbohidratos.", because the app has no step that writes a summary.
- A gap I closed later: when I opened an old chat, the comparison and the full recipe did not come back. See "Changes".
- 164 Python tests pass, 2 of them new: the model and the cost on each step, and `GET /sessions/{id}`. 13 screen tests pass in `react/` with `npm test`: the word list, the card with and without an estimate, the full recipe with and without the split, notes, and an estimate, the comparison, and the whole app with a fake API: a starter prompt, a quick reply, a compare turn, a confirm turn, and an error.
