import datetime

from .models import Reading


class InMemoryStore:
    """The same methods as DynamoStore, kept in memory. Used by tests and local runs."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._readings: dict[str, list[Reading]] = {}   # vehicle_id -> its readings
        self._vehicles: dict[str, dict] = {}            # vehicle_id -> {"created_at", "vin", "owner_id", "device_id"}
        self._devices: dict[str, dict] = {}             # device_id -> {"created_at", "vehicle_id", "vin"}

    # --- vehicles: the cars ---
    def add_vehicle(self, vehicle_id: str, vin: str | None = None, owner_id: str | None = None):
        car = self._vehicles.setdefault(vehicle_id, {})
        car.setdefault("created_at", datetime.datetime.now(datetime.timezone.utc).isoformat())
        if vin:
            car["vin"] = vin
        if owner_id:
            car["owner_id"] = owner_id

    def vehicle(self, vehicle_id: str) -> dict:
        return self._vehicles.get(vehicle_id, {})

    def owner_of(self, vehicle_id: str) -> str | None:
        return self.vehicle(vehicle_id).get("owner_id")

    def vehicle_for_vin(self, vin: str) -> str | None:
        return next((v for v, car in self._vehicles.items() if car.get("vin") == vin), None)

    def all_vehicles(self, limit: int = 100, owner_id: str | None = None) -> list[dict]:
        cars = [v for v, car in self._vehicles.items() if owner_id is None or car.get("owner_id") == owner_id]
        newest_first = sorted(cars, key=lambda v: self._vehicles[v]["created_at"], reverse=True)
        return [{"id": v, "createdAt": self._vehicles[v]["created_at"], "vin": self._vehicles[v].get("vin"),
                 "deviceId": self._vehicles[v].get("device_id"), "ownerId": self._vehicles[v].get("owner_id")}
                for v in newest_first[:limit]]

    def set_owner(self, vehicle_id: str, owner_id: str | None):
        """Give the car to someone, or to no one (None): then only admins see it."""
        if owner_id:
            self._vehicles[vehicle_id]["owner_id"] = owner_id
        else:
            self._vehicles[vehicle_id].pop("owner_id", None)

    # --- devices: the trackers ---
    def add_device(self, device_id: str):
        self._devices.setdefault(device_id, {"created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()})

    def device(self, device_id: str) -> dict:
        return self._devices.get(device_id, {})
    
    def set_online(self, device_id: str, online: bool, at: datetime.datetime) -> bool:
        """Note that a tracker connected or dropped. False if it isn't one of ours, or a newer change is already saved."""
        device = self._devices.get(device_id)
        if device is None or device.get("online_since", "") >= at.isoformat():
            return False
        device.update(online=online, online_since=at.isoformat())
        return True
    
    def all_devices(self) -> list[dict]:
        return [{"id": d, "vehicleId": row.get("vehicle_id"), "vin": row.get("vin"), "createdAt": row.get("created_at")}
                for d, row in sorted(self._devices.items())]

    
    def assign(self, device_id: str, vehicle_id: str, vin: str | None = None) -> bool:
        """Put a tracker in a vehicle. Returns False if it was already there."""
        self.add_vehicle(vehicle_id, vin=vin)
        self.add_device(device_id)
        device, car = self._devices[device_id], self._vehicles[vehicle_id]
        device["vin"] = car.get("vin")
        old = device.get("vehicle_id")
        if old == vehicle_id:
            return False
        device["vehicle_id"], car["device_id"] = vehicle_id, device_id
        if old and self._vehicles[old].get("device_id") == device_id:
            del self._vehicles[old]["device_id"]
        return True

    # --- readings ---
    def save(self, vehicle_id: str, readings: list[Reading]):
        self._readings.setdefault(vehicle_id, []).extend(readings)

    def latest(self, vehicle_id: str, before: datetime.datetime | None = None) -> Reading | None:
        readings = [r for r in self._readings.get(vehicle_id, []) if before is None or r.ts < before]
        return max(readings, key=lambda r: r.ts) if readings else None

    def recent_faults(self, vehicle_id: str, limit: int = 20) -> list[Reading]:
        readings = sorted(self._readings.get(vehicle_id, []), key=lambda r: r.ts, reverse=True)
        return [r for r in readings if r.fault_codes][:limit]

    def readings_since(self, vehicle_id: str, since: datetime) -> list[Reading]:
        readings = [r for r in self._readings.get(vehicle_id, []) if r.ts >= since]
        return sorted(readings, key=lambda r: r.ts)   # oldest first

    def readings_between(self, vehicle_id: str, start: datetime, end: datetime) -> list[Reading]:
        return [r for r in self.readings_since(vehicle_id, start) if r.ts < end]

    # --- daily totals: kept on the vehicle, as {"2026-12-14": {...that day's totals...}} ---
    def daily(self, vehicle_id: str) -> dict[str, dict]:
        return dict(self.vehicle(vehicle_id).get("daily", {}))

    def save_daily(self, vehicle_id: str, daily: dict[str, dict]):
        self._vehicles[vehicle_id]["daily"] = daily