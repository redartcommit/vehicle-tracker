"""The nightly rollup: EventBridge runs this once a day, just after midnight UTC.

For every vehicle it adds up each finished day that has no stored totals yet, and saves them on the vehicle's row.
Looking back several days, not only at yesterday, means a missed night repairs itself on the next run,
and the first run fills in the history.
"""
import logging
from datetime import date, datetime, timedelta, timezone

from .dynamo_store import RETENTION_DAYS
from .main import store
from .usage import KEEP_DAYS, totals_for

log = logging.getLogger()
log.setLevel(logging.INFO)

LOOK_BACK_DAYS = RETENTION_DAYS - 1   # readings older than this have started deleting themselves, so their day would come up short


def roll_up(today: date, look_back: int = LOOK_BACK_DAYS) -> int:
    """Store totals for every finished day in the look-back window that doesn't have them yet. Returns how many were stored."""
    days = [str(today - timedelta(days=n)) for n in range(look_back, 0, -1)]   # oldest first; today isn't finished, so it's left out
    oldest_kept = str(today - timedelta(days=KEEP_DAYS))
    stored = 0
    for car in store.all_vehicles(limit=10_000):
        daily = store.daily(car["id"])
        missing = [day for day in days if day not in daily]
        if not missing:
            continue
        for day in missing:
            daily[day] = totals_for(store, car["id"], date.fromisoformat(day))
        store.save_daily(car["id"], {day: totals for day, totals in daily.items() if day >= oldest_kept})   # drop days past the limit
        stored += len(missing)
    return stored


def handler(event, context):
    stored = roll_up(datetime.now(timezone.utc).date())
    log.info("stored %d daily totals", stored)
    return {"stored": stored}