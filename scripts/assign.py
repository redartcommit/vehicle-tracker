"""Put a tracker in a vehicle by hand, making the vehicle if it's new.

    python scripts/assign.py rated-E my-car --owner you@example.com

Trackers also do this on their own: each reading carries the car's VIN, and a tracker that reports
a different VIN moves to that car. Use this script to give a car a name you chose and an owner.
Without --vin, the vehicle learns its VIN from the tracker's next reading.
"""
import argparse

import boto3

from fleet import owner_id_for, store


def main():
    parser = argparse.ArgumentParser(description="Assign a tracker to a vehicle")
    parser.add_argument("device_id", help="the tracker, e.g. rated-E")
    parser.add_argument("vehicle_id", help="a short name for the car, e.g. my-car")
    parser.add_argument("--vin", help="the car's VIN, if you want to set it now")
    parser.add_argument("--owner", metavar="EMAIL", help="the owner's sign-in email")
    args = parser.parse_args()

    # A real tracker has an IoT Thing, so this catches a mistyped name.
    iot = boto3.client("iot")
    try:
        iot.describe_thing(thingName=args.device_id)
    except iot.exceptions.ResourceNotFoundException:
        raise SystemExit(f"No tracker named {args.device_id}. Provision it first.")

    fleet = store()
    owner_id = owner_id_for(args.owner) if args.owner else None
    fleet.add_vehicle(args.vehicle_id, vin=args.vin, owner_id=owner_id)
    moved = fleet.assign(args.device_id, args.vehicle_id, vin=args.vin)
    print(f"{args.device_id} {'is now' if moved else 'was already'} in {args.vehicle_id}"
          + (f", owned by {args.owner}" if args.owner else ""))


if __name__ == "__main__":
    main()