from __future__ import annotations

import asyncio
import os
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    mcp_url = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000/mcp")
    api_url = mcp_url.rsplit("/mcp", 1)[0]
    response = httpx.post(
        f"{api_url}/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        timeout=10,
    )
    response.raise_for_status()
    token = response.json()["token"]
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                print("MCP tools", ", ".join(tool.name for tool in tools.tools))
                result = await session.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 2})
                print("search_restaurants result content blocks", len(result.content))
                print("First response block", result.content[0].text[:350] if result.content else "<empty>")


if __name__ == "__main__":
    asyncio.run(main())
