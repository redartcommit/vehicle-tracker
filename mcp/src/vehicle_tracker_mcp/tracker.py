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

# The signed-in person's access token for the request being handled. remote_app.py sets it after checking it,
# and every API call passes it on, so the API applies that person's access: owners see their cars, admins see all.
caller_token: ContextVar[str | None] = ContextVar("caller_token", default=None)

ERROR_MESSAGES = {
    401: "The tracker API didn't accept this sign-in. Reconnect the connector to sign in again.",
    403: "That vehicle doesn't belong to the signed-in account.",
    404: "Nothing found for that vehicle: no readings yet, or no trips in the last 24 hours.",
    422: "That request wasn't valid. For usage, ask for between 1 and 90 days.",
}


def auth_headers() -> dict:
    token = caller_token.get()
    return {"Authorization": f"Bearer {token}"} if token else {}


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
            # No answer at all: DNS, timeout or a dropped connection.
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


def format_tracker(d: dict) -> str:
    """Whether the tracker itself is online, and its own battery. Empty when neither is known."""
    tracker, volts = d.get("tracker") or {}, d.get("trackerBatteryVolts")
    lines = []
    if tracker.get("online") is not None:
        lines.append(f"Tracker: {'online' if tracker['online'] else 'offline'} since {tracker['since']}")
    if volts is not None:
        lines.append(f"Tracker battery: {volts} V")
    if d.get("carLink") is False:
        lines.append("Car link: the tracker can't reach the car's OBD adapter")    
    return "".join("\n" + line for line in lines)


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
        f"Fuel: {show(d['fuelPercent'], '%')}{as_of(d, 'fuelPercent')}\n"
        f"Battery: {show(d['batteryVolts'], ' V')}{as_of(d, 'batteryVolts')}\n"
        f"Odometer: {show(d['odometerMiles'], ' mi')}{as_of(d, 'odometerMiles')}\n"
        f"Fault codes: {faults}{format_tracker(d)}"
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


def minutes(m: int) -> str:
    """Minutes as hours and minutes once there's an hour or more."""
    return f"{m // 60} hr {m % 60} min" if m >= 60 else f"{m} min"


def format_usage(body: dict) -> str:
    """Turn the usage response into readable text."""
    d, u = body["data"], body["data"]["usage"]
    if not u["trips"]:
        return f"{d['id']} wasn't driven in the last {d['days']} days."
    idle_share = "" if u["idlePercent"] is None else f" ({u['idlePercent']}% of engine-on time)"
    return (
        f"Usage for {d['id']}, last {d['days']} days (today included)\n"
        f"Trips: {u['trips']}\n"
        f"Distance: {u['distanceMiles']} mi\n"
        f"Driving time: {minutes(u['drivingMinutes'])}\n"
        f"Idle time: {minutes(u['idleMinutes'])}{idle_share}\n"
        f"Fuel used: {show(u['fuelUsedGallons'], ' gal')}\n"
        f"Fuel burned while idling: {show(u['idleFuelGallons'], ' gal')}\n"
        f"Fuel economy: {show(u['averageMpg'], ' mpg')}"
    )


def format_dashboard_link(body: dict) -> str:
    """Build the dashboard link. Everything after the # stays in the browser and is never sent to a server."""
    d = body["data"]
    details = urlencode({"api": API_URL, "v": d["id"], "t": d["ticket"]})
    return (
        f"Live dashboard for {d['id']}: {DASHBOARD_URL}/#{details}\n"
        f"The link works until {d['expiresAt']}."
    )


def as_of(d: dict, stat: str) -> str:
    """When a value is older than the reading itself, say when it was measured."""
    measured = d.get("statTimes", {}).get(stat)
    return f" (last known, measured {measured})" if measured and measured != d["time"] else ""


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


@mcp.tool()
async def get_vehicle_usage(vehicle_id: str, days: int = 7) -> str:
    """Get how much a vehicle was used over the last few days: trips, distance, driving time,
    idle time (engine running but not moving), fuel used, fuel burned while idling and fuel economy.
    Use this for questions about a week or a month, like "how much did it idle this week?"

    Args:
        vehicle_id: The vehicle's ID from list_vehicles, for example "my-car".
        days: How many days to cover, counting today. 7 by default, 90 at most.
    """
    body = await make_api_request(f"/vehicles/{vehicle_id}/usage?days={days}")
    return format_usage(body)