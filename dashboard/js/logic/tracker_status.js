// The tracker itself (the board in the car): is it online, can it reach the car, and how is its own battery?
// The car and its tracker are separate. "Parked" is about the car; "Offline" is about the tracker.

import { ageInSeconds, formatNumber, shortTime } from "./format.js";

// ---------- When silence means something ----------
const CURRENT_SECONDS = 90; // a reading newer than this counts as "now"
const LOST_SECONDS = 15; // engine running means about one reading a second, so this much silence is worth saying
const GIVE_UP_SECONDS = 75; // AWS notices a silent tracker within about 45 s. Past this, if it still says online, the tracker is there but has nothing to send
const PARKED_GAP_SECONDS = 180; // parked means one reading a minute, so this is a few in a row that didn't come

// ---------- The board's 18650 battery ----------
const LOW_VOLTS = 3.5;
const NEARLY_EMPTY_VOLTS = 3.3;

// Was the engine running, or the car moving, in this reading?
export const wasActive = (reading) => reading.rpm > 0 || reading.speedMph > 1;

// The API says null when no tracker is in the vehicle, and leaves it out when it can't tell.
export const hasNoTracker = (reading) => reading.tracker === null;

// The tracker's battery in words, or "" when nothing is known.
export function describeTrackerBattery(reading) {
  if (hasNoTracker(reading)) return "";
  const volts = reading.trackerBatteryVolts;
  if (volts == null) {
    const canTell = reading.carLink != null; // older firmware doesn't say
    return canTell && !reading.onBattery ? "Plugged in" : ""; // on USB the board can't measure its battery
  }
  const level = volts < NEARLY_EMPTY_VOLTS ? "nearly empty" : volts < LOW_VOLTS ? "low" : "good";
  return `Battery ${formatNumber(volts, 1)} V, ${level}`;
}

// Why a tracker most likely went quiet, going by the last battery level it sent.
function likelyCause(reading) {
  const volts = reading.trackerBatteryVolts;
  if (volts == null) return "It may have lost signal or power.";
  if (volts < LOW_VOLTS) return `Its battery was at ${formatNumber(volts, 1)} V, so it most likely ran out. Charge it.`;
  return `Its battery was at ${formatNumber(volts, 1)} V, so it didn't run out. It most likely lost signal or was switched off.`;
}

// What the tracker is doing. Null when there's nothing to go on: no reading, or an API that doesn't say.
//   state: none (not installed), online, checking, offline, quiet (online but not sending) or nocar (can't reach the car)
export function trackerStatus(reading) {
  if (!reading) return null;
  if (hasNoTracker(reading)) return { state: "none", text: "Not installed", detail: "Showing this car's last readings." };
  const { online, since } = reading.tracker || {};
  const age = ageInSeconds(reading);
  const active = wasActive(reading);

  const cameBack = new Date(reading.time) > new Date(since); // AWS says it dropped, but a newer reading has arrived
  if (online === false && !cameBack) return { state: "offline", text: `Offline since ${shortTime(since)}`, detail: likelyCause(reading) };
  if (active && age > LOST_SECONDS && age <= GIVE_UP_SECONDS)
    return { state: "checking", text: "Connection lost, checking…", detail: `Nothing for ${Math.round(age)} seconds.` };
  if (online == null && reading.carLink == null) return null;
  if (online && age > (active ? GIVE_UP_SECONDS : PARKED_GAP_SECONDS))
    return {
      state: "quiet",
      text: "Online, but not sending readings",
      detail: "It may not see enough sky for GPS, like in a garage.",
    };
  if (reading.carLink === false)
    return {
      state: "nocar",
      text: "Can't reach the car",
      detail: "The tracker is working, but the OBD adapter isn't answering. Location still updates.",
    };
  return online || age < CURRENT_SECONDS ? { state: "online", text: "Online", detail: "" } : null;
}

// Is this reading what the car is doing now? Not once its tracker is gone or has gone quiet, however recent the reading is.
export function isCurrent(reading) {
  const state = trackerStatus(reading)?.state;
  return ageInSeconds(reading) < CURRENT_SECONDS && !["none", "offline", "checking"].includes(state);
}

// The tracker's own problems, in the same shape as the car's alerts.
export function trackerAlerts(reading) {
  if (hasNoTracker(reading)) return [];
  const status = trackerStatus(reading);
  const volts = reading.trackerBatteryVolts;
  if (status?.state === "offline") {
    const wasRunning = wasActive(reading);
    return [
      {
        severity: wasRunning ? "high" : "med",
        title: wasRunning ? "Tracker went offline while the engine was running" : "Tracker is offline",
        detail: `${status.text}. ${status.detail}`,
        isTracker: true,
      },
    ];
  }
  const alerts = [];
  if (status?.state === "nocar")
    alerts.push({
      severity: "med",
      title: "Tracker can't reach the car",
      detail: `${status.detail} Check that the adapter is plugged in.`,
      isTracker: true,
    });
  if (volts != null && volts < LOW_VOLTS) {
    const nearlyEmpty = volts < NEARLY_EMPTY_VOLTS;
    alerts.push({
      severity: nearlyEmpty ? "high" : "med",
      title: nearlyEmpty ? "Tracker battery is nearly empty" : "Tracker battery is low",
      detail: `${formatNumber(volts, 1)} V. Charge it soon, or tracking will stop.`,
      isTracker: true,
    });
  }
  return alerts;
}
