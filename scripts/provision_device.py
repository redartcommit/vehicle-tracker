"""Give a tracker everything it needs to come online, in one command.

For each device ID:
  1. A device key, hashed into the devices table (registers the car; also used by POST /telematics tests).
  2. An AWS IoT Thing named after the device, with its own certificate, under the shared sammy-iot policy.
  3. One firmware secrets file holding the ID, key, certificate and private key. Gitignored: never commit it.
"""
import argparse
import hashlib
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

DEVICES_TABLE = "sammy-telemetry-devices"
IOT_POLICY = "sammy-iot"   # made by Terraform (infra/iot.tf); one policy for every device
FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"


# ---------- Device key (the devices table) ----------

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


# ---------- IoT identity (Thing + certificate) ----------

def retire_certificate(iot, device_id: str, cert_arn: str):
    # Unhook the old certificate from the policy and the Thing, switch it off, then delete it.
    cert_id = cert_arn.split("/")[-1]
    iot.detach_policy(policyName=IOT_POLICY, target=cert_arn)
    iot.detach_thing_principal(thingName=device_id, principal=cert_arn)
    iot.update_certificate(certificateId=cert_id, newStatus="INACTIVE")
    for _ in range(5):   # detaching from the Thing takes a moment to settle before AWS allows the delete
        try:
            iot.delete_certificate(certificateId=cert_id, forceDelete=True)
            return
        except ClientError as e:
            if e.response["Error"]["Code"] != "DeleteConflictException":
                raise
            time.sleep(2)
    print(f"  {cert_id[:10]}…: switched off but not deleted yet; it can't connect, delete it later in the console")


def make_iot_identity(iot, device_id: str, replace: bool) -> dict:
    # The Thing's name must equal the device ID: the policy only lets a board connect as its own Thing
    # and publish on sammy/<its name>/readings.
    try:
        iot.create_thing(thingName=device_id)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceAlreadyExistsException":
            raise
    old = iot.list_thing_principals(thingName=device_id)["principals"]

    # A new certificate and private key. AWS keeps only the certificate; the private key exists once, here.
    cert = iot.create_keys_and_certificate(setAsActive=True)
    iot.attach_policy(policyName=IOT_POLICY, target=cert["certificateArn"])
    iot.attach_thing_principal(thingName=device_id, principal=cert["certificateArn"])

    # Retire the old certificates only after the new one is in place, like the device keys.
    if replace:
        for arn in old:
            retire_certificate(iot, device_id, arn)
    elif old:
        print(f"  {device_id} still has {len(old)} older certificate(s); use --replace to retire them")

    return {
        "endpoint": iot.describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"],
        "cert": cert["certificatePem"].strip(),
        "private_key": cert["keyPair"]["PrivateKey"].strip(),
    }


# ---------- Firmware secrets file ----------

def write_secrets(device_id: str, key: str, iot: dict, filename: str) -> Path:
    FIRMWARE_DIR.mkdir(exist_ok=True)
    path = FIRMWARE_DIR / filename
    path.write_text(
        "#pragma once\n"
        "// Made by scripts/provision_device.py. Holds this board's private key: gitignored, never commit.\n"
        f'#define DEVICE_ID "{device_id}"\n'
        f'#define DEVICE_KEY "{key}"   // only for POST /telematics tests\n'
        f'#define IOT_ENDPOINT "{iot["endpoint"]}"\n'
        f'const char IOT_CERT[] = R"({iot["cert"]})";\n'
        f'const char IOT_KEY[] = R"({iot["private_key"]})";\n'
    )
    return path


def main():
    parser = argparse.ArgumentParser(description="Provision tracker devices")
    parser.add_argument("device_ids", nargs="+")
    parser.add_argument("--replace", action="store_true",
                        help="retire this device's old keys and certificates after making new ones")
    args = parser.parse_args()

    table = boto3.resource("dynamodb").Table(DEVICES_TABLE)
    iot = boto3.client("iot")
    single = len(args.device_ids) == 1
    for device_id in args.device_ids:
        key = provision(table, device_id, args.replace)
        identity = make_iot_identity(iot, device_id, args.replace)
        name = "secrets.h" if single else f"secrets_{device_id}.h"
        path = write_secrets(device_id, key, identity, name)
        print(f"{device_id}: provisioned, key and certificate written to {path}")


if __name__ == "__main__":
    main()