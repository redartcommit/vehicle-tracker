"""Turns the API's answers into plain text for Claude to read."""
import os
from urllib.parse import urlencode

from .api_client import API_URL

DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "http://localhost:8000").rstrip("/")


def show(value, unit: str = "") -> str:
    return "unknown" if value is None else f"{value}{unit}"


def show_minutes(minutes: int) -> str:
    return f"{minutes // 60} hr {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def show_remembered(status: dict, field: str, unit: str) -> str:
    """A value the car may have stopped reporting. An old one says when it was measured."""
    measured_at = status.get("statTimes", {}).get(field)
    is_old = measured_at and measured_at != status["time"]
    return show(status[field], unit) + (f" (last known, measured {measured_at})" if is_old else "")


def show_odometer(status: dict) -> str:
    if status.get("odometerIsEstimated"):
        return show(status["odometerMiles"], " mi") + " (estimated from GPS, because this car doesn't report its own)"
    return show_remembered(status, "odometerMiles", " mi")


def format_vehicles(vehicles: list[dict]) -> str:
    if not vehicles:
        return "No vehicles found."
    lines = [f"{vehicle['id']} (VIN {show(vehicle.get('vin'))}, registered {show(vehicle.get('createdAt'))})"
             for vehicle in vehicles]
    return "\n".join(["Vehicles, newest registered first:", *lines])


def format_location(vehicle_id: str, location: dict) -> str:
    return "\n".join([
        f"Vehicle: {vehicle_id}",
        f"Time: {location['time']}",
        f"Location: {location['latitude']}, {location['longitude']}",
        f"Speed: {show(location.get('speedMph'))} mph",
    ])


def format_faults(faults: list[dict]) -> str:
    if not faults:
        return "No fault codes reported."
    return "\n".join(["Recent fault codes:", *(f"{fault['time']}: {', '.join(fault['codes'])}" for fault in faults)])


def tracker_lines(status: dict) -> list[str]:
    """What's known about the tracker itself. Older firmware and new trackers leave some of this out."""
    no_tracker_installed = "tracker" in status and status["tracker"] is None
    if no_tracker_installed:
        return ["Tracker: none installed, so these are its last readings"]
    tracker = status.get("tracker") or {}
    battery_volts = status.get("trackerBatteryVolts")
    lines = []
    if tracker.get("online") is not None:
        lines.append(f"Tracker: {'online' if tracker['online'] else 'offline'} since {tracker['since']}")
    if battery_volts is not None:
        lines.append(f"Tracker battery: {battery_volts} V")
    if status.get("carLink") is False:
        lines.append("Car link: the tracker can't reach the car's OBD adapter")
    return lines


def format_status(status: dict) -> str:
    position = f"{status['latitude']},{status['longitude']}"
    coolant_fahrenheit = None if status["coolantC"] is None else round(status["coolantC"] * 9 / 5 + 32)
    return "\n".join([
        f"Vehicle: {status['id']} (VIN {show(status['vin'])})",
        f"Time: {status['time']}",
        f"Location: {status['latitude']}, {status['longitude']} (https://maps.apple.com/?q={position})",
        f"Speed: {show(status['speedMph'], ' mph')}",
        f"Engine: {show(status['rpm'], ' rpm')}, coolant {show(coolant_fahrenheit, ' °F')}",
        f"Fuel: {show_remembered(status, 'fuelPercent', '%')}",
        f"Battery: {show_remembered(status, 'batteryVolts', ' V')}",
        f"Odometer: {show_odometer(status)}",
        f"Fault codes: {', '.join(status['faultCodes']) or 'none'}",
        *tracker_lines(status),
    ])


def format_trip(vehicle_id: str, trip: dict) -> str:
    return "\n".join([
        f"Latest trip for {vehicle_id}",
        f"From {trip['startTime']} to {trip['endTime']}",
        f"Distance: {trip['distanceMiles']} mi in {trip['drivingMinutes']} min",
        f"Average speed: {trip['averageSpeedMph']} mph (max {show(trip['maxSpeedMph'], ' mph')})",
        f"Fuel used: {show(trip['fuelUsedGallons'], ' gal')}",
        f"Fuel economy: {show(trip['averageMpg'], ' mpg')}",
    ])


def format_usage(vehicle_id: str, days: int, usage: dict) -> str:
    if not usage["trips"]:
        return f"{vehicle_id} wasn't driven in the last {days} days."
    idle_share = "" if usage["idlePercent"] is None else f" ({usage['idlePercent']}% of engine-on time)"
    return "\n".join([
        f"Usage for {vehicle_id}, last {days} days (today included)",
        f"Trips: {usage['trips']}",
        f"Distance: {usage['distanceMiles']} mi",
        f"Driving time: {show_minutes(usage['drivingMinutes'])}",
        f"Idle time: {show_minutes(usage['idleMinutes'])}{idle_share}",
        f"Fuel used: {show(usage['fuelUsedGallons'], ' gal')}",
        f"Fuel burned while idling: {show(usage['idleFuelGallons'], ' gal')}",
        f"Fuel economy: {show(usage['averageMpg'], ' mpg')}",
    ])


def format_dashboard_link(vehicle_id: str, ticket: str, expires_at: str) -> str:
    # Everything after the # stays in the browser, so the ticket is never sent to the site's server.
    link_details = urlencode({"api": API_URL, "v": vehicle_id, "t": ticket})
    return f"Live dashboard for {vehicle_id}: {DASHBOARD_URL}/#{link_details}\nThe link works until {expires_at}."
