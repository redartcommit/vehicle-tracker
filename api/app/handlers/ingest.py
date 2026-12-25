"""Saves each reading. AWS IoT Core runs this for every message on sammy/<tracker>/readings.

A tracker says which vehicle it's in by the VIN it reads from the engine, so this is also where trackers get assigned:
  - same VIN as last time: nothing to do
  - a VIN we know: the tracker moves to that vehicle
  - a VIN we've never seen: a new vehicle is made for it, with no owner yet, so only admins see it
Readings are saved under the vehicle, so a tracker moved to another car never mixes the two cars' data.
"""
import hashlib
import logging

from pydantic import ValidationError

from ..logic.odometer import estimate_odometer
from ..logic.readings import REMEMBERED_FIELDS, Reading
from ..services.database import database, stored_mileage
from ..services.live_updates import send_reading

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def new_vehicle_id(vin: str) -> str:
    """Made from the VIN, so two readings arriving together make the same vehicle, not two. It doesn't reveal the VIN."""
    return "veh-" + hashlib.sha256(vin.encode()).hexdigest()[:8]


def find_or_assign_vehicle(reading: Reading) -> str | None:
    """The vehicle this tracker is in right now. Moves the tracker when the VIN it reports changes."""
    tracker = database.get_tracker(reading.device_id)
    assigned_vehicle_id = tracker.get("vehicle_id")
    if not reading.vin or reading.vin == tracker.get("vin"):
        return assigned_vehicle_id

    vehicle_id = database.find_vehicle_by_vin(reading.vin)
    if not vehicle_id:
        assigned_by_hand = assigned_vehicle_id and not tracker.get("vin")   # that vehicle's VIN wasn't known: this is it
        vehicle_id = assigned_vehicle_id if assigned_by_hand else new_vehicle_id(reading.vin)
    if database.assign_tracker(reading.device_id, vehicle_id, vin=reading.vin):
        logger.info("tracker %s is now in vehicle %s", reading.device_id, vehicle_id)
    return vehicle_id


def fill_in_missing_values(vehicle_id: str, reading: Reading) -> None:
    """If the car left out fuel, battery or odometer, repeat the last value it gave, with its original time.
    A car that never gives an odometer gets an estimate instead."""
    reading.last_known, reading.estimated_odometer_mi = {}, None
    missing_fields = [field for field in REMEMBERED_FIELDS if getattr(reading, field) is None]
    if not missing_fields:
        return
    previous = database.get_latest_reading(vehicle_id, before=reading.ts)
    if previous:
        remembered = {field: previous.measurement(field) for field in missing_fields}
        reading.last_known = {field: measured for field, measured in remembered.items() if measured}
    if reading.measurement("odometer_mi") is None:
        known_mileage = stored_mileage(database.get_vehicle(vehicle_id))
        reading.estimated_odometer_mi = estimate_odometer(reading, previous, known_mileage)


def handler(event, context):
    # The IoT policy only lets a tracker publish on its own topic, and the rule adds the name from that topic.
    topic_device = event.pop("topic_device", None)
    try:
        reading = Reading.model_validate(event)
    except ValidationError as error:
        logger.warning("dropped a bad reading from %s: %s", topic_device, error.errors())
        return {"accepted": 0}
    if reading.device_id != topic_device:
        logger.warning("reading says %s but came in on %s's topic", reading.device_id, topic_device)
        return {"accepted": 0}

    vehicle_id = find_or_assign_vehicle(reading)
    if not vehicle_id:
        logger.warning("tracker %s isn't in a vehicle yet and sent no VIN: run scripts/assign.py", topic_device)
        return {"accepted": 0}
    fill_in_missing_values(vehicle_id, reading)
    database.save_readings(vehicle_id, [reading])
    send_reading(vehicle_id, reading)
    return {"accepted": 1}
