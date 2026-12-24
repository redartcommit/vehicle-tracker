"""Serves the tools in tools.py over the network, and decides who is allowed in.

Who gets in: people signed in with Amazon Cognito (OAuth). The steps Claude follows:
  1. Claude calls /mcp with no token and gets a 401 that points at a small "metadata" document.
  2. That document names this server and the sign-in service to use (our Cognito user pool).
  3. Claude sends the person to Cognito's sign-in page and comes back with an access token.
  4. Every later call carries that token. It's checked here, then passed on to the tracker API.
"""
import os
from collections.abc import Mapping
from functools import lru_cache

import jwt
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from .api_client import caller_token
from .tools import mcp

MCP_URL = os.environ["MCP_URL"]                     # this server's public address, exactly as it's typed into Claude
COGNITO_ISSUER = os.environ["COGNITO_ISSUER"]       # our user pool: the only sign-in service this server trusts
CLAUDE_CLIENT_ID = os.environ["COGNITO_CLIENT_ID"]  # the app client made for Claude
READ_SCOPE = f"{MCP_URL}/read"                      # the permission a token needs to use these tools

METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
METADATA = {
    "resource": MCP_URL,
    "authorization_servers": [COGNITO_ISSUER],
    "scopes_supported": ["openid", READ_SCOPE],
    "bearer_methods_supported": ["header"],
}
# Sent with every 401, so Claude knows where to start signing in.
SIGN_IN_CHALLENGE = f'Bearer resource_metadata="{MCP_URL.removesuffix("/mcp")}{METADATA_PATH}"'

# Hostnames this server may be reached at. Defaults to local testing only.
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost:*,127.0.0.1:*").split(",")


@lru_cache
def _public_keys() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{COGNITO_ISSUER}/.well-known/jwks.json")


def signing_key(token: str):
    return _public_keys().get_signing_key_from_jwt(token).key


def rejection_reason(token: str) -> str | None:
    """Why a token isn't a valid sign-in for this server. None if it is."""
    try:
        claims = jwt.decode(token, signing_key(token), algorithms=["RS256"], issuer=COGNITO_ISSUER,
                            options={"require": ["exp", "iss", "sub"], "verify_aud": False})
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as error:
        return f"bad token: {error}"
    if claims.get("token_use") != "access" or claims.get("client_id") != CLAUDE_CLIENT_ID:
        return "not an access token issued to Claude's app client"
    if READ_SCOPE not in claims.get("scope", "").split():
        return "token lacks the read scope"
    if "aud" in claims and claims["aud"] != MCP_URL:   # Cognito adds aud when the token was requested for one server
        return "token was issued for a different server"
    return None


def bearer_token(scope: Mapping) -> str:
    """The token from an "Authorization: Bearer <token>" header, or "" if there isn't one."""
    header = dict(scope["headers"]).get(b"authorization", b"").decode()
    return header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""


class RequireSignIn:
    """Serve the metadata document to anyone. Everything else needs a valid Cognito access token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] == METADATA_PATH:
            return await JSONResponse(METADATA)(scope, receive, send)

        token = bearer_token(scope)
        rejected_because = rejection_reason(token) if token else "no token"
        if rejected_because:
            if token:
                print(f"sign-in rejected: {rejected_because}")   # goes to CloudWatch; the token itself is never logged
            response = JSONResponse({"error": "unauthorized"}, status_code=401,
                                    headers={"WWW-Authenticate": SIGN_IN_CHALLENGE})
            return await response(scope, receive, send)

        caller_token.set(token)
        await self.app(scope, receive, send)


security = TransportSecuritySettings(allowed_hosts=ALLOWED_HOSTS)
app = RequireSignIn(mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=security))
