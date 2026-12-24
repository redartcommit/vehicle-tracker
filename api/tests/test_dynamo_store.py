from datetime import datetime, timezone

import boto3
import pytest
from moto import mock_aws

from app.dynamo_store import DynamoStore, RETENTION_DAYS
from app.models import Reading

TELEMATICS = "test-telematics"
VEHICLES = "test-vehicles"
DEVICES = "test-devices"


@pytest.fixture
def store(monkeypatch):
    # Fake credentials so nothing can ever reach the real AWS account.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    with mock_aws():
        db = boto3.resource("dynamodb")
        # Same keys and indexes as infra/main.tf.
        table(db, TELEMATICS, "vehicle_id", "ts")
        table(db, VEHICLES, "vehicle_id", indexes={"by_owner": "owner_id", "by_vin": "vin"})
        table(db, DEVICES, "device_id")
        yield DynamoStore(TELEMATICS, VEHICLES, DEVICES)


def table(db, name, hash_key, range_key=None, indexes=None):
    keys = [hash_key] + ([range_key] if range_key else [])
    extra = {}
    if indexes:
        extra["GlobalSecondaryIndexes"] = [
            {"IndexName": index, "KeySchema": [{"AttributeName": attr, "KeyType": "HASH"}],
             "Projection": {"ProjectionType": "ALL"}} for index, attr in indexes.items()]
    db.create_table(
        TableName=name,
        KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in zip(keys, ["HASH", "RANGE"])],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"}
                              for a in keys + list((indexes or {}).values())],
        BillingMode="PAY_PER_REQUEST", **extra)


def reading(minute: int, **extra) -> Reading:
    ts = datetime(2026, 12, 3, 12, minute, tzinfo=timezone.utc)
    fields = {"device_id": "tracker1", "ts": ts, "lat": 27.87, "lon": -82.33, }
    return Reading(**{**fields, **extra})  # extra overrides the defaults

def test_every_reading_field_survives_the_round_trip(store):
    full = reading(
        1,
        speed_mph=42.5, rpm=1800, coolant_c=88.0,
        fuel_pct=13.3, battery_v=14.7, odometer_mi=53654.8,
        vin="WP0ZZZ99ZTS390000",
        fault_codes=["P0420"], on_battery=True, fuel_rate_gph=0.4,
        tracker_battery_v=3.91, car_link=True,
        last_known={"fuel_pct": {"value": 14.1, "time": "2026-12-03T12:00:00Z"}},
    )
    # Guard: if a field is added to Reading, it must be added to this sample too.
    assert full.model_fields_set == set(Reading.model_fields)

    store.save("car1", [full])
    assert store.latest("car1") == full

def test_saved_reading_gets_an_expiry_for_ttl(store):
    r = reading(1)
    store.save("car1", [r])
    # Read the raw item, since expires_at isn't part of the Reading model.
    items = boto3.resource("dynamodb").Table(TELEMATICS).scan()["Items"]
    assert len(items) == 1
    assert items[0]["expires_at"] == int(r.ts.timestamp()) + RETENTION_DAYS * 86400


def ids(vehicles):
    return [v["id"] for v in vehicles]


def test_all_vehicles_empty(store):
    assert store.all_vehicles() == []


def test_all_vehicles_newest_first(store):
    store.add_vehicle("car1")
    store.add_vehicle("car2")
    vehicles = store.all_vehicles()
    assert ids(vehicles) == ["car2", "car1"]
    assert all(v["createdAt"] for v in vehicles)


def test_all_vehicles_one_entry_per_car(store):
    store.add_vehicle("car1")
    store.add_vehicle("car1")  # same car, added twice
    assert ids(store.all_vehicles()) == ["car1"]


def test_all_vehicles_respects_limit(store):
    for i in range(5):
        store.add_vehicle(f"car{i}")
    assert len(store.all_vehicles(limit=3)) == 3


def test_all_vehicles_without_a_date_sort_last(store):
    boto3.resource("dynamodb").Table(VEHICLES).put_item(Item={"vehicle_id": "old-car"})   # a row with no date
    store.add_vehicle("new-car")
    vehicles = store.all_vehicles()
    assert ids(vehicles) == ["new-car", "old-car"]
    assert vehicles[1]["createdAt"] is None


def test_owner_of(store):
    store.add_vehicle("car1", owner_id="user-1")
    store.add_vehicle("car2")
    assert store.owner_of("car1") == "user-1"
    assert store.owner_of("car2") is None
    assert store.owner_of("nope") is None


def test_adding_again_keeps_the_owner_and_date(store):
    store.add_vehicle("car1", owner_id="user-1")
    first = store.all_vehicles()[0]["createdAt"]
    store.add_vehicle("car1")   # added again without naming an owner
    assert store.owner_of("car1") == "user-1"
    assert store.all_vehicles()[0]["createdAt"] == first


def test_all_vehicles_for_one_owner(store):
    store.add_vehicle("car1", owner_id="user-1")
    store.add_vehicle("car2", owner_id="user-2")
    store.add_vehicle("car3", owner_id="user-1")
    assert ids(store.all_vehicles(owner_id="user-1")) == ["car3", "car1"]
    assert ids(store.all_vehicles(owner_id="nobody")) == []


def test_assign_links_the_tracker_and_the_car(store):
    assert store.assign("tracker1", "car1", vin="W1KAF4GB3NR000000") is True
    assert store.device("tracker1")["vehicle_id"] == "car1"
    assert store.device("tracker1")["vin"] == "W1KAF4GB3NR000000"
    assert store.vehicle("car1")["device_id"] == "tracker1"
    assert store.vehicle_for_vin("W1KAF4GB3NR000000") == "car1"
    assert store.vehicle_for_vin("WP0ZZZ99ZTS390000") is None


def test_assigning_again_is_not_a_new_move(store):
    store.assign("tracker1", "car1")
    assert store.assign("tracker1", "car1", vin="W1KAF4GB3NR000000") is False   # same car: only the VIN is learned
    assert store.device("tracker1")["vin"] == "W1KAF4GB3NR000000"
    assert store.vehicle("car1")["device_id"] == "tracker1"


def test_moving_a_tracker_frees_the_old_car(store):
    store.assign("tracker1", "car1", vin="W1KAF4GB3NR000000")
    store.assign("tracker1", "car2", vin="WP0ZZZ99ZTS390000")
    assert "device_id" not in store.vehicle("car1")
    assert store.vehicle("car2")["device_id"] == "tracker1"
    assert store.device("tracker1")["vin"] == "WP0ZZZ99ZTS390000"


def test_assign_by_hand_takes_the_cars_known_vin(store):
    store.add_vehicle("car1", vin="W1KAF4GB3NR000000")
    store.assign("tracker1", "car1")
    assert store.device("tracker1")["vin"] == "W1KAF4GB3NR000000"


def test_each_vehicle_keeps_its_own_readings(store):
    store.save("car1", [reading(0, lat=27.0)])
    store.save("car2", [reading(1, lat=28.0)])   # same tracker, moved to another car
    assert store.latest("car1").lat == 27.0
    assert store.latest("car2").lat == 28.0


def test_mqtt_ingest_moves_the_tracker_on_real_tables(store, monkeypatch):
    from app import iot
    monkeypatch.setattr(iot, "store", store)
    store.add_vehicle("my-car", owner_id="user-1")
    store.assign("tracker1", "my-car")   # by hand, VIN not known yet

    def send(minute, vin):
        msg = {"device_id": "tracker1", "ts": f"2026-12-07T12:{minute:02d}:00Z", "lat": 27.95, "lon": -82.46,
               "speed_mph": minute, "vin": vin, "topic_device": "tracker1"}
        return iot.handler(msg, None)

    assert send(1, "W1KAF4GB3NR000000") == {"accepted": 1}   # my-car learns its VIN
    assert send(2, "WP0ZZZ99ZTS390000") == {"accepted": 1}   # a car nobody has seen: a new vehicle
    assert send(3, "W1KAF4GB3NR000000") == {"accepted": 1}   # back in my-car, found by its VIN
    other = iot.new_vehicle_id("WP0ZZZ99ZTS390000")
    assert store.latest("my-car").speed_mph == 3
    assert store.latest(other).speed_mph == 2
    assert store.owner_of("my-car") == "user-1" and store.owner_of(other) is None
    assert store.vehicle("my-car")["device_id"] == "tracker1" and "device_id" not in store.vehicle(other)


def test_save_then_latest_returns_newest(store):
    store.save("car1", [reading(0), reading(5, lat=28.0)])
    latest = store.latest("car1")
    assert latest.lat == 28.0
    assert latest.ts == datetime(2026, 12, 3, 12, 5, tzinfo=timezone.utc)


def test_resent_reading_does_not_duplicate(store):
    resent = reading(0, fault_codes=["P0420"])
    store.save("car1", [resent])
    store.save("car1", [resent])  # same vehicle + ts, as if the first send was never acknowledged
    assert len(store.recent_faults("car1")) == 1


def test_recent_faults_only_returns_readings_with_codes(store):
    store.save("car1", [reading(0), reading(1, fault_codes=["P0420"]), reading(2)])
    faults = store.recent_faults("car1")
    assert [f.fault_codes for f in faults] == [["P0420"]]

