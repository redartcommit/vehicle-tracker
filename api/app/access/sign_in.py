"""People sign in with Amazon Cognito. This checks the token they send and says who they are.

A Cognito access token is a JWT: signed JSON holding facts ("claims") about the person. Before trusting one, we check that:
  1. Cognito signed it, using Cognito's published public keys. An edited token fails here.
  2. It came from our user pool (iss) and hasn't expired (exp).
  3. It's an access token, not an ID token (token_use).
  4. It was issued to one of our apps (client_id).
"""
import os
from dataclasses import dataclass
from functools import lru_cache

import jwt

REQUIRED_CLAIMS = ["exp", "iss", "sub", "token_use", "client_id"]


class SignInError(Exception):
    """Why a token was turned away, with the HTTP status that says so."""

    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status


@dataclass(frozen=True)
class Caller:
    user_id: str    # Cognito's "sub": a permanent ID for this person
    is_admin: bool


@lru_cache
def _public_keys(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json")


def signing_key(token: str, issuer: str):
    return _public_keys(issuer).get_signing_key_from_jwt(token).key


def is_sign_in_token(token: str) -> bool:
    return token.count(".") == 2   # a JWT has three parts; a dashboard ticket has two


def caller_from_token(token: str) -> Caller:
    issuer = os.environ.get("COGNITO_ISSUER")
    our_client_ids = [client_id for client_id in os.environ.get("COGNITO_CLIENT_IDS", "").split(",") if client_id]
    if not issuer or not our_client_ids:
        raise SignInError(503, "sign-in not configured")
    try:
        claims = jwt.decode(
            token,
            signing_key(token, issuer),
            algorithms=["RS256"],
            issuer=issuer,
            # Cognito access tokens name their app in client_id, checked below, not in aud.
            # A token Claude gets for the MCP server does carry an aud, which would otherwise be refused.
            options={"require": REQUIRED_CLAIMS, "verify_aud": False},
        )
    except jwt.PyJWKClientConnectionError as error:
        raise SignInError(503, "couldn't reach the sign-in service") from error
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as error:
        raise SignInError(401, "sign-in token is invalid or expired") from error
    if claims["token_use"] != "access" or claims["client_id"] not in our_client_ids:
        raise SignInError(401, "not an access token for this API")
    return Caller(user_id=claims["sub"], is_admin="admins" in claims.get("cognito:groups", []))
