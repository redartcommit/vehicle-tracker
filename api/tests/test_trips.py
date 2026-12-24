from datetime import datetime, timedelta, timezone

from app.logic.readings import Reading
from app.logic.trips import summarize_latest_trip

START = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def reading(minute: float, **extra) -> Reading:
    fields = {"device_id": "car1", "ts": START + timedelta(minutes=minute),
              "lat": 27.87, "lon": -82.33, "rpm": 1500, "speed_mph": 30}
    return Reading(**{**fields, **extra})

def drive(first: int, last: int, odo_start: float, odo_end: float, **extra) -> list[Reading]:
    """One reading per minute from `first` to `last`, with the odometer rising evenly."""
    n = last - first
    return [reading(first + i, odometer_mi=odo_start + (odo_end - odo_start) * i / n, **extra)
            for i in range(n + 1)]

def test_no_engine_readings_means_no_trip():
    assert summarize_latest_trip([reading(0, rpm=0), reading(1, rpm=None)]) is None


def test_trip_uses_odometer_for_distance():
    trip = summarize_latest_trip(drive(0, 30, 100.0, 115.0))
    assert trip["distanceMiles"] == 15.0
    assert trip["drivingMinutes"] == 30
    assert trip["averageSpeedMph"] == 30.0


def test_long_gap_starts_a_new_trip():
    morning = drive(0, 10, 100.0, 105.0)
    evening = drive(300, 320, 105.0, 112.0)
    trip = summarize_latest_trip(morning + evening)
    assert trip["distanceMiles"] == 7.0      # only the evening trip
    assert trip["drivingMinutes"] == 20


def test_trip_fuel_economy():
    # 1 gallon per hour for 30 minutes = 0.5 gallons, over 15 miles = 30 mpg
    trip = summarize_latest_trip(drive(0, 30, 100.0, 115.0, fuel_rate_gph=1.0))
    assert trip["fuelUsedGallons"] == 0.5
    assert trip["averageMpg"] == 30.0

def test_falls_back_to_gps_without_odometer():
    # About 0.69 miles apart (0.01 degrees of latitude)
    trip = summarize_latest_trip([reading(0), reading(1, lat=27.88)])
    assert 0.6 < trip["distanceMiles"] < 0.8
