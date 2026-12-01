import argparse
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

KEY_HEADER = "X-Device-Key"  
START_LAT, START_LON = 27.8661, -82.3265  


def read_secrets(path: Path) -> tuple[str, str]:
    text = path.read_text()
    device_id = re.search(r'#define DEVICE_ID "(.+?)"', text).group(1)
    key = re.search(r'#define DEVICE_KEY "(.+?)"', text).group(1)
    return device_id, key


def make_reading(device_id: str, step: int, lat: float, lon: float) -> dict:
    speed = max(0.0, random.gauss(45, 10))
    return {
        "device_id": device_id,
        "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "speed_mph": round(speed, 1),
        "rpm": int(800 + speed * 45),
        "coolant_c": round(min(90.0, 40 + step * 2.5), 1),
        "fault_codes": ["P0420"] if random.random() < 0.1 else [],
        "on_battery": False,
    }


def send(url: str, key: str, reading: dict) -> int:
    req = urllib.request.Request(
        f"{url.rstrip('/')}/telematics",
        data=json.dumps(reading).encode("utf-8"),
        headers={"Content-Type": "application/json", KEY_HEADER: key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as err:
        return err.code


def main():
    parser = argparse.ArgumentParser(description="Pretend to be a tracker")
    parser.add_argument("secrets_file", type=Path)
    parser.add_argument("--url", default=os.environ.get("API_URL"))
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    if not args.url:
        parser.error("set --url or the API_URL environment variable")

    device_id, key = read_secrets(args.secrets_file)
    lat, lon = START_LAT, START_LON
    for step in range(args.count):
        lat += random.uniform(0.0005, 0.0015)  # drift north, like driving
        lon += random.uniform(-0.0005, 0.0005)
        reading = make_reading(device_id, step, lat, lon)
        status = send(args.url, key, reading)
        print(f"{step + 1}/{args.count} {device_id} -> {status}")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()