"""Dashboard tickets: a short-lived pass that lets one link read one vehicle.

A ticket is two parts joined by a dot: the facts (which vehicle, when it expires) and a signature made with a secret
only this server knows. Change either part and the signature no longer matches, so nobody can forge or extend one.
"""
import base64
import hashlib
import hmac
import json
import os
import time

TICKET_MINUTES = 15


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(facts: str) -> str:
    secret = os.environ["TICKET_SECRET"].encode()
    return _encode(hmac.new(secret, facts.encode(), hashlib.sha256).digest())


def make_ticket(vehicle_id: str, minutes: int = TICKET_MINUTES) -> tuple[str, int]:
    """Return the ticket and when it expires, as a Unix time."""
    expires_at = int(time.time()) + minutes * 60
    facts = _encode(json.dumps({"v": vehicle_id, "exp": expires_at}).encode())
    return f"{facts}.{_sign(facts)}", expires_at


def vehicle_for_ticket(ticket: str) -> str | None:
    """The vehicle a ticket is for, or None if it's forged, expired or malformed."""
    try:
        facts, signature = ticket.split(".")
        if not hmac.compare_digest(signature, _sign(facts)):
            return None
        details = json.loads(_decode(facts))
        return details["v"] if details["exp"] > time.time() else None
    except (ValueError, KeyError, TypeError):
        return None
