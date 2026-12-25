"""The nightly rollup: EventBridge runs this once a day, just after midnight UTC.

For every vehicle it adds up each finished day that has no stored totals yet. Looking back several days, not only at
yesterday, means a missed night repairs itself on the next run, and the first run fills in the history.
It also saves the latest mileage estimate of vehicles that don't report their own.
"""
import logging
from datetime import date, datetime, timedelta, timezone

from ..logic.usage import DAYS_KEPT, day_totals
from ..services.database import READING_DAYS_KEPT, database

logger = logging.getLogger()
logger.setLevel(logging.INFO)

LOOK_BACK_DAYS = READING_DAYS_KEPT - 1   # older readings have started deleting themselves, so their day would come up short


def store_missing_totals(today: date, look_back_days: int = LOOK_BACK_DAYS) -> int:
    """Returns how many days were added up. Today isn't finished, so it's left out."""
    finished_days = [today - timedelta(days=days_ago) for days_ago in range(look_back_days, 0, -1)]
    oldest_day_kept = str(today - timedelta(days=DAYS_KEPT))
    stored_count = 0
    for vehicle in database.list_vehicles(limit=10_000):
        vehicle_id = vehicle["id"]
        daily_totals = database.get_daily_totals(vehicle_id)
        missing_days = [day for day in finished_days if str(day) not in daily_totals]
        if not missing_days:
            continue
        for day in missing_days:
            daily_totals[str(day)] = day_totals(database.get_readings_for_day(vehicle_id, day), day)
        database.save_daily_totals(
            vehicle_id, {day: totals for day, totals in daily_totals.items() if day >= oldest_day_kept})
        stored_count += len(missing_days)
    return stored_count


def keep_mileage_estimates() -> None:
    """Copy each vehicle's latest estimate to its row, because the readings it comes from delete themselves."""
    for vehicle in database.list_vehicles(limit=10_000):
        if vehicle["mileage"] is None:
            continue
        reading = database.get_latest_reading(vehicle["id"])
        estimate = reading.mileage_estimate() if reading else None
        if estimate:
            database.save_mileage(vehicle["id"], estimate)


def handler(event, context):
    keep_mileage_estimates()
    stored_count = store_missing_totals(datetime.now(timezone.utc).date())
    logger.info("stored %d daily totals", stored_count)
    return {"stored": stored_count}
