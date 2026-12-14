# 015 — When things fail, and speed

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. The chat works now. This step does two things: the chat keeps working when a call fails, and it is fast enough to feel like a chat.

Before 2026-11-28, this was part of spec 004, "The two agents", and part of spec 005, "The four screens". I split the specs so each one is one small step that I can build and check.

## Why this step exists

Any model call can fail. The model can answer with broken JSON, it can take too long, or the provider can be down. The exam also asks me to show the latency in the demo. And when the screen waits a long time with no sign of life, the app looks broken.

## Done when

### When a call fails

- Some model calls do not answer with text for the person. They answer with data, such as the kind of the message or the estimates. For these calls, I ask OpenRouter for a fixed JSON shape, called a JSON schema. Then the API checks the answer with Pydantic, a Python library that checks data.
- Every call follows the same rule when it fails: try DeepSeek one more time, then try Gemini, then use a safe default. A safe default is the answer that the code uses when every try failed. These are the safe defaults:

  | Call | Safe default |
  |---|---|
  | Read the message | The message is `other`. The reply asks the person to say it in another way, such as "Can you say it in another way?", in the session language. So no search and no pick happen by mistake. |
  | A step of the recipe agent | The agent stops, and it uses the recipes it found so far. |
  | Estimate | No row is saved. The screen says that time and nutrition are not available. |
  | Reply | A short fixed message from the word list (spec 010), such as "Here are some options:", with the cards. |
  | Translation on a `confirm` turn | The recipe in English, with a short note. The next pick of this recipe tries again. |
  | Picture | The recipe without a picture. The next pick of this recipe tries again. |

- The fallback happens in two places. OpenRouter has its own fallback list: I send DeepSeek first and Gemini second, and when DeepSeek is down or too busy, OpenRouter moves to Gemini by itself. My code handles the problem that OpenRouter cannot see: the answer arrives, but the JSON is broken.
- If Langfuse is down, the turn still works, and the person still gets the reply. Only the trace of that turn is lost.

### Speed

- One message can take at most 2 minutes in total. When the time runs out, the recipe agent stops, and the reply uses what it has.
- I measure the time of each message in Langfuse (spec 014), before and after this step. I do not set target numbers before I measure.
- While a message runs, the screen shows each step when it finishes. LangGraph can tell the API each time a node finishes, and the API sends that to the screen right away. The chat shows the steps in the person's language, such as "Reading your message…", "Searching recipes…", "Estimating times…", and "Writing the reply…". So the person sees that something is happening.
- On a `confirm` turn, the translation (spec 010) and the picture (spec 013) run at the same time, in two nodes side by side. So the turn waits only for the slower one, not for both one after the other.

### Tests

- The unit tests use a fake model that answers with broken JSON. The code tries again, then tries the fallback, then uses the safe default of that call. Another test checks that a Langfuse error does not stop the turn.

## Decisions

- A safe default never does something the person did not ask for. When the read call fails, the message becomes `other`. So a failure never starts a search or a pick by mistake.
- Most of the speed comes from spec 009: the recipe agent runs only when it is needed. The rules in this step make the wait shorter, and they make it visible.

## Changes

### 2026-12-04 — the agent always runs

The decision above says that most of the speed comes from spec 009, because the recipe agent runs only when it is needed. After I built this step, I changed spec 009 (Changes, 2026-12-04): the agent now chooses on every search turn, from 20 recipes. So a search turn has one or two more model calls. The rules in this step stay the same.

### 2026-12-14 — no words before the language of the message is known

In a new chat, I wrote in Portuguese, and the screen said "TastyAI is thinking…" in English for a few seconds. Later, in a Portuguese chat, I wrote in English, and the screen said "TastyAI está pensando…". Both have the same cause: before "read the message" finishes, the screen used the old chat language, or English. But the person can switch language in any message, so the language of this message is known only after "read the message". Now the steps before it carry no language, and the screen shows only three dots, with no words. After "read the message", it shows "thinking…" and the steps in the right language. I did not use lingua to guess the language early: a guess can still be wrong, and the dots are only on screen for one or two seconds.

### 2026-12-14 — the time limit is a real deadline

The regression (spec 017) failed on one message: the compare message of the exam case timed out after 3 minutes. In the API log, "read the message" took about 7 minutes, and then its JSON was broken. So the 2-minute limit did not work. The cause: each call gave the time that is left to the OpenAI client as its timeout. But that timeout is only the longest wait between two pieces of data, not the time of the whole call. And while the model works, OpenRouter sends small "still working" pieces, so the wait never runs out. Now every try is also stopped by the code when the time that is left is over (Python's `asyncio.wait_for`, like a `CancellationToken` with a deadline in .NET). Then the safe default of that call is used, as before. The picture already worked like this. A call that ends in time does not change. The judge has its own time limit, so it gets the same deadline. A call outside any time limit still has no deadline, as before.

## Not in this step

- No new features. This step only makes the existing steps safe and fast.

## After I build it

Built on 2026-12-04.

- Every model call now follows one rule when it fails: try again, then use the other model, then a safe default. One message has a time limit. The translation and the picture run at the same time, and the screen shows each step while the message runs, in the chat language.
- I ran the exam conversation before and after this step. Most messages got faster.
- The first time limit was too short: on the pick, reading the message took so long that the picture had no time left, and the recipe came without it. I made the limit longer, and the picture came back.
- The slowest step is still "read the message", because the model reasons first.
- After the agent started to choose on every search (spec 009, Changes), the first message became slower, but the recipes fit the request better. After "¿algo más rápido?", the fastest recipe is now the first card.
- New tests check that a broken answer is tried again, that each call uses its safe default when every try fails, that no model is called when no time is left, that the translation and the picture run side by side, and that the screen shows the steps and the errors.
