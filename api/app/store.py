"""Everything the tracker keeps in DynamoDB. This is the only code that touches the tables.

Three tables, each built around the questions asked of it:
  telematics:  what did this vehicle report, in time order?     (vehicle_id + ts)
  vehicles:    who owns this car?                               (vehicle_id)
               which cars are mine? which car has this VIN?     (the by_owner and by_vin indexes)
  devices:     which vehicle is this tracker in? is it online?  (device_id)

Each Lambda's role decides what it may do here. The API can only read, for example.
"""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from itertools import islice

import boto3
from boto3.dynamodb.conditions import Attr, Key

from .models import Reading

RETENTION_DAYS = 30   # readings delete themselves after this


# ---------- Helpers ----------

def ts_key(ts: datetime) -> str:
    """The same UTC format every time, so DynamoDB sorts readings by time correctly."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def faults_of(vehicle_id: str) -> str:
    """Where copies of a vehicle's readings with fault codes go. Names can't contain a "#", so it's never a real vehicle."""
    return f"{vehicle_id}#faults"


def for_dynamo(as_json: str) -> dict:
    return json.loads(as_json, parse_float=Decimal)   # DynamoDB takes Decimal, not float


def all_items(call, **kwargs):
    """Every item from a scan or query, following DynamoDB's pages."""
    while True:
        page = call(**kwargs)
        yield from page["Items"]
        if "LastEvaluatedKey" not in page:
            return
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def change(table, key: dict, fields: dict, *, once: dict | None = None, only_if=None) -> bool:
    """Change some fields of one row and leave the rest alone. A field set to None is removed.

    once:     fields to fill in only if they're missing
    only_if:  a condition the row has to meet. If it doesn't, nothing changes and this returns False.
    """
    once = once or {}
    sets = [f"#{f} = :{f}" for f, value in fields.items() if value is not None]
    sets += [f"#{f} = if_not_exists(#{f}, :{f})" for f in once]
    removes = [f"#{f}" for f, value in fields.items() if value is None]
    values = {f":{f}": value for f, value in {**fields, **once}.items() if value is not None}

    request = {"Key": key, "ExpressionAttributeNames": {f"#{f}": f for f in {**fields, **once}}}
    request["UpdateExpression"] = (f"SET {', '.join(sets)} " if sets else "") + (f"REMOVE {', '.join(removes)}" if removes else "")
    if values:
        request["ExpressionAttributeValues"] = values
    if only_if is not None:
        request["ConditionExpression"] = only_if
    try:
        table.update_item(**request)
        return True
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        return False


# ---------- Rows, shaped for the API ----------

def car_summary(car: dict) -> dict:
    return {"id": car["vehicle_id"], "createdAt": car.get("created_at"), "vin": car.get("vin"),
            "deviceId": car.get("device_id"), "ownerId": car.get("owner_id")}


def daily_totals(car: dict) -> dict[str, dict]:
    """A vehicle row's stored totals for each finished day: {"2026-12-14": {...}, "2026-12-15": {...}}"""
    return {day: {name: float(value) for name, value in totals.items()} for day, totals in car.get("daily", {}).items()}


class Store:
    def __init__(self, telematics: str, vehicles: str, devices: str | None = None):
        db = boto3.resource("dynamodb")
        self._telematics = db.Table(telematics)
        self._vehicles = db.Table(vehicles)
        self._devices = db.Table(devices) if devices else None   # not every Lambda needs, or may use, this one

    # ---------- Vehicles: the cars ----------

    def add_vehicle(self, vehicle_id: str, vin: str | None = None, owner_id: str | None = None):
        """Make a vehicle, or fill in one that exists. Leaving out the VIN or owner keeps whatever is there."""
        known = {field: value for field, value in {"vin": vin, "owner_id": owner_id}.items() if value}
        change(self._vehicles, {"vehicle_id": vehicle_id}, known, once={"created_at": now()})

    def vehicle(self, vehicle_id: str) -> dict:
        """The vehicle's row, or {} if there's no such vehicle."""
        return self._vehicles.get_item(Key={"vehicle_id": vehicle_id}).get("Item", {})

    def owner_of(self, vehicle_id: str) -> str | None:
        return self.vehicle(vehicle_id).get("owner_id")

    def vehicle_for_vin(self, vin: str) -> str | None:
        found = self._vehicles.query(IndexName="by_vin", KeyConditionExpression=Key("vin").eq(vin), Limit=1)["Items"]
        return found[0]["vehicle_id"] if found else None

    def all_vehicles(self, limit: int = 100, owner_id: str | None = None) -> list[dict]:
        """One owner's cars, or every car, newest registered first."""
        if owner_id:
            cars = all_items(self._vehicles.query, IndexName="by_owner", KeyConditionExpression=Key("owner_id").eq(owner_id))
        else:
            cars = all_items(self._vehicles.scan)   # reads the whole table: fine for a fleet this size
        newest_first = sorted(cars, key=lambda car: car.get("created_at") or "", reverse=True)
        return [car_summary(car) for car in newest_first[:limit]]

    def set_owner(self, vehicle_id: str, owner_id: str | None):
        """Give the car to someone, or to no one (None): then only admins see it."""
        change(self._vehicles, {"vehicle_id": vehicle_id}, {"owner_id": owner_id or None})

    def daily(self, vehicle_id: str) -> dict[str, dict]:
        return daily_totals(self.vehicle(vehicle_id))

    def save_daily(self, vehicle_id: str, daily: dict[str, dict]):
        """Replace the stored totals. Only the nightly rollup writes them, so there's nothing to merge."""
        change(self._vehicles, {"vehicle_id": vehicle_id}, {"daily": for_dynamo(json.dumps(daily))})

    # ---------- Devices: the trackers ----------

    def add_device(self, device_id: str):
        change(self._devices, {"device_id": device_id}, {}, once={"created_at": now()})

    def device(self, device_id: str) -> dict:
        """The tracker's row, or {} if there's no such tracker."""
        return self._devices.get_item(Key={"device_id": device_id}).get("Item", {})

    def all_devices(self) -> list[dict]:
        rows = sorted(all_items(self._devices.scan), key=lambda row: row["device_id"])
        return [{"id": row["device_id"], "vehicleId": row.get("vehicle_id"), "vin": row.get("vin"),
                 "createdAt": row.get("created_at")} for row in rows]

    def tracker_in(self, car: dict) -> dict | None:
        """The tracker in this vehicle's row, and whether it's online (None = not known yet). None if the car has no tracker."""
        if not car.get("device_id"):
            return None
        device = self.device(car["device_id"])
        return {"id": car["device_id"], "online": device.get("online"), "since": device.get("online_since")}

    def set_online(self, device_id: str, online: bool, at: datetime) -> bool:
        """Note that a tracker connected or dropped. False if it isn't one of ours, or a newer change is already saved."""
        # IoT Core can deliver these events late, twice or out of order, so only a newer one counts.
        newer = Attr("online_since").not_exists() | Attr("online_since").lt(ts_key(at))
        return change(self._devices, {"device_id": device_id}, {"online": online, "online_since": ts_key(at)},
                      only_if=Attr("device_id").exists() & newer)

    def assign(self, device_id: str, vehicle_id: str, vin: str | None = None) -> bool:
        """Put a tracker in a vehicle, making the vehicle if it's new. Returns False if it was already there."""
        self.add_vehicle(vehicle_id, vin=vin)
        vin = vin or self.vehicle(vehicle_id).get("vin")   # the tracker row keeps a copy of its car's VIN
        tracker, old = {"device_id": device_id}, self.device(device_id).get("vehicle_id")

        # Only the first writer wins, so two readings arriving together make one move, not two.
        elsewhere = Attr("vehicle_id").not_exists() | Attr("vehicle_id").ne(vehicle_id)
        if not change(self._devices, tracker, {"vehicle_id": vehicle_id, "vin": vin}, once={"created_at": now()}, only_if=elsewhere):
            if vin:   # already in this car: just note its VIN
                change(self._devices, tracker, {"vin": vin})
            return False

        change(self._vehicles, {"vehicle_id": vehicle_id}, tracker)
        if old:   # the car it came out of has no tracker now, unless another one already took its place
            change(self._vehicles, {"vehicle_id": old}, {"device_id": None}, only_if=Attr("device_id").eq(device_id))
        return True

    # ---------- Readings ----------

    def save(self, vehicle_id: str, readings: list[Reading]):
        # The same vehicle and time overwrites the old item, so a resent reading never duplicates.
        with self._telematics.batch_writer(overwrite_by_pkeys=["vehicle_id", "ts"]) as batch:
            for r in readings:
                item = for_dynamo(r.model_dump_json()) | {   # device_id stays on the item: which tracker reported it
                    "vehicle_id": vehicle_id,
                    "ts": ts_key(r.ts),
                    "expires_at": int(r.ts.timestamp()) + RETENTION_DAYS * 86400,   # DynamoDB deletes it after this
                }
                batch.put_item(Item=item)
                if r.fault_codes:   # a second copy, kept apart, so finding faults never means reading every reading
                    batch.put_item(Item=item | {"vehicle_id": faults_of(vehicle_id)})

    def _newest(self, key, limit: int) -> list[Reading]:
        found = all_items(self._telematics.query, KeyConditionExpression=key, ScanIndexForward=False, Limit=limit)
        return [Reading.model_validate(item) for item in islice(found, limit)]

    def latest(self, vehicle_id: str, before: datetime | None = None) -> Reading | None:
        """The newest reading, or the newest one before a given time."""
        key = Key("vehicle_id").eq(vehicle_id)
        if before:
            key &= Key("ts").lt(ts_key(before))
        return next(iter(self._newest(key, limit=1)), None)

    def recent_faults(self, vehicle_id: str, limit: int = 20) -> list[Reading]:
        """The newest readings that carried fault codes."""
        return self._newest(Key("vehicle_id").eq(faults_of(vehicle_id)), limit)

    def readings(self, vehicle_id: str, start: datetime, end: datetime | None = None) -> list[Reading]:
        """Readings from start up to (not including) end, oldest first. No end means everything since."""
        ts = Key("ts").between(ts_key(start), ts_key(end)) if end else Key("ts").gte(ts_key(start))
        found = all_items(self._telematics.query, KeyConditionExpression=Key("vehicle_id").eq(vehicle_id) & ts)
        return [r for r in map(Reading.model_validate, found) if not end or r.ts < end]


# Terraform gives each Lambda the names of the tables it may use.
store = Store(os.environ["TELEMATICS_TABLE"], os.environ["VEHICLES_TABLE"], os.environ.get("DEVICES_TABLE"))
