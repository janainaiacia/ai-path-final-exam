"""Spec 006: try a conversation in the terminal, against the running API.

Usage:
  .venv/bin/python scripts/chat.py                       # type messages, empty line to stop
  .venv/bin/python scripts/chat.py "message 1" "message 2"
"""

import sys

import httpx

API = "http://localhost:8080"


def show(body: dict) -> None:
    print(f"  kind: {body['kind']}")
    print(f"  reply: {body['reply']}")
    for card in body.get("cards") or []:
        print(f"    {card['position']}. [{card['id']}] {card['title']}")
    if body.get("recipe"):
        recipe = body["recipe"]
        print(f"    recipe: {recipe['title']} ({len(recipe['ingredients'])} ingredients, "
              f"{len(recipe['steps'])} steps, {len(recipe['notes'])} notes)")
    steps = ", ".join(f"{s['name']} ({s['kind']}, {s['latency_ms']} ms, {s['tokens']} tokens)" for s in body["steps"])
    print(f"  steps: {steps}")


def main() -> None:
    with httpx.Client(base_url=API, timeout=120) as client:
        session = client.post("/sessions").json()["id"]
        print(f"session {session}")
        messages = iter(sys.argv[1:]) if len(sys.argv) > 1 else iter(lambda: input("> "), "")
        for message in messages:
            print(f"\n> {message}")
            response = client.post("/chat", json={"session_id": session, "message": message})
            response.raise_for_status()
            show(response.json())


if __name__ == "__main__":
    main()
