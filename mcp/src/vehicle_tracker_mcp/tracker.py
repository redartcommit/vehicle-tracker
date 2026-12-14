from contextvars import ContextVar
from typing import Any

import httpx2
import os

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from urllib.parse import urlencode

DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "http://localhost:8000").rstrip("/")

# Initialize MCPServer
mcp = MCPServer("vehicle-tracker-mcp", description="Query a DIY vehicle tracker: live location, vehicle status (fuel, battery, odometer), recent trips and engine fault codes")


# Constants
API_URL = os.environ["API_URL"].rstrip("/")
READ_KEY = os.environ.get("READ_KEY")   # only for running this file locally over stdio; the hosted server has none

# The signed-in person's access token for the request being handled. remote_app.py sets it after checking it,
# and every API call passes it on, so the API applies that person's access: owners see their cars, admins see all.
caller_token: ContextVar[str | None] = ContextVar("caller_token", default=None)

ERROR_MESSAGES = {
    401: "The tracker API didn't accept this sign-in. Reconnect the connector to sign in again.",
    403: "That vehicle doesn't belong to the signed-in account.",
    404: "Nothing found for that vehicle: no readings yet, or no trips in the last 24 hours.",
}


def auth_headers() -> dict:
    token = caller_token.get()
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {"X-Api-Key": READ_KEY} if READ_KEY else {}


async def make_api_request(path: str, method: str = "GET") -> Any:
    """Call a path on the tracker API as the signed-in person."""
    url = f"{API_URL}/{path.lstrip('/')}"
    headers = auth_headers()
    async with httpx2.AsyncClient() as client:
        try:
            response = await client.request(method, url, headers=headers, timeout=10.0)
            response.raise_for_status()
            return response.json()
        except httpx2.HTTPStatusError as e:
            # The API answered with an error status (401, 404, 503...).
            status = e.response.status_code
            raise ToolError(ERROR_MESSAGES.get(status, f"API returned {status}.")) from e
        except httpx2.RequestError as e:
            # The API answered with an error status (401, 404, 503...).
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

def format_vehicles(body: dict) -> str:
    """Turn the vehicles response into readable text, newest first."""
    vehicles = body["data"]["vehicles"]
    if not vehicles:
        return "No vehicles found."
    lines = [f"{v['id']} (VIN {show(v.get('vin'))}, registered {show(v.get('createdAt'))})" for v in vehicles]
    return "Vehicles, newest registered first:\n" + "\n".join(lines)

def show(value, unit: str = "") -> str:
    """A value with its unit, or 'unknown' when the car didn't report it."""
    return "unknown" if value is None else f"{value}{unit}"


def format_status(body: dict) -> str:
    """Turn the status response into readable text."""
    d = body["data"]
    coolant_f = None if d["coolantC"] is None else round(d["coolantC"] * 9 / 5 + 32)
    faults = ", ".join(d["faultCodes"]) or "none"
    return (
        f"Vehicle: {d['id']} (VIN {show(d['vin'])})\n"
        f"Time: {d['time']}\n"
        f"Location: {d['latitude']}, {d['longitude']} (https://maps.apple.com/?q={d['latitude']},{d['longitude']})\n"
        f"Speed: {show(d['speedMph'], ' mph')}\n"
        f"Engine: {show(d['rpm'], ' rpm')}, coolant {show(coolant_f, ' °F')}\n"
        f"Fuel: {show(d['fuelPercent'], '%')}\n"
        f"Battery: {show(d['batteryVolts'], ' V')}\n"
        f"Odometer: {show(d['odometerMiles'], ' mi')}\n"
        f"Fault codes: {faults}"
    )


def format_trip(body: dict) -> str:
    """Turn the latest-trip response into readable text."""
    t = body["data"]["trip"]
    return (
        f"Latest trip for {body['data']['id']}\n"
        f"From {t['startTime']} to {t['endTime']}\n"
        f"Distance: {t['distanceMiles']} mi in {t['drivingMinutes']} min\n"
        f"Average speed: {t['averageSpeedMph']} mph (max {show(t['maxSpeedMph'], ' mph')})\n"
        f"Fuel used: {show(t['fuelUsedGallons'], ' gal')}\n"
        f"Fuel economy: {show(t['averageMpg'], ' mpg')}"
    )

def format_dashboard_link(body: dict) -> str:
    """Build the dashboard link. Everything after the # stays in the browser and is never sent to a server."""
    d = body["data"]
    details = urlencode({"api": API_URL, "v": d["id"], "t": d["ticket"]})
    return (
        f"Live dashboard for {d['id']}: {DASHBOARD_URL}/#{details}\n"
        f"The link works until {d['expiresAt']}."
    )


@mcp.tool()
async def get_dashboard_link(vehicle_id: str) -> str:
    """Get a link that opens the vehicle's live dashboard in a browser.
    The link is a temporary pass for this one vehicle. Give it to the user exactly as returned.

    Args:
        vehicle_id: The vehicle's ID from list_vehicles, for example "my-car".
    """
    body = await make_api_request(f"/vehicles/{vehicle_id}/dashboard-ticket", method="POST")
    return format_dashboard_link(body)

@mcp.tool()
async def get_vehicle_location(vehicle_id: str) -> str:
    """Get a vehicle's latest GPS location, speed, and the time it was recorded.

    Args:
        vehicle_id: The vehicle's ID from list_vehicles, for example "my-car".
    """
    body = await make_api_request(f"/vehicles/{vehicle_id}/location")
    return format_location(body)

@mcp.tool()
async def get_vehicle_faults(vehicle_id: str) -> str:
    """Get a vehicle's recent engine fault codes, if any.

    Args:
        vehicle_id: The vehicle's ID from list_vehicles, for example "my-car".
    """
    body = await make_api_request(f"/vehicles/{vehicle_id}/faults")
    return format_faults(body)

@mcp.tool()
async def list_vehicles() -> str:
    """List the vehicles the signed-in person can see, newest first, with each one's VIN and when it was registered.
    Use this to find a vehicle ID for the other tools when one isn't already provided."""
    body = await make_api_request("/vehicles")
    return format_vehicles(body)


@mcp.tool()
async def get_vehicle_status(vehicle_id: str) -> str:
    """Get a vehicle's latest full status: fuel level, battery voltage, odometer,
    engine RPM, coolant temperature, speed, VIN and any fault codes.

    Args:
        vehicle_id: The vehicle's ID from list_vehicles, for example "my-car".
    """
    body = await make_api_request(f"/vehicles/{vehicle_id}/status")
    return format_status(body)


@mcp.tool()
async def get_latest_trip(vehicle_id: str) -> str:
    """Get a summary of a vehicle's most recent trip in the last 24 hours:
    distance, driving time, average and top speed, fuel used and fuel economy.

    Args:
        vehicle_id: The vehicle's ID from list_vehicles, for example "my-car".
    """
    body = await make_api_request(f"/vehicles/{vehicle_id}/trips/latest")
    return format_trip(body)



if __name__ == "__main__":
    mcp.run(transport="stdio")