"""The tracker API: what each route answers. Who may call it is in access.py, and where the data lives is in store.py."""
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from mangum import Mangum

from .access import owned_car, readable_car, signed_in, web_app
from .auth import Caller
from .models import Reading, VehicleStatus
from .sketchfab import download_link
from .store import daily_totals, store
from .tickets import make_ticket
from .trips import latest_trip
from .usage import KEEP_DAYS, summarize, totals_for

app = web_app("Sammy Telemetry API")

SignedIn = Annotated[Caller, Depends(signed_in)]
READERS = [Depends(readable_car)]                       # only people (or a ticket) allowed to see this car
ReadableCar = Annotated[dict, Depends(readable_car)]   # the same check, for routes that also use the car's row


def latest_reading(vehicle_id: str) -> Reading:
    reading = store.latest(vehicle_id)
    if reading is None:
        raise HTTPException(404, "no readings")
    return reading


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def me(caller: SignedIn):
    """Who the API thinks you are, from your sign-in token."""
    return {"data": {"userId": caller.user_id, "admin": caller.is_admin}}


@app.get("/vehicles")
def all_vehicles(caller: SignedIn, limit: int = 100):
    """Your cars, newest registered first. Admins see every car."""
    return {"data": {"vehicles": store.all_vehicles(limit, owner_id=None if caller.is_admin else caller.user_id)}}


@app.get("/vehicles/{vehicle_id}/location", dependencies=READERS)
def get_location(vehicle_id: str):
    r = latest_reading(vehicle_id)
    # Shaped loosely like Samsara's vehicle location response
    location = {"time": r.ts.isoformat(), "latitude": r.lat, "longitude": r.lon, "speedMph": r.speed_mph}
    return {"data": {"id": vehicle_id, "location": location}}


@app.get("/vehicles/{vehicle_id}/status")
def get_status(vehicle_id: str, car: ReadableCar):
    """The latest reading in full, and whether the tracker itself is online."""
    status = VehicleStatus.from_reading(vehicle_id, latest_reading(vehicle_id))
    return {"data": {**status.model_dump(), "tracker": store.tracker_in(car)}}


@app.get("/vehicles/{vehicle_id}/faults", dependencies=READERS)
def get_faults(vehicle_id: str, limit: int = Query(default=20, ge=1)):
    faults = [{"time": r.ts.isoformat(), "codes": r.fault_codes} for r in store.recent_faults(vehicle_id, limit)]
    return {"data": {"id": vehicle_id, "faults": faults}}


@app.get("/vehicles/{vehicle_id}/trips/latest", dependencies=READERS)
def get_latest_trip(vehicle_id: str):
    trip = latest_trip(store.readings(vehicle_id, start=datetime.now(timezone.utc) - timedelta(hours=24)))
    if trip is None:
        raise HTTPException(404, "no trips in the last 24 hours")
    return {"data": {"id": vehicle_id, "trip": trip}}


@app.get("/vehicles/{vehicle_id}/usage")
def get_usage(vehicle_id: str, car: ReadableCar, days: int = Query(default=7, ge=1, le=KEEP_DAYS)):
    """Driving time, idle time, distance and fuel over the last few days, today included."""
    today = datetime.now(timezone.utc).date()
    first = today - timedelta(days=days - 1)
    # Finished days come from storage, already added up by the nightly job. Only today is worked out now.
    by_day = {day: totals for day, totals in daily_totals(car).items() if str(first) <= day < str(today)}
    by_day[str(today)] = totals_for(vehicle_id, today)
    return {"data": {"id": vehicle_id, "days": days, "usage": summarize(by_day.values()),
                     "byDay": [{"day": day, **summarize([totals])} for day, totals in sorted(by_day.items())]}}


@app.post("/vehicles/{vehicle_id}/dashboard-ticket", dependencies=[Depends(owned_car)])
def create_dashboard_ticket(vehicle_id: str):
    """Give the vehicle's owner a short-lived ticket that only reads this one vehicle. A ticket can't make more tickets."""
    if not os.environ.get("TICKET_SECRET"):
        raise HTTPException(503, "tickets not configured")
    ticket, expires = make_ticket(vehicle_id)
    return {"data": {"id": vehicle_id, "ticket": ticket, "expiresAt": datetime.fromtimestamp(expires, timezone.utc).isoformat()}}


@app.get("/vehicles/{vehicle_id}/model-link", dependencies=READERS)
def get_model_link(vehicle_id: str, uid: str):
    """A temporary download link for the 3D model the dashboard picked for this car."""
    return {"data": download_link(uid)}


handler = Mangum(app)   # Lambda entry point
