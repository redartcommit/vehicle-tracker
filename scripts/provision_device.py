"""Give a tracker everything it needs to come online, in one command.

For each device ID:
  1. A row in the devices table: this tracker exists.
  2. An AWS IoT Thing named after the device, with its own certificate, under the shared sammy-iot policy.
  3. One firmware secrets file holding the ID, certificate and private key. Gitignored: never commit it.

Which car it's in comes later: the tracker reports the car's VIN, or you run scripts/assign.py.
"""
import argparse
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from fleet import database

IOT_POLICY = "sammy-iot"   # made by Terraform (infra/ingest.tf); one policy for every device
FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"


# ---------- IoT identity (Thing + certificate) ----------

def retire_certificate(iot, device_id: str, certificate_arn: str):
    """Unhook an old certificate from the policy and the Thing, switch it off, then delete it."""
    certificate_id = certificate_arn.split("/")[-1]
    iot.detach_policy(policyName=IOT_POLICY, target=certificate_arn)
    iot.detach_thing_principal(thingName=device_id, principal=certificate_arn)
    iot.update_certificate(certificateId=certificate_id, newStatus="INACTIVE")
    for _ in range(5):   # detaching from the Thing takes a moment to settle before AWS allows the delete
        try:
            iot.delete_certificate(certificateId=certificate_id, forceDelete=True)
            return
        except ClientError as error:
            if error.response["Error"]["Code"] != "DeleteConflictException":
                raise
            time.sleep(2)
    print(f"  {certificate_id[:10]}…: switched off but not deleted yet; it can't connect, delete it later in the console")


def make_iot_identity(iot, device_id: str, replace: bool) -> dict:
    # The Thing's name must equal the device ID: the policy only lets a board connect as its own Thing
    # and publish on sammy/<its name>/readings.
    try:
        iot.create_thing(thingName=device_id)
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceAlreadyExistsException":
            raise
    old_certificate_arns = iot.list_thing_principals(thingName=device_id)["principals"]

    # A new certificate and private key. AWS keeps only the certificate; the private key exists once, here.
    certificate = iot.create_keys_and_certificate(setAsActive=True)
    iot.attach_policy(policyName=IOT_POLICY, target=certificate["certificateArn"])
    iot.attach_thing_principal(thingName=device_id, principal=certificate["certificateArn"])

    # Retire the old certificates only after the new one is in place.
    if replace:
        for certificate_arn in old_certificate_arns:
            retire_certificate(iot, device_id, certificate_arn)
    elif old_certificate_arns:
        print(f"  {device_id} still has {len(old_certificate_arns)} older certificate(s); use --replace to retire them")

    return {
        "endpoint": iot.describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"],
        "certificate": certificate["certificatePem"].strip(),
        "private_key": certificate["keyPair"]["PrivateKey"].strip(),
    }


# ---------- Firmware secrets file ----------

def write_secrets(device_id: str, identity: dict, filename: str) -> Path:
    FIRMWARE_DIR.mkdir(exist_ok=True)
    path = FIRMWARE_DIR / filename
    path.write_text(
        "#pragma once\n"
        "// Made by scripts/provision_device.py. Holds this board's private key: gitignored, never commit.\n"
        f'#define DEVICE_ID "{device_id}"\n'
        f'#define IOT_ENDPOINT "{identity["endpoint"]}"\n'
        f'const char IOT_CERT[] = R"({identity["certificate"]})";\n'
        f'const char IOT_KEY[] = R"({identity["private_key"]})";\n'
    )
    return path


def main():
    parser = argparse.ArgumentParser(description="Provision tracker devices")
    parser.add_argument("device_ids", nargs="+")
    parser.add_argument("--replace", action="store_true",
                        help="retire this device's old certificates after making a new one")
    args = parser.parse_args()

    iot = boto3.client("iot")
    only_one = len(args.device_ids) == 1
    for device_id in args.device_ids:
        database.add_tracker(device_id)
        identity = make_iot_identity(iot, device_id, args.replace)
        filename = "secrets.h" if only_one else f"secrets_{device_id}.h"
        path = write_secrets(device_id, identity, filename)
        print(f"{device_id}: provisioned, certificate written to {path}")


if __name__ == "__main__":
    main()
