from typing import Any

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import os

# Initialize MCPServer
mcp = MCPServer("vehicle-tracker-mcp", description="Query a DIY vehicle tracker's live location and engine fault codes")


# Constants
API_URL = os.environ["API_URL"].rstrip("/")
READ_KEY = os.environ.get("READ_KEY")
KEY_HEADER = "X-Api-Key"  

ERROR_MESSAGES = {
    401: "Read key rejected. Check READ_KEY.",
    404: "No readings found for that vehicle.",
    503: "Read key isn't configured on the server.",
}


async def make_api_request(path: str) -> Any:
    """GET a path on the tracker API with the read key."""
    url = f"{API_URL}/{path.lstrip('/')}"
    headers = {KEY_HEADER: READ_KEY}
    async with httpx2.AsyncClient() as client:
        try:
            response = await client.get(url, headers=headers, timeout=10.0)
            response.raise_for_status()
            return response.json()
        except httpx2.HTTPStatusError as e:
            """Requests gets rejected by API"""
            status = e.response.status_code
            raise ToolError(ERROR_MESSAGES.get(status, f"API returned {status}.")) from e
        except httpx2.RequestError as e:
            """Requests fails to reach  API"""
            raise ToolError(f"Couldn't reach the tracker API: {e}") from e

        
def format_location(body: dict) -> str:
    """Turn the location response into readable text."""
    data = body["data"]
    loc = data["location"]
    speed = loc.get("speedMph")
    return (
        f"Vehicle: {data['id']}\n"
        f"Time: {loc['time']}\n"
        f"Location: {loc['latitude']}, {loc['longitude']}\n"
        f"Speed: {speed if speed is not None else 'unknown'} mph"
    )


def format_faults(body: dict) -> str:
    """Turn the faults response into readable text."""
    readings = body["data"]["faults"]
    if not readings:
        return "No fault codes reported."
    lines = [f"{r['time']}: {', '.join(r['codes'])}" for r in readings]
    return "Recent fault codes:\n" + "\n".join(lines)

@mcp.tool()
async def get_vehicle_location(device_id: str) -> str:
    """Get a vehicle's latest GPS location, speed, and the time it was recorded.

    Args:
        device_id: The vehicle's ID, for example "car1".
    """
    body = await make_api_request(f"/vehicles/{device_id}/location")
    return format_location(body)

@mcp.tool()
async def get_vehicle_faults(device_id: str) -> str:
    """Get a vehicle's recent engine fault codes, if any.

    Args:
        device_id: The vehicle's ID, for example "car1".
    """
    body = await make_api_request(f"/vehicles/{device_id}/faults")
    return format_faults(body)


if __name__ == "__main__":
    mcp.run(transport="stdio")