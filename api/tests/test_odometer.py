"""Vehicles that don't report their own odometer: an admin enters it once, and GPS adds the miles."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.handlers import admin, api, ingest, rollup
from app.logic.odometer import MAX_MILEAGE, miles_driven
from app.logic.readings import Measurement, Reading
from app.services import live_updates
from app.services.database import database
from conftest import ADMIN

NOW = datetime.now(timezone.utc).replace(microsecond=0)
ENTERED_AT = NOW - timedelta(hours=1)
MILES_PER_DEGREE = 69.0934   # of latitude
api_client, admin_client = TestClient(api.app), TestClient(admin.app)


@pytest.fixture(autouse=True)
def old_car():
    database.assign_tracker("tracker1", "old-car")


def enter_mileage(miles, at=ENTERED_AT):
    assert database.save_mileage("old-car", Measurement(value=miles, time=at))


def send(seconds, miles_north=0.0, speed_mph=30, **extra):
    """One reading, sent this long after the mileage was entered, this far north of where the car started."""
    message = {"device_id": "tracker1", "topic_device": "tracker1", "ts": (ENTERED_AT + timedelta(seconds=seconds)).isoformat(),
               "lat": 27.0 + miles_north / MILES_PER_DEGREE, "lon": -82.0, "speed_mph": speed_mph, "rpm": 1500, **extra}
    assert ingest.handler(message, None) == {"accepted": 1}


def status():
    return api_client.get("/vehicles/old-car/status", headers=ADMIN).json()["data"]


def test_nothing_is_guessed_until_the_mileage_is_entered():
    send(1)
    assert status()["odometerMiles"] is None and status()["odometerIsEstimated"] is False


def test_gps_miles_are_added_to_the_entered_mileage():
    enter_mileage(214_000)
    for second in range(0, 601):   # ten minutes at 30 mph, one reading a second
        send(second, miles_north=second * 30 / 3600)
    assert status()["odometerMiles"] == pytest.approx(214_005, abs=0.1)
    assert status()["odometerIsEstimated"] is True


def test_a_new_entry_shows_at_once_and_takes_over():
    enter_mileage(214_000)
    send(1)
    send(61, miles_north=0.5)
    edit = {"mileage": 215_000}
    assert admin_client.put("/admin/vehicles/old-car", headers=ADMIN, json=edit).json()["data"]["mileage"] == 215_000
    assert status()["odometerMiles"] == 215_000   # before the next reading arrives
    send(3700, miles_north=0.5)
    send(3760, miles_north=1.0)
    assert status()["odometerMiles"] == 215_000.5


def test_the_cars_own_odometer_always_wins():
    enter_mileage(214_000)
    send(1, odometer_mi=53_654.8)
    assert status()["odometerMiles"] == 53_654.8 and status()["odometerIsEstimated"] is False
    send(61, miles_north=0.5)   # it left the odometer out this time
    assert status()["odometerMiles"] == 53_654.8 and status()["odometerIsEstimated"] is False


def test_parked_drift_and_bad_fixes_add_nothing_but_a_real_gap_does():
    enter_mileage(214_000)
    send(0, speed_mph=0)
    for minute in range(1, 60, 2):
        send(minute * 60, miles_north=0.01, speed_mph=0)   # wandering 50 feet and back, for an hour
        send(minute * 60 + 60, speed_mph=0)
    assert status()["odometerMiles"] == 214_000
    send(3601, miles_north=40, speed_mph=0)                # 40 miles in a second, and back again
    send(3602, speed_mph=0)
    assert status()["odometerMiles"] == 214_000
    send(7202, miles_north=12, speed_mph=0)                # the tracker was off while the car was driven somewhere
    assert status()["odometerMiles"] == 214_012


def test_readings_that_arrive_together_or_twice_count_once():
    enter_mileage(214_000)
    for second, miles in ((0, 0), (120, 1.0), (60, 0.5), (120, 1.0), (180, 1.5), (180, 1.5)):
        send(second, miles_north=miles)
    assert status()["odometerMiles"] == 214_001.5


def test_dashboards_hear_the_same_estimate(monkeypatch):
    sent = []
    monkeypatch.setattr(live_updates, "_send", lambda vehicle_id, payload: sent.append(payload))
    enter_mileage(214_000)
    send(0)
    send(60, miles_north=0.5)
    assert '"odometerMiles":214000.5' in sent[-1] and '"odometerIsEstimated":true' in sent[-1]


def test_the_nightly_rollup_keeps_the_estimate_after_its_readings_are_deleted(monkeypatch):
    enter_mileage(214_000)
    send(0)
    send(60, miles_north=0.5)
    rollup.handler({}, None)
    send(120, miles_north=1.0)   # the first miles after the rollup count too
    assert status()["odometerMiles"] == 214_001

    monkeypatch.setattr(database, "get_latest_reading", lambda vehicle_id, before=None: None)   # everything has expired
    send(180, miles_north=1.5)
    monkeypatch.undo()
    assert database.get_latest_reading("old-car").estimated_odometer_mi == pytest.approx(214_000.5, abs=0.001)


def test_the_rollup_never_undoes_a_newer_entry():
    enter_mileage(214_000)
    send(0)
    admin_client.put("/admin/vehicles/old-car", headers=ADMIN, json={"mileage": 300_000})
    rollup.handler({}, None)
    assert status()["odometerMiles"] == 300_000


@pytest.mark.parametrize("mileage, accepted", [(0, True), (599_999.9, True), (MAX_MILEAGE, False), (-1, False), ("lots", False)])
def test_any_mileage_under_600_000_is_accepted(mileage, accepted):
    answer = admin_client.put("/admin/vehicles/old-car", headers=ADMIN, json={"mileage": mileage})
    assert (answer.status_code == 200) is accepted


def test_no_time_between_readings_is_no_distance():
    here = Reading(device_id="tracker1", ts=NOW, lat=27.0, lon=-82.0, speed_mph=30)
    assert miles_driven(here, here.model_copy(update={"lat": 27.1})) == 0