def test_duplicate_in_same_batch_is_saved_once(store):
    resent = reading(0, fault_codes=["P0420"])
    store.save("car1", [resent, resent])  # a backlog upload can repeat a reading in one batch
    assert len(store.recent_faults("car1")) == 1


def test_recent_faults_respects_limit(store):
    store.save("car1", [reading(m, fault_codes=["P0420"]) for m in range(3)])
    assert len(store.recent_faults("car1", limit=2)) == 2

def test_readings_between_keeps_the_start_and_drops_the_end(store):
    store.save("car1", [reading(m) for m in range(10)])
    at = lambda minute: datetime(2026, 12, 3, 12, minute, tzinfo=timezone.utc)
    assert [r.ts.minute for r in store.readings_between("car1", at(3), at(6))] == [3, 4, 5]


def test_daily_totals_live_on_the_vehicle_row_and_leave_the_rest_alone(store):
    totals = {"trips": 2, "driving_hours": 1.25, "idle_hours": 0.2, "distance_miles": 41.7,
              "fuel_gallons": 1.84, "idle_fuel_gallons": 0.11, "fuel_hours": 1.45}
    store.add_vehicle("car1", vin="WP0ZZZ99ZTS390000", owner_id="user-1")
    store.add_vehicle("car2")
    assert store.daily("car1") == {}
    store.save_daily("car1", {"2026-12-03": totals, "2026-12-05": {**totals, "trips": 1}})
    assert store.daily("car1") == {"2026-12-03": totals, "2026-12-05": {**totals, "trips": 1}}
    assert store.daily("car2") == {}
    assert store.owner_of("car1") == "user-1" and store.vehicle_for_vin("WP0ZZZ99ZTS390000") == "car1"   # the owner and VIN are untouched
    store.add_vehicle("car1", owner_id="user-2")                                                        # and changing them keeps the totals
    assert len(store.daily("car1")) == 2
    assert [car["id"] for car in store.all_vehicles(owner_id="user-2")] == ["car1"]

def test_owner_can_be_set_and_taken_away(store):
    store.add_vehicle("car1", owner_id="user-1")
    store.set_owner("car1", "user-2")
    assert store.owner_of("car1") == "user-2" and store.all_vehicles()[0]["ownerId"] == "user-2"
    store.set_owner("car1", None)
    assert store.owner_of("car1") is None and store.all_vehicles(owner_id="user-2") == []


def test_all_devices_lists_every_tracker_with_its_car(store):
    store.add_device("tracker2")
    store.assign("tracker1", "car1", vin="WP0ZZZ99ZTS390000")
    assert [(d["id"], d["vehicleId"], d["vin"]) for d in store.all_devices()] == [
        ("tracker1", "car1", "WP0ZZZ99ZTS390000"), ("tracker2", None, None)]    


def test_last_known_values_survive_while_parked(store, monkeypatch):
    from app import iot
    from app.models import VehicleStatus
    monkeypatch.setattr(iot, "store", store)
    store.assign("tracker1", "car1")

    def send(minute, **values):
        iot.handler({"device_id": "tracker1", "ts": f"2026-12-07T12:{minute:02d}:00Z", "lat": 27.95, "lon": -82.46,
                     "topic_device": "tracker1", **values}, None)

    send(1, fuel_pct=40.0, battery_v=14.2, odometer_mi=53654.8, rpm=700)   # engine on
    send(2, battery_v=12.6)                                                # only the battery answers
    send(3)                                                                # engine off
    send(4)
    status = VehicleStatus.from_reading("car1", store.latest("car1"))
    assert (status.fuelPercent, status.batteryVolts, status.odometerMiles) == (40.0, 12.6, 53654.8)
    assert {name: t.minute for name, t in status.statTimes.items()} == {
        "fuelPercent": 1, "batteryVolts": 2, "odometerMiles": 1}
    assert status.time.minute == 4 and status.rpm is None     # location is current, and an old rpm is never repeated
    assert store.latest("car1").fuel_pct is None              # the reading itself still says what the car really sent



def test_tracker_online_keeps_only_the_newest_change(store):
    at = lambda minute: datetime(2026, 12, 23, 15, minute, tzinfo=timezone.utc)
    store.assign("tracker1", "car1")
    assert store.set_online("tracker1", True, at(1)) is True
    assert store.set_online("tracker1", False, at(5)) is True
    assert store.set_online("tracker1", True, at(3)) is False       # an older event, delivered late
    assert store.set_online("tracker1", False, at(5)) is False      # the same event, delivered twice
    assert store.device("tracker1")["online"] is False and store.device("tracker1")["vehicle_id"] == "car1"
    assert store.set_online("some-browser", True, at(6)) is False   # not a tracker: no row is made for it
    assert store.device("some-browser") == {}