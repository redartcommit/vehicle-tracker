import pytest
from fastapi.testclient import TestClient

from app import main
from app.main import hash_key

READ_KEY = "test-read-key"
KEY = {"X-Device-Key": "test-key"}
client = TestClient(main.app)


@pytest.fixture(autouse=True)
def fresh_store():
    main.store.reset()
    main.store.register_device("car1", main.hash_key("test-key"))

@pytest.fixture(autouse=True)
def read_key_env(monkeypatch):
    monkeypatch.setenv("READ_KEY_HASHES", hash_key(READ_KEY))

def reading(ts="2026-11-23T12:00:00Z", device_id="car1", **extra):
    return {"device_id": device_id, "ts": ts, "lat": 27.95, "lon": -82.46, **extra}


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_rejects_missing_or_bad_key():
    assert client.post("/telematics", json=reading()).status_code == 401
    bad = {"X-Device-Key": "wrong"}
    assert client.post("/telematics", json=reading(), headers=bad).status_code == 401


def test_single_reading_then_location():
    r = client.post("/telematics", json=reading(speed_mph=35), headers=KEY)
    assert r.status_code == 202
    loc = client.get("/vehicles/car1/location", headers={"X-Api-Key": READ_KEY}).json()["data"]["location"]
    assert loc["latitude"] == 27.95 and loc["speedMph"] == 35
    

def test_batch_returns_latest():
    batch = [reading("2026-11-23T12:00:00Z"), reading("2026-11-23T12:05:00Z", lat=28.0)]
    r = client.post("/telematics", json=batch, headers=KEY)
    assert r.json() == {"accepted": 2}
    loc = client.get("/vehicles/car1/location", headers={"X-Api-Key": READ_KEY}).json()["data"]["location"]
    assert loc["latitude"] == 28.0


def test_get_all_vehicles():
    r = client.get("/vehicles", headers={"X-Api-Key": READ_KEY})
    assert r.status_code == 200
    vehicles = r.json()["data"]["vehicles"]
    assert [v["id"] for v in vehicles] == ["car1"]
    assert vehicles[0]["createdAt"]


def test_cannot_post_for_another_device():
    r = client.post("/telematics", json=reading(device_id="car2"), headers=KEY)
    assert r.status_code == 403


def test_faults_and_unknown_vehicle():
    client.post("/telematics", json=reading(fault_codes=["P0301"]), headers=KEY)
    faults = client.get("/vehicles/car1/faults", headers={"X-Api-Key": READ_KEY}).json()["data"]["faults"]
    assert faults[0]["codes"] == ["P0301"]
    assert client.get("/vehicles/nope/location", headers={"X-Api-Key": READ_KEY}).status_code == 404

def test_location_no_key_is_401():
    assert client.get("/vehicles/dev-car/location").status_code == 401


def test_location_wrong_key_is_401():
    r = client.get("/vehicles/dev-car/location", headers={"X-Api-Key": "wrong"})
    assert r.status_code == 401


def test_faults_no_key_is_401():
    assert client.get("/vehicles/dev-car/faults").status_code == 401


def test_read_key_not_configured_is_503(monkeypatch):
    monkeypatch.delenv("READ_KEY_HASHES")
    r = client.get("/vehicles/dev-car/location", headers={"X-Api-Key": READ_KEY})
    assert r.status_code == 503

def test_second_read_key_also_works(monkeypatch):
    monkeypatch.setenv("READ_KEY_HASHES", f"{hash_key('other-key')},{hash_key(READ_KEY)}")
    r = client.get("/vehicles", headers={"X-Api-Key": READ_KEY})
    assert r.status_code == 200


def test_health_needs_no_key():
    assert client.get("/health").status_code == 200

def test_vehicles_no_key_is_401():
    assert client.get("/vehicles").status_code == 401


def test_vehicles_lists_each_car_once():
    main.store.register_device("car1", main.hash_key("second-key"))  # rotated key
    main.store.register_device("car2", main.hash_key("car2-key"))
    r = client.get("/vehicles", headers={"X-Api-Key": READ_KEY})
    assert [v["id"] for v in r.json()["data"]["vehicles"]] == ["car2", "car1"]   # newest registered first


def test_location_is_newest_even_if_sent_out_of_order():
    batch = [reading("2026-11-23T12:05:00Z", lat=28.0), reading("2026-11-23T12:00:00Z")]
    client.post("/telematics", json=batch, headers=KEY)
    loc = client.get("/vehicles/car1/location", headers={"X-Api-Key": READ_KEY}).json()["data"]["location"]
    assert loc["latitude"] == 28.0


def test_faults_skips_readings_without_codes():
    batch = [reading("2026-11-23T12:00:00Z"), reading("2026-11-23T12:01:00Z", fault_codes=["P0420"])]
    client.post("/telematics", json=batch, headers=KEY)
    faults = client.get("/vehicles/car1/faults", headers={"X-Api-Key": READ_KEY}).json()["data"]["faults"]
    assert [f["codes"] for f in faults] == [["P0420"]]


def test_faults_respects_limit():
    batch = [reading(f"2026-11-23T12:0{m}:00Z", fault_codes=["P0420"]) for m in range(3)]
    client.post("/telematics", json=batch, headers=KEY)
    r = client.get("/vehicles/car1/faults?limit=2", headers={"X-Api-Key": READ_KEY})
    assert len(r.json()["data"]["faults"]) == 2

def test_status_returns_latest_full_reading():
    client.post("/telematics", json=reading(speed_mph=35, fuel_pct=40.0, battery_v=14.7,
                                            odometer_mi=53654.8, vin="WP0ZZZ99ZTS390000"), headers=KEY)
    data = client.get("/vehicles/car1/status", headers={"X-Api-Key": READ_KEY}).json()["data"]
    assert data["speedMph"] == 35
    assert data["fuelPercent"] == 40.0
    assert data["batteryVolts"] == 14.7
    assert data["odometerMiles"] == 53654.8
    assert data["vin"] == "WP0ZZZ99ZTS390000"


def test_status_no_key_is_401():
    assert client.get("/vehicles/car1/status").status_code == 401


def test_status_unknown_vehicle_is_404():
    assert client.get("/vehicles/nope/status", headers={"X-Api-Key": READ_KEY}).status_code == 404


def test_vehicles_include_the_vin():
    main.store.register_device("car2", main.hash_key("car2-key"))  # registered, but has never sent a reading
    client.post("/telematics", json=reading(vin="W1KAF4GB3NR000000"), headers=KEY)
    vehicles = client.get("/vehicles", headers={"X-Api-Key": READ_KEY}).json()["data"]["vehicles"]
    assert {v["id"]: v["vin"] for v in vehicles} == {"car1": "W1KAF4GB3NR000000", "car2": None}