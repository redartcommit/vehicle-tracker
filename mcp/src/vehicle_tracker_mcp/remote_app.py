"""Remote (Streamable HTTP) entry point for the vehicle tracker MCP server.

tracker.py stays the single source of the tools. This file only decides how
they're served over the network and who is allowed in.
"""
import hashlib
import hmac
import os

from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from vehicle_tracker_mcp.tracker import mcp

MCP_TOKEN_HASH = os.environ["MCP_TOKEN_HASH"]

# Hostnames this server may be reached at, comma-separated. Defaults to local testing only.
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost:*,127.0.0.1:*").split(",")

def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()

class RequireBearer:
    """Reject any HTTP request that doesn't carry Authorization: Bearer <MCP_TOKEN_HASH>."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            auth_header = headers.get(b"authorization", b"").decode()
            token = auth_header.removeprefix("Bearer ")
            if not auth_header.startswith("Bearer ") or not hmac.compare_digest(hash_key(token), MCP_TOKEN_HASH):
                await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


security = TransportSecuritySettings(allowed_hosts=ALLOWED_HOSTS)
app = RequireBearer(mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=security))