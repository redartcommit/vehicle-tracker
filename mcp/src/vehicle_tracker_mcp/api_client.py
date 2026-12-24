"""Calls the tracker API as the signed-in person."""
import os
from contextvars import ContextVar

import httpx2
from mcp.server.mcpserver.exceptions import ToolError

API_URL = os.environ["API_URL"].rstrip("/")

ERROR_MESSAGES = {
    401: "The tracker API didn't accept this sign-in. Reconnect the connector to sign in again.",
    403: "That vehicle doesn't belong to the signed-in account.",
    404: "Nothing found for that vehicle: no readings yet, or no trips in the last 24 hours.",
    422: "That request wasn't valid. For usage, ask for between 1 and 90 days.",
}

# remote_app.py sets this for each request. Passing it on lets the API decide what this person may see.
caller_token: ContextVar[str | None] = ContextVar("caller_token", default=None)

# Shared by every tool call, because setting up a new secure client each time is slow.
http_client = httpx2.AsyncClient(timeout=10.0)


async def call_api(path: str, method: str = "GET") -> dict:
    token = caller_token.get()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        response = await http_client.request(method, API_URL + path, headers=headers)
        response.raise_for_status()
    except httpx2.HTTPStatusError as error:
        status_code = error.response.status_code
        raise ToolError(ERROR_MESSAGES.get(status_code, f"API returned {status_code}.")) from error
    except httpx2.RequestError as error:
        raise ToolError(f"Couldn't reach the tracker API: {error}") from error
    return response.json()["data"]
