import base64
import json

import pytest

from app.handlers import live_auth
from app.handlers.ingest import handler
from app.services import live_updates
from app.services.database import database
from conftest import token

ARN = "arn:aws:iot:us-east-1:123456789012"


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("IOT_ARN", ARN)
    database.add_vehicle("car1", owner_id="user-1")
    database.add_vehicle("car2", owner_id="someone-else")


def connect(headers=None, **mqtt):
    """What IoT Core hands the authorizer when a browser connects with this sign-in."""
    if headers:
        mqtt["password"] = base64.b64encode(headers["Authorization"].removeprefix("Bearer ").encode()).decode()
    return live_auth.handler({"protocolData": {"mqtt": {"username": "dashboard", **mqtt}}}, None)


def allowed(answer, action):
    statements = [s for doc in answer["policyDocuments"] for s in json.loads(doc)["Statement"]]
    return [r for s in statements if s["Action"] == action for r in s["Resource"]]


def test_owner_may_listen_to_their_own_cars_only():
    answer = connect(token())
    assert answer["isAuthenticated"] is True
    assert allowed(answer, "iot:Subscribe") == [f"{ARN}:topicfilter/live/car1"]
    assert allowed(answer, "iot:Receive") == [f"{ARN}:topic/live/car1"]
    assert allowed(answer, "iot:Connect") == [f"{ARN}:client/web-*"]     # never under a tracker's name
    assert allowed(answer, "iot:Publish") == []                           # browsers listen; they can't send
    assert answer["principalId"].isalnum()


def test_admin_may_listen_to_every_car():
    assert allowed(connect(token(["admins"])), "iot:Subscribe") == [f"{ARN}:topicfilter/live/*"]


def test_signed_in_with_no_cars_can_connect_but_hear_nothing():
    answer = connect(token(sub="nobody"))
    assert answer["isAuthenticated"] is True and allowed(answer, "iot:Subscribe") == []


@pytest.mark.parametrize("attempt", [
    lambda: connect(),                                        # no password at all
    lambda: connect(password="not base64 !!"),
    lambda: connect(password=base64.b64encode(b"not.a.token").decode()),
    lambda: connect(token(exp=1)),                            # an expired sign-in
    lambda: connect(token(client_id="someone-elses-app")),
    lambda: live_auth.handler({}, None),
])
def test_anything_but_a_good_sign_in_is_turned_away(attempt):
    assert attempt() == {"isAuthenticated": False}


def test_a_vehicle_name_that_could_widen_the_permission_is_left_out():
    database.add_vehicle("*", owner_id="user-1")
    database.add_vehicle("a/b", owner_id="user-1")
    assert allowed(connect(token()), "iot:Subscribe") == [f"{ARN}:topicfilter/live/car1"]
    assert live_updates.live_topic("*") is None and live_updates.live_topic("a/b") is None and live_updates.live_topic("my-car") == "live/my-car"


def test_many_cars_are_spread_over_several_small_policies():
    for n in range(20):
        database.add_vehicle(f"van-{n}", owner_id="user-1")
    answer = connect(token())
    assert len(allowed(answer, "iot:Subscribe")) == 21
    assert len(answer["policyDocuments"]) <= 10 and all(len(doc) <= 2048 for doc in answer["policyDocuments"])


class FakeIot:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def publish(self, **message):
        if self.fail:
            raise RuntimeError("IoT Core is unreachable")
        self.sent.append(message)


def reading(**extra):
    return {"device_id": "tracker1", "ts": "2026-12-07T12:00:00Z", "lat": 27.95, "lon": -82.46, "topic_device": "tracker1", **extra}


def test_a_saved_reading_is_pushed_on_its_vehicles_topic(monkeypatch):
    fake = FakeIot()
    monkeypatch.setattr(live_updates, "_iot_client", lambda: fake)
    database.assign_tracker("tracker1", "car1")
    assert handler(reading(speed_mph=30, rpm=1500), None) == {"accepted": 1}
    assert [m["topic"] for m in fake.sent] == ["live/car1"]
    pushed = json.loads(fake.sent[0]["payload"])
    assert pushed["id"] == "car1" and pushed["speedMph"] == 30 and pushed["rpm"] == 1500     # same shape as GET /status


def test_a_failed_push_never_loses_the_reading(monkeypatch):
    monkeypatch.setattr(live_updates, "_iot_client", lambda: FakeIot(fail=True))
    database.assign_tracker("tracker1", "car1")
    assert handler(reading(speed_mph=30), None) == {"accepted": 1}
    assert database.get_latest_reading("car1").speed_mph == 30


def test_nothing_is_pushed_without_an_endpoint(monkeypatch):
    monkeypatch.delenv("IOT_ENDPOINT", raising=False)
    live_updates._iot_client.cache_clear()
    database.assign_tracker("tracker1", "car1")
    assert handler(reading(), None) == {"accepted": 1}      # saved as usual
    assert live_updates._iot_client() is None                               # and nothing tried to reach IoT Core
