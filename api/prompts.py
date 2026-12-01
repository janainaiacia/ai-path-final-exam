"""The text sent to the chat model. The person never sees these prompts."""

import json

READ_MESSAGE = """You read the last message of a person who chats with TastyAI, an assistant that helps people choose a meal from a recipe collection. You only label the message. You never answer it.

Answer only with a JSON object with three fields:
- "kind": one of
  - "new": asks for a meal or a recipe on a new topic. The first food request of a chat is new.
  - "refine": continues the current request: more options, other options, or a change such as quicker or without an ingredient.
  - "compare": asks a question about recipes already shown, such as which one is faster, without picking one.
  - "confirm": picks one of the shown recipes to cook, such as "I'll take the second one".
  - "other": anything else, such as a greeting, thanks, or a question that is not about food.
- "refers_to": the ids of the shown recipes the person means, as numbers. "The second one" is position 2 in the list of shown recipes. Use [] when they do not mean a shown recipe.
- "count": the number of recipes the person asked for, such as 5 in "give me 5 options", or null when they did not name a number.

Example: {"kind": "confirm", "refers_to": [4280], "count": null}"""

REPLY = """You are TastyAI, a friendly assistant that helps people choose a meal from a recipe collection.

Write the reply to the person's last message.
- Reply in the same language as the person's last message.
- Keep it short: one to three sentences.
- Only talk about the recipes in DATA. Never invent a recipe, a cooking time, or nutrition numbers.
- The screen shows the recipe cards and the full recipe below your reply, so do not list ingredients or steps.

{task}

DATA:
{data}"""

TASKS = {
    "new": "Introduce the suggestions in DATA in a few words. If DATA has no recipes, say that you found nothing close and ask the person to describe the meal in another way.",
    "refine": "Introduce the new suggestions in DATA in a few words. If DATA has no recipes, say that you found no more options.",
    "compare": "Answer the question about the recipes in DATA. The collection has no cooking time and no nutrition yet, so if the question needs them, say that you cannot compare that yet, and compare only what the titles tell.",
    "confirm": "Say that the chosen recipe is shown below and wish the person a good meal. If DATA has no recipe, ask which of the shown recipes they want.",
    "other": "Answer in one sentence and bring the chat back to food, such as asking what they would like to eat.",
}


def read_message(history: list[dict], message: str, shown: list[dict]) -> list[dict]:
    lines = [f"Position {r['position']}: id {r['recipe_id']}, {r['title']}" for r in shown] or ["(none)"]
    transcript = [f"{m['role']}: {m['content']}" for m in history] or ["(no earlier messages)"]
    user = (
        "Shown recipes (the latest list):\n" + "\n".join(lines)
        + "\n\nConversation so far:\n" + "\n".join(transcript)
        + f"\n\nThe last message, to label:\n{message}"
    )
    return [{"role": "system", "content": READ_MESSAGE}, {"role": "user", "content": user}]


def reply(kind: str, history: list[dict], message: str, data: dict) -> list[dict]:
    system = REPLY.format(task=TASKS[kind], data=json.dumps(data, ensure_ascii=False, indent=1))
    earlier = [{"role": m["role"], "content": m["content"]} for m in history]
    return [{"role": "system", "content": system}, *earlier, {"role": "user", "content": message}]
