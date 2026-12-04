# 013 — The picture of the dish

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. This spec adds one picture of the dish when the person picks a recipe.

Before 2026-11-28, memory and the picture were one spec, "Memory and the picture", with the number 006. I split the specs so each one is one small step that I can build and check. Today spec 006 is the chat API and the graph, and memory is spec 012.

## Why this step exists

The exam asks for an image of each final recipe choice. It does not need to look like a photo, but it must match the recipe.

## Done when

- The person picks a recipe with a message, such as "the second one", or with a click on a card (spec 011). Then the API looks for that recipe id in the `recipe_images` table. If the id already has a picture, the screen shows the saved picture, and the API does not call the image model.
- The picture is a new node in the graph, "make the picture". It runs only on a `confirm` turn, after the recipe is opened, and the reply waits for it. It shows in the steps of the turn, like the other nodes.
- Before the picture, the chat model describes the dish, in a step called "describe the dish". It reads the English title, ingredients, and steps, and writes one English sentence of at most 40 words about how the finished dish looks: the main food, its color and texture, and what is a filling, a coating, a sauce, or a topping. For example, the eggs of a milanesa are for the breading, so they are not on the plate. It writes no amounts, cans, or brands. This call has no reasoning, and it runs only when the recipe has no picture yet.
- The first time a recipe id is picked, the picture comes from `black-forest-labs/flux.2-klein-4b` through OpenRouter. This is a different model from DeepSeek. DeepSeek writes the reply, and this model only makes the picture.
- Its price depends on the size of the picture, so I ask for 512×512. The screen shows the picture at 512×512 or smaller, so a bigger picture only costs more. If OpenRouter does not accept 512×512 for this model, I use its default size, and the API makes the picture smaller before it saves it (see below).
- The text sent to the image model is a fixed English template, and the code fills it: "Food photography of {English title}. {the description} Served on a plate, natural light, no text, no people." If the description call fails or writes nothing, the code uses "The finished, cooked dish, made with {the first 5 ingredient names}." instead, so the picture is still made. The title, the ingredients, and the steps come from the recipe data (`get_recipes`, spec 005), so the picture matches the real recipe. No text from the person ever goes into the description call or this prompt. If it did, a message could try to make the picture show something else.
- I save the picture in its own table, `recipe_images`, with one row per recipe id. The table comes from a new Flyway file, `V7__create_recipe_images.sql`. The API owns this table: only the API reads it and writes it (spec 005). It writes a row only when that recipe id has no picture yet. The `recipes` table does not change (spec 005).
- Before I save the picture, the API makes it smaller: at most 512×512, compressed as WebP, a picture format for the web. I save it as bytes (the Postgres type `bytea`).
- The screen loads the picture from a normal address, such as `/recipes/123/image`. The API reads the row and sends it as a WebP picture.
- No MCP tool returns the picture. What a tool returns goes to the model, and a picture is far too big to send to a chat model.
- I save the picture itself. A link from OpenRouter can stop working at some point, and then the picture is lost. A later pick of the same recipe id, and a reload of the page, read the picture from Postgres.
- The picture is shown on the Final recipe screen (spec 011).

## Decisions

- I chose `black-forest-labs/flux.2-klein-4b`. It is cheaper than `openai/gpt-image-2`, and FLUX models make good pictures of food. It has been on OpenRouter since January 2026, and it has no end date. `openai/gpt-image-2` will be removed on 2027-02-10. The exam says the picture does not need to look like a photo, so a small, fast model is enough. The app makes only a few pictures, because each recipe id gets one picture.
- The API asks OpenRouter for a picture and saves it. This is not an MCP tool, because an MCP tool only reads the recipe data. Making a picture calls a model and saves new data, and that is the API's job (spec 005).
- The picture goes in its own table, `recipe_images`, not in a new column on the `recipes` table. Only the loader writes the `recipes` table, and the MCP server is the only door to the recipe data (spec 005). It is the same choice as the translations (spec 010): only picked recipes get a row.
- Two models, each for one job. The image model only draws the words it gets, and it does not understand cooking: with "eggs" in the words, it draws an egg on the plate. The chat model reads the steps and knows what the plate looks like. The image model gets one short sentence, because it follows a short prompt better than a whole recipe. Many titles do not say what the food is, such as "Grandma's Casserole", so the title alone often gives the wrong dish.
- I did not choose an image model that reads the whole recipe itself, such as `openai/gpt-image-2`. It costs several times more for each picture than this small image model and one short chat call together.
- I save the picture as bytes, not as base64 text, so it is smaller, and the browser loads it from a normal address.

## Changes

### 2026-11-27 — the image model

Before this change, the model was `openai/gpt-image-2`. When I checked the OpenRouter list, it cost more than this spec said. OpenAI image models also do not make small pictures, and this model will be removed on 2027-02-10.

I compared the image models on OpenRouter and chose `black-forest-labs/flux.2-klein-4b`. It is cheap, it is not new or a preview, and its price depends on the size, so a smaller picture costs less.

### 2026-12-03 — ingredient names, not ingredient lines

Before this change, the prompt had the first 5 ingredient lines, such as "1 can Fri chik, cut into bite size pieces". The model drew the lines as they are: for "Chicken Milano" it drew the can with its label, a raw cube of butter, and raw onion pieces. Now the prompt has the short ingredient names, such as "rice, butter, onion", and it asks for the finished, cooked dish. For this, `get_recipes` now also returns the ingredient names (spec 005). I deleted the wrong picture, so the next pick of that recipe makes a new one.

### 2026-12-03 — a description of the dish

Before this change, the prompt had the title and the first 5 ingredient names, and the image model put each name on the plate. For "Milanesa De Pollo Rellena" it drew an egg yolk on top, because "eggs" was in the names, but the eggs are for the breading. Now the chat model reads the recipe first and writes one sentence about how the dish looks. The names stay only as a backup when that call fails.

## Not in this step

- No second image for a recipe id that already has one. A later pick of that id reuses the saved picture.
- On a `confirm` turn, the picture is made first, and then the reply and the translation (spec 010), one after the other. Running them at the same time comes in a later step.

## After I build it

Built on 2026-12-03.

- The picture is in `api/pictures.py`. The table comes from `V7__create_recipe_images.sql`. The graph has a new node, "make the picture", between "open the recipe" and the reply. The API has a new endpoint, `GET /recipes/{id}/image`, and the full recipe in `POST /chat` and in an old chat has a new field, `image`, with that address.
- The Final recipe screen shows the picture beside the title, like my design. A recipe without a picture shows the title alone, with no empty box.
- I used two chats with the real model:
  - Chat 1, in English: "I'd like a cozy casserole for dinner tonight", then "The second one, please." The picture of "Cheesy Scalloped Corn Bake" took about 8 seconds and cost $0.014. It matched the recipe: corn, cracker crumbs, and a creamy sauce on a plate, with no text and no people.
  - Chat 2, in Spanish: "Hola, quiero hacer el Cheesy Scalloped Corn Bake", then "Ese, el primero". The same recipe reused the saved picture: no call to the image model, and the step "reuse the picture" took less than 40 milliseconds. The table still had one row.
- What I changed from the plan:
  - This model is not served by chat completions. The API calls the OpenRouter Images API instead, and asks for the picture inside the answer, not as a link.
  - This model does not take a size, only a shape ("1:1"). So it makes its default size, and the API makes the picture smaller before it saves it, as the spec says.
  - The picture runs before the reply, not after the translation. Before the reply, the recipe is still in English, and the prompt needs the English title and ingredient lines.
  - A saved picture shows in the steps as "reuse the picture", so the trace says why the image model did not run.
  - If the image model fails, the recipe shows without a picture, and nothing is saved, so the next pick tries again. Without this, one failed picture would lose the whole reply.
- A day later, "give me a recipe of chicken milanesa" showed the wrong things, and I fixed five problems:
  - A `vegetarian` diet from a test chat was still in long-term memory, so every chicken recipe was left out. I deleted the test facts.
  - The reply said "I don't have chicken milanesa". Now it says why first: "You follow a vegetarian diet, so I left out chicken." (spec 008)
  - The vegetarian search still returned "Chicken For 6" and "Chicken Magnifico", because their ingredients do not say chicken. The filters now also read the title. (spec 004)
  - "A recipe" was read as a count of 1, so only one card came back. Now it gives 3. (spec 007)
  - The picture of "Chicken Milano" showed a can with the label "Fri Chik" and a raw cube of butter. The prompt now uses the ingredient names. (see Changes)
  - After the fixes, the same message returned "Milanesa De Pollo Rellena", "Spicy Chicken Milanese", and "Lemon Chicken Milanese". The picture of the first one is a cooked chicken cutlet with cheese and red pepper. It is better, but not perfect: it also shows an egg yolk on top, because "eggs" is in the names, and the eggs are for the breading.
  - Then I added the "describe the dish" step (see Changes). I deleted the milanesa picture and picked the recipe again. The description call read 597 tokens, took 0.7 seconds, and cost $0.0002. The new picture is a golden breaded chicken breast with sesame seeds, cut open to show the spinach, red pepper, and melted cheese inside. No egg on the plate. The API log shows the whole prompt sent to the image model.
  - 7 new tests for these fixes: a food only in the title, for the avoid filter and the search; the request that a rule leaves out (chicken for a vegetarian, a whole word only, a group name, nothing to name, and the data the reply gets). 212 Python tests pass.
  - 3 more tests for the description: it gets only the recipe, never the person's message; a failed or empty description still makes the picture from the ingredient names; and the description becomes one short line. 215 Python tests pass.
- 205 Python tests pass, 13 of them new: the prompt from the title and the first 5 ingredient lines, no text from the person in the prompt, a WebP of at most 512×512 that keeps its shape, the first pick makes and saves the picture, a saved picture is reused, the English recipe in a Spanish chat, a failed picture, no picture for any other kind or for a pick of two recipes, one row per recipe in Postgres, and the endpoint with an old chat. 24 screen tests pass, 2 of them new: the picture with its text in the person's language, and no picture when there is none.
