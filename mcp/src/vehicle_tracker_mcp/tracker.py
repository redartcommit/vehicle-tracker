from typing import Any

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import os

# Initialize MCPServer
mcp = MCPServer("vehicle-tracker-mcp", description="Query a DIY vehicle tracker: live location, vehicle status (fuel, battery, odometer), recent trips and engine fault codes")


# Constants
API_URL = os.environ["API_URL"].rstrip("/")
READ_KEY = os.environ["READ_KEY"]
KEY_HEADER = "X-Api-Key"  

ERROR_MESSAGES = {
    401: "Read key rejected. Check READ_KEY.",
    404: "Nothing found for that vehicle: no readings yet, or no trips in the last 24 hours.",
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
    """Turn the vehicles response into readable text."""
    vehicles = body["data"]["vehicles"]
    if not vehicles:
        return "No vehicles found."
    return "Available vehicles:\n" + "\n".join(vehicles)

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

@mcp.tool()
async def list_vehicles() -> str:
    """List the IDs of every vehicle registered with the tracking service.
Use this to find a vehicle ID for the location and fault tools when one isn't already provided."""
    body = await make_api_request("/vehicles")
    return format_vehicles(body)


@mcp.tool()
async def get_vehicle_status(device_id: str) -> str:
    """Get a vehicle's latest full status: fuel level, battery voltage, odometer,
    engine RPM, coolant temperature, speed, VIN and any fault codes.

    Args:
        device_id: The vehicle's ID, for example "car1".
    """
    body = await make_api_request(f"/vehicles/{device_id}/status")
    return format_status(body)


@mcp.tool()
async def get_latest_trip(device_id: str) -> str:
    """Get a summary of a vehicle's most recent trip in the last 24 hours:
    distance, driving time, average and top speed, fuel used and fuel economy.

    Args:
        device_id: The vehicle's ID, for example "car1".
    """
    body = await make_api_request(f"/vehicles/{device_id}/trips/latest")
    return format_trip(body)



if __name__ == "__main__":
    mcp.run(transport="stdio")