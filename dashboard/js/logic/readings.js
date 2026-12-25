// What the car reports, and what it means in plain words.

import { ageInSeconds, celsiusToFahrenheit, shortTime, timeAgo } from "./format.js";
import { isCurrent, trackerStatus, wasActive } from "./tracker_status.js";

// ---------- When a value is worth worrying about ----------
export const LOW_FUEL_PERCENT = 15;
export const HOT_COOLANT_C = 110;
export const WEAK_BATTERY_VOLTS = 12.0;
export const NOT_CHARGING_VOLTS = 13.0;
export const SILENT_SECONDS = 86400;
const HEALTHY_BATTERY_VOLTS = 12.4;
const WARMED_UP_COOLANT_C = 70;
const WORTH_DATING_MS = 120000; // a value measured longer than this before its reading says when

// ---------- The readings the dashboard can show ----------
export const METRICS = {
  speed: { label: "Speed", unit: "mph", min: 0, max: 120, decimals: 0, valueIn: (reading) => reading.speedMph },
  rpm: { label: "Engine", unit: "rpm", min: 0, max: 7000, decimals: 0, valueIn: (reading) => reading.rpm },
  coolant: {
    label: "Coolant",
    unit: "°F",
    min: 100,
    max: 260,
    decimals: 0,
    valueIn: (reading) => (reading.coolantC == null ? null : celsiusToFahrenheit(reading.coolantC)),
  },
  battery: { label: "Battery", unit: "V", min: 11, max: 15.5, decimals: 1, valueIn: (reading) => reading.batteryVolts },
  fuel: { label: "Fuel", unit: "%", min: 0, max: 100, decimals: 0, valueIn: (reading) => reading.fuelPercent },
  fuelRate: { label: "Fuel flow", unit: "gal/h", min: 0, max: 6, decimals: 2, valueIn: (reading) => reading.fuelRateGph },
};
const ZERO_WHEN_NOT_CURRENT = ["speed", "rpm", "fuelRate"]; // an old speed would be misleading; an old fuel level isn't

export function metricValue(metricName, reading) {
  if (!isCurrent(reading) && ZERO_WHEN_NOT_CURRENT.includes(metricName)) return 0;
  return METRICS[metricName].valueIn(reading);
}
// How full a gauge should be, from 0 to 1.
export const metricFraction = (metricName, value) => {
  const { min, max } = METRICS[metricName];
  return value == null ? 0 : Math.max(0, Math.min(1, (value - min) / (max - min)));
};

// ---------- In plain words ----------
export const isOlder = (reading, other) => !!(reading && other && new Date(reading.time) < new Date(other.time));

// What the vehicle is doing right now, in two or three words. rank sorts the fleet, busiest first.
export function vehicleState(reading) {
  if (!reading) return { kind: "none", rank: 4, text: "No readings yet" };
  const age = ageInSeconds(reading);
  const current = isCurrent(reading);
  const tracker = trackerStatus(reading)?.state;
  if (tracker === "none") return { kind: "off", rank: 3, text: "No tracker · last seen " + timeAgo(age) };
  if (tracker === "checking") return { kind: "lost", rank: 0, text: "Connection lost, checking…" };
  if (tracker === "offline") {
    const since = shortTime(reading.tracker.since);
    return wasActive(reading) // it was running when we lost it, so "Parked" would be a guess
      ? { kind: "off", rank: 0, text: "Tracker offline since " + since }
      : { kind: "parked", rank: 2, text: "Parked · tracker offline since " + since };
  }
  if (current && reading.speedMph > 1) return { kind: "moving", rank: 0, text: `Driving · ${Math.round(reading.speedMph)} mph` };
  if (current && reading.rpm > 0) return { kind: "idle", rank: 1, text: "Idling" };
  if (tracker === "nocar") return { kind: "off", rank: 2, text: "Tracker can't reach the car" };
  if (current) return { kind: "parked", rank: 2, text: "Parked" };
  if (age < SILENT_SECONDS) return { kind: "parked", rank: 2, text: "Parked · last seen " + timeAgo(age) };
  return { kind: "off", rank: 3, text: "Not reporting · last seen " + timeAgo(age) };
}

// The car reports its own odometer, rather than the API estimating it from GPS.
export const reportsOdometer = (reading) => reading?.odometerMiles != null && !reading.odometerIsEstimated;

// Fuel, battery and odometer stop with the engine, so the API repeats the last value the car gave, with the time it was measured.
// "As of 4:12 PM" when that was well before the reading itself, "Estimated from GPS" for a mileage the car didn't give, otherwise "".
export function valueNote(reading, field) {
  if (field === "odometerMiles" && reading.odometerIsEstimated) return "Estimated from GPS";
  const measuredAt = reading[field] == null ? null : reading.statTimes?.[field];
  const isOldValue = measuredAt && new Date(reading.time) - new Date(measuredAt) > WORTH_DATING_MS;
  return isOldValue ? "As of " + shortTime(measuredAt) : "";
}

export function describeBattery(reading) {
  const volts = reading.batteryVolts;
  if (volts == null) return "";
  if (reading.rpm > 0) return volts >= NOT_CHARGING_VOLTS ? "Charging normally" : "Not charging properly";
  if (volts >= HEALTHY_BATTERY_VOLTS) return "Good";
  return volts >= WEAK_BATTERY_VOLTS ? "Fair" : "Low";
}

export function describeEngineTemperature(reading) {
  if (reading.coolantC == null) return "";
  if (!(reading.rpm > 0)) return "Engine off";
  if (reading.coolantC >= HOT_COOLANT_C) return "Hot";
  return reading.coolantC < WARMED_UP_COOLANT_C ? "Warming up" : "Normal";
}
