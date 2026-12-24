from datetime import timedelta
from math import asin, cos, radians, sin, sqrt

from .models import Reading

MAX_GAP = timedelta(minutes=5)   # a longer pause than this ends the trip


def miles_between(a: Reading, b: Reading) -> float:
    """Straight-line distance between two GPS points (haversine formula)."""
    lat1, lon1, lat2, lon2 = map(radians, [a.lat, a.lon, b.lat, b.lon])
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * asin(sqrt(h))   # 3958.8 = Earth's radius in miles


def latest_trip(readings: list[Reading]) -> dict | None:
    """Summarize the most recent trip in a list of readings (oldest first)."""
    driving = [r for r in readings if r.rpm]   # engine running
    if not driving:
        return None

    # Walk backward from the newest reading until there's a gap
    first = len(driving) - 1
    while first > 0 and driving[first].ts - driving[first - 1].ts <= MAX_GAP:
        first -= 1
    trip = driving[first:]
    pairs = list(zip(trip, trip[1:]))   # each reading with the next one

    start, end = trip[0], trip[-1]
    # Prefer the car's odometer; fall back to adding up GPS hops while moving
    if start.odometer_mi is not None and end.odometer_mi is not None:
        distance = end.odometer_mi - start.odometer_mi
    else:
        distance = sum(miles_between(a, b) for a, b in pairs if b.speed_mph)

    hours = (end.ts - start.ts).total_seconds() / 3600
    speeds = [r.speed_mph for r in trip if r.speed_mph is not None]
    # Fuel used: each reading's rate times the time until the next reading
    gallons = sum(a.fuel_rate_gph * (b.ts - a.ts).total_seconds() / 3600
                  for a, b in pairs if a.fuel_rate_gph is not None)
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
