from datetime import datetime, timezone

import boto3
import pytest
from moto import mock_aws

from app.dynamo_store import DynamoStore
from app.models import Reading
from app.dynamo_store import DynamoStore, RETENTION_DAYS

TELEMATICS = "test-telematics"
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
        # Same keys as infra/main.tf.
        db.create_table(
            TableName=TELEMATICS,
            KeySchema=[
                {"AttributeName": "device_id", "KeyType": "HASH"},
                {"AttributeName": "ts", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "device_id", "AttributeType": "S"},
                {"AttributeName": "ts", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        db.create_table(
            TableName=DEVICES,
            KeySchema=[{"AttributeName": "key_hash", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "key_hash", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield DynamoStore(TELEMATICS, DEVICES)


def reading(minute: int, **extra) -> Reading:
    ts = datetime(2026, 12, 3, 12, minute, tzinfo=timezone.utc)
    fields = {"device_id": "car1", "ts": ts, "lat": 27.87, "lon": -82.33, }
    return Reading(**{**fields, **extra})  # extra overrides the defaults

def test_every_reading_field_survives_the_round_trip(store):
    full = reading(
        1,
        speed_mph=42.5, rpm=1800, coolant_c=88.0,
        fuel_pct=13.3, battery_v=14.7, odometer_mi=53654.8,
        vin="WP0ZZZ99ZTS390000",
        fault_codes=["P0420"], on_battery=True, fuel_rate_gph=0.4,
    )
    # Guard: if a field is added to Reading, it must be added to this sample too.
    assert full.model_fields_set == set(Reading.model_fields)

    store.save([full])
    assert store.latest("car1") == full

def test_saved_reading_gets_an_expiry_for_ttl(store):
    r = reading(1)
    store.save([r])
    # Read the raw item, since expires_at isn't part of the Reading model.
    items = boto3.resource("dynamodb").Table(TELEMATICS).scan()["Items"]
    assert len(items) == 1
    assert items[0]["expires_at"] == int(r.ts.timestamp()) + RETENTION_DAYS * 86400


def test_all_device_ids_empty(store):
    assert store.all_device_ids() == []


def test_all_device_ids_lists_registered_cars(store):
    store.register_device("car1", "hash-a")
    store.register_device("car2", "hash-b")
    assert sorted(store.all_device_ids()) == ["car1", "car2"]


def test_all_device_ids_one_entry_per_car(store):
    store.register_device("car1", "hash-a")
    store.register_device("car1", "hash-b")  # same car, second key
    assert store.all_device_ids() == ["car1"]


def test_all_device_ids_respects_limit(store):
    for i in range(5):
        store.register_device(f"car{i}", f"hash-{i}")
    assert len(store.all_device_ids(limit=3)) == 3


def test_device_for_key_hash(store):
    store.register_device("car1", "hash-a")
    assert store.device_for_key_hash("hash-a") == "car1"
    assert store.device_for_key_hash("nope") is None


def test_save_then_latest_returns_newest(store):
    store.save([reading(0), reading(5, lat=28.0)])
    latest = store.latest("car1")
    assert latest.lat == 28.0
    assert latest.ts == datetime(2026, 12, 3, 12, 5, tzinfo=timezone.utc)


def test_resent_reading_does_not_duplicate(store):
    resent = reading(0, fault_codes=["P0420"])
    store.save([resent])
    store.save([resent])  # same device_id + ts, as if the 202 never arrived
    assert len(store.recent_faults("car1")) == 1


def test_recent_faults_only_returns_readings_with_codes(store):
    store.save([reading(0), reading(1, fault_codes=["P0420"]), reading(2)])
    faults = store.recent_faults("car1")
    assert [f.fault_codes for f in faults] == [["P0420"]]

def test_duplicate_in_same_batch_is_saved_once(store):
    resent = reading(0, fault_codes=["P0420"])
    store.save([resent, resent])  # a backlog upload can repeat a reading in one batch
    assert len(store.recent_faults("car1")) == 1


def test_recent_faults_respects_limit(store):
    store.save([reading(m, fault_codes=["P0420"]) for m in range(3)])
    assert len(store.recent_faults("car1", limit=2)) == 2