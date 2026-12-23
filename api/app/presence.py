"""Is the tracker itself online? AWS IoT Core runs this each time a tracker connects or drops.

A tracker that loses signal or runs out of battery can't tell us. IoT Core notices for it: once a tracker has been
silent for 1.5 times its keep-alive, the broker drops it and announces that on $aws/events/presence/disconnected.
"""
import json
import logging
from datetime import datetime, timezone

from .live import push
from .main import store, tracker_of

log = logging.getLogger()
log.setLevel(logging.INFO)


def handler(event, context):
    device, kind, reason = event.get("clientId"), event.get("eventType"), event.get("disconnectReason")
    if kind not in ("connected", "disconnected"):
        return {"changed": False}
    if reason == "DUPLICATE_CLIENTID":   # the same tracker reconnected before its old connection timed out: still online
        return {"changed": False}

    at = datetime.fromtimestamp(event["timestamp"] / 1000, timezone.utc)
    changed = store.set_online(device, kind == "connected", at)
    if changed:
        log.info("tracker %s %s (%s)", device, kind, reason or "ok")
        vehicle_id = store.device(device).get("vehicle_id")
        if vehicle_id:   # tell any dashboard watching this car
            push(vehicle_id, json.dumps({"id": vehicle_id, "tracker": tracker_of(vehicle_id)}))
    return {"changed": changed}