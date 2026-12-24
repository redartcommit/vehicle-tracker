"""Who may do what: the checks every web route goes through before it runs.

  signed_in         anyone with a valid sign-in
  signed_in_admin   a member of the admins group
  owned_vehicle     this vehicle's owner, or an admin
  readable_vehicle  the same, or a dashboard ticket for this vehicle

The two vehicle checks hand the route the vehicle's row, so it's read once per request.
"""
from typing import Annotated

from fastapi import Depends, Header, HTTPException

from ..services.database import database
from .sign_in import Caller, SignInError, caller_from_token, is_sign_in_token
from .tickets import vehicle_for_ticket

Authorization = Annotated[str | None, Header()]


def bearer_token(authorization: str | None) -> str:
    """The token from an "Authorization: Bearer <token>" header, or "" if there isn't one."""
    kind, _, token = (authorization or "").partition(" ")
    return token if kind == "Bearer" else ""


def signed_in(authorization: Authorization = None) -> Caller:
    token = bearer_token(authorization)
    if not is_sign_in_token(token):
        raise HTTPException(401, "sign in first")
    try:
        return caller_from_token(token)
    except SignInError as error:
        raise HTTPException(error.status, str(error)) from error


def signed_in_admin(caller: Annotated[Caller, Depends(signed_in)]) -> Caller:
    if not caller.is_admin:
        raise HTTPException(403, "admins only")
    return caller


def owned_vehicle(vehicle_id: str, authorization: Authorization = None) -> dict:
    caller = signed_in(authorization)
    vehicle = database.get_vehicle(vehicle_id)
    if not caller.is_admin and vehicle.get("owner_id") != caller.user_id:
        raise HTTPException(403, "you can only see your own vehicles")   # same answer whether the vehicle exists or not
    return vehicle


def readable_vehicle(vehicle_id: str, authorization: Authorization = None) -> dict:
    token = bearer_token(authorization)
    if not token or is_sign_in_token(token):
        return owned_vehicle(vehicle_id, authorization)
    if vehicle_for_ticket(token) != vehicle_id:
        raise HTTPException(401, "ticket is invalid or expired")
    return database.get_vehicle(vehicle_id)
