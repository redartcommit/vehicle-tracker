"""The dashboard's 3D cars come from Sketchfab. Downloading one takes an account token, which only this server holds."""
import json
import os
import re
import urllib.error
import urllib.request

from fastapi import HTTPException

MODEL_ID = re.compile(r"[0-9a-f]{32}")


def get_download_link(model_id: str) -> dict:
    """Swap a model ID for a temporary download link."""
    token = os.environ.get("SKETCHFAB_TOKEN")
    if not token:
        raise HTTPException(503, "Sketchfab token not configured")
    if not MODEL_ID.fullmatch(model_id):
        raise HTTPException(422, "not a Sketchfab model ID")

    request = urllib.request.Request(f"https://api.sketchfab.com/v3/models/{model_id}/download",
                                     headers={"Authorization": f"Token {token}"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            downloads = json.load(response)
    except urllib.error.HTTPError as error:
        raise HTTPException(502, f"Sketchfab answered {error.code}") from error
    except urllib.error.URLError as error:
        raise HTTPException(502, "couldn't reach Sketchfab") from error

    download = downloads.get("glb") or downloads.get("gltf")
    if not download:
        raise HTTPException(502, "that model has no download")
    return {"url": download["url"], "size": download.get("size")}
