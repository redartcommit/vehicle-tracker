"""Estimates the mileage of vehicles that don't report their own, which is common before the 2021 model year.

An admin enters the number on the dash once. Each new reading then adds the GPS distance since the one before it.
"""
from .readings import Measurement, Reading
from .trips import hours_between, miles_between
from .usage import IDLE_SPEED_MPH

MAX_MILEAGE = 600_000
PARKED_DRIFT_MILES = 0.25   # GPS wanders while parked; farther than this, the car really moved
FASTEST_BELIEVABLE_MPH = 150   # a faster hop is a bad GPS fix


def miles_driven(start: Reading, end: Reading) -> float:
    miles, hours = miles_between(start, end), hours_between(start, end)
    if hours <= 0 or miles / hours > FASTEST_BELIEVABLE_MPH:
        return 0
    was_moving = max(start.speed_mph or 0, end.speed_mph or 0) > IDLE_SPEED_MPH
    return miles if was_moving or miles > PARKED_DRIFT_MILES else 0


def newest_mileage(reading: Reading | None, known_mileage: Measurement | None) -> Measurement | None:
    """The reading's estimate, or the mileage on the vehicle's row if that was set after it."""
    estimate = reading.mileage_estimate() if reading else None
    if estimate is None or (known_mileage and known_mileage.time > reading.ts):
        return known_mileage
    return estimate


def estimate_odometer(reading: Reading, previous: Reading | None, known_mileage: Measurement | None) -> float | None:
    """None until an admin has entered the mileage."""
    start = newest_mileage(previous, known_mileage)
    if start is None:
        return None
    was_just_entered = start is known_mileage
    return start.value if was_just_entered else round(start.value + miles_driven(previous, reading), 5)
