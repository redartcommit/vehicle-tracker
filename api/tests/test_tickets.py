import pytest
from fastapi.testclient import TestClient

from app import main
from app.main import hash_key
from app.models import Reading
from app.tickets import make_ticket, ticket_vehicle

READ_KEY = "test-read-key"
READ = {"X-Api-Key": READ_KEY}
client = TestClient(main.app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("READ_KEY_HASHES", hash_key(READ_KEY))
    monkeypatch.setenv("TICKET_SECRET", "test-secret")
    main.store.reset()
    main.store.add_vehicle("car1")
    main.store.save("car1", [Reading(device_id="tracker1", ts="2026-11-23T12:00:00Z", lat=27.95, lon=-82.46)])


def bearer(ticket):
    return {"Authorization": f"Bearer {ticket}"}


def test_ticket_needs_a_sign_in_or_the_read_key():
    assert client.post("/vehicles/car1/dashboard-ticket").status_code == 401


def test_a_ticket_cannot_make_another_ticket():
    ticket = client.post("/vehicles/car1/dashboard-ticket", headers=READ).json()["data"]["ticket"]
    assert client.post("/vehicles/car1/dashboard-ticket", headers=bearer(ticket)).status_code == 401


def test_ticket_reads_its_own_vehicle_only():
    ticket = client.post("/vehicles/car1/dashboard-ticket", headers=READ).json()["data"]["ticket"]
    assert client.get("/vehicles/car1/status", headers=bearer(ticket)).status_code == 200
    assert client.get("/vehicles/car2/status", headers=bearer(ticket)).status_code == 401
    assert client.get("/vehicles", headers=bearer(ticket)).status_code == 401      # the full list still needs the read key


def test_expired_or_edited_ticket_is_rejected():
    expired, _ = make_ticket("car1", minutes=-1)
    assert client.get("/vehicles/car1/status", headers=bearer(expired)).status_code == 401
    good, _ = make_ticket("car1")
    facts, signature = good.split(".")
    other_facts = make_ticket("car2")[0].split(".")[0]
    assert ticket_vehicle(good) == "car1"
    assert ticket_vehicle(f"{other_facts}.{signature}") is None                     # car2's facts with car1's signature
    assert ticket_vehicle("garbage") is None


def test_read_key_still_works():
    assert client.get("/vehicles/car1/status", headers=READ).status_code == 200


def test_model_link_checks_the_uid_and_needs_a_token(monkeypatch):
    assert client.get("/vehicles/car1/model-link?uid=abc", headers=READ).status_code == 503   # no token set
    monkeypatch.setenv("SKETCHFAB_TOKEN", "x")
    assert client.get("/vehicles/car1/model-link?uid=not-a-model-id", headers=READ).status_code == 422