"""Readings that arrive over MQTT: AWS IoT Core runs this for each message on sammy/<device>/readings."""
import logging

from pydantic import ValidationError

from .main import store
from .models import Reading

log = logging.getLogger()
log.setLevel(logging.INFO)


def handler(event, context):
    # IoT Core already checked the certificate, and the policy only lets a device publish on its own topic.
    # The rule adds that topic's device name as topic_device.
    device = event.pop("topic_device", None)
    try:
        reading = Reading.model_validate(event)
    except ValidationError as e:
        log.warning("dropped a bad reading from %s: %s", device, e.errors())   # like a 422: retrying won't help
        return {"accepted": 0}
    if reading.device_id != device:
        log.warning("reading says %s but came in on %s's topic", reading.device_id, device)   # like the API's 403
        return {"accepted": 0}
    store.save([reading])
    return {"accepted": 1}