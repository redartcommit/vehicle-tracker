import pytest
from fastapi.testclient import TestClient

from app.access.tickets import make_ticket, vehicle_for_ticket
from app.handlers import api
from app.logic.readings import Reading
from app.services.database import database
from conftest import ADMIN

client = TestClient(api.app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("TICKET_SECRET", "test-secret")
    database.add_vehicle("car1")
    database.save_readings("car1", [Reading(device_id="tracker1", ts="2026-11-23T12:00:00Z", lat=27.95, lon=-82.46)])


def bearer(ticket):
    return {"Authorization": f"Bearer {ticket}"}


def test_ticket_needs_a_sign_in():
    assert client.post("/vehicles/car1/dashboard-ticket").status_code == 401


def test_a_ticket_cannot_make_another_ticket():
    ticket = client.post("/vehicles/car1/dashboard-ticket", headers=ADMIN).json()["data"]["ticket"]
    assert client.post("/vehicles/car1/dashboard-ticket", headers=bearer(ticket)).status_code == 401


def test_ticket_reads_its_own_vehicle_only():
    ticket = client.post("/vehicles/car1/dashboard-ticket", headers=ADMIN).json()["data"]["ticket"]
    assert client.get("/vehicles/car1/status", headers=bearer(ticket)).status_code == 200
    assert client.get("/vehicles/car2/status", headers=bearer(ticket)).status_code == 401
    assert client.get("/vehicles", headers=bearer(ticket)).status_code == 401      # the full list needs a sign-in


def test_expired_or_edited_ticket_is_rejected():
    expired, _ = make_ticket("car1", minutes=-1)
    assert client.get("/vehicles/car1/status", headers=bearer(expired)).status_code == 401
    good, _ = make_ticket("car1")
    facts, signature = good.split(".")
    other_facts = make_ticket("car2")[0].split(".")[0]
    assert vehicle_for_ticket(good) == "car1"
    assert vehicle_for_ticket(f"{other_facts}.{signature}") is None                     # car2's facts with car1's signature
    assert vehicle_for_ticket("garbage") is None


def test_model_link_checks_the_uid_and_needs_a_token(monkeypatch):
    assert client.get("/vehicles/car1/model-link?uid=abc", headers=ADMIN).status_code == 503   # no token set
    monkeypatch.setenv("SKETCHFAB_TOKEN", "x")
    assert client.get("/vehicles/car1/model-link?uid=not-a-model-id", headers=ADMIN).status_code == 422
