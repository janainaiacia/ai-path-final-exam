"""Spec 005: call the two MCP tools over HTTP, with no agent and no screen.

Usage: .venv/bin/python scripts/check_mcp.py [http://localhost:8000/mcp]
"""

import sys

import anyio
from mcp import Client

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/mcp"


async def main() -> None:
    async with Client(URL) as client:
        tools = (await client.list_tools()).tools
        print("Tools:", ", ".join(tool.name for tool in tools))

        print('\nsearch_recipes("chicken cacciatore", avoid=["onions"], count=3)')
        found = await client.call_tool(
            "search_recipes", {"query": "chicken cacciatore", "avoid": ["onions"], "count": 3}
        )
        summaries = found.structured_content["result"]
        for r in summaries:
            flags = ["named" if r["named"] else "by meaning", "close" if r["close"] else "NOT close"]
            if r["avoided"]:
                flags.append("has avoided: " + ", ".join(r["avoided"]))
            print(f'  [{r["id"]}] {r["title"]}  score={r["score"]}  ({"; ".join(flags)})')

        ids = [r["id"] for r in summaries[:2]] + [999999999]
        print(f"\nget_recipes({ids})  (the last id does not exist)")
        recipes = (await client.call_tool("get_recipes", {"ids": ids})).structured_content["result"]
        for r in recipes:
            print(f'  [{r["id"]}] {r["title"]}: {len(r["ingredients"])} ingredients, '
                  f'{len(r["steps"])} steps, {len(r["notes"])} notes')
            print(f'      first step: {r["steps"][0]}')


anyio.run(main)
