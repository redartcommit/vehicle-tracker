"""Push live updates to dashboards through AWS IoT Core, so the page doesn't have to keep asking.

Everything about a vehicle goes out on its own topic, live/<vehicle_id>. Trackers publish under their tracker name,
but people are allowed to see vehicles, so the browser listens by vehicle. live.py decides who may listen.
"""
import json
import logging
import os
import re
from functools import lru_cache

import boto3

from .models import Reading, VehicleStatus

log = logging.getLogger()

# A vehicle ID becomes part of a topic name and of a permission. Only plain names are allowed there:
# a "/" would change the topic's shape, and a "*" or "+" in a permission would match other people's cars.
PLAIN_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")


@lru_cache
def _iot():
    # Terraform sets IOT_ENDPOINT on the Lambdas that push. In tests there's none, so nothing is sent.
    endpoint = os.environ.get("IOT_ENDPOINT")
    return boto3.client("iot-data", endpoint_url=f"https://{endpoint}") if endpoint else None


def topic_for(vehicle_id: str) -> str | None:
    return f"live/{vehicle_id}" if PLAIN_ID.fullmatch(vehicle_id) else None


def _push(vehicle_id: str, payload: str):
    client, topic = _iot(), topic_for(vehicle_id)
    if not client or not topic:
        return
    try:
        client.publish(topic=topic, qos=0, payload=payload)
    except Exception as e:   # it's already saved; a missed push only means the dashboard falls back to asking
        log.warning("couldn't push to %s: %s", vehicle_id, e)


def push_reading(vehicle_id: str, reading: Reading):
    """A new reading, in the same shape the API's /status route returns."""
    _push(vehicle_id, VehicleStatus.from_reading(vehicle_id, reading).model_dump_json())


def push_tracker(vehicle_id: str, tracker: dict | None):
    """The tracker came online or dropped."""
    _push(vehicle_id, json.dumps({"id": vehicle_id, "tracker": tracker}))
