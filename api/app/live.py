"""Who may listen to live updates. IoT Core runs authorizer() each time a browser connects.

It checks the person's Cognito sign-in token, the same one the API checks, and answers with the topics
that person may listen to. push.py is the other half: it sends the updates.
"""
import base64
import json
import os
import re

from .auth import SignInError, caller_from_token
from .push import PLAIN_ID
from .store import store

CARS_PER_POLICY = 6      # IoT Core takes up to 10 policy documents of 2,048 characters each
SESSION_SECONDS = 3600   # a browser's connection lasts as long as a sign-in token does, then it reconnects with a new one


def allow(action: str, resources: list[str]) -> dict:
    return {"Effect": "Allow", "Action": action, "Resource": resources}


def authorizer(event, context):
    """IoT Core asks: who is connecting, and what may they do? The browser sends its sign-in token as the MQTT password."""
    try:
        token = base64.b64decode(event["protocolData"]["mqtt"]["password"]).decode()   # IoT Core base64-encodes the password
        caller = caller_from_token(token)
    except (KeyError, TypeError, ValueError, SignInError):
        return {"isAuthenticated": False}

    iot = os.environ["IOT_ARN"]   # "arn:aws:iot:<region>:<account>"
    if caller.is_admin:
        cars = ["*"]              # admins may watch every car
    else:
        owned = (car["id"] for car in store.all_vehicles(limit=1000, owner_id=caller.user_id))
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
