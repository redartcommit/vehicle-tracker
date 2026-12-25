// With the engine off, the car's computer stops answering, so a parked reading has no fuel, battery or odometer in it.
// The API fills in the last value the car gave. This is the backstop for readings saved before the API did that, and for the VIN:
// the last value this browser saw.

import { browserStorage } from "../config.js";

const REMEMBERED_FIELDS = ["vin", "fuelPercent", "batteryVolts", "odometerMiles"];

export function fillInLastKnown(reading) {
  if (!reading || !reading.id) return reading;
  const storageKey = "known." + reading.id;
  const known = browserStorage.get(storageKey, {});
  const filled = { ...reading };
  let learned = false;
  for (const field of REMEMBERED_FIELDS) {
    if (field === "odometerMiles" && reading.odometerIsEstimated) continue; // the car didn't give this one
    if (reading[field] == null) {
      if (known[field] != null) filled[field] = known[field];
    } else if (known[field] !== reading[field]) {
      known[field] = reading[field];
      learned = true;
    }
  }
  if (learned) browserStorage.set(storageKey, known);
  return filled;
}
