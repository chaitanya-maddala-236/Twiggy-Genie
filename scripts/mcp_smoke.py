from __future__ import annotations

import asyncio
import json
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def result_json(result) -> dict:
    if result.isError:
        message = result.content[0].text if result.content else "Tool call failed"
        raise RuntimeError(message)
    if not result.content or not getattr(result.content[0], "text", None):
        raise RuntimeError("MCP tool returned no JSON content")
    return json.loads(result.content[0].text)


async def main() -> None:
    mcp_url = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000/mcp")
    api_url = mcp_url.rsplit("/mcp", 1)[0]
    response = httpx.post(
        f"{api_url}/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        timeout=20,
    )
    response.raise_for_status()
    token = response.json()["token"]

    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = {tool.name for tool in (await session.list_tools()).tools}
                required = {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "view_cart",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order",
                }
                assert required <= tools, f"Missing MCP tools: {sorted(required - tools)}"

                matches = result_json(await session.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 20}))
                assert matches["restaurants"], "No restaurants returned for Bengaluru"
                restaurant_id = matches["restaurants"][0]["id"]
                menu = result_json(await session.call_tool("get_menu", {"restaurant_id": restaurant_id, "limit": 100}))
                dish = next((item for item in menu["dishes"] if item["eligible_for_profile"] and item["price_rupees"] <= 500), None)
                assert dish, f"No profile-eligible dish available at {restaurant_id}"

                cart = result_json(await session.call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": 1, "max_total": 500}))
                assert cart["items"], "Dish did not appear in cart"
                viewed_cart = result_json(await session.call_tool("view_cart", {}))
                assert viewed_cart["cart_id"] == cart["cart_id"] and viewed_cart["items"], "view_cart did not return the user's active cart"
                preview = result_json(await session.call_tool("preview_order", {}))
                confirmation_id = preview.get("confirmation_id")
                assert confirmation_id, "Preview did not return a confirmation ID"

                order = result_json(await session.call_tool("place_order", {"confirmation_id": confirmation_id}))
                order_id = order.get("order_id")
                assert order_id and order["status"] == "PLACED", "Order placement failed"
                tracked = result_json(await session.call_tool("track_order", {"order_id": order_id}))
                assert tracked["order_id"] == order_id, "Tracking returned the wrong order"
                cancelled = result_json(await session.call_tool("cancel_order", {"order_id": order_id}))
                assert cancelled["status"] == "CANCELLED", "Order cancellation failed"

                print("MCP tools", ", ".join(sorted(required)))
                print(f"E2E passed: {restaurant_id} / {dish['name']} / {order_id} / final status {cancelled['status']}")


if __name__ == "__main__":
    asyncio.run(main())
