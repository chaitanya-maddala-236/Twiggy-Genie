"""Synchronous bridge from the first-party agent into its mounted MCP server.

The chat route runs in FastAPI's worker thread. Calls therefore use the official
MCP TypeScript/Python protocol client over an in-process ASGI transport, avoiding
network self-calls while preserving HTTP auth, transport middleware and schemas.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
from contextvars import ContextVar
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .commerce import CommerceError


mcp_bearer_token: ContextVar[str | None] = ContextVar("twiggy_agent_mcp_bearer", default=None)
mcp_call_count: ContextVar[int] = ContextVar("twiggy_agent_mcp_call_count", default=0)


def _decode_result(result: Any) -> dict[str, Any]:
    if result.isError:
        message = result.content[0].text if result.content else "MCP tool failed."
        match = re.search(r"\b([A-Z][A-Z0-9_]+):\s*(.*)", message, re.S)
        if match:
            return {"__mcp_client_error__": match.group(1), "message": match.group(2).strip(), "status_code": 400}
        return {"__mcp_client_error__": "MCP_TOOL_ERROR", "message": message, "status_code": 502}
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    if result.content and getattr(result.content[0], "text", None):
        decoded = json.loads(result.content[0].text)
        if isinstance(decoded, dict):
            return decoded
    return {"__mcp_client_error__": "MCP_RESPONSE_INVALID", "message": "The MCP tool returned an invalid response.", "status_code": 502}


def _unwrap_result(result: dict[str, Any]) -> dict[str, Any]:
    if "__mcp_client_error__" in result:
        raise CommerceError(result["__mcp_client_error__"], result.get("message", "MCP tool failed."), result.get("status_code", 400))
    return result


async def _call_tool_async(name: str, arguments: dict[str, Any], token: str) -> dict[str, Any]:
    # Import lazily to avoid a module cycle while main.py mounts this app.
    from .main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver", headers={"Authorization": f"Bearer {token}"}) as client:
        async with streamable_http_client("http://testserver/mcp", http_client=client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                return _decode_result(result)


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    token = mcp_bearer_token.get()
    if not token:
        raise RuntimeError("An authenticated MCP bearer token is required for first-party protocol calls.")
    mcp_call_count.set(mcp_call_count.get() + 1)

    coroutine = _call_tool_async(name, arguments, token)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _unwrap_result(asyncio.run(coroutine))

    # Keep this bridge safe if a caller is later moved into an async context.
    result: list[dict[str, Any]] = []
    failure: list[BaseException] = []

    def run_in_thread() -> None:
        try:
            result.append(asyncio.run(coroutine))
        except BaseException as error:  # pass the original error to the caller
            failure.append(error)

    thread = threading.Thread(target=run_in_thread, name="twiggy-mcp-client", daemon=True)
    thread.start()
    thread.join()
    if failure:
        raise failure[0]
    return _unwrap_result(result[0])
