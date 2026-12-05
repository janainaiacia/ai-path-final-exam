# 014 — Traces

Status: ready to build  
Date: 2026-11-21

I wrote this with the other specs, before the code. This step adds traces. A trace is the proof that the exam asks to see in the demo: what ran for one message, how long each part took, the tokens, and the cost.

Before 2026-11-28, the checks and the traces were one spec, "Checks and traces", with the number 007. I split the specs so each one is one small step that I can build and check. Today spec 007 is reading the message.

## Why this step exists

The exam asks that each interaction can be seen as a trace, not as random log lines. In the demo I must show token usage, cost, latency, and the orchestration graph.

## Done when

- One message from the person runs a list of steps in order, such as load memory, read the message, search recipes, and write the reply. Each step has what ran, how long it took, the tokens, and the cost. This list goes to Langfuse. I do not copy it into a Postgres table: the chat messages stay in Postgres, and the steps stay on Langfuse.
- Each message is one trace on Langfuse. The trace has the chat's session id, so the Langfuse Sessions page shows all the messages of one chat together.
- I do not write a log line for each step by hand. Langfuse has a handler for LangGraph: a small piece of code that LangGraph calls when each node starts and ends. It records each node and each tool call, inside the trace. Langfuse uses the same record to draw the graph of the orchestrator.
- The handler does not see the model calls, because my code calls OpenRouter with the OpenAI client, not through LangChain. So I use the Langfuse version of the OpenAI client. It is the same client with the same methods, and it records each chat model call inside the trace, with its model, its tokens, and the text sent. This includes every call: read the message, the recipe agent, the estimates, the reply, the missing lines of a translation, and describe the dish.
- The image model is called with a plain HTTP request, not with the OpenAI client. So I record that one call by hand, as one step in the trace, with its model and its cost.
- The trace also goes inside the MCP server. When the API calls a tool, the MCP SDK sends the trace id inside the tool call, in a field named `traceparent`. This field is a standard from OpenTelemetry, a common tool to follow one request across many services. The MCP server reads it and sends its own steps to Langfuse, under the same trace, such as the embedding call for the search words and the Postgres query inside `search_recipes`.
- OpenRouter already returns the real cost of each call, and the code already reads it: it is the cost that Insights shows. I send that cost to Langfuse with each call. I do not add model prices in the Langfuse settings. The image model is priced by the size of the picture, not by tokens, so a price per token could not show its cost.
- The reply row already has an empty column for the trace id (spec 006). This step fills it with the trace id of that turn.
- The Session trace screen (spec 011) lists the turns of the chat. When I click a turn, the screen asks the API for its trace, and the API reads it from Langfuse with that trace id. The screen shows the step names, the time, the tokens, and the cost. It does not show the text sent to the model, so it never shows the system prompt.
- Langfuse is only for me, the developer. It keeps the full text sent to each model, with the system prompt, because that is how I find a problem. It never has the OpenRouter key.

## Decisions

- I use the free plan on the Langfuse website. I do not run Langfuse or another tracing tool on my machine. The Langfuse keys live in `.env`, next to the OpenRouter key. The API and the MCP server read them. The screen never sees them.
- I follow the trace into the MCP server, even though the embedding there costs almost nothing. The reason is not the cost. Following one request across services is the common way to trace, and it shows in the demo that one message really goes from the API into the MCP server.

## Changes

### 2026-11-27 — what the trace can show

Before this change, a rule against prompt injection said that the trace never shows the system prompt, the private rules the model gets. But Langfuse saves the full text sent to each model, and the system prompt is part of that text. Seeing that text is the reason to have a trace.

So now there are two places. Langfuse is only for me, the developer, and it keeps the full text. The app's trace screen is what a person can see, and it shows only the step names, the time, the tokens, the cost, and the checks. The rule "never print the system prompt" is for the reply and the app's trace screen. The OpenRouter key is still in neither place.

### 2026-12-03 — model calls and their cost

Before this change, this spec said that the LangGraph handler records each model call, and that I add the price of each model in the Langfuse settings. But my code calls OpenRouter with the OpenAI client, not through LangChain, so the handler would not see the model calls. Now the Langfuse version of the OpenAI client records them, and the image call is recorded by hand. For the cost, OpenRouter already returns the real cost of each call, so I send that cost to Langfuse. It is more exact than a price that I type, and it works for the image model too.

### 2026-12-03 — where the trace id goes

Before this change, this spec said that the API sends the trace id in an HTTP header named `traceparent`. When I built it, I found that the MCP SDK already sends `traceparent` inside each tool call, in the `_meta` field of the request, and the MCP server reads it there. It is the same OpenTelemetry standard, so I use it and do not add a header.

## Not in this step

- No checks and no judge yet.
- No rule yet for when Langfuse is down.

These come in later steps.

## After I build it

Built on 2026-12-04.

- Each message is now one trace on Langfuse, with the chat's session id. The model calls, the tool calls, and the MCP server's own steps are all inside it. The reply row keeps the trace id, and the Session trace screen reads the steps back.
- The cost on Langfuse matched OpenRouter and the cost in the chat response.
- The graph is on each trace, in the Graph tab. It took a few tries to look right:
  - The model calls were not inside their node, because the Langfuse handler ran on another thread. Now it runs inside the node.
  - FastAPI made its own traces, so I turned them off.
  - The routers had no name. Now they have one, such as "route by kind".
  - Opening an old chat made empty traces. Now that read is not traced.
  - The recipe agent was one box with no loop. I moved its nodes into the main graph and named it "orchestrator", so Langfuse draws the loop in the right order (spec 009, Changes).
- The trace showed that "read the message" sometimes reasons for a long time, which makes the message slow. This is one reason for spec 015.
- New tests check one trace for each message, the trace id on the reply row, what the screen reads, that the screen never gets the text sent to the model, and that an old chat makes no trace.
