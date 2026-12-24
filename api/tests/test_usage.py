from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.handlers import api
from app.handlers.rollup import store_missing_totals
from app.logic.readings import Reading
from app.logic.usage import day_totals, summarize_days
from app.services.database import database
from conftest import ADMIN

DAY = datetime(2026, 12, 5, tzinfo=timezone.utc)   # midnight UTC at the start of the day being added up
client = TestClient(api.app)


def reading(minute: float, **extra) -> Reading:
    """A reading `minute` minutes after noon on DAY: driving at 30 mph unless told otherwise."""
    fields = {"device_id": "tracker1", "ts": DAY + timedelta(hours=12, minutes=minute),
              "lat": 27.87, "lon": -82.33, "rpm": 1500, "speed_mph": 30}
    return Reading(**{**fields, **extra})


def week_of(readings) -> dict:
    return summarize_days([day_totals(readings, DAY.date())])


def test_no_readings_is_all_zeros():
    assert week_of([]) == {"trips": 0, "distanceMiles": 0.0, "drivingMinutes": 0, "idleMinutes": 0, "idlePercent": None,
                           "fuelUsedGallons": None, "idleFuelGallons": None, "averageMpg": None}


def test_driving_and_idling_are_counted_apart():
    # 20 minutes driving at 3 gal/h, then 10 minutes stopped with the engine running at 0.6 gal/h, then engine off
    readings = [reading(m, odometer_mi=100 + m * 0.5, fuel_rate_gph=3.0) for m in range(20)]
    readings += [reading(m, speed_mph=0, rpm=750, odometer_mi=110.0, fuel_rate_gph=0.6) for m in range(20, 30)]
    readings += [reading(30, speed_mph=0, rpm=0, odometer_mi=110.0, fuel_rate_gph=0)]
    total = week_of(readings)
    assert total["trips"] == 1
    assert total["drivingMinutes"] == 20 and total["idleMinutes"] == 10
    assert total["idlePercent"] == 33
    assert total["distanceMiles"] == 10.0
    assert total["fuelUsedGallons"] == 1.1          # 20 min at 3 gal/h = 1.0, plus 10 min at 0.6 gal/h = 0.1
    assert total["idleFuelGallons"] == 0.1
    assert total["averageMpg"] == 9.1


def test_parked_time_and_gaps_count_for_nothing():
    parked = [reading(m, rpm=0, speed_mph=0) for m in range(0, 60)]                 # engine off for an hour
    first = [reading(m) for m in range(60, 70)]                                    # a 9-minute drive...
    second = [reading(m) for m in range(200, 210)]                                 # ...and another, hours later
    total = week_of(parked + first + second)
    assert total["trips"] == 2
    assert total["drivingMinutes"] == 18 and total["idleMinutes"] == 0             # the gap between the drives isn't counted


def test_no_fuel_rate_means_no_fuel_numbers():
    total = week_of([reading(m, odometer_mi=100 + m) for m in range(5)])
    assert total["distanceMiles"] == 4.0
    assert total["fuelUsedGallons"] is None and total["averageMpg"] is None


def test_a_drive_across_midnight_is_split_between_the_days_and_counted_as_one_trip():
    drive = [reading(m) for m in range(710, 731)]                                   # 11:50 PM to 12:10 AM, one reading a minute
    before, after = day_totals(drive, DAY.date()), day_totals(drive, DAY.date() + timedelta(days=1))
    assert summarize_days([before])["drivingMinutes"] == 10 and summarize_days([after])["drivingMinutes"] == 10
    assert before["trips"] == 1 and after["trips"] == 0                             # the trip belongs to the day it started
    assert summarize_days([before, after])["drivingMinutes"] == 20


def fill(vehicle_id, days_ago, minutes=10):
    """A short drive `days_ago` days back, at noon UTC."""
    noon = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
    database.save_readings(vehicle_id, [Reading(device_id="tracker1", ts=noon + timedelta(minutes=m), lat=27.9, lon=-82.4, rpm=1500, speed_mph=30)
                                 for m in range(minutes + 1)])


def test_rollup_stores_each_finished_day_once():
    database.add_vehicle("car1")
    fill("car1", 1); fill("car1", 3)
    today = datetime.now(timezone.utc).date()
    assert store_missing_totals(today, look_back_days=5) == 5                                         # five finished days, driven or not
    assert database.get_daily_totals("car1")[str(today - timedelta(days=3))]["trips"] == 1
    assert str(today) not in database.get_daily_totals("car1")                              # today isn't finished
    assert store_missing_totals(today, look_back_days=5) == 0                                         # nothing left to do: a second run changes nothing


def test_rollup_drops_days_older_than_the_limit():
    database.add_vehicle("car1")
    today = datetime.now(timezone.utc).date()
    database.save_daily_totals("car1", {str(today - timedelta(days=200)): {"trips": 1}, str(today - timedelta(days=40)): {"trips": 1}})
    store_missing_totals(today, look_back_days=2)
    assert sorted(database.get_daily_totals("car1")) == [str(today - timedelta(days=n)) for n in (40, 2, 1)]


def test_usage_route_reads_stored_days_and_adds_today():
    database.add_vehicle("car1")
    fill("car1", 2); fill("car1", 10)
    today = datetime.now(timezone.utc).date()
    database.save_readings("car1", [Reading(device_id="tracker1", ts=datetime.now(timezone.utc) - timedelta(seconds=s), lat=27.9, lon=-82.4, rpm=800, speed_mph=0)
                             for s in (60, 0)])                                     # idling for the last minute: today, not stored yet
    assert client.get("/vehicles/car1/usage", headers=ADMIN).json()["data"]["usage"]["drivingMinutes"] == 0   # before the rollup: finished days aren't there
    store_missing_totals(today, look_back_days=20)
    week = client.get("/vehicles/car1/usage", headers=ADMIN).json()["data"]
    assert week["days"] == 7 and week["usage"]["drivingMinutes"] == 10 and week["usage"]["trips"] == 2
    assert [d["day"] for d in week["byDay"]] == [str(today - timedelta(days=n)) for n in range(6, -1, -1)]
    assert week["byDay"][-1]["idleMinutes"] == 1 or week["byDay"][-2]["idleMinutes"] == 1   # the idle minute, today (or split by midnight)
    assert client.get("/vehicles/car1/usage?days=30", headers=ADMIN).json()["data"]["usage"]["drivingMinutes"] == 20
    assert client.get("/vehicles/car1/usage?days=0", headers=ADMIN).status_code == 422
    assert client.get("/vehicles/car1/usage?days=91", headers=ADMIN).status_code == 422    # only 90 days are kept
    assert client.get("/vehicles/car1/usage").status_code == 401
