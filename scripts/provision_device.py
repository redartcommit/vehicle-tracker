import argparse
import hashlib
import secrets
from datetime import datetime, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr

DEVICES_TABLE = "sammy-telemetry-devices"
FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def old_hashes(table, device_id: str) -> list[str]:
    # Small table, so a scan is fine here. Not for production scale.
    hashes, kwargs = [], {"FilterExpression": Attr("device_id").eq(device_id)}
    while True:
        page = table.scan(**kwargs)
        hashes += [item["key_hash"] for item in page["Items"]]
        if "LastEvaluatedKey" not in page:
            return hashes
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def provision(table, device_id: str, replace: bool) -> str:
    stale = old_hashes(table, device_id) if replace else []
    key = secrets.token_urlsafe(32)
    table.put_item(
        Item={
            "key_hash": hash_key(key),
            "device_id": device_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        ConditionExpression="attribute_not_exists(key_hash)",
    )
    for h in stale:
        table.delete_item(Key={"key_hash": h})
    return key


def write_secrets(device_id: str, key: str, filename: str) -> Path:
    FIRMWARE_DIR.mkdir(exist_ok=True)
    path = FIRMWARE_DIR / filename
    path.write_text(
        "#pragma once\n"
        f'#define DEVICE_ID "{device_id}"\n'
        f'#define DEVICE_KEY "{key}"\n'
    )
    return path


def main():
    parser = argparse.ArgumentParser(description="Provision tracker devices")
    parser.add_argument("device_ids", nargs="+")
    parser.add_argument("--replace", action="store_true",
                        help="delete this device's old keys after saving the new one")
    args = parser.parse_args()

    table = boto3.resource("dynamodb").Table(DEVICES_TABLE)
    single = len(args.device_ids) == 1
    for device_id in args.device_ids:
        key = provision(table, device_id, args.replace)
        name = "secrets.h" if single else f"secrets_{device_id}.h"
        path = write_secrets(device_id, key, name)
        print(f"{device_id}: provisioned, key written to {path}")


if __name__ == "__main__":
    main()