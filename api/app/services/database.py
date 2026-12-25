"""Everything the project keeps in DynamoDB. This is the only code that touches the tables.

Three tables, each built around the questions asked of it:
  telematics:  what did this vehicle report, in time order?     (vehicle_id + ts)
  vehicles:    who owns this vehicle?                           (vehicle_id)
               which are mine? which one has this VIN?          (the by_owner and by_vin indexes)
  devices:     which vehicle is this tracker in? is it online?  (device_id)

Each Lambda's role decides what it may do here. The API can only read, for example.
"""
import json
import os
from collections.abc import Iterator
from datetime import date, datetime, timezone
from decimal import Decimal
from itertools import islice

import boto3
from boto3.dynamodb.conditions import Attr, Key

from ..logic.readings import Measurement, Reading
from ..logic.trips import MAX_READING_GAP
from ..logic.usage import day_bounds

READING_DAYS_KEPT = 30   # DynamoDB deletes readings after this
SECONDS_PER_DAY = 86400


# ---------- Helpers ----------

def sortable_time(moment: datetime) -> str:
    """The same UTC format every time, so DynamoDB sorts readings by time correctly."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def current_time() -> str:
    return datetime.now(timezone.utc).isoformat()


def faults_partition(vehicle_id: str) -> str:
    """Where copies of a vehicle's readings with fault codes go. Names can't contain a "#", so it's never a real vehicle."""
    return f"{vehicle_id}#faults"


def to_dynamo(json_text: str) -> dict:
    return json.loads(json_text, parse_float=Decimal)   # DynamoDB takes Decimal, not float


def all_rows(read_page, **request) -> Iterator[dict]:
    """Every row from a scan or query, following DynamoDB's pages."""
    while True:
        page = read_page(**request)
        yield from page["Items"]
        if "LastEvaluatedKey" not in page:
            return
        request["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def update_row(table, key: dict, changes: dict, *, fill_if_missing: dict | None = None, only_if=None) -> bool:
    """Change some fields of one row, making the row if it's new. A field changed to None is removed.

    only_if is a condition the row has to meet. If it doesn't, nothing changes and this returns False.
    """
    fill_if_missing = fill_if_missing or {}
    to_set = {field: value for field, value in changes.items() if value is not None}
    to_remove = [field for field, value in changes.items() if value is None]

    # DynamoDB wants placeholders instead of names and values: "SET #vin = :vin REMOVE #owner_id"
    set_parts = [f"#{field} = :{field}" for field in to_set]
    set_parts += [f"#{field} = if_not_exists(#{field}, :{field})" for field in fill_if_missing]
    expression = []
    if set_parts:
        expression.append("SET " + ", ".join(set_parts))
    if to_remove:
        expression.append("REMOVE " + ", ".join(f"#{field}" for field in to_remove))

    request = {
        "Key": key,
        "UpdateExpression": " ".join(expression),
        "ExpressionAttributeNames": {f"#{field}": field for field in [*changes, *fill_if_missing]},
    }
    new_values = {f":{field}": value for field, value in {**to_set, **fill_if_missing}.items()}
    if new_values:
        request["ExpressionAttributeValues"] = new_values
    if only_if is not None:
        request["ConditionExpression"] = only_if
    try:
        table.update_item(**request)
        return True
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        return False


# ---------- Rows, shaped for the API ----------

def stored_mileage(vehicle: dict) -> Measurement | None:
    """The mileage an admin entered, kept up to date by the nightly rollup. None if nobody has entered one."""
    if "known_mileage_mi" not in vehicle:
        return None
    return Measurement(value=vehicle["known_mileage_mi"], time=vehicle["known_mileage_at"])


def vehicle_summary(vehicle: dict) -> dict:
    mileage = stored_mileage(vehicle)
    return {
        "id": vehicle["vehicle_id"],
        "createdAt": vehicle.get("created_at"),
        "vin": vehicle.get("vin"),
        "deviceId": vehicle.get("device_id"),
        "ownerId": vehicle.get("owner_id"),
        "mileage": mileage.value if mileage else None,
        "mileageAt": mileage.time.isoformat() if mileage else None,
    }


def tracker_summary(tracker: dict) -> dict:
    return {
        "id": tracker["device_id"],
        "vehicleId": tracker.get("vehicle_id"),
        "vin": tracker.get("vin"),
        "createdAt": tracker.get("created_at"),
    }


def stored_daily_totals(vehicle: dict) -> dict[str, dict]:
    """The totals the nightly rollup saved on a vehicle's row: {"2026-12-14": {...}, "2026-12-15": {...}}"""
    return {day: {field: float(value) for field, value in totals.items()}
            for day, totals in vehicle.get("daily", {}).items()}


class Database:
    def __init__(self, telematics_table: str, vehicles_table: str, devices_table: str):
        dynamo = boto3.resource("dynamodb")
        self._telematics = dynamo.Table(telematics_table)
        self._vehicles = dynamo.Table(vehicles_table)
        self._devices = dynamo.Table(devices_table)

    # ---------- Vehicles ----------

    def add_vehicle(self, vehicle_id: str, vin: str | None = None, owner_id: str | None = None):
        """Make a vehicle, or fill in one that exists. Leaving out the VIN or owner keeps whatever is there."""
        known = {field: value for field, value in {"vin": vin, "owner_id": owner_id}.items() if value}
        update_row(self._vehicles, {"vehicle_id": vehicle_id}, known, fill_if_missing={"created_at": current_time()})

    def get_vehicle(self, vehicle_id: str) -> dict:
        """The vehicle's row, or {} if there's no such vehicle."""
        return self._vehicles.get_item(Key={"vehicle_id": vehicle_id}).get("Item", {})

    def find_vehicle_by_vin(self, vin: str) -> str | None:
        matches = self._vehicles.query(IndexName="by_vin", KeyConditionExpression=Key("vin").eq(vin), Limit=1)["Items"]
        return matches[0]["vehicle_id"] if matches else None

    def list_vehicles(self, limit: int = 100, owner_id: str | None = None) -> list[dict]:
        """One owner's vehicles, or every vehicle, newest registered first."""
        if owner_id:
            vehicles = all_rows(self._vehicles.query, IndexName="by_owner", KeyConditionExpression=Key("owner_id").eq(owner_id))
        else:
            vehicles = all_rows(self._vehicles.scan)   # reads the whole table: fine for a fleet this size
        newest_first = sorted(vehicles, key=lambda vehicle: vehicle.get("created_at") or "", reverse=True)
        return [vehicle_summary(vehicle) for vehicle in newest_first[:limit]]

    def set_owner(self, vehicle_id: str, owner_id: str | None):
        """Give the vehicle to someone, or to no one (None): then only admins see it."""
        update_row(self._vehicles, {"vehicle_id": vehicle_id}, {"owner_id": owner_id or None})

    def save_mileage(self, vehicle_id: str, mileage: Measurement) -> bool:
        """The starting point for estimating the odometer. False if a newer one is already saved."""
        measured_at = sortable_time(mileage.time)
        is_newer = Attr("known_mileage_at").not_exists() | Attr("known_mileage_at").lt(measured_at)
        changes = {"known_mileage_mi": Decimal(str(mileage.value)), "known_mileage_at": measured_at}
        return update_row(self._vehicles, {"vehicle_id": vehicle_id}, changes, only_if=is_newer)

    def get_daily_totals(self, vehicle_id: str) -> dict[str, dict]:
        return stored_daily_totals(self.get_vehicle(vehicle_id))

    def save_daily_totals(self, vehicle_id: str, daily_totals: dict[str, dict]):
        """Replace the stored totals. Only the nightly rollup writes them, so there's nothing to merge."""
        update_row(self._vehicles, {"vehicle_id": vehicle_id}, {"daily": to_dynamo(json.dumps(daily_totals))})

    # ---------- Trackers ----------

    def add_tracker(self, device_id: str):
        update_row(self._devices, {"device_id": device_id}, {}, fill_if_missing={"created_at": current_time()})

    def get_tracker(self, device_id: str) -> dict:
        """The tracker's row, or {} if there's no such tracker."""
        return self._devices.get_item(Key={"device_id": device_id}).get("Item", {})

    def list_trackers(self) -> list[dict]:
        trackers = sorted(all_rows(self._devices.scan), key=lambda tracker: tracker["device_id"])
        return [tracker_summary(tracker) for tracker in trackers]

    def get_tracker_status(self, vehicle: dict) -> dict | None:
        """Is the tracker in this vehicle online? online is None until we know. None if the vehicle has no tracker."""
        device_id = vehicle.get("device_id")
        if not device_id:
            return None
        tracker = self.get_tracker(device_id)
        return {"id": device_id, "online": tracker.get("online"), "since": tracker.get("online_since")}

    def set_tracker_online(self, device_id: str, online: bool, changed_at: datetime) -> bool:
        """Note that a tracker connected or dropped. False if it isn't one of ours, or a newer change is already saved."""
        since = sortable_time(changed_at)
        is_ours = Attr("device_id").exists()
        # IoT Core can deliver these events late, twice or out of order, so only a newer one counts.
        is_newer = Attr("online_since").not_exists() | Attr("online_since").lt(since)
        return update_row(self._devices, {"device_id": device_id}, {"online": online, "online_since": since},
                          only_if=is_ours & is_newer)

    def assign_tracker(self, device_id: str, vehicle_id: str, vin: str | None = None) -> bool:
        """Put a tracker in a vehicle, making the vehicle if it's new. Returns False if it was already there."""
        self.add_vehicle(vehicle_id, vin=vin)
        vin = vin or self.get_vehicle(vehicle_id).get("vin")   # the tracker's row keeps a copy of its vehicle's VIN
        previous_vehicle_id = self.get_tracker(device_id).get("vehicle_id")
        tracker_key = {"device_id": device_id}

        # Only the first writer wins, so two readings arriving together make one move, not two.
        is_elsewhere = Attr("vehicle_id").not_exists() | Attr("vehicle_id").ne(vehicle_id)
        moved = update_row(self._devices, tracker_key, {"vehicle_id": vehicle_id, "vin": vin},
                           fill_if_missing={"created_at": current_time()}, only_if=is_elsewhere)
        if not moved:
            if vin:
                update_row(self._devices, tracker_key, {"vin": vin})
            return False

        update_row(self._vehicles, {"vehicle_id": vehicle_id}, {"device_id": device_id})
        if previous_vehicle_id:   # it has no tracker now, unless another one already took this one's place
            update_row(self._vehicles, {"vehicle_id": previous_vehicle_id}, {"device_id": None},
                       only_if=Attr("device_id").eq(device_id))
        return True

    # ---------- Readings ----------

    def save_readings(self, vehicle_id: str, readings: list[Reading]):
        # The same vehicle and time overwrites the old row, so a resent reading never duplicates.
        with self._telematics.batch_writer(overwrite_by_pkeys=["vehicle_id", "ts"]) as batch:
            for reading in readings:
                row = to_dynamo(reading.model_dump_json()) | {
                    "vehicle_id": vehicle_id,
                    "ts": sortable_time(reading.ts),
                    "expires_at": int(reading.ts.timestamp()) + READING_DAYS_KEPT * SECONDS_PER_DAY,
                }
                batch.put_item(Item=row)
                if reading.fault_codes:   # a second copy, kept apart, so finding faults never means reading every reading
                    batch.put_item(Item=row | {"vehicle_id": faults_partition(vehicle_id)})

    def _newest_readings(self, key_condition, limit: int) -> list[Reading]:
        rows = all_rows(self._telematics.query, KeyConditionExpression=key_condition, ScanIndexForward=False, Limit=limit)
        return [Reading.model_validate(row) for row in islice(rows, limit)]

    def get_latest_reading(self, vehicle_id: str, before: datetime | None = None) -> Reading | None:
        """The newest reading, or the newest one before a given time."""
        key_condition = Key("vehicle_id").eq(vehicle_id)
        if before:
            key_condition &= Key("ts").lt(sortable_time(before))
        return next(iter(self._newest_readings(key_condition, limit=1)), None)

    def get_readings_with_faults(self, vehicle_id: str, limit: int = 20) -> list[Reading]:
        """The newest readings that carried fault codes."""
        return self._newest_readings(Key("vehicle_id").eq(faults_partition(vehicle_id)), limit)

    def get_readings(self, vehicle_id: str, start: datetime, end: datetime | None = None) -> list[Reading]:
        """Readings from start up to (not including) end, oldest first. No end means everything since."""
        in_range = Key("ts").between(sortable_time(start), sortable_time(end)) if end else Key("ts").gte(sortable_time(start))
        rows = all_rows(self._telematics.query, KeyConditionExpression=Key("vehicle_id").eq(vehicle_id) & in_range)
        readings = [Reading.model_validate(row) for row in rows]
        return [reading for reading in readings if not end or reading.ts < end]

    def get_readings_for_day(self, vehicle_id: str, day: date) -> list[Reading]:
        """One UTC day, plus a few minutes either side to show whether a trip was already under way."""
        day_start, day_end = day_bounds(day)
        return self.get_readings(vehicle_id, day_start - MAX_READING_GAP, day_end + MAX_READING_GAP)


# Terraform gives every Lambda these names.
database = Database(os.environ["TELEMATICS_TABLE"], os.environ["VEHICLES_TABLE"], os.environ["DEVICES_TABLE"])
