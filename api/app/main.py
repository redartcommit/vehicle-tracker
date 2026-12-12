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
from .models import Reading, VehicleStatus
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
        return DynamoStore(os.environ["TELEMATICS_TABLE"], os.environ["DEVICES_TABLE"])
    return InMemoryStore()

store = make_store()


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# Local dev: register one device from env vars so you can test without a database.
if os.environ.get("DEV_DEVICE_KEY"):
    store.register_device(
        os.environ.get("DEV_DEVICE_ID", "dev-car"),
        hash_key(os.environ["DEV_DEVICE_KEY"]),
    )
    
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


def require_reader(
    device_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Allow one vehicle's GET routes to a signed-in admin, a dashboard ticket for that vehicle, or the read key."""
    token = bearer_token(authorization)
    if token and looks_like_jwt(token):
        if not caller_from_token(token).is_admin:
            raise HTTPException(403, "you can only see your own vehicles")   # owners arrive in the next step
        return
    if token:
        if ticket_vehicle(token) == device_id:
            return
        raise HTTPException(401, "ticket is invalid or expired")
    require_read_key(x_api_key)


def require_fleet_reader(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Allow the full vehicle list to a signed-in admin or the read key. Tickets only ever cover one car."""
    token = bearer_token(authorization)
    if token and looks_like_jwt(token):
        if not caller_from_token(token).is_admin:
            raise HTTPException(403, "you can only see your own vehicles")   # owners arrive in the next step
        return
    require_read_key(x_api_key)


def authenticate_device(x_device_key: str | None = Header(default=None)) -> str:
    """Return the device_id that owns this key, or reject with 401."""
    if not x_device_key:
        raise HTTPException(status_code=401, detail="missing device key")
    device_id = store.device_for_key_hash(hash_key(x_device_key))
    if device_id is None:
        raise HTTPException(status_code=401, detail="unknown device key")
    return device_id


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/telematics", status_code=202)
def post_telematics(
    body: Reading | list[Reading],
    device_id: str = Depends(authenticate_device),
):
    
    readings = body if isinstance(body, list) else [body]
    # A device may only post its own readings.
    if any(r.device_id != device_id for r in readings):
        raise HTTPException(status_code=403, detail="device_id does not match key")
    store.save(readings)
    return {"accepted": len(readings)}


@app.get("/vehicles/{device_id}/location", dependencies=[Depends(require_reader)])
def get_location(device_id: str):
    r = store.latest(device_id)
    if r is None:
        raise HTTPException(status_code=404, detail="no readings")
    # Shaped loosely like Samsara's vehicle location response
    return {
        "data": {
            "id": device_id,
            "location": {
                "time": r.ts.isoformat(),
                "latitude": r.lat,
                "longitude": r.lon,
                "speedMph": r.speed_mph,
            },
        }
    }


@app.get("/vehicles/{device_id}/faults", dependencies=[Depends(require_reader)])
def get_faults(device_id: str, limit: int = 20):
    faults = store.recent_faults(device_id, limit)
    return {
        "data": {
            "id": device_id,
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

@app.get("/vehicles", dependencies=[Depends(require_fleet_reader)])
def all_vehicles(limit: int = 100):
    # Newest registered first. The date comes from the devices table, the VIN from the car's latest reading.
    vehicles = store.all_devices(limit)
    for v in vehicles:
        latest = store.latest(v["id"])  # one extra lookup per car, fine for a small fleet
        v["vin"] = latest.vin if latest else None
    return {"data": {"vehicles": vehicles}}       


@app.get("/vehicles/{device_id}/status", dependencies=[Depends(require_reader)])
def get_status(device_id: str):
    r = store.latest(device_id)
    if r is None:
        raise HTTPException(status_code=404, detail="no readings")
    return {"data": VehicleStatus.from_reading(r)}


@app.get("/vehicles/{device_id}/trips/latest", dependencies=[Depends(require_reader)])
def get_latest_trip(device_id: str):
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    trip = latest_trip(store.readings_since(device_id, since))
    if trip is None:
        raise HTTPException(status_code=404, detail="no trips in the last 24 hours")
    return {"data": {"id": device_id, "trip": trip}}


@app.post("/vehicles/{device_id}/dashboard-ticket", dependencies=[Depends(require_read_key)])
def create_dashboard_ticket(device_id: str):
    """Trade the read key for a short-lived ticket that only reads this one vehicle."""
    if not os.environ.get("TICKET_SECRET"):
        raise HTTPException(503, "tickets not configured")
    ticket, expires = make_ticket(device_id)
    expires_at = datetime.fromtimestamp(expires, timezone.utc).isoformat()
    return {"data": {"id": device_id, "ticket": ticket, "expiresAt": expires_at}}


@app.get("/vehicles/{device_id}/model-link", dependencies=[Depends(require_reader)])
def get_model_link(device_id: str, uid: str):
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


handler = Mangum(app)  # Lambda entry point (used from Day 2)