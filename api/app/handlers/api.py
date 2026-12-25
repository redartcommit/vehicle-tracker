"""The tracker API: one function per route. Runs for every address except /admin and /mcp."""
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from mangum import Mangum

from ..access.permissions import owned_vehicle, readable_vehicle, signed_in
from ..access.sign_in import Caller
from ..access.tickets import make_ticket
from ..access.web_app import web_app
from ..logic.odometer import newest_mileage
from ..logic.readings import Reading, VehicleStatus
from ..logic.trips import summarize_latest_trip
from ..logic.usage import DAYS_KEPT, day_totals, summarize_days
from ..services.database import database, stored_daily_totals, stored_mileage
from ..services.sketchfab import get_download_link

app = web_app("Sammy Telemetry API")

SignedIn = Annotated[Caller, Depends(signed_in)]
ReadableVehicle = Annotated[dict, Depends(readable_vehicle)]   # checks permission and hands over the vehicle's row
MUST_BE_READABLE = [Depends(readable_vehicle)]                  # the same check, for routes that don't need the row
MUST_BE_OWNED = [Depends(owned_vehicle)]


def latest_reading_or_404(vehicle_id: str) -> Reading:
    reading = database.get_latest_reading(vehicle_id)
    if reading is None:
        raise HTTPException(404, "no readings")
    return reading


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def get_me(caller: SignedIn):
    """Who the API thinks you are, from your sign-in token."""
    return {"data": {"userId": caller.user_id, "admin": caller.is_admin}}


@app.get("/vehicles")
def list_vehicles(caller: SignedIn, limit: int = 100):
    """Your vehicles, newest registered first. Admins see every vehicle."""
    owner_id = None if caller.is_admin else caller.user_id
    return {"data": {"vehicles": database.list_vehicles(limit, owner_id=owner_id)}}


@app.get("/vehicles/{vehicle_id}/location", dependencies=MUST_BE_READABLE)
def get_location(vehicle_id: str):
    reading = latest_reading_or_404(vehicle_id)
    location = {   # shaped loosely like Samsara's vehicle location response
        "time": reading.ts.isoformat(),
        "latitude": reading.lat,
        "longitude": reading.lon,
        "speedMph": reading.speed_mph,
    }
    return {"data": {"id": vehicle_id, "location": location}}


@app.get("/vehicles/{vehicle_id}/status")
def get_status(vehicle_id: str, vehicle: ReadableVehicle):
    """The latest reading in full, and whether the tracker itself is online."""
    reading = latest_reading_or_404(vehicle_id)
    status = VehicleStatus.from_reading(vehicle_id, reading, newest_mileage(reading, stored_mileage(vehicle)))
    return {"data": {**status.model_dump(), "tracker": database.get_tracker_status(vehicle)}}


@app.get("/vehicles/{vehicle_id}/faults", dependencies=MUST_BE_READABLE)
def get_faults(vehicle_id: str, limit: int = Query(default=20, ge=1)):
    readings = database.get_readings_with_faults(vehicle_id, limit)
    faults = [{"time": reading.ts.isoformat(), "codes": reading.fault_codes} for reading in readings]
    return {"data": {"id": vehicle_id, "faults": faults}}


@app.get("/vehicles/{vehicle_id}/trips/latest", dependencies=MUST_BE_READABLE)
def get_latest_trip(vehicle_id: str):
    yesterday = datetime.now(timezone.utc) - timedelta(hours=24)
    trip = summarize_latest_trip(database.get_readings(vehicle_id, start=yesterday))
    if trip is None:
        raise HTTPException(404, "no trips in the last 24 hours")
    return {"data": {"id": vehicle_id, "trip": trip}}


@app.get("/vehicles/{vehicle_id}/usage")
def get_usage(vehicle_id: str, vehicle: ReadableVehicle, days: int = Query(default=7, ge=1, le=DAYS_KEPT)):
    """Driving time, idle time, distance and fuel over the last few days, today included."""
    today = datetime.now(timezone.utc).date()
    first_day = today - timedelta(days=days - 1)
    totals_by_day = {day: totals for day, totals in stored_daily_totals(vehicle).items() if str(first_day) <= day < str(today)}
    totals_by_day[str(today)] = day_totals(database.get_readings_for_day(vehicle_id, today), today)
    return {"data": {
        "id": vehicle_id,
        "days": days,
        "usage": summarize_days(totals_by_day.values()),
        "byDay": [{"day": day, **summarize_days([totals])} for day, totals in sorted(totals_by_day.items())],
    }}


@app.post("/vehicles/{vehicle_id}/dashboard-ticket", dependencies=MUST_BE_OWNED)
def create_dashboard_ticket(vehicle_id: str):
    """A short-lived pass that reads this one vehicle. A ticket can't make more tickets."""
    if not os.environ.get("TICKET_SECRET"):
        raise HTTPException(503, "tickets not configured")
    ticket, expires_at = make_ticket(vehicle_id)
    return {"data": {
        "id": vehicle_id,
        "ticket": ticket,
        "expiresAt": datetime.fromtimestamp(expires_at, timezone.utc).isoformat(),
    }}


@app.get("/vehicles/{vehicle_id}/model-link", dependencies=MUST_BE_READABLE)
def get_model_link(vehicle_id: str, uid: str):
    """A temporary download link for the 3D model the dashboard picked for this vehicle."""
    return {"data": get_download_link(uid)}


handler = Mangum(app)
