"""The tools Claude can use. Each one asks the tracker API and answers in plain text."""
from typing import Annotated

from mcp.server import MCPServer
from pydantic import Field

from .api_client import call_api
from .formatting import (
    format_dashboard_link, format_faults, format_location, format_status, format_trip, format_usage, format_vehicles,
)

mcp = MCPServer("vehicle-tracker-mcp", description="Query a DIY vehicle tracker: live location, vehicle status (fuel, battery, odometer), recent trips and engine fault codes")

VehicleId = Annotated[str, Field(description='The vehicle\'s ID from list_vehicles, for example "my-car".')]
Days = Annotated[int, Field(description="How many days to cover, counting today. 7 by default, 90 at most.")]


@mcp.tool()
async def list_vehicles() -> str:
    """List the vehicles the signed-in person can see, newest first, with each one's VIN and when it was registered.
    Use this to find a vehicle ID for the other tools when one isn't already provided."""
    answer = await call_api("/vehicles")
    return format_vehicles(answer["vehicles"])


@mcp.tool()
async def get_vehicle_status(vehicle_id: VehicleId) -> str:
    """Get a vehicle's latest full status: fuel level, battery voltage, odometer,
    engine RPM, coolant temperature, speed, VIN and any fault codes."""
    return format_status(await call_api(f"/vehicles/{vehicle_id}/status"))


@mcp.tool()
async def get_vehicle_location(vehicle_id: VehicleId) -> str:
    """Get a vehicle's latest GPS location, speed, and the time it was recorded."""
    answer = await call_api(f"/vehicles/{vehicle_id}/location")
    return format_location(answer["id"], answer["location"])


@mcp.tool()
async def get_vehicle_faults(vehicle_id: VehicleId) -> str:
    """Get a vehicle's recent engine fault codes, if any."""
    answer = await call_api(f"/vehicles/{vehicle_id}/faults")
    return format_faults(answer["faults"])


@mcp.tool()
async def get_latest_trip(vehicle_id: VehicleId) -> str:
    """Get a summary of a vehicle's most recent trip in the last 24 hours:
    distance, driving time, average and top speed, fuel used and fuel economy."""
    answer = await call_api(f"/vehicles/{vehicle_id}/trips/latest")
    return format_trip(answer["id"], answer["trip"])


@mcp.tool()
async def get_vehicle_usage(vehicle_id: VehicleId, days: Days = 7) -> str:
    """Get how much a vehicle was used over the last few days: trips, distance, driving time,
    idle time (engine running but not moving), fuel used, fuel burned while idling and fuel economy.
    Use this for questions about a week or a month, like "how much did it idle this week?"
    """
    answer = await call_api(f"/vehicles/{vehicle_id}/usage?days={days}")
    return format_usage(answer["id"], answer["days"], answer["usage"])


@mcp.tool()
async def get_dashboard_link(vehicle_id: VehicleId) -> str:
    """Get a link that opens the vehicle's live dashboard in a browser.
    The link is a temporary pass for this one vehicle. Give it to the user exactly as returned."""
    answer = await call_api(f"/vehicles/{vehicle_id}/dashboard-ticket", method="POST")
    return format_dashboard_link(answer["id"], answer["ticket"], answer["expiresAt"])
