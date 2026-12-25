"""The admin console's API: invite people, register vehicles, give a vehicle an owner, put a tracker in it.

It has its own Lambda, reached at /admin/..., so the main API can stay read-only. Every route needs a signed-in admin.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from mangum import Mangum
from pydantic import BaseModel, Field

from ..access.permissions import signed_in_admin
from ..access.web_app import web_app
from ..logic.odometer import MAX_MILEAGE
from ..logic.readings import Measurement
from ..services import people
from ..services.database import database, vehicle_summary
from ..services.live_updates import SAFE_VEHICLE_ID

admin_routes = APIRouter(prefix="/admin", dependencies=[Depends(signed_in_admin)])


class Invite(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    admin: bool = False


class VehicleEdit(BaseModel):
    """Only the fields that are sent are changed. owner_id: null takes the owner away."""
    owner_id: str | None = None
    device_id: str | None = None
    vin: str | None = Field(default=None, min_length=17, max_length=17)
    mileage: float | None = Field(default=None, ge=0, lt=MAX_MILEAGE)   # what the dash says right now


@admin_routes.get("/overview")
def get_overview():
    """Everything the console shows, in one answer."""
    return {"data": {
        "people": people.list_people(),
        "vehicles": database.list_vehicles(limit=1000),
        "trackers": database.list_trackers(),
    }}


@admin_routes.post("/people", status_code=201)
def invite_person(invite: Invite):
    try:
        return {"data": people.invite_person(invite.email.lower(), admin=invite.admin)}
    except people.AlreadyInvited as error:
        raise HTTPException(409, "someone with that email is already invited") from error


@admin_routes.put("/vehicles/{vehicle_id}")
def save_vehicle(vehicle_id: str, edit: VehicleEdit):
    """Register a vehicle if it's new, and set its owner, tracker and mileage."""
    # Check everything before changing anything, so a typo can't leave a half-made vehicle behind.
    if not SAFE_VEHICLE_ID.fullmatch(vehicle_id):
        raise HTTPException(422, "a vehicle's name may only use letters, numbers, dots, dashes and underscores")
    if edit.owner_id and edit.owner_id not in {person["userId"] for person in people.list_people()}:
        raise HTTPException(404, "no person with that ID")
    if edit.device_id and not database.get_tracker(edit.device_id):
        raise HTTPException(404, "no tracker by that name. Provision it first with scripts/provision_device.py")

    database.add_vehicle(vehicle_id, vin=edit.vin)
    if "owner_id" in edit.model_fields_set:
        database.set_owner(vehicle_id, edit.owner_id)
    if edit.device_id:
        database.assign_tracker(edit.device_id, vehicle_id, vin=edit.vin)
    if edit.mileage is not None:
        database.save_mileage(vehicle_id, Measurement(value=edit.mileage, time=datetime.now(timezone.utc)))
    return {"data": vehicle_summary(database.get_vehicle(vehicle_id))}


app = web_app("Sammy Telemetry admin")
app.include_router(admin_routes)
handler = Mangum(app)
