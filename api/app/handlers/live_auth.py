"""Who may listen to live updates. IoT Core runs this each time a browser connects.

The browser sends the same sign-in token the API takes, as its MQTT password. The answer names the topics
that person may listen to. services/live_updates.py is the other half: it sends the updates.
"""
import base64
import json
import os
import re

from ..access.sign_in import Caller, SignInError, caller_from_token
from ..services.database import database
from ..services.live_updates import SAFE_VEHICLE_ID

VEHICLES_PER_POLICY = 6   # IoT Core takes up to 10 policy documents of 2,048 characters each
MAX_VEHICLES = VEHICLES_PER_POLICY * 9
SESSION_SECONDS = 3600    # as long as a sign-in token lasts; then the browser reconnects with a new one
REFRESH_SECONDS = 300


def allow(action: str, resources: list[str]) -> dict:
    return {"Effect": "Allow", "Action": action, "Resource": resources}


def vehicles_to_hear(caller: Caller) -> list[str]:
    if caller.is_admin:
        return ["*"]
    owned_ids = [vehicle["id"] for vehicle in database.list_vehicles(limit=1000, owner_id=caller.user_id)]
    return [vehicle_id for vehicle_id in owned_ids if SAFE_VEHICLE_ID.fullmatch(vehicle_id)][:MAX_VEHICLES]


def listening_policies(vehicle_ids: list[str]) -> list[list[dict]]:
    iot_arn = os.environ["IOT_ARN"]   # "arn:aws:iot:<region>:<account>"
    # Browsers must connect as "web-...". A tracker's connection is named after the tracker,
    # and IoT Core drops an old connection when a new one takes its name, so a browser may never borrow one.
    policies = [[allow("iot:Connect", [f"{iot_arn}:client/web-*"])]]
    for first in range(0, len(vehicle_ids), VEHICLES_PER_POLICY):
        group = vehicle_ids[first:first + VEHICLES_PER_POLICY]
        policies.append([
            allow("iot:Subscribe", [f"{iot_arn}:topicfilter/live/{vehicle_id}" for vehicle_id in group]),
            allow("iot:Receive", [f"{iot_arn}:topic/live/{vehicle_id}" for vehicle_id in group]),
        ])
    return policies


def handler(event, context):
    try:
        token = base64.b64decode(event["protocolData"]["mqtt"]["password"]).decode()
        caller = caller_from_token(token)
    except (KeyError, TypeError, ValueError, SignInError):
        return {"isAuthenticated": False}

    return {
        "isAuthenticated": True,
        "principalId": re.sub(r"[^A-Za-z0-9]", "", caller.user_id)[:128] or "user",   # letters and digits only
        "disconnectAfterInSeconds": SESSION_SECONDS,
        "refreshAfterInSeconds": REFRESH_SECONDS,
        "policyDocuments": [json.dumps({"Version": "2012-10-17", "Statement": statements})
                            for statements in listening_policies(vehicles_to_hear(caller))],
    }
