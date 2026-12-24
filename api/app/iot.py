"""Readings that arrive over MQTT: AWS IoT Core runs this for each message on sammy/<device>/readings.

A tracker (device) and a car (vehicle) are separate things. The tracker says which car it's in by the VIN
it reads from the engine, so this is also where a tracker gets assigned to its vehicle:
  - same VIN as last time: nothing to do
  - a VIN we know: the tracker moves to that vehicle
  - a VIN we've never seen: a new vehicle is made for it (no owner yet, so only admins see it)
Readings are saved under the vehicle, so a tracker moved to another car never mixes the two cars' data.
"""
import hashlib
import logging

from pydantic import ValidationError
from .models import REMEMBERED, Reading
from .push import push_reading
from .store import store

log = logging.getLogger()
log.setLevel(logging.INFO)


def new_vehicle_id(vin: str) -> str:
    """Made from the VIN, so two readings arriving together make the same vehicle, not two. It doesn't reveal the VIN."""
    return "veh-" + hashlib.sha256(vin.encode()).hexdigest()[:8]


def vehicle_for(reading: Reading) -> str | None:
    """The vehicle this tracker is in right now. Moves the tracker when the VIN it reports changes."""
    device = store.device(reading.device_id)
    if not reading.vin or reading.vin == device.get("vin"):
        return device.get("vehicle_id")   # same car as last time, or the car didn't report a VIN

    vehicle_id = store.vehicle_for_vin(reading.vin)
    if not vehicle_id:
        # Assigned by hand to a vehicle whose VIN isn't known yet: this is that VIN. Otherwise it's a new car.
        learning = device.get("vehicle_id") and not device.get("vin")
        vehicle_id = device["vehicle_id"] if learning else new_vehicle_id(reading.vin)
    if store.assign(reading.device_id, vehicle_id, vin=reading.vin):
        log.info("tracker %s is now in vehicle %s", reading.device_id, vehicle_id)
    return vehicle_id


def remember(vehicle_id: str, reading: Reading) -> None:
    """If the car left out fuel, battery or odometer, carry over the last value it gave, with its original time."""
    reading.last_known = {}
    missing = [name for name in REMEMBERED if getattr(reading, name) is None]
    previous = store.latest(vehicle_id, before=reading.ts) if missing else None
    if previous:
        reading.last_known = {name: stat for name in missing if (stat := previous.stat(name))}


def handler(event, context):
    # IoT Core already checked the certificate, and the policy only lets a device publish on its own topic.
    # The rule adds the device name from that topic as topic_device.
    device = event.pop("topic_device", None)
    try:
        reading = Reading.model_validate(event)
    except ValidationError as e:
        log.warning("dropped a bad reading from %s: %s", device, e.errors())   # retrying won't help
        return {"accepted": 0}
    if reading.device_id != device:
        log.warning("reading says %s but came in on %s's topic", reading.device_id, device)
        return {"accepted": 0}

    vehicle_id = vehicle_for(reading)
    if not vehicle_id:
        log.warning("tracker %s isn't in a vehicle yet and sent no VIN: run scripts/assign.py", device)
        return {"accepted": 0}
    remember(vehicle_id, reading)
    store.save(vehicle_id, [reading])
    push_reading(vehicle_id, reading)   # push it to any dashboard watching this car
    return {"accepted": 1}
