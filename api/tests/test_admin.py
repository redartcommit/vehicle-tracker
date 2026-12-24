import pytest
from fastapi.testclient import TestClient

from app.handlers import admin
from app.services import people
from app.services.database import database
from conftest import ADMIN, owner_of, token

client = TestClient(admin.app)
PEOPLE = [{"userId": "user-1", "email": "one@example.com", "admin": False, "status": "CONFIRMED", "enabled": True, "createdAt": "2026-12-01T00:00:00+00:00"}]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    database.add_vehicle("car1", owner_id="user-1")
    database.add_tracker("tracker1")
    monkeypatch.setattr(people, "list_people", lambda: PEOPLE)


@pytest.mark.parametrize("call", [
    lambda headers: client.get("/admin/overview", headers=headers),
    lambda headers: client.post("/admin/people", headers=headers, json={"email": "new@example.com"}),
    lambda headers: client.put("/admin/vehicles/car9", headers=headers, json={}),
])
def test_only_admins_get_in(call):
    assert call({}).status_code == 401            # not signed in
    assert call(token()).status_code == 403       # signed in, but an ordinary owner
    assert database.get_vehicle("car9") == {}       # and nothing was changed


def test_overview_lists_people_vehicles_and_trackers():
    database.assign_tracker("tracker1", "car1")
    data = client.get("/admin/overview", headers=ADMIN).json()["data"]
    assert data["people"] == PEOPLE
    assert [(v["id"], v["ownerId"], v["deviceId"]) for v in data["vehicles"]] == [("car1", "user-1", "tracker1")]
    assert [(t["id"], t["vehicleId"]) for t in data["trackers"]] == [("tracker1", "car1")]


def test_invite_a_person(monkeypatch):
    asked = []
    monkeypatch.setattr(people, "invite_person", lambda email, admin=False: asked.append((email, admin)) or {"userId": "user-2", "email": email, "admin": admin})
    response = client.post("/admin/people", headers=ADMIN, json={"email": "Driver@Example.com", "admin": True})
    assert response.status_code == 201 and response.json()["data"]["email"] == "driver@example.com"
    assert asked == [("driver@example.com", True)]                      # emails are stored in lower case
    assert client.post("/admin/people", headers=ADMIN, json={"email": "not an email"}).status_code == 422


def test_inviting_someone_twice_is_a_409(monkeypatch):
    def taken(email, admin=False):
        raise people.AlreadyInvited(email)
    monkeypatch.setattr(people, "invite_person", taken)
    assert client.post("/admin/people", headers=ADMIN, json={"email": "one@example.com"}).status_code == 409


def test_register_a_vehicle_with_its_owner_and_tracker():
    response = client.put("/admin/vehicles/drivers-car", headers=ADMIN, json={"owner_id": "user-1", "device_id": "tracker1"})
    assert response.status_code == 200
    car = response.json()["data"]
    assert (car["id"], car["ownerId"], car["deviceId"], car["vin"]) == ("drivers-car", "user-1", "tracker1", None)
    assert database.get_tracker("tracker1")["vehicle_id"] == "drivers-car"


def test_moving_a_tracker_takes_it_out_of_the_old_car():
    database.assign_tracker("tracker1", "car1")
    client.put("/admin/vehicles/car2", headers=ADMIN, json={"device_id": "tracker1"})
    cars = {v["id"]: v["deviceId"] for v in client.get("/admin/overview", headers=ADMIN).json()["data"]["vehicles"]}
    assert cars == {"car1": None, "car2": "tracker1"}


def test_only_the_fields_sent_are_changed():
    database.assign_tracker("tracker1", "car1")
    client.put("/admin/vehicles/car1", headers=ADMIN, json={})                      # nothing sent: nothing changes
    assert owner_of("car1") == "user-1" and database.get_vehicle("car1")["device_id"] == "tracker1"
    client.put("/admin/vehicles/car1", headers=ADMIN, json={"owner_id": None})      # null: take the owner away
    assert owner_of("car1") is None and database.get_vehicle("car1")["device_id"] == "tracker1"


def test_a_typo_changes_nothing():
    assert client.put("/admin/vehicles/car9", headers=ADMIN, json={"owner_id": "nobody"}).status_code == 404
    assert client.put("/admin/vehicles/car9", headers=ADMIN, json={"device_id": "no-such-tracker"}).status_code == 404
    assert client.put("/admin/vehicles/bad*name", headers=ADMIN, json={}).status_code == 422
    assert client.put("/admin/vehicles/car9", headers=ADMIN, json={"vin": "TOO-SHORT"}).status_code == 422
    assert database.get_vehicle("car9") == {} and database.get_vehicle("bad*name") == {}
