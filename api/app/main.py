import os
import json
import re
import urllib.error
import urllib.request

from .auth import Caller, caller_from_token, looks_like_jwt
from .tickets import make_ticket, ticket_vehicle
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from mangum import Mangum
from fastapi.middleware.cors import CORSMiddleware
from .models import VehicleStatus
from .store import InMemoryStore
from datetime import datetime, timedelta, timezone
from .trips import latest_trip
from .usage import KEEP_DAYS, summarize, totals_for

app = FastAPI(title="Sammy Telemetry API", version="0.1.0")

# Browsers ask permission (an OPTIONS "preflight") before sending a sign-in token or ticket from another site.
# API Gateway passes that question through to us, so the app has to answer it.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://sammy-telematics.surge.sh", "http://localhost:8000"],
    allow_methods=["GET"],
    allow_headers=["authorization"],
    max_age=3600,
)


def make_store():
    # On Lambda, Terraform sets STORE_DB=dynamo plus the table names. Locally and in tests, use memory.
    if os.environ.get("STORE_DB") == "dynamo":
        from .dynamo_store import DynamoStore
        return DynamoStore(
            os.environ["TELEMATICS_TABLE"],
            os.environ["VEHICLES_TABLE"],
            os.environ.get("DEVICES_TABLE"),  
        )
    return InMemoryStore()

store = make_store()


def bearer_token(authorization: str | None) -> str | None:
    """The token from an "Authorization: Bearer <token>" header, if there is one."""
    if authorization and authorization.startswith("Bearer "):
        return authorization.removeprefix("Bearer ")
    return None


def signed_in(authorization: str | None = Header(default=None)) -> Caller:
    """The person making this request, from their Cognito sign-in token. No token, or a ticket: 401."""
    token = bearer_token(authorization)
    if not token or not looks_like_jwt(token):
        raise HTTPException(401, "sign in first")
    return caller_from_token(token)


def require_owner(vehicle_id: str, authorization: str | None = Header(default=None)) -> None:
    """Allow a vehicle's owner, or an admin. A dashboard ticket is not enough."""
    caller = signed_in(authorization)
    if not caller.is_admin and store.owner_of(vehicle_id) != caller.user_id:
        raise HTTPException(403, "you can only see your own vehicles")   # same answer whether the car exists or not


def require_reader(vehicle_id: str, authorization: str | None = Header(default=None)) -> None:
    """Allow one vehicle's GET routes to its owner or an admin, or to a dashboard ticket for that vehicle."""
    token = bearer_token(authorization)
    if token and not looks_like_jwt(token):
        if ticket_vehicle(token) == vehicle_id:
            return
        raise HTTPException(401, "ticket is invalid or expired")
    require_owner(vehicle_id, authorization)


def fleet_scope(caller: Caller = Depends(signed_in)) -> str | None:
    """Whose cars the vehicle list shows: None means every car (admins), else one owner's user ID."""
    return None if caller.is_admin else caller.user_id


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def me(caller: Caller = Depends(signed_in)):
    """Who the API thinks you are, from your sign-in token."""
    return {"data": {"userId": caller.user_id, "admin": caller.is_admin}}


@app.get("/vehicles")
def all_vehicles(limit: int = 100, owner_id: str | None = Depends(fleet_scope)):
    # Newest registered first, each with its VIN and the tracker that's in it.
    return {"data": {"vehicles": store.all_vehicles(limit, owner_id=owner_id)}}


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


def tracker_of(vehicle_id: str) -> dict | None:
    """The tracker in this vehicle, and whether it's online. None if there's no tracker in it."""
    device_id = store.vehicle(vehicle_id).get("device_id")
    if not device_id:
        return None
    device = store.device(device_id)
    return {"id": device_id, "online": device.get("online"), "since": device.get("online_since")}   # online None = not known yet

@app.get("/vehicles/{vehicle_id}/status", dependencies=[Depends(require_reader)])
def get_status(vehicle_id: str):
    r = store.latest(vehicle_id)
    if r is None:
        raise HTTPException(status_code=404, detail="no readings")
    return {"data": {**VehicleStatus.from_reading(vehicle_id, r).model_dump(), "tracker": tracker_of(vehicle_id)}}


@app.get("/vehicles/{vehicle_id}/faults", dependencies=[Depends(require_reader)])
def get_faults(vehicle_id: str, limit: int = 20):
    faults = store.recent_faults(vehicle_id, limit)
    return {
        "data": {
            "id": vehicle_id,
            "faults": [{"time": r.ts.isoformat(), "codes": r.fault_codes} for r in faults],
        }
    }


@app.get("/vehicles/{vehicle_id}/trips/latest", dependencies=[Depends(require_reader)])
def get_latest_trip(vehicle_id: str):
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    trip = latest_trip(store.readings_since(vehicle_id, since))
    if trip is None:
        raise HTTPException(status_code=404, detail="no trips in the last 24 hours")
    return {"data": {"id": vehicle_id, "trip": trip}}


@app.get("/vehicles/{vehicle_id}/usage", dependencies=[Depends(require_reader)])
def get_usage(vehicle_id: str, days: int = Query(default=7, ge=1, le=KEEP_DAYS)):
    """Driving time, idle time, distance and fuel over the last few days, today included."""
    today = datetime.now(timezone.utc).date()
    first = today - timedelta(days=days - 1)
    # Finished days come from storage, already added up by the nightly job. Only today is worked out now.
    by_day = {day: totals for day, totals in store.daily(vehicle_id).items() if str(first) <= day < str(today)}
    by_day[str(today)] = totals_for(store, vehicle_id, today)
    return {"data": {"id": vehicle_id, "days": days, "usage": summarize(by_day.values()),
                     "byDay": [{"day": day, **summarize([totals])} for day, totals in sorted(by_day.items())]}}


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