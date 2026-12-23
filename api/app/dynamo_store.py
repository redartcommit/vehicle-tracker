import json
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr, Key

from .models import Reading

RETENTION_DAYS = 30  # readings delete themselves after this


def ts_key(ts: datetime) -> str:
    # Same UTC format every time, so DynamoDB sorts readings by time correctly.
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def all_items(call, **kwargs):
    """Every item from a scan or query, following DynamoDB's pages."""
    while True:
        resp = call(**kwargs)
        yield from resp.get("Items", [])
        if "LastEvaluatedKey" not in resp:
            return
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


class DynamoStore:
    # Three tables, each built around the questions asked of it:
    #   telematics:  what did this vehicle report, in time order?        (vehicle_id + ts)
    #   vehicles:    who owns this car?                                   (vehicle_id)
    #                which cars are mine? / which car has this VIN?       (the by_owner and by_vin indexes)
    #   devices:     which vehicle is this tracker in right now?          (device_id)
    # The vehicles row also carries "daily": a JSON object of that car's totals for each day, written by the nightly rollup.
    # The API only reads. The MQTT ingest Lambda writes readings, and the rollup Lambda writes the daily totals.
    def __init__(self, telematics_table: str, vehicles_table: str, devices_table: str | None = None):
        db = boto3.resource("dynamodb")
        self._telematics = db.Table(telematics_table)
        self._vehicles = db.Table(vehicles_table)
        self._devices = db.Table(devices_table) if devices_table else None

    # --- vehicles: the cars ---
    def add_vehicle(self, vehicle_id: str, vin: str | None = None, owner_id: str | None = None):
        # The first registration date sticks. Leaving out the VIN or owner keeps whatever is there.
        update, values = "SET created_at = if_not_exists(created_at, :c)", {":c": datetime.now(timezone.utc).isoformat()}
        if vin:
            update, values[":n"] = update + ", vin = :n", vin
        if owner_id:
            update, values[":o"] = update + ", owner_id = :o", owner_id
        self._vehicles.update_item(Key={"vehicle_id": vehicle_id}, UpdateExpression=update,
                                   ExpressionAttributeValues=values)

    def vehicle(self, vehicle_id: str) -> dict:
        # One direct lookup by car, so checking ownership on every request stays fast and cheap.
        return self._vehicles.get_item(Key={"vehicle_id": vehicle_id}).get("Item") or {}

    def owner_of(self, vehicle_id: str) -> str | None:
        return self.vehicle(vehicle_id).get("owner_id")

    def vehicle_for_vin(self, vin: str) -> str | None:
        found = self._vehicles.query(IndexName="by_vin", KeyConditionExpression=Key("vin").eq(vin), Limit=1)["Items"]
        return found[0]["vehicle_id"] if found else None

    def all_vehicles(self, limit: int = 100, owner_id: str | None = None) -> list[dict]:
        # One owner's cars come straight from the by_owner index. Admins get every car (a scan, fine for a fleet this size).
        if owner_id:
            items = all_items(self._vehicles.query, IndexName="by_owner",
                              KeyConditionExpression=Key("owner_id").eq(owner_id))
        else:
            items = all_items(self._vehicles.scan)
        newest_first = sorted(items, key=lambda car: car.get("created_at") or "", reverse=True)
        return [{"id": car["vehicle_id"], "createdAt": car.get("created_at"), "vin": car.get("vin"),
                 "deviceId": car.get("device_id"), "ownerId": car.get("owner_id")} for car in newest_first[:limit]]

    def set_owner(self, vehicle_id: str, owner_id: str | None):
        """Give the car to someone, or to no one (None): then only admins see it."""
        if owner_id:
            self._vehicles.update_item(Key={"vehicle_id": vehicle_id}, UpdateExpression="SET owner_id = :o",
                                       ExpressionAttributeValues={":o": owner_id})
        else:
            self._vehicles.update_item(Key={"vehicle_id": vehicle_id}, UpdateExpression="REMOVE owner_id")

    # --- devices: the trackers ---
    def add_device(self, device_id: str):
        self._devices.update_item(Key={"device_id": device_id},
                                  UpdateExpression="SET created_at = if_not_exists(created_at, :c)",
                                  ExpressionAttributeValues={":c": datetime.now(timezone.utc).isoformat()})

    def device(self, device_id: str) -> dict:
        return self._devices.get_item(Key={"device_id": device_id}).get("Item") or {}

    def set_online(self, device_id: str, online: bool, at: datetime) -> bool:
        """Note that a tracker connected or dropped. False if it isn't one of ours, or a newer change is already saved."""
        try:
            self._devices.update_item(
                Key={"device_id": device_id},
                UpdateExpression="SET #online = :o, online_since = :t",
                # IoT Core can deliver these events late, twice or out of order, so only a newer one counts.
                ConditionExpression="attribute_exists(device_id) AND (attribute_not_exists(online_since) OR online_since < :t)",
                ExpressionAttributeNames={"#online": "online"},
                ExpressionAttributeValues={":o": online, ":t": ts_key(at)},
            )
            return True
        except self._devices.meta.client.exceptions.ConditionalCheckFailedException:
            return False    
    
    def all_devices(self) -> list[dict]:
        rows = sorted(all_items(self._devices.scan), key=lambda row: row["device_id"])
        return [{"id": row["device_id"], "vehicleId": row.get("vehicle_id"), "vin": row.get("vin"),
                 "createdAt": row.get("created_at")} for row in rows]
    
    def assign(self, device_id: str, vehicle_id: str, vin: str | None = None) -> bool:
        """Put a tracker in a vehicle. Returns False if it was already there."""
        self.add_vehicle(vehicle_id, vin=vin)
        vin = vin or self.vehicle(vehicle_id).get("vin")   # the tracker row keeps a copy of its car's VIN
        old = self.device(device_id).get("vehicle_id")
        set_vin = ", vin = :n" if vin else " REMOVE vin"
        values = {":v": vehicle_id, ":c": datetime.now(timezone.utc).isoformat(), **({":n": vin} if vin else {})}
        try:
            # Only the first writer wins, so two readings arriving together make one move, not two.
            self._devices.update_item(
                Key={"device_id": device_id},
                UpdateExpression="SET vehicle_id = :v, created_at = if_not_exists(created_at, :c)" + set_vin,
                ConditionExpression="attribute_not_exists(vehicle_id) OR vehicle_id <> :v",
                ExpressionAttributeValues=values,
            )
        except self._devices.meta.client.exceptions.ConditionalCheckFailedException:
            if vin:   # already in this car: just note its VIN
                self._devices.update_item(Key={"device_id": device_id}, UpdateExpression="SET vin = :n",
                                          ExpressionAttributeValues={":n": vin})
            return False

        self._vehicles.update_item(Key={"vehicle_id": vehicle_id}, UpdateExpression="SET device_id = :d",
                                   ExpressionAttributeValues={":d": device_id})
        if old:
            try:   # the car it came out of no longer has a tracker (unless another one took its place)
                self._vehicles.update_item(Key={"vehicle_id": old}, UpdateExpression="REMOVE device_id",
                                           ConditionExpression="device_id = :d",
                                           ExpressionAttributeValues={":d": device_id})
            except self._vehicles.meta.client.exceptions.ConditionalCheckFailedException:
                pass
        return True

    # --- readings ---
    def save(self, vehicle_id: str, readings: list[Reading]):
        # Same vehicle_id + ts overwrites the old item, so a resent reading never duplicates.
        with self._telematics.batch_writer(overwrite_by_pkeys=["vehicle_id", "ts"]) as batch:
            for r in readings:
                item = json.loads(r.model_dump_json(), parse_float=Decimal)  # DynamoDB needs Decimal, not float
                item["vehicle_id"] = vehicle_id   # device_id stays on the item: which tracker reported it
                item["ts"] = ts_key(r.ts)
                item["expires_at"] = int(r.ts.timestamp()) + RETENTION_DAYS * 86400  # DynamoDB TTL
                batch.put_item(Item=item)

    def latest(self, vehicle_id: str, before: datetime | None = None) -> Reading | None:
        """The newest reading, or the newest one before a given time."""
        key = Key("vehicle_id").eq(vehicle_id)
        if before:
            key = key & Key("ts").lt(ts_key(before))
        resp = self._telematics.query(
            KeyConditionExpression=key,
            ScanIndexForward=False,  # newest first
            Limit=1,
        )
        items = resp.get("Items", [])
        return Reading.model_validate(items[0]) if items else None

    def recent_faults(self, vehicle_id: str, limit: int = 20) -> list[Reading]:
        results, start_key = [], None
        while len(results) < limit:
            kwargs = {
                "KeyConditionExpression": Key("vehicle_id").eq(vehicle_id),
                "FilterExpression": Attr("fault_codes").size().gt(0),
                "ScanIndexForward": False,
            }
            if start_key:
                kwargs["ExclusiveStartKey"] = start_key
            resp = self._telematics.query(**kwargs)
            results += [Reading.model_validate(i) for i in resp.get("Items", [])]
            start_key = resp.get("LastEvaluatedKey")
            if not start_key:
                break
        return results[:limit]

    def readings_since(self, vehicle_id: str, since: datetime) -> list[Reading]:
        items = all_items(self._telematics.query,   # oldest first by default
                          KeyConditionExpression=Key("vehicle_id").eq(vehicle_id) & Key("ts").gte(ts_key(since)))
        return [Reading.model_validate(i) for i in items]

    def readings_between(self, vehicle_id: str, start: datetime, end: datetime) -> list[Reading]:
        items = all_items(self._telematics.query,
                          KeyConditionExpression=Key("vehicle_id").eq(vehicle_id) & Key("ts").between(ts_key(start), ts_key(end)))
        return [r for r in map(Reading.model_validate, items) if r.ts < end]

    # --- daily totals: a JSON object on the vehicle's row, {"2026-12-14": {...that day's totals...}} ---
    def daily(self, vehicle_id: str) -> dict[str, dict]:
        stored = self.vehicle(vehicle_id).get("daily", {})
        return {day: {k: float(v) for k, v in totals.items()} for day, totals in stored.items()}

    def save_daily(self, vehicle_id: str, daily: dict[str, dict]):
        # One writer (the nightly rollup) replaces the whole object, so there's nothing to merge.
        self._vehicles.update_item(Key={"vehicle_id": vehicle_id}, UpdateExpression="SET #daily = :d",
                                   ExpressionAttributeNames={"#daily": "daily"},
                                   ExpressionAttributeValues={":d": json.loads(json.dumps(daily), parse_float=Decimal)})   # DynamoDB needs Decimal, not float