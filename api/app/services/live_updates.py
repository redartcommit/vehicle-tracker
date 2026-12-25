"""Sends live updates to dashboards through AWS IoT Core, so the page doesn't have to keep asking.

Everything about a vehicle goes out on its own topic, live/<vehicle_id>. Trackers publish under their tracker name,
but people are allowed to see vehicles, so the browser listens by vehicle. handlers/live_auth.py decides who may listen.
"""
import json
import logging
import os
import re
from functools import lru_cache

import boto3

from ..logic.readings import Reading, VehicleStatus

logger = logging.getLogger()

# A vehicle ID becomes part of a topic name and of a permission. Only plain names are allowed there:
# a "/" would change the topic's shape, and a "*" or "+" in a permission would match other people's vehicles.
SAFE_VEHICLE_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")


@lru_cache
def _iot_client():
    endpoint = os.environ.get("IOT_ENDPOINT")   # only set on the Lambdas that send updates
    return boto3.client("iot-data", endpoint_url=f"https://{endpoint}") if endpoint else None


def live_topic(vehicle_id: str) -> str | None:
    return f"live/{vehicle_id}" if SAFE_VEHICLE_ID.fullmatch(vehicle_id) else None


def _send(vehicle_id: str, payload: str):
    client, topic = _iot_client(), live_topic(vehicle_id)
    if not client or not topic:
        return
    try:
        client.publish(topic=topic, qos=0, payload=payload)
    except Exception as error:   # it's already saved, and the dashboard falls back to asking
        logger.warning("couldn't send a live update for %s: %s", vehicle_id, error)


def send_reading(vehicle_id: str, reading: Reading):
    """A new reading, in the same shape as the API's /status route."""
    status = VehicleStatus.from_reading(vehicle_id, reading, reading.mileage_estimate())
    _send(vehicle_id, status.model_dump_json())


def send_tracker_status(vehicle_id: str, tracker_status: dict | None):
    _send(vehicle_id, json.dumps({"id": vehicle_id, "tracker": tracker_status}))
