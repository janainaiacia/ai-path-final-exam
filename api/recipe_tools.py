"""The two recipe tools from spec 005, called over HTTP on the MCP server."""

from typing import Protocol

from mcp import Client


class ToolError(Exception):
    pass


class RecipeTools(Protocol):
    async def search(
        self, query: str, count: int, leave_out_ids: list[int], must_have: list[str] = (), avoid: list[str] = (),
        title_lookup: bool = True,
    ) -> list[dict]: ...

    async def get(self, ids: list[int]) -> list[dict]: ...


class McpRecipeTools:
    def __init__(self, url: str):
        self._url = url

    async def search(
        self, query: str, count: int, leave_out_ids: list[int], must_have: list[str] = (), avoid: list[str] = (),
        title_lookup: bool = True,
    ) -> list[dict]:
        return await self._call(
            "search_recipes",
            {"query": query, "count": count, "leave_out_ids": leave_out_ids,
             "must_have": list(must_have), "avoid": list(avoid), "title_lookup": title_lookup},
        )

    async def get(self, ids: list[int]) -> list[dict]:
        return await self._call("get_recipes", {"ids": ids})

    async def _call(self, tool: str, arguments: dict) -> list[dict]:
        async with Client(self._url) as client:
            result = await client.call_tool(tool, arguments)
        if result.is_error:
            raise ToolError(f"{tool} failed: {result.content}")
        return result.structured_content["result"]
