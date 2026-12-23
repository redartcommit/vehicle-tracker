"""The admin console's API: invite people, register vehicles, give a vehicle an owner, put a tracker in it.

This is its own small app on its own Lambda, reached at /admin/..., so the main API can stay read-only.
Every route needs a signed-in admin (a member of the Cognito "admins" group).
"""
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from pydantic import BaseModel, Field

from . import people
from .auth import Caller
from .live import PLAIN_ID
from .main import signed_in, store

app = FastAPI(title="Sammy Telemetry admin", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://sammy-telematics.surge.sh", "http://localhost:8000"],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["authorization", "content-type"],
    max_age=3600,
)


def require_admin(caller: Caller = Depends(signed_in)) -> Caller:
    if not caller.is_admin:
        raise HTTPException(403, "admins only")
    return caller


admin = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])


@admin.get("/overview")
def overview():
    """Everything the console shows, in one answer: the people, the vehicles and the trackers."""
    return {"data": {"people": people.everyone(), "vehicles": store.all_vehicles(limit=1000), "trackers": store.all_devices()}}


class Invite(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    admin: bool = False


@admin.post("/people", status_code=201)
def invite_person(body: Invite):
    """Add a person. Cognito emails them a temporary password and has them choose their own at first sign-in."""
    try:
        return {"data": people.invite(body.email.lower(), admin=body.admin)}
    except people.AlreadyInvited:
        raise HTTPException(409, "someone with that email is already invited")


class VehicleEdit(BaseModel):
    """Only the fields that are sent are changed. owner_id: null takes the owner away."""
    owner_id: str | None = None
    device_id: str | None = None
    vin: str | None = Field(default=None, min_length=17, max_length=17)


@admin.put("/vehicles/{vehicle_id}")
def save_vehicle(vehicle_id: str, body: VehicleEdit):
    """Register a vehicle (if it's new), and set its owner and tracker. The same steps as scripts/assign.py."""
    if not PLAIN_ID.fullmatch(vehicle_id):
        raise HTTPException(422, "a vehicle's name may only use letters, numbers, dots, dashes and underscores")
    sent = body.model_fields_set
    # Check everything before changing anything, so a typo can't leave a half-made vehicle behind
    if body.owner_id and body.owner_id not in {p["userId"] for p in people.everyone()}:
        raise HTTPException(404, "no person with that ID")
    if body.device_id and not store.device(body.device_id):
        raise HTTPException(404, "no tracker by that name. Provision it first with scripts/provision_device.py")

    store.add_vehicle(vehicle_id, vin=body.vin)
    if "owner_id" in sent:
        store.set_owner(vehicle_id, body.owner_id)
    if body.device_id:
        store.assign(body.device_id, vehicle_id, vin=body.vin)   # the tracker leaves whichever car it was in
    return {"data": next(car for car in store.all_vehicles(limit=1000) if car["id"] == vehicle_id)}


app.include_router(admin)
handler = Mangum(app)   # Lambda entry point