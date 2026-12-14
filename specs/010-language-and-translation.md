# 010 — Language and translation

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. This step keeps the whole conversation in the person's language.

Before 2026-11-28, this was part of spec 004, "The two agents", and part of spec 005, "The four screens". I split the specs so each one is one small step that I can build and check.

## Why this step exists

The exam asks the assistant to find the language of the first message by itself, and to keep the whole conversation in that language. In the exam example, the final recipe is also in Spanish. The recipes in Postgres are in English.

## Done when

### The session language

- The reply is in the person's language. English, Spanish, and Portuguese are the ones I care about. The read-the-message call returns `language` (spec 007), but the reply does not simply use it. The reply call receives the session language, with the rule "write in this language".
- The first message of a session sets the session language. It is saved in the `language` column of the sessions table (spec 006). Every reply of that session uses it.
- Short messages are hard to read. In a Spanish chat, "ok" can look like English, and "Lasagna" can look like Italian. So the session language changes only when the person clearly switches: the message has at least 4 words, the model says it is another language, and `lingua-py` finds the same language with high confidence. `lingua-py` is a free Python library that finds the language of a text. It runs on my machine, it does not call a model, and it gives the same answer every time. "ok", "Lasagna", and "la segunda" (the second one) never change the language.
- When the person asks for a language, such as "In English, please" or "Em português" (In Portuguese), the session language changes to it, even with fewer than 4 words. The read-the-message call returns this in its own field, `asked_language`, which is empty when the person did not ask. A message written in another language is not a request: "Lasagna" does not ask for Italian. `lingua-py` does not check this case, because the language the person asks for can be different from the language of the message.
- A new session does not take the language from long-term memory. It uses the language of its own first message. A person who wrote in Spanish last week and writes in English today gets English.

### What the reply call writes

- The reply call receives the messages since the latest `new` (spec 007), the session language, and the results of this turn: the recipes or the comparison. With the messages, the reply does not repeat itself, and it can answer naturally to "and something faster?" or "thanks!". These messages stay short, because each `new` starts them again.
- The model can write in many languages, so I do not need a separate translation model. But the model only writes what I ask it to write. The recipes come from Postgres in English, so the reply call must also write the recipe parts the person sees.
- On a `new` or `refine` turn, the reply call returns the short message, the title of each card in the person's language, and 2 or 3 quick replies in the person's language, such as "¿Algo más rápido?" (Something faster?). This is the same call, not an extra one.
- The translated card title is the title saved in the shown recipes table (spec 006). So an old session shows the same Spanish titles again, and the read-the-message call sees that "Pollo a la Cacciatore" was recipe 123.
- A click on a quick reply sends its text as the next message.
- On a `confirm` turn, the reply call also returns the chosen recipe in the person's language: title, ingredients, steps, and notes, in the same order as the English recipe. The code saves it in a new table, `recipe_translations`, with one row per recipe id and language. The table comes from a new Flyway file, `V5__create_recipe_translations.sql`. The next time that recipe is picked in that language, in any chat, the code reads the saved row, and the reply call only writes the short message. When the language is English, nothing is translated or saved. This is the only long reply, because it has the whole recipe.
- A translation must not lose a line. A missing ingredient is a safety problem, because a person with an allergy would not see it. So the code checks each line:
  - The reply call gets the ingredients, steps, and notes as numbered lines, and returns the translation of each number. So the code knows exactly which line is missing.
  - When a line is missing or empty, the code asks the other model for only the missing lines, in the same turn: `google/gemini-3.1-flash-lite` when DeepSeek translated, or DeepSeek when the fallback did. The code knows which model answered. OpenRouter changes the model only when a call fails, and a call with a missing line does not fail, so the code chooses the model itself. A different model is less likely to make the same mistake again. This is a small call, and it happens only when a line is missing.
  - This call returns only the missing lines, but it receives the whole English recipe and the lines already translated, with the rule "use the same words for the same ingredients". The meaning does not change, because each line is translated from the same English line. But without the other lines, the other model could name an ingredient in a different way, such as "calabacín" in the ingredients and "zapallito" in a step for zucchini, and the person could think they are two different foods.
  - Only if both models miss a line, the screen shows the English line in its place, so no ingredient is ever lost. The recipe can be a little mixed, but it is complete. This should be rare.
  - The code saves the translation only when every line is there. A mixed translation is never saved, so the next pick of that recipe in that language tries again.

### Words on the screen

- Words that the screen adds around the recipe, such as "Ingredients", "Steps", "Notes", and "estimated by AI", come from a small fixed word list in English, Spanish, and Portuguese. The frame of the app, such as the session list and the Insights panel, stays in English. The exam asks for the conversation in the person's language, not the whole app.

### Tests

- Unit tests check the language rule: "ok", "Lasagna", and "Chicken Parmesan, please" do not change a Spanish session, and a full English sentence does. "In English, please" changes it, even with only 3 words.
- Unit tests check the translated lines: a complete translation is saved, a missing line is asked for again from the other model, with only that line, a line still missing shows the English line in its place, and a mixed translation is not saved.

## Decisions

- The translation uses the same chat model, `deepseek/deepseek-v4.1-flash`, with the same fallback. It is part of the reply call, not a new step. I do not add a translation model.
- For a missing line, I ask the other model, and only for the missing lines. I thought about other ways. Translating the whole recipe again costs more. A stronger model, or two models for every recipe, would cost more on every first pick, even when nothing is wrong. With my way, I pay only when a line is missing, with the whole recipe as context, and a good translation is saved, so each recipe pays once for each language.
- Translations go in their own table, not in new columns on the recipes table. Only the loader writes the recipes table (spec 005). A recipe can also have one translation for each language. With a table, only picked recipes get a row, and a new language is a new row.
- The table has a `language` column, such as `es`. This is the language of that translation. It is not the person's language. The person's language is on the session.
- I save the translation for two reasons. A later pick does not pay for it again. And a refresh shows the same words, not a slightly different new translation.

## Changes

### 2026-12-04 — the translation has its own call

Before this change, on a `confirm` turn the reply call wrote the short message and the whole recipe in the person's language, in one call. Spec 015 runs the translation and the picture at the same time, so now the translation is its own call, in its own node: "translate the recipe". The reply call writes only the short message. The rest did not change: the numbered lines, the check of each line, the other model for a missing line, and the saved row. The new call has no reasoning, like the estimate. In the exam conversation it took about 2 seconds. Before, the reply call with the recipe took about 12 seconds.

### 2026-12-14 — the reply is checked for its language before it is sent

In a Portuguese chat, I wrote one message in English. The session language changed to English, as it should, and the prompt said "in English". But the reply model saw four earlier replies in Portuguese, and it wrote Portuguese again. The language check of spec 016 found it (score 0), but only after the reply was on the screen. Two changes:

- The reply prompt repeats the language at the end, next to the person's message: "(Write the reply in English.)". The model follows what is near the end more than the top of the prompt.
- Before the reply is sent, lingua checks its language, with the same rule as the language check: the recipe titles are taken out, the reply needs at least 4 words, and lingua must be at least 0.9 sure. A reply in another language is a broken answer, so the call tries again, like any broken answer (spec 015).

## Not in this step

- No picture. That comes in a later step.

## After I build it

Built on 2026-12-02.

- The language rule is in `api/language.py`, with `lingua-py` limited to English, Spanish, and Portuguese. The line checks of a translation are in `api/translate.py`. The new table comes from `V5__create_recipe_translations.sql`.
- The reply call now answers in JSON: the message, 2 or 3 quick replies, the translated titles on a `new` or `refine` turn, and the translated recipe on a `confirm` turn. `POST /chat` returns the session language and the quick replies, and the full recipe says its language.
- The Spanish exam conversation stayed in Spanish on every reply: "Quiero una cena italiana baja en carbohidratos" (I want a low-carb Italian dinner), "¿Algo más rápido?" (Something faster?), "ok", and "La primera" (The first one). The cards came with Spanish titles, such as "Pizza baja en carbohidratos" and "Lasaña de calabacín en sartén", and the quick replies were "¿Algo más rápido?", "La segunda", and "La tercera". "ok" did not change the language.
- The pick translated "Skillet Zucchini Lasagna" with all 7 ingredients and 8 steps on the first try, so the other model was not needed, and the row was saved. That reply call used about 2,100 tokens. In a second chat, the same pick reused the saved row, and the reply call used about 900 tokens.
- "In English, please" changed the session to English with 3 words, through `asked_language`. The reply and the quick replies after it were in English.
- The whole test on the real model, two chats with 8 messages, cost about $0.02.
- A limit of `lingua-py`: Spanish and Portuguese look alike in short sentences. "Quero um jantar rápido" (I want a quick dinner) scores 0.51 for Portuguese and 0.48 for Spanish, so a 4-word Portuguese message does not change a Spanish session. A longer sentence does, and so does "Em português".
- The fixed word list for the screen, such as "Ingredients" and "estimated by AI", is not in the API. It belongs to the screens, so it comes with the next step.
- A gap for a later step: "What is the second ingredient?" after a pick is an `other` message, and the reply does not get the recipe on screen, so it cannot answer. The recipe is still on the screen below the reply.
- 162 tests pass, 22 of them new: the language rule (the first message, short messages, a full sentence, the model and `lingua-py` must agree, a language asked for with few words), the reply fields (the session language in the prompt, the quick replies, the translated titles, a missing title keeps the English one, a reply that is not JSON), the translated lines (complete and saved, a missing line asked from the other model with the whole recipe, the retry asks DeepSeek when the fallback translated, a line still missing shows the English line and nothing is saved, a saved row reused, an English session translates nothing), and the Postgres table.
