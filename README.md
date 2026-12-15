# TastyAI

A chat assistant that helps a person choose a meal from the RecipeNLG recipes. The person writes in their own language, gets a few suggestions, can compare them or ask for changes, and picks one. Then they get the full recipe in their language, with an estimate of time and nutrition and a picture of the dish.

[![Demo video (10 min): click to watch](docs/demo-video.jpg)](https://drive.google.com/file/d/1xNM0TNUgAwq5bV8sTQNTPCIOLfPY9AmF/view?usp=sharing)

## Where to start

- **[Demo video](https://drive.google.com/file/d/1xNM0TNUgAwq5bV8sTQNTPCIOLfPY9AmF/view?usp=sharing) (10 min):** the architecture, a live session in Portuguese and English, the traces and scores on Langfuse, and the main code.
- **[Architecture](docs/architecture.md):** the agentic architecture, memory, the design decisions and what I did not choose, observability and evaluation, the models, how I worked, and the challenges.
- **[Specs](specs/README.md):** the 17 steps I used to build the app, in order. Each spec has dated "Changes" notes and an "After I build it" section, so it shows how the plan changed while I built.

## The code

| Folder | What it is |
|---|---|
| [`api/`](api/) | The chat API: FastAPI, the LangGraph orchestrator, the recipe agent, memory, and the checks and judge |
| [`mcp/`](mcp/) | The MCP server with the recipe tools |
| [`common/`](common/) | Code shared by the loader, the MCP server, and the chat API: the search and the ingredient matching |
| [`loader/`](loader/) | Cleans the dataset and loads the recipes with their embeddings |
| [`react/`](react/) | The screens |
| [`db/migration/`](db/migration/) | The Flyway files that create the tables |
| [`evals/`](evals/) | The regression run: fixed conversations scored by the checks in code and the judge |
