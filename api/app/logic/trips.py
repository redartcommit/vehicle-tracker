"""Works out a vehicle's latest trip from its readings."""
from datetime import timedelta
from math import asin, cos, radians, sin, sqrt

from .readings import Reading

MAX_READING_GAP = timedelta(minutes=5)   # a longer pause than this ends the trip
EARTH_RADIUS_MILES = 3958.8


def miles_between(start: Reading, end: Reading) -> float:
    """Straight-line distance between two GPS points (haversine formula)."""
    start_lat, start_lon, end_lat, end_lon = map(radians, [start.lat, start.lon, end.lat, end.lon])
    haversine = (sin((end_lat - start_lat) / 2) ** 2
                 + cos(start_lat) * cos(end_lat) * sin((end_lon - start_lon) / 2) ** 2)
    return EARTH_RADIUS_MILES * 2 * asin(sqrt(haversine))


def hours_between(start: Reading, end: Reading) -> float:
    return (end.ts - start.ts).total_seconds() / 3600


def latest_trip_readings(readings: list[Reading]) -> list[Reading]:
    """The engine-on readings since the last long gap. Expects readings oldest first."""
    engine_on = [reading for reading in readings if reading.rpm]
    first = len(engine_on) - 1
    while first > 0 and engine_on[first].ts - engine_on[first - 1].ts <= MAX_READING_GAP:
        first -= 1
    return engine_on[max(first, 0):]


def summarize_latest_trip(readings: list[Reading]) -> dict | None:
    """The most recent trip in a list of readings, oldest first. None if the engine never ran."""
    trip = latest_trip_readings(readings)
    if not trip:
        return None
    start, end = trip[0], trip[-1]
    neighbors = list(zip(trip, trip[1:]))

    # The car's odometer is best. Without it, add up the GPS hops made while moving.
    if start.odometer_mi is not None and end.odometer_mi is not None:
        distance = end.odometer_mi - start.odometer_mi
    else:
        distance = sum(miles_between(current, following) for current, following in neighbors if following.speed_mph)

    hours = hours_between(start, end)
    speeds = [reading.speed_mph for reading in trip if reading.speed_mph is not None]
    gallons = sum(current.fuel_rate_gph * hours_between(current, following)
                  for current, following in neighbors if current.fuel_rate_gph is not None)
    return {
        "startTime": start.ts.isoformat(),
        "endTime": end.ts.isoformat(),
        "distanceMiles": round(distance, 1),
        "drivingMinutes": round(hours * 60),
        "averageSpeedMph": round(distance / hours, 1) if hours > 0 else 0,
        "maxSpeedMph": max(speeds) if speeds else None,
        "fuelUsedGallons": round(gallons, 2) if gallons > 0 else None,
        "averageMpg": round(distance / gallons, 1) if gallons > 0 else None,
    }
