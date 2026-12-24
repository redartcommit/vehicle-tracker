"""The dashboard's 3D cars come from Sketchfab. Downloading one takes an account token, which only this server holds."""
import json
import os
import re
import urllib.error
import urllib.request

from fastapi import HTTPException


def download_link(uid: str) -> dict:
    """Swap a model ID for a temporary download link."""
    token = os.environ.get("SKETCHFAB_TOKEN")
    if not token:
        raise HTTPException(503, "Sketchfab token not configured")
    if not re.fullmatch(r"[0-9a-f]{32}", uid):
        raise HTTPException(422, "not a Sketchfab model ID")

    request = urllib.request.Request(f"https://api.sketchfab.com/v3/models/{uid}/download",
                                     headers={"Authorization": f"Token {token}"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            links = json.load(response)
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Sketchfab answered {e.code}") from e
    except urllib.error.URLError as e:
        raise HTTPException(502, "couldn't reach Sketchfab") from e

    link = links.get("glb") or links.get("gltf")
    if not link:
        raise HTTPException(502, "that model has no download")
    return {"url": link["url"], "size": link.get("size")}
