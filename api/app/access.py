"""Who may do what: the checks every web route goes through before it runs.

  signed_in      anyone with a valid sign-in
  require_admin  a member of the admins group
  owned_car      this car's owner, or an admin
  readable_car   the same, or a dashboard ticket for this car

The two car checks hand the route the car's row, so it's read once per request.
"""
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .auth import Caller, SignInError, caller_from_token, looks_like_jwt
from .store import store
from .tickets import ticket_vehicle

Authorization = Annotated[str | None, Header()]


def web_app(title: str) -> FastAPI:
    """A new app that the dashboard's page is allowed to call."""
    app = FastAPI(title=title, version="0.1.0")
    # Browsers ask permission (an OPTIONS "preflight") before a page calls another site.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://sammy-telematics.surge.sh", "http://localhost:8000"],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["authorization", "content-type"],
        max_age=3600,
    )
    return app


def bearer_token(authorization: str | None) -> str:
    """The token from an "Authorization: Bearer <token>" header, or "" if there isn't one."""
    kind, _, token = (authorization or "").partition(" ")
    return token if kind == "Bearer" else ""


def signed_in(authorization: Authorization = None) -> Caller:
    """The person making this request, from their Cognito sign-in token. No token, or a ticket: 401."""
    token = bearer_token(authorization)
    if not looks_like_jwt(token):
        raise HTTPException(401, "sign in first")
    try:
        return caller_from_token(token)
    except SignInError as e:
        raise HTTPException(e.status, str(e)) from e


def require_admin(caller: Annotated[Caller, Depends(signed_in)]) -> Caller:
    if not caller.is_admin:
        raise HTTPException(403, "admins only")
    return caller


def owned_car(vehicle_id: str, authorization: Authorization = None) -> dict:
    caller, car = signed_in(authorization), store.vehicle(vehicle_id)
    if not caller.is_admin and car.get("owner_id") != caller.user_id:
        raise HTTPException(403, "you can only see your own vehicles")   # same answer whether the car exists or not
    return car


def readable_car(vehicle_id: str, authorization: Authorization = None) -> dict:
    token = bearer_token(authorization)
    if not token or looks_like_jwt(token):
        return owned_car(vehicle_id, authorization)
    if ticket_vehicle(token) != vehicle_id:
        raise HTTPException(401, "ticket is invalid or expired")
    return store.vehicle(vehicle_id)
