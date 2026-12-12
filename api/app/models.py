from datetime import datetime
from pydantic import BaseModel, Field

# what a valid reading looks like.
class Reading(BaseModel):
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

# What the status route returns: the latest reading, shaped for apps.
class VehicleStatus(BaseModel):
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

    @classmethod
    def from_reading(cls, vehicle_id: str, r: Reading) -> "VehicleStatus":
        return cls(
            id=vehicle_id, vin=r.vin, time=r.ts,
            latitude=r.lat, longitude=r.lon,
            speedMph=r.speed_mph, rpm=r.rpm, coolantC=r.coolant_c,
            fuelPercent=r.fuel_pct, batteryVolts=r.battery_v, odometerMiles=r.odometer_mi,
            faultCodes=r.fault_codes, onBattery=r.on_battery, fuelRateGph=r.fuel_rate_gph,
        )