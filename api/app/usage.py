"""How much a vehicle was used: driving time, idle time, distance and fuel, one day at a time.

A day's totals are worked out from its readings once, by the nightly rollup (rollup.py), and stored on the vehicle's row
as a JSON object: {"2026-12-14": {...}, "2026-12-15": {...}}. Asking for a week then reads that one row instead of a week of readings.
Only today, which isn't over yet, is worked out on request. Days are UTC days.
"""
from datetime import date, datetime, time, timedelta, timezone

from .models import Reading
from .store import store
from .trips import MAX_GAP, miles_between

IDLE_MPH = 1.0   # engine running at or under this speed counts as idling
KEEP_DAYS = 90   # days of totals kept on each vehicle's row. A row has a size limit, and it's read on every request, so it stays small


def day_totals(readings: list[Reading], start: datetime, end: datetime) -> dict:
    """Add up what happened between start and end. Readings are oldest first and may run a little past both ends.

    Works on pairs of neighbors: what the car was doing at one reading is assumed to last until the next one.
    A pair belongs to the day its first reading falls in, so a drive across midnight is split between the two days.
    """
    trips, in_trip = 0, False
    driving = idle = distance = fuel = idle_fuel = fuel_hours = 0.0
    for a, b in zip(readings, readings[1:]):
        gap = b.ts - a.ts
        if not a.rpm or gap > MAX_GAP:   # engine off, or a hole in the data: nothing to count, and the trip is over
            in_trip = False
            continue
        started, in_trip = not in_trip, True
        if not start <= a.ts < end:      # the minutes either side only tell us whether a trip was already under way
            continue
        trips += started
        hours = gap.total_seconds() / 3600
        moving = (a.speed_mph or 0) > IDLE_MPH
        if moving:
            driving += hours
        else:
            idle += hours
        if a.fuel_rate_gph is not None:
            fuel_hours += hours
            fuel += a.fuel_rate_gph * hours
            idle_fuel += 0 if moving else a.fuel_rate_gph * hours
        # Prefer the car's odometer; fall back to the GPS hop while moving
        if a.odometer_mi is not None and b.odometer_mi is not None:
            distance += max(0.0, b.odometer_mi - a.odometer_mi)
        elif moving:
            distance += miles_between(a, b)
    return {"trips": trips, "driving_hours": round(driving, 4), "idle_hours": round(idle, 4), "distance_miles": round(distance, 2),
            "fuel_gallons": round(fuel, 3), "idle_fuel_gallons": round(idle_fuel, 3), "fuel_hours": round(fuel_hours, 4)}


def totals_for(vehicle_id: str, day: date) -> dict:
    """One vehicle's totals for one UTC day, straight from its readings."""
    start = datetime.combine(day, time.min, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return day_totals(store.readings(vehicle_id, start - MAX_GAP, end + MAX_GAP), start, end)


def summarize(days) -> dict:
    """Several days' totals added together, in the shape the API returns."""
    days = list(days)
    total = lambda key: sum(d.get(key, 0) for d in days)
    driving, idle, distance, fuel = total("driving_hours"), total("idle_hours"), total("distance_miles"), total("fuel_gallons")
    has_fuel = total("fuel_hours") > 0   # did the car report a fuel rate at all?
    return {
        "trips": int(total("trips")),
        "distanceMiles": round(distance, 1),
        "drivingMinutes": round(driving * 60),
        "idleMinutes": round(idle * 60),
        "idlePercent": round(idle / (driving + idle) * 100) if driving + idle > 0 else None,   # share of engine-on time spent not moving
        "fuelUsedGallons": round(fuel, 2) if has_fuel else None,
        "idleFuelGallons": round(total("idle_fuel_gallons"), 2) if has_fuel else None,
        "averageMpg": round(distance / fuel, 1) if fuel > 0 else None,
    }
