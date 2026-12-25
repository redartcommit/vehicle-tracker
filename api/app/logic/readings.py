"""What a tracker sends, and what apps get back."""
from datetime import datetime

from pydantic import BaseModel, Field


class Measurement(BaseModel):
    """One value and the moment it was measured."""
    value: float
    time: datetime

    def rounded(self, decimals: int) -> "Measurement":
        return Measurement(value=round(self.value, decimals), time=self.time)


# Worth repeating while the engine is off. Speed and rpm aren't: an old speed would be misleading.
REMEMBERED_FIELDS = ("fuel_pct", "battery_v", "odometer_mi")


class Reading(BaseModel):
    """What a tracker sends. Anything that doesn't fit this is dropped."""
    device_id: str = Field(min_length=1, max_length=64)
    ts: datetime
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
    # Filled in by the ingest Lambda, never by the tracker:
    last_known: dict[str, Measurement] = {}
    estimated_odometer_mi: float | None = Field(default=None, ge=0)   # only for vehicles that don't report their own

    def measurement(self, field: str) -> Measurement | None:
        """This reading's own value, or the last one the car gave before it."""
        value = getattr(self, field)
        return Measurement(value=value, time=self.ts) if value is not None else self.last_known.get(field)

    def mileage_estimate(self) -> Measurement | None:
        miles = self.estimated_odometer_mi
        return Measurement(value=miles, time=self.ts) if miles is not None else None


class VehicleStatus(BaseModel):
    """The latest reading, shaped for apps."""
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
    odometerIsEstimated: bool = False   # worked out from GPS, because the car doesn't report its own
    faultCodes: list[str]
    onBattery: bool
    fuelRateGph: float | None
    trackerBatteryVolts: float | None = None
    carLink: bool | None = None
    statTimes: dict[str, datetime] = {}   # when fuel, battery and odometer were each measured

    @classmethod
    def from_reading(cls, vehicle_id: str, reading: Reading, mileage_estimate: Measurement | None = None) -> "VehicleStatus":
        """mileage_estimate is only used if the car has never reported its own odometer."""
        odometer = reading.measurement("odometer_mi")
        measurements = {
            "fuelPercent": reading.measurement("fuel_pct"),
            "batteryVolts": reading.measurement("battery_v"),
            "odometerMiles": odometer or (mileage_estimate and mileage_estimate.rounded(1)),
        }
        return cls(
            id=vehicle_id,
            vin=reading.vin,
            time=reading.ts,
            latitude=reading.lat,
            longitude=reading.lon,
            speedMph=reading.speed_mph,
            rpm=reading.rpm,
            coolantC=reading.coolant_c,
            odometerIsEstimated=odometer is None and mileage_estimate is not None,
            faultCodes=reading.fault_codes,
            onBattery=reading.on_battery,
            fuelRateGph=reading.fuel_rate_gph,
            trackerBatteryVolts=reading.tracker_battery_v,
            carLink=reading.car_link,
            statTimes={name: measured.time for name, measured in measurements.items() if measured},
            **{name: measured.value if measured else None for name, measured in measurements.items()},
        )
