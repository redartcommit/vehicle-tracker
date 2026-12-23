"""Live readings for the dashboard, pushed through AWS IoT Core instead of asked for on a timer.

Two halves:
  publish()     The ingest Lambda calls this after saving a reading. It re-publishes the reading on the vehicle's own
                topic, live/<vehicle_id>. Trackers publish under their tracker name, but people are allowed to see
                vehicles, so the browser listens by vehicle.
  authorizer()  IoT Core runs this when a browser connects. It checks the person's Cognito sign-in token, the same
                one the API checks, and answers with the topics that person may listen to.
"""
import base64
import json
import logging
import os
import re
from functools import lru_cache

import boto3
from fastapi import HTTPException

from .auth import caller_from_token
from .main import store
from .models import Reading, VehicleStatus

log = logging.getLogger()

# A vehicle ID becomes part of a topic name and of a permission. Only plain names are allowed there:
# a "/" would change the topic's shape, and a "*" or "+" in a permission would match other people's cars.
PLAIN_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")
CARS_PER_POLICY = 6        # IoT Core takes up to 10 policy documents of 2,048 characters each
SESSION_SECONDS = 3600     # a browser's connection lasts as long as a sign-in token does, then it reconnects with a new one


def topic_for(vehicle_id: str) -> str | None:
    return f"live/{vehicle_id}" if PLAIN_ID.fullmatch(vehicle_id) else None


# ---------- Publishing (the ingest Lambda) ----------
@lru_cache
def _iot():
    # Terraform sets IOT_ENDPOINT on the ingest Lambda. Locally and in tests there's none, so nothing is published.
    endpoint = os.environ.get("IOT_ENDPOINT")
    return boto3.client("iot-data", endpoint_url=f"https://{endpoint}") if endpoint else None


def publish(vehicle_id: str, reading: Reading) -> bool:
    """Push a reading to everyone watching this vehicle, in the same shape the API's /status route returns."""
    return push(vehicle_id, VehicleStatus.from_reading(vehicle_id, reading).model_dump_json())


def push(vehicle_id: str, payload: str) -> bool:
    """Send a message to everyone watching this vehicle."""
    client, topic = _iot(), topic_for(vehicle_id)
    if not client or not topic:
        return False
    try:
        client.publish(topic=topic, qos=0, payload=payload)
        return True
    except Exception as e:   # it's already saved; a missed push only means the dashboard falls back to asking
        log.warning("couldn't push to %s: %s", vehicle_id, e)
        return False


# ---------- Who may listen (IoT Core's custom authorizer) ----------
def allow(action: str, resources: list[str]) -> dict:
    return {"Effect": "Allow", "Action": action, "Resource": resources}


def authorizer(event, context):
    """IoT Core asks: who is connecting, and what may they do? The browser sends its sign-in token as the MQTT password."""
    try:
        token = base64.b64decode(event["protocolData"]["mqtt"]["password"]).decode()   # IoT Core base64-encodes the password
        caller = caller_from_token(token)
    except (KeyError, TypeError, ValueError, HTTPException):
        return {"isAuthenticated": False}

    iot = os.environ["IOT_ARN"]   # "arn:aws:iot:<region>:<account>"
    if caller.is_admin:
        cars = ["*"]              # admins may watch every car
    else:
        owned = [car["id"] for car in store.all_vehicles(limit=1000, owner_id=caller.user_id)]
        cars = [car for car in owned if PLAIN_ID.fullmatch(car)][:CARS_PER_POLICY * 9]

    # Browsers must connect as "web-...". A tracker's connection is named after the tracker,
    # and IoT Core drops an old connection when a new one takes its name, so a browser may never borrow one.
    policies = [[allow("iot:Connect", [f"{iot}:client/web-*"])]]
    for i in range(0, len(cars), CARS_PER_POLICY):
        group = cars[i:i + CARS_PER_POLICY]
        policies.append([allow("iot:Subscribe", [f"{iot}:topicfilter/live/{car}" for car in group]),
                         allow("iot:Receive", [f"{iot}:topic/live/{car}" for car in group])])
    return {
        "isAuthenticated": True,
        "principalId": re.sub(r"[^A-Za-z0-9]", "", caller.user_id)[:128] or "user",   # letters and digits only
        "disconnectAfterInSeconds": SESSION_SECONDS,
        "refreshAfterInSeconds": 300,
        "policyDocuments": [json.dumps({"Version": "2012-10-17", "Statement": statements}) for statements in policies],
    }