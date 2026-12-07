"""Generate the dashboard's car picture from a VIN.

Decodes the VIN with NHTSA's free decoder (year, make, model, body style), then asks
OpenAI's image API for a studio shot on a transparent background. The dashboard shows
cars/<VIN>.png automatically when it exists, and its built-in line art when it doesn't.

    export OPENAI_API_KEY=...        # your key; this script never stores it
    python make_car_image.py <VIN> --color "selenite grey"

A VIN doesn't include paint color, so pass --color to match your car.
"""
import argparse
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

MODEL = os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-1")
OUT_DIR = Path(__file__).resolve().parent / "cars"


def get_json(url: str, body: dict | None = None, headers: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.load(resp)


def decode_vin(vin: str) -> str:
    v = get_json(f"https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}?format=json")["Results"][0]
    parts = [v.get("ModelYear"), v.get("Make", "").title(), v.get("Series") or v.get("Model"),
             (v.get("BodyClass") or "").split("/")[0]]
    car = " ".join(p for p in parts if p)
    if not car:
        sys.exit("NHTSA couldn't decode that VIN.")
    return car


def main():
    parser = argparse.ArgumentParser(description="Generate the dashboard car image for a VIN")
    parser.add_argument("vin")
    parser.add_argument("--color", default="metallic silver", help='paint color, e.g. "selenite grey"')
    args = parser.parse_args()
    vin = args.vin.strip().upper()
    if len(vin) != 17:
        sys.exit("A VIN is 17 characters.")
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit("Set OPENAI_API_KEY first.")

    car = decode_vin(vin)
    print(f"Decoded: {car}")
    prompt = (
        f"Studio product photo of a {args.color} {car}, front three-quarter view from slightly above, "
        "facing right, whole car in frame with a little margin, soft even lighting with crisp reflections, "
        "a subtle soft shadow under the car, transparent background. "
        "No license plate text, no people, no extra text or watermarks."
    )
    result = get_json(
        "https://api.openai.com/v1/images/generations",
        {"model": MODEL, "prompt": prompt, "size": "1536x1024", "background": "transparent", "output_format": "png"},
        {"Authorization": f"Bearer {key}"},
    )
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / f"{vin}.png"
    path.write_bytes(base64.b64decode(result["data"][0]["b64_json"]))
    print(f"Saved {path}. Reload the dashboard to see it.")


if __name__ == "__main__":
    main()
