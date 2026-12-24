"""Remote (Streamable HTTP) entry point for the vehicle tracker MCP server.

tracker.py stays the single source of the tools. This file only decides how
they're served over the network and who is allowed in.

Who gets in: people signed in with Amazon Cognito (OAuth). The steps Claude follows:
  1. Claude calls /mcp with no token and gets a 401 that points at a small "metadata" document.
  2. That document names this server and the sign-in service to use (our Cognito user pool).
  3. Claude sends the person to Cognito's sign-in page and comes back with an access token.
  4. Every later call carries that token. It's checked here, then passed on to the tracker API.
"""
import os
from functools import lru_cache

import jwt
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from .api_client import caller_token
from .tracker import mcp

MCP_URL = os.environ["MCP_URL"]              # this server's public address, exactly as it's typed into Claude
ISSUER = os.environ["COGNITO_ISSUER"]        # our user pool: the only sign-in service this server trusts
CLIENT_ID = os.environ["COGNITO_CLIENT_ID"]  # the app client made for Claude
SCOPE = f"{MCP_URL}/read"                    # the permission a token needs to use these tools

METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
METADATA = {
    "resource": MCP_URL,
    "authorization_servers": [ISSUER],
    "scopes_supported": ["openid", SCOPE],
    "bearer_methods_supported": ["header"],
}
# Sent with every 401, so Claude knows where to start signing in.
CHALLENGE = f'Bearer resource_metadata="{MCP_URL.removesuffix("/mcp")}{METADATA_PATH}"'

# Hostnames this server may be reached at, comma-separated. Defaults to local testing only.
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost:*,127.0.0.1:*").split(",")


@lru_cache
def _jwks() -> jwt.PyJWKClient:
    # Cognito publishes its public keys here. Downloaded once per Lambda instance, then cached.
    return jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json")


def signing_key(token: str):
    return _jwks().get_signing_key_from_jwt(token).key


def why_rejected(token: str) -> str | None:
    """None if the token is a valid sign-in for this server, else the reason it isn't."""
    try:
        claims = jwt.decode(token, signing_key(token), algorithms=["RS256"], issuer=ISSUER,
                            options={"require": ["exp", "iss", "sub"], "verify_aud": False})
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as e:
        return f"bad token: {e}"
    if claims.get("token_use") != "access" or claims.get("client_id") != CLIENT_ID:
        return "not an access token issued to Claude's app client"
    if SCOPE not in claims.get("scope", "").split():
        return "token lacks the read scope"
    if "aud" in claims and claims["aud"] != MCP_URL:   # Cognito adds aud when the token was requested for one server
        return "token was issued for a different server"
    return None


class RequireSignIn:
    """Serve the metadata document to anyone. Everything else needs a valid Cognito access token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] == METADATA_PATH:
            return await JSONResponse(METADATA)(scope, receive, send)

        header = dict(scope["headers"]).get(b"authorization", b"").decode()
        token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
        problem = why_rejected(token) if token else "no token"
        if problem:
            if token:
                print(f"sign-in rejected: {problem}")   # shows up in CloudWatch; the token itself is never logged
            response = JSONResponse({"error": "unauthorized"}, status_code=401, headers={"WWW-Authenticate": CHALLENGE})
            return await response(scope, receive, send)

        caller_token.set(token)   # the tools pass it on to the tracker API
        await self.app(scope, receive, send)


security = TransportSecuritySettings(allowed_hosts=ALLOWED_HOSTS)
app = RequireSignIn(mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=security))
