"""Dashboard tickets: a short-lived pass that lets one link read one vehicle.

A ticket is two parts joined by a dot: the facts (which vehicle, when it expires)
and a signature made with a secret only this server knows. Change either part and
the signature no longer matches, so nobody can forge one or stretch its time.
"""
import base64
import hashlib
import hmac
import json
import os
import time

TICKET_MINUTES = 15


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _sign(facts: str) -> str:
    secret = os.environ["TICKET_SECRET"].encode()
    return _b64(hmac.new(secret, facts.encode(), hashlib.sha256).digest())


def make_ticket(vehicle_id: str, minutes: int = TICKET_MINUTES) -> tuple[str, int]:
    """Return (ticket, expiry as a Unix time)."""
    expires = int(time.time()) + minutes * 60
    facts = _b64(json.dumps({"v": vehicle_id, "exp": expires}).encode())
    return f"{facts}.{_sign(facts)}", expires


def ticket_vehicle(ticket: str) -> str | None:
    """Return the vehicle a ticket is for, or None if it's forged, expired or malformed."""
    try:
        facts, signature = ticket.split(".")
        if not hmac.compare_digest(signature, _sign(facts)):
            return None
        data = json.loads(base64.urlsafe_b64decode(facts + "=" * (-len(facts) % 4)))
        return data["v"] if data["exp"] > time.time() else None
    except (ValueError, KeyError, TypeError):
        return None
