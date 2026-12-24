"""Give vehicles an owner, or change it.

    python scripts/set_owner.py veh-1a2b3c4d --owner you@example.com

A vehicle a tracker found on its own (a new VIN) starts with no owner, so only admins see it.
"""
import argparse

from fleet import database, owner_id_for


def main():
    parser = argparse.ArgumentParser(description="Set the owner of vehicles")
    parser.add_argument("vehicle_ids", nargs="+")
    parser.add_argument("--owner", metavar="EMAIL", required=True, help="the owner's sign-in email")
    args = parser.parse_args()

    owner_id = owner_id_for(args.owner)
    for vehicle_id in args.vehicle_ids:
        if not database.get_vehicle(vehicle_id):
            print(f"{vehicle_id}: no vehicle by that ID, skipped")   # a typo must not make a new vehicle
            continue
        database.add_vehicle(vehicle_id, owner_id=owner_id)
        print(f"{vehicle_id}: owned by {args.owner}")


if __name__ == "__main__":
    main()
