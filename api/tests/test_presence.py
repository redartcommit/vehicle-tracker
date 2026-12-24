import json

import pytest
from fastapi.testclient import TestClient

from app.handlers import api, ingest
from app.handlers.presence import handler
from app.services import live_updates
from app.services.database import database
from conftest import ADMIN

client = TestClient(api.app)


@pytest.fixture(autouse=True)
def pushed(monkeypatch):
    """A tracker in car1 that has sent one reading. Returns the messages pushed to dashboards after that."""
    sent = []

    class FakeIot:
        def publish(self, topic, qos, payload):
            sent.append((topic, json.loads(payload)))

    database.assign_tracker("tracker1", "car1")
    ingest.handler({"device_id": "tracker1", "ts": "2026-12-23T15:00:00Z", "lat": 27.95, "lon": -82.46,
                 "tracker_battery_v": 3.9, "car_link": False, "topic_device": "tracker1"}, None)
    monkeypatch.setattr(live_updates, "_iot_client", lambda: FakeIot())
    return sent


def event(kind, second, client_id="tracker1", **extra):
    """What IoT Core announces when a client connects or drops."""
    return handler({"clientId": client_id, "eventType": kind, "timestamp": 1798038000000 + second * 1000, **extra}, None)


def status():
    return client.get("/vehicles/car1/status", headers=ADMIN).json()["data"]


def test_not_known_until_the_first_event():
    assert status()["tracker"] == {"id": "tracker1", "online": None, "since": None}
    assert status()["trackerBatteryVolts"] == 3.9 and status()["carLink"] is False


def test_going_silent_shows_offline_and_tells_the_dashboard(pushed):
    event("connected", 0)
    assert event("disconnected", 60, disconnectReason="MQTT_KEEP_ALIVE_TIMEOUT") == {"changed": True}
    tracker = status()["tracker"]
    assert tracker["online"] is False and tracker["since"]
    assert pushed[-1] == ("live/car1", {"id": "car1", "tracker": tracker})


def test_reconnecting_before_the_old_connection_times_out_stays_online(pushed):
    event("connected", 0)
    event("connected", 30)
    assert event("disconnected", 31, disconnectReason="DUPLICATE_CLIENTID") == {"changed": False}
    assert status()["tracker"]["online"] is True


def test_other_clients_and_events_are_ignored(pushed):
    assert event("connected", 0, client_id="web-abc") == {"changed": False}
    assert event("connect_failed", 0) == {"changed": False}
    assert pushed == []
