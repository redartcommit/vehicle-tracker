import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth, main
from app.main import hash_key
from app.models import Reading

ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_test"
CLIENT = "dashboard-client"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)   # stands in for Cognito's signing key
client = TestClient(main.app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("COGNITO_CLIENT_IDS", CLIENT)
    monkeypatch.setenv("READ_KEY_HASHES", hash_key("test-read-key"))
    monkeypatch.setattr(auth, "signing_key", lambda token, issuer: KEY.public_key())   # skip the JWKS download
    main.store.reset()
    main.store.add_vehicle("car1")
    main.store.save("car1", [Reading(device_id="tracker1", ts="2026-11-23T12:00:00Z", lat=27.95, lon=-82.46)])


def token(groups=(), key=KEY, **changes):
    claims = {"sub": "user-1", "iss": ISSUER, "token_use": "access", "client_id": CLIENT,
              "exp": int(time.time()) + 3600, "cognito:groups": list(groups), **changes}
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}


def test_me_says_who_you_are():
    assert client.get("/me", headers=token(["admins"])).json()["data"] == {"userId": "user-1", "admin": True}
    assert client.get("/me", headers=token()).json()["data"]["admin"] is False
    assert client.get("/me").status_code == 401


def test_admin_sees_any_car_and_the_list():
    assert client.get("/vehicles/car1/status", headers=token(["admins"])).status_code == 200
    assert client.get("/vehicles", headers=token(["admins"])).status_code == 200


def test_owner_sees_only_their_own_cars():
    main.store.add_vehicle("car2", owner_id="user-1")   # user-1 owns car2, not car1
    assert client.get("/vehicles/car2/status", headers=token()).status_code == 404   # allowed in, just no readings yet
    assert client.get("/vehicles/car1/status", headers=token()).status_code == 403
    assert client.get("/vehicles/nope/status", headers=token()).status_code == 403   # can't tell a missing car from someone else's
    listed = client.get("/vehicles", headers=token()).json()["data"]["vehicles"]
    assert [v["id"] for v in listed] == ["car2"]


def test_signed_in_with_no_cars_sees_an_empty_list():
    assert client.get("/vehicles", headers=token()).json()["data"]["vehicles"] == []


def test_admin_list_shows_every_car():
    main.store.add_vehicle("car2", owner_id="someone-else")
    listed = client.get("/vehicles", headers=token(["admins"])).json()["data"]["vehicles"]
    assert sorted(v["id"] for v in listed) == ["car1", "car2"]


@pytest.mark.parametrize("bad", [
    {"exp": int(time.time()) - 10},           # expired
    {"iss": "https://evil.example.com"},      # another user pool
    {"token_use": "id"},                      # an ID token, not an access token
    {"client_id": "someone-elses-app"},       # issued to an app we don't know
])
def test_bad_tokens_are_rejected(bad):
    assert client.get("/vehicles/car1/status", headers=token(["admins"], **bad)).status_code == 401


def test_token_signed_by_someone_else_is_rejected():
    forger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert client.get("/vehicles/car1/status", headers=token(["admins"], key=forger)).status_code == 401


def test_read_key_still_works():
    assert client.get("/vehicles", headers={"X-Api-Key": "test-read-key"}).status_code == 200

def test_token_with_an_audience_is_accepted():
    # A token Claude gets for the MCP server names that server in "aud". The API checks client_id instead.
    assert client.get("/vehicles", headers=token(["admins"], aud="https://example.com/mcp")).status_code == 200


def test_owner_can_get_a_dashboard_ticket_for_their_car_only(monkeypatch):
    monkeypatch.setenv("TICKET_SECRET", "test-secret")
    main.store.add_vehicle("car2", owner_id="user-1")
    assert client.post("/vehicles/car2/dashboard-ticket", headers=token()).status_code == 200
    assert client.post("/vehicles/car1/dashboard-ticket", headers=token()).status_code == 403