"""Shared by every API test: a stand-in for Cognito, so tests can sign in without the real service."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth

ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_test"
CLIENT = "dashboard-client"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)   # stands in for Cognito's signing key


def token(groups=(), key=KEY, **changes):
    """Request headers for a signed-in person: user-1, in the given groups. Pass claims to change them."""
    claims = {"sub": "user-1", "iss": ISSUER, "token_use": "access", "client_id": CLIENT,
              "exp": int(time.time()) + 3600, "cognito:groups": list(groups), **changes}
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}


ADMIN = token(["admins"])   # an admin's headers: may see every car


@pytest.fixture(autouse=True)
def cognito(monkeypatch):
    monkeypatch.setenv("COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("COGNITO_CLIENT_IDS", CLIENT)
    monkeypatch.setattr(auth, "signing_key", lambda token, issuer: KEY.public_key())   # skip the JWKS download