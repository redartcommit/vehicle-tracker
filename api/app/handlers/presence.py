"""Is the tracker itself online? AWS IoT Core runs this each time a tracker connects or drops.

A tracker that loses signal or runs out of battery can't tell us, but IoT Core notices: once a tracker has been silent
for 1.5 times its keep-alive, it drops the connection and announces that on $aws/events/presence/disconnected.
"""
import logging
from datetime import datetime, timezone

from ..services.database import database
from ..services.live_updates import send_tracker_status

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event, context):
    device_id, event_type, reason = event.get("clientId"), event.get("eventType"), event.get("disconnectReason")
    still_connected = reason == "DUPLICATE_CLIENTID"   # it reconnected before its old connection timed out
    if event_type not in ("connected", "disconnected") or still_connected:
        return {"changed": False}

    changed_at = datetime.fromtimestamp(event["timestamp"] / 1000, timezone.utc)
    changed = database.set_tracker_online(device_id, event_type == "connected", changed_at)
    if changed:
        logger.info("tracker %s %s (%s)", device_id, event_type, reason or "ok")
        vehicle_id = database.get_tracker(device_id).get("vehicle_id")
        if vehicle_id:
            send_tracker_status(vehicle_id, database.get_tracker_status(database.get_vehicle(vehicle_id)))
    return {"changed": changed}
