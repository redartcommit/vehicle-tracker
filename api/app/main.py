import hashlib
import hmac
import os
import json
import re
import urllib.error
import urllib.request

from .auth import caller_from_token, looks_like_jwt
from .tickets import make_ticket, ticket_vehicle
from fastapi import Depends, FastAPI, Header, HTTPException
from mangum import Mangum
from fastapi.middleware.cors import CORSMiddleware
from .models import VehicleStatus
from .store import InMemoryStore
from datetime import datetime, timedelta, timezone
from .trips import latest_trip

app = FastAPI(title="Sammy Telemetry API", version="0.1.0")

# Browsers ask permission (an OPTIONS "preflight") before sending a key or ticket header from another site.
# API Gateway passes that question through to us, so the app has to answer it.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://sammy-telematics.surge.sh", "http://localhost:8000"],
    allow_methods=["GET"],
    allow_headers=["x-api-key", "authorization"],
    max_age=3600,
)

def make_store():
    # On Lambda, Terraform sets STORE_DB=dynamo plus the table names. Locally and in tests, use memory.
    if os.environ.get("STORE_DB") == "dynamo":
        from .dynamo_store import DynamoStore
        return DynamoStore(
            os.environ["TELEMATICS_TABLE"],
            os.environ["VEHICLES_TABLE"],
            os.environ.get("DEVICES_TABLE"),   # only the MQTT ingest Lambda gets this one
        )
    return InMemoryStore()

store = make_store()


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def require_read_key(x_api_key: str | None = Header(default=None)) -> None:
    """Allow GET requests only with the correct X-Api-Key, else 401."""
    hashes = [h for h in os.environ.get("READ_KEY_HASHES", "").split(",") if h]
    if not hashes:
        raise HTTPException(503, "read key not configured")
    incoming = hash_key(x_api_key or "")
    if not any(hmac.compare_digest(incoming, h) for h in hashes):
        raise HTTPException(401, "invalid read key")

def bearer_token(authorization: str | None) -> str | None:
    """The token from an "Authorization: Bearer <token>" header, if there is one."""
    if authorization and authorization.startswith("Bearer "):
        return authorization.removeprefix("Bearer ")
    return None


def require_owner(
    vehicle_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Allow a vehicle's owner or an admin (signed in), or the read key. A dashboard ticket is not enough."""
    token = bearer_token(authorization)
    if token and looks_like_jwt(token):
        caller = caller_from_token(token)
        if caller.is_admin or store.owner_of(vehicle_id) == caller.user_id:
            return
        raise HTTPException(403, "you can only see your own vehicles")   # same answer whether the car exists or not
    if token:
        raise HTTPException(401, "sign in first")
    require_read_key(x_api_key)


def require_reader(
    vehicle_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Allow one vehicle's GET routes to everyone require_owner allows, plus a dashboard ticket for that vehicle."""
    token = bearer_token(authorization)
    if token and not looks_like_jwt(token):
        if ticket_vehicle(token) == vehicle_id:
            return
        raise HTTPException(401, "ticket is invalid or expired")
    require_owner(vehicle_id, x_api_key, authorization)


def fleet_scope(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> str | None:
    """Whose cars the vehicle list shows: None means every car (admins, the read key), else one owner's user ID."""
    token = bearer_token(authorization)
    if token and looks_like_jwt(token):
        caller = caller_from_token(token)
        return None if caller.is_admin else caller.user_id
    require_read_key(x_api_key)   # tickets only ever cover one car, so they can't open the list
    return None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/vehicles/{vehicle_id}/location", dependencies=[Depends(require_reader)])
def get_location(vehicle_id: str):
    r = store.latest(vehicle_id)
    if r is None:
        raise HTTPException(status_code=404, detail="no readings")
    # Shaped loosely like Samsara's vehicle location response
    return {
        "data": {
            "id": vehicle_id,
            "location": {
                "time": r.ts.isoformat(),
                "latitude": r.lat,
                "longitude": r.lon,
                "speedMph": r.speed_mph,
            },
        }
    }


@app.get("/vehicles/{vehicle_id}/faults", dependencies=[Depends(require_reader)])
def get_faults(vehicle_id: str, limit: int = 20):
    faults = store.recent_faults(vehicle_id, limit)
    return {
        "data": {
            "id": vehicle_id,
            "faults": [{"time": r.ts.isoformat(), "codes": r.fault_codes} for r in faults],
        }
    }


@app.get("/me")
def me(authorization: str | None = Header(default=None)):
    """Who the API thinks you are, from your sign-in token."""
    token = bearer_token(authorization)
    if not token or not looks_like_jwt(token):
        raise HTTPException(401, "sign in first")
    caller = caller_from_token(token)
    return {"data": {"userId": caller.user_id, "admin": caller.is_admin}}


@app.get("/vehicles")
def all_vehicles(limit: int = 100, owner_id: str | None = Depends(fleet_scope)):
    # Newest registered first, each with its VIN and the tracker that's in it.
    return {"data": {"vehicles": store.all_vehicles(limit, owner_id=owner_id)}}


@app.get("/vehicles/{vehicle_id}/status", dependencies=[Depends(require_reader)])
def get_status(vehicle_id: str):
    r = store.latest(vehicle_id)
    if r is None:
        raise HTTPException(status_code=404, detail="no readings")
    return {"data": VehicleStatus.from_reading(vehicle_id, r)}


@app.get("/vehicles/{vehicle_id}/trips/latest", dependencies=[Depends(require_reader)])
def get_latest_trip(vehicle_id: str):
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    trip = latest_trip(store.readings_since(vehicle_id, since))
    if trip is None:
        raise HTTPException(status_code=404, detail="no trips in the last 24 hours")
    return {"data": {"id": vehicle_id, "trip": trip}}


@app.post("/vehicles/{vehicle_id}/dashboard-ticket", dependencies=[Depends(require_owner)])
def create_dashboard_ticket(vehicle_id: str):
    """Give the vehicle's owner a short-lived ticket that only reads this one vehicle. A ticket can't make more tickets."""
    if not os.environ.get("TICKET_SECRET"):
        raise HTTPException(503, "tickets not configured")
    ticket, expires = make_ticket(vehicle_id)
    expires_at = datetime.fromtimestamp(expires, timezone.utc).isoformat()
    return {"data": {"id": vehicle_id, "ticket": ticket, "expiresAt": expires_at}}


@app.get("/vehicles/{vehicle_id}/model-link", dependencies=[Depends(require_reader)])
def get_model_link(vehicle_id: str, uid: str):
    """Swap a Sketchfab model ID for a temporary download link, using the token only this server holds."""
    token = os.environ.get("SKETCHFAB_TOKEN")
    if not token:
        raise HTTPException(503, "Sketchfab token not configured")
    if not re.fullmatch(r"[0-9a-f]{32}", uid):
        raise HTTPException(422, "not a Sketchfab model ID")
    request = urllib.request.Request(
        f"https://api.sketchfab.com/v3/models/{uid}/download",
        headers={"Authorization": f"Token {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            links = json.load(response)
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Sketchfab answered {e.code}") from e
    except urllib.error.URLError as e:
        raise HTTPException(502, "couldn't reach Sketchfab") from e
    link = links.get("glb") or links.get("gltf")
    if not link:
        raise HTTPException(502, "that model has no download")
    return {"data": {"url": link["url"], "size": link.get("size")}}


handler = Mangum(app)  # Lambda entry point