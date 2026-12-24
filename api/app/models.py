from datetime import datetime

from pydantic import BaseModel, Field


class Stat(BaseModel):
    """One value and the moment it was measured."""
    value: float
    time: datetime


# The values worth remembering while the engine is off. Speed and rpm aren't: an old speed would be misleading.
REMEMBERED = ("fuel_pct", "battery_v", "odometer_mi")


class Reading(BaseModel):
    """What a tracker sends. Anything that doesn't fit this is dropped."""
    device_id: str = Field(min_length=1, max_length=64)
    ts: datetime                                   # ISO 8601, e.g. 2026-11-10T14:05:12Z
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    speed_mph: float | None = Field(default=None, ge=0, le=200)
    rpm: int | None = Field(default=None, ge=0, le=10000)
    coolant_c: float | None = None
    fault_codes: list[str] = []
    on_battery: bool = False
    fuel_pct: float | None = Field(default=None, ge=0, le=100)
    battery_v: float | None = Field(default=None, ge=0, le=20)
    odometer_mi: float | None = Field(default=None, ge=0)
    vin: str | None = Field(default=None, min_length=17, max_length=17)
    fuel_rate_gph: float | None = Field(default=None, ge=0, le=50)
    car_link: bool | None = None       # is the tracker reaching the car? None = older firmware that doesn't say
    tracker_battery_v: float | None = Field(default=None, ge=0, le=6)   # the board's own battery, not the car's
    last_known: dict[str, Stat] = {}   # filled in by the ingest Lambda, never by the tracker

    def stat(self, name: str) -> Stat | None:
        """This reading's own value, or the last one the car gave before it."""
        value = getattr(self, name)
        return Stat(value=value, time=self.ts) if value is not None else self.last_known.get(name)


class VehicleStatus(BaseModel):
    """What the status route returns: the latest reading, shaped for apps."""
    id: str
    vin: str | None
    time: datetime
    latitude: float
    longitude: float
    speedMph: float | None
    rpm: int | None
    coolantC: float | None
    fuelPercent: float | None
    batteryVolts: float | None
    odometerMiles: float | None
    faultCodes: list[str]
    onBattery: bool
    fuelRateGph: float | None
    trackerBatteryVolts: float | None = None
    carLink: bool | None = None
    statTimes: dict[str, datetime] = {}   # when fuel, battery and odometer were each measured

    @classmethod
    def from_reading(cls, vehicle_id: str, r: Reading) -> "VehicleStatus":
        stats = {"fuelPercent": r.stat("fuel_pct"), "batteryVolts": r.stat("battery_v"), "odometerMiles": r.stat("odometer_mi")}
        return cls(
            id=vehicle_id, vin=r.vin, time=r.ts,
            latitude=r.lat, longitude=r.lon,
            speedMph=r.speed_mph, rpm=r.rpm, coolantC=r.coolant_c,
            **{name: stat.value if stat else None for name, stat in stats.items()},
            faultCodes=r.fault_codes, onBattery=r.on_battery, fuelRateGph=r.fuel_rate_gph,
            trackerBatteryVolts=r.tracker_battery_v, carLink=r.car_link,
            statTimes={name: stat.time for name, stat in stats.items() if stat},
        )
