# 008 — Diets

Status: ready to build  
Date: 2026-11-27

I wrote this with the other specs, before the code. This step turns a diet, such as "I'm vegetarian", or a family of foods, such as "I'm allergic to seafood", into words that the avoid filter can use.

Before 2026-11-28, this was part of spec 004, "The two agents". Then it was part of spec 007, "Reading the message". I split it again because 007 was still too long, and diets are their own topic.

## Why this step exists

The exam asks the assistant to understand the person's constraints and preferences. "I'm vegetarian" is one of the most natural things to say to a meal assistant. But a diet is not one ingredient, so the avoid filter from spec 004 cannot use the word "vegetarian" by itself. No recipe has an ingredient called "vegetarian".

## Done when

- The read-the-message call (spec 007) picks a diet from my list. It can be for always, such as "I'm vegetarian", or only for this meal, such as "Algo vegetariano para hoy".
- In `api/`, one file has ingredient groups, and each group is a fixed word list: `meat`, `poultry`, `fish`, `shellfish`, `dairy`, `egg`, `gluten`, and `nuts`. For example, `meat` has beef, pork, bacon, ham, sausage, and lamb, and `dairy` has milk, cheese, butter, cream, and yogurt.
- Each diet is a list of groups:
  - `vegetarian`: meat, poultry, fish, shellfish
  - `vegan`: meat, poultry, fish, shellfish, dairy, egg, and honey
  - `pescatarian`: meat, poultry
  - `dairy-free`: dairy
  - `gluten-free`: gluten
  - `nut-free`: nuts
- Before a search, the orchestrator adds the words of the diet's groups to the avoid list (spec 007). The model only understands the sentence and picks the diet. The code applies the rule, and the words are the same every time.
- A new diet is one new line. When I add a missing word to a group, such as "prosciutto" to `meat`, every diet with that group gets it.
- The groups also work for an avoided family of foods. When an avoided word is the name of a group, such as `shellfish` or `nuts`, the code avoids every word in that group. Some words name more than one group: `seafood` means `fish` and `shellfish`. Without this, "I'm allergic to seafood" would avoid only the word "seafood", which recipes almost never write. They write "1 lb shrimp" or "2 salmon fillets". In the same way, the avoid filter from spec 004 finds "walnuts" for `nuts`, but not "pecans" or "almonds".
- An avoided word that is not a group name does not grow into its group. "I'm allergic to shrimp" does not avoid crab or lobster, because the code does not add rules that the person did not ask for.
- For an avoided word that is not a group name, the read-the-message call (spec 007) also writes the other names of the same food, in English. "I'm allergic to shrimp" becomes shrimp, prawn, and scampi. Word matching cannot know that they are the same food, but the model does. The model only adds other names of the same food. It never adds other foods, so "shrimp" never becomes crab.
- The other names are kept with the avoid word, in the same rule. A later message uses the same list. It does not ask the model again, so the list cannot change from one message to the next.
- When an avoid is new, the reply shows the final list of words that the model wrote, so the person can see it and fix it, such as "I'll avoid: shrimp, prawns, scampi. Did I miss anything?". A missing word is never hidden. For a group name, the reply names the groups, such as "I'll avoid fish and shellfish", because the fixed list is long, and it is the same every time.
- When the person names a diet that is not on my list, such as keto, the model writes the avoid words itself. They are normal `avoid` words, one for each word. The reply lists them too, such as "I'll avoid: sugar, flour, rice, potatoes. Did I miss anything?".
- A diet is never relaxed when no recipe fits. It is about safety, like the avoids (spec 007).
- When the request names a food that a diet or an avoid leaves out, such as "chicken milanesa" for a vegetarian, the search still leaves that food out. The code finds the food in the request words and the rule that leaves it out, and the reply says it first, in one sentence, such as "You follow a vegetarian diet, so I left out chicken." Then it offers the suggestions. It never says that the dish is not in the collection, because the dish can be there.
- A word filter helps avoid some ingredients, but it cannot guarantee that a recipe is safe. For example, gluten can be in soy sauce or ready-made sauces, even when the recipe does not mention it. When the person says they have an allergy or celiac disease, the reply adds a short note reminding them to check the product labels before cooking.
- Unit tests check the diet groups: a recipe with bacon, chicken broth, or shrimp is never shown to a vegetarian, a recipe with cheese or egg is never shown to a vegan, and a recipe with flour is never shown to a gluten-free person.
- Unit tests check the group names: avoiding `seafood` leaves out shrimp, crab, and salmon, avoiding `nuts` leaves out pecans and almonds, and avoiding `shrimp` still keeps a salmon recipe.
- Unit tests check a request that a rule leaves out: "chicken milanesa" for a vegetarian names chicken and the diet, a whole word only ("graham crackers" is not ham), and nothing when the request has no left-out food.
- Unit tests check the other names: an avoid of shrimp with prawn and scampi leaves out a recipe with "1 lb prawns", a later message uses the saved list without a new model call, and the reply of a new avoid lists every word.

## Decisions

- Diets use fixed word lists in code, not a list the model writes. Recipe apps and food labels usually do the same: a few ingredient groups, and each diet is a mix of groups. The person has one diet setting. If the model wrote the list each time, it could forget a word such as "bacon", and nobody would notice. The model writes the list only for a diet I do not know, and then the person sees every word.
- I thought about two other ways. The model could write the avoid words for every diet. That is more flexible, but it can miss a word, and it makes many badges. Or I could have no diets at all. That is the simplest, but "I'm vegetarian" would save nothing, and that is wrong.
- The code turns a group name into its words, not the model. The same word always gives the same list. A model could forget "anchovy" one day and remember it the next.
- For one food, the model writes its other names, because no fixed list knows every name of every food. I do not let the model decide alone: it writes the names once, the person sees them in the reply, and the code keeps them with the rule. A model that writes the list again on every message could forget "scampi" one day, and nobody would notice. Writing the names in the same read-the-message call costs no extra call.
- I filter at search time, with the same avoid filter. Big recipe services often save a diet label on each recipe when they load it. I do not add a diet column to the 200K recipes, because the loader would change and the result would be the same.

## Not in this step

- No saving of memory. That comes in a later step.

## After I build it

Built on 2026-12-02.

- The groups and the diets are in `api/diets.py`. The code that turns a diet, a group name, and the other names into avoid words is in `api/rules.py`.
- "I'm vegetarian. What can I make for dinner tonight?" saved the diet `vegetarian` for always. The search returned "Layered Vegetarian Dinner", "Vegetarian Fusilli", and "Summer Vegetarian Chili", and then 5 more, such as "3 Bean Vegetarian Chili". The reply said "I'll leave out meat, poultry, fish and shellfish — anything else you'd like me to avoid?".
- I read the ingredients of all 8 vegetarian recipes. None has meat, poultry, or fish, so no meat word was missing. But I found a missing dairy word: "Vegetarian Lasagna" has "3/4 c. Romano, grated", with no word "cheese". A vegan would get it. I added the cheese names that do not have the word "cheese", such as romano, pecorino, and asiago, to `dairy`.
- "Estoy en keto. ¿Qué puedo cenar?" did not work well the first time. The model wrote only the 4 words of my example: sugar, flour, rice, and potato. Then two "Macaroni" recipes came back, because "pasta" does not find "macaroni". Now the prompt asks for the specific names that recipes use, and puts the diet name in the search words. The second try returned "Mediterranean Dinner Salad", "Dinner Salad", and "Low Carb Cheeseburger Bake", and the reply listed the 12 words to avoid.
- "I'm allergic to seafood. Suggest a pasta dish." saved avoid `seafood`. The reply said it will avoid fish and shellfish, and added a note to check the product labels. Then "I'm also allergic to shrimp" saved shrimp with prawn and scampi, and the reply listed the three words.
- A word filter also leaves out some recipes that are safe, because a word can be inside another word. I accept this, as in spec 004:
  - `nut` also finds "coconut", "nutmeg", and "butternut squash".
  - `milk` and `butter` also find "coconut milk", "almond milk", and "peanut butter".
  - `ham` also finds "graham crackers".
- 104 tests pass, 15 of them new: the diets (bacon, chicken broth, and shrimp for a vegetarian; cheese, egg, honey, and Romano for a vegan; flour and soy sauce for gluten-free), a diet for this meal, a diet that is not on my list, the group names (seafood, nuts), shrimp that does not grow into its group, the other names, a group name that gets no other names, the saved names that win, and the new avoids that the reply shows.
