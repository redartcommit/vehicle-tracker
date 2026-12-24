import pytest
from fastapi.testclient import TestClient

from app.handlers import api
from app.logic.readings import Reading
from app.services.database import database
from conftest import ADMIN

client = TestClient(api.app)


@pytest.fixture(autouse=True)
def one_vehicle():
    database.add_vehicle("car1")


def reading(ts="2026-11-23T12:00:00Z", device_id="tracker1", **extra):
    return {"device_id": device_id, "ts": ts, "lat": 27.95, "lon": -82.46, **extra}


def send(body, vehicle_id="car1"):
    """Save a vehicle's readings, as the MQTT ingest Lambda does once it knows which car the tracker is in."""
    database.save_readings(vehicle_id, [Reading.model_validate(r) for r in (body if isinstance(body, list) else [body])])


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_single_reading_then_location():
    send(reading(speed_mph=35))
    loc = client.get("/vehicles/car1/location", headers=ADMIN).json()["data"]["location"]
    assert loc["latitude"] == 27.95 and loc["speedMph"] == 35


def test_batch_returns_latest():
    batch = [reading("2026-11-23T12:00:00Z"), reading("2026-11-23T12:05:00Z", lat=28.0)]
    send(batch)
    loc = client.get("/vehicles/car1/location", headers=ADMIN).json()["data"]["location"]
    assert loc["latitude"] == 28.0


def test_get_all_vehicles():
    response = client.get("/vehicles", headers=ADMIN)
    assert response.status_code == 200
    vehicles = response.json()["data"]["vehicles"]
    assert [v["id"] for v in vehicles] == ["car1"]
    assert vehicles[0]["createdAt"]


def test_faults_and_unknown_vehicle():
    send(reading(fault_codes=["P0301"]))
    faults = client.get("/vehicles/car1/faults", headers=ADMIN).json()["data"]["faults"]
    assert faults[0]["codes"] == ["P0301"]
    assert client.get("/vehicles/nope/location", headers=ADMIN).status_code == 404


@pytest.mark.parametrize("path", ["/vehicles", "/vehicles/car1/location", "/vehicles/car1/faults",
                                  "/vehicles/car1/status", "/vehicles/car1/trips/latest"])
def test_every_data_route_needs_a_sign_in(path):
    assert client.get(path).status_code == 401


def test_the_old_read_key_no_longer_works():
    assert client.get("/vehicles", headers={"X-Api-Key": "test-read-key"}).status_code == 401


def test_sign_in_not_configured_is_503(monkeypatch):
    monkeypatch.delenv("COGNITO_ISSUER")
    assert client.get("/vehicles", headers=ADMIN).status_code == 503


def test_health_needs_no_sign_in():
    assert client.get("/health").status_code == 200


def test_vehicles_lists_each_car_once():
    database.add_vehicle("car1")   # added again: still one entry
    database.add_vehicle("car2")
    response = client.get("/vehicles", headers=ADMIN)
    assert [v["id"] for v in response.json()["data"]["vehicles"]] == ["car2", "car1"]   # newest registered first


def test_location_is_newest_even_if_sent_out_of_order():
    batch = [reading("2026-11-23T12:05:00Z", lat=28.0), reading("2026-11-23T12:00:00Z")]
    send(batch)
    loc = client.get("/vehicles/car1/location", headers=ADMIN).json()["data"]["location"]
    assert loc["latitude"] == 28.0


def test_faults_skips_readings_without_codes():
    batch = [reading("2026-11-23T12:00:00Z"), reading("2026-11-23T12:01:00Z", fault_codes=["P0420"])]
    send(batch)
    faults = client.get("/vehicles/car1/faults", headers=ADMIN).json()["data"]["faults"]
    assert [f["codes"] for f in faults] == [["P0420"]]


def test_faults_respects_limit():
    batch = [reading(f"2026-11-23T12:0{m}:00Z", fault_codes=["P0420"]) for m in range(3)]
    send(batch)
    response = client.get("/vehicles/car1/faults?limit=2", headers=ADMIN)
    assert len(response.json()["data"]["faults"]) == 2


def test_status_returns_latest_full_reading():
    send(reading(speed_mph=35, fuel_pct=40.0, battery_v=14.7,
                 odometer_mi=53654.8, vin="WP0ZZZ99ZTS390000"))
    data = client.get("/vehicles/car1/status", headers=ADMIN).json()["data"]
    assert data["speedMph"] == 35
    assert data["fuelPercent"] == 40.0
    assert data["batteryVolts"] == 14.7
    assert data["odometerMiles"] == 53654.8
    assert data["vin"] == "WP0ZZZ99ZTS390000"


def test_status_unknown_vehicle_is_404():
    assert client.get("/vehicles/nope/status", headers=ADMIN).status_code == 404


def test_vehicles_include_the_vin_and_tracker():
    database.add_vehicle("car2")                      # registered, but no tracker in it yet
    database.assign_tracker("tracker1", "car1", vin="W1KAF4GB3NR000000")
    vehicles = client.get("/vehicles", headers=ADMIN).json()["data"]["vehicles"]
    assert {v["id"]: (v["vin"], v["deviceId"]) for v in vehicles} == {
        "car1": ("W1KAF4GB3NR000000", "tracker1"), "car2": (None, None)}


def test_status_carries_the_vehicle_id_not_the_tracker():
    send(reading())
    assert client.get("/vehicles/car1/status", headers=ADMIN).json()["data"]["id"] == "car1"
