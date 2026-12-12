# Specs

These specs build TastyAI step by step. I build them in this order. Each spec is one small step that I can build and check before the next one.

| Spec | Step | Flyway file |
|---|---|---|
| 001 | Docker, Postgres, and Flyway | V1 recipes |
| 002 | Clean recipes | V1_1 recipe notes |
| 003 | Load and embed the recipes | V2 load state |
| 004 | Search by meaning | |
| 005 | Recipe tools (MCP server) | |
| 006 | The chat API and the graph | V3 chat tables |
| 007 | Reading the message | V3_1 session rules for always |
| 008 | Diets | |
| 009 | The search, the recipe agent, and the estimates | V4 estimates |
| 010 | Language and translation | V5 translations |
| 011 | The four screens | |
| 012 | Memory | V6 memory |
| 013 | The picture of the dish | V7 pictures |
| 014 | Traces | |
| 015 | When things fail, and speed | |
| 016 | Checks | |
| 017 | The regression run | |

## How to read a spec

- **Status** says if the step is ready to build, or built.
- **Why this step exists** links the step to the exam.
- **Done when** is the list I check after I build the step.
- **Decisions** says what I chose and why.
- **Changes** has a dated note when I changed a decision that I had already written. This shows how the specs changed while I built.
- **After I build it** is empty until I build the step. Then I write what really happened: the numbers, the cost, and what surprised me.

