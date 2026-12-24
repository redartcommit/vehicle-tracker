"""How much a vehicle was used: driving time, idle time, distance and fuel, one UTC day at a time.

The nightly rollup adds up each finished day once and stores the totals on the vehicle's row, so asking for a week
reads that one row instead of a week of readings. Only today is worked out on request.
"""
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone

from .readings import Reading
from .trips import MAX_READING_GAP, hours_between, miles_between

IDLE_SPEED_MPH = 1.0   # engine running at or under this speed counts as idling
DAYS_KEPT = 90         # a vehicle's row has a size limit and is read on every request, so it stays small


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def day_totals(readings: list[Reading], day: date) -> dict:
    """Add up one day. Readings are oldest first and may run a little past both ends of it.

    What the car was doing at one reading is assumed to last until the following one. That stretch belongs to the day
    it starts in, so a drive across midnight is split between the two days.
    """
    day_start, day_end = day_bounds(day)
    trips, in_trip = 0, False
    driving_hours = idle_hours = distance = fuel = idle_fuel = fuel_hours = 0.0
    for current, following in zip(readings, readings[1:]):
        engine_off = not current.rpm
        if engine_off or following.ts - current.ts > MAX_READING_GAP:
            in_trip = False
            continue
        trip_started, in_trip = not in_trip, True
        if not day_start <= current.ts < day_end:   # only here to show whether a trip was already under way
            continue
        trips += trip_started

        hours = hours_between(current, following)
        moving = (current.speed_mph or 0) > IDLE_SPEED_MPH
        if moving:
            driving_hours += hours
        else:
            idle_hours += hours

        if current.fuel_rate_gph is not None:
            gallons = current.fuel_rate_gph * hours
            fuel_hours += hours
            fuel += gallons
            idle_fuel += 0 if moving else gallons

        # The car's odometer is best. Without it, use the GPS hop.
        if current.odometer_mi is not None and following.odometer_mi is not None:
            distance += max(0.0, following.odometer_mi - current.odometer_mi)
        elif moving:
            distance += miles_between(current, following)
    return {
        "trips": trips,
        "driving_hours": round(driving_hours, 4),
        "idle_hours": round(idle_hours, 4),
        "distance_miles": round(distance, 2),
        "fuel_gallons": round(fuel, 3),
        "idle_fuel_gallons": round(idle_fuel, 3),
        "fuel_hours": round(fuel_hours, 4),
    }


def summarize_days(days: Iterable[dict]) -> dict:
    """Several days' totals added together, in the shape the API returns."""
    days = list(days)

    def total(field: str) -> float:
        return sum(day.get(field, 0) for day in days)

    driving_hours, idle_hours = total("driving_hours"), total("idle_hours")
    engine_hours = driving_hours + idle_hours
    distance, fuel = total("distance_miles"), total("fuel_gallons")
    car_reports_fuel = total("fuel_hours") > 0
    return {
        "trips": int(total("trips")),
        "distanceMiles": round(distance, 1),
        "drivingMinutes": round(driving_hours * 60),
        "idleMinutes": round(idle_hours * 60),
        "idlePercent": round(idle_hours / engine_hours * 100) if engine_hours > 0 else None,
        "fuelUsedGallons": round(fuel, 2) if car_reports_fuel else None,
        "idleFuelGallons": round(total("idle_fuel_gallons"), 2) if car_reports_fuel else None,
        "averageMpg": round(distance / fuel, 1) if fuel > 0 else None,
    }
