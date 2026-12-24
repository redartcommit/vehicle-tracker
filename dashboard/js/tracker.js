// The tracker itself (the board in the car): is it online, can it reach the car, and how is its own battery?
// The car and its tracker are separate. "Parked" is about the car; "Offline" is about the tracker.

import { FRESH_S } from "./config.js";
import { fmt, ageOf, clock } from "./util.js";

// ---------- When silence means something ----------
const LOST_S = 15; // engine running means about one reading a second, so this much silence is worth saying
const GIVE_UP_S = 75; // AWS notices a silent tracker within about 45 s. Past this, if it still says online, the tracker is there but has nothing to send
const PARKED_GAP_S = 180; // parked means one reading a minute, so this is a few in a row that didn't come
const LOW_V = 3.5,
  EMPTY_V = 3.3; // the board's 18650 battery

// Was the engine running, or the car moving, in this reading?
export const wasActive = (s) => s.rpm > 0 || s.speedMph > 1;

// The tracker's battery in words, or "" when nothing is known. With no voltage it's on USB: the board can't measure the battery then.
export function trackerBattery(s) {
  const v = s.trackerBatteryVolts;
  if (v == null) return s.carLink == null || s.onBattery ? "" : "Plugged in"; // carLink is missing from older firmware, which can't tell
  return `Battery ${fmt(v, 1)} V, ${v < EMPTY_V ? "nearly empty" : v < LOW_V ? "low" : "good"}`;
}

// Why a tracker most likely went quiet, going by the last battery level it sent.
function likelyCause(s) {
  const v = s.trackerBatteryVolts;
  if (v == null) return "It may have lost signal or power.";
  if (v < LOW_V) return `Its battery was at ${fmt(v, 1)} V, so it most likely ran out. Charge it.`;
  return `Its battery was at ${fmt(v, 1)} V, so it didn't run out. It most likely lost signal or was switched off.`;
}

// What the tracker is doing. Null when there's nothing to go on: no reading, or an API that doesn't say.
//   k: online, checking, offline, quiet (online but not sending) or nocar (can't reach the car)
export function trackerOf(s) {
  if (!s) return null;
  const { online, since } = s.tracker || {},
    age = ageOf(s);
  // AWS says it dropped. A reading newer than that means it's already back.
  if (online === false && !(new Date(s.time) > new Date(since)))
    return { k: "offline", word: `Offline since ${clock(since)}`, detail: likelyCause(s) };
  if (wasActive(s) && age > LOST_S && age <= GIVE_UP_S)
    return { k: "checking", word: "Connection lost, checking…", detail: `Nothing for ${Math.round(age)} seconds.` };
  if (online == null && s.carLink == null) return null;
  if (online && age > (wasActive(s) ? GIVE_UP_S : PARKED_GAP_S))
    return { k: "quiet", word: "Online, but not sending readings", detail: "It may not see enough sky for GPS, like in a garage." };
  if (s.carLink === false)
    return {
      k: "nocar",
      word: "Can't reach the car",
      detail: "The tracker is working, but the OBD adapter isn't answering. Location still updates.",
    };
  return online || age < FRESH_S ? { k: "online", word: "Online", detail: "" } : null;
}

// Is this reading what the car is doing now? Not once its tracker has gone quiet, however recent the reading is.
export function isNow(s) {
  const k = trackerOf(s)?.k;
  return ageOf(s) < FRESH_S && k !== "offline" && k !== "checking";
}

// The tracker's own problems, in the same shape as the car's alerts.
export function trackerAlerts(s) {
  const t = trackerOf(s),
    v = s.trackerBatteryVolts;
  if (t?.k === "offline")
    return [
      {
        sev: wasActive(s) ? "high" : "med",
        title: wasActive(s) ? "Tracker went offline while the engine was running" : "Tracker is offline",
        detail: `${t.word}. ${t.detail}`,
        tracker: true,
      },
    ];
  const out = [];
  if (t?.k === "nocar")
    out.push({ sev: "med", title: "Tracker can't reach the car", detail: `${t.detail} Check that the adapter is plugged in.` });
  if (v != null && v < LOW_V)
    out.push({
      sev: v < EMPTY_V ? "high" : "med",
      title: v < EMPTY_V ? "Tracker battery is nearly empty" : "Tracker battery is low",
      detail: `${fmt(v, 1)} V. Charge it soon, or tracking will stop.`,
    });
  return out.map((a) => ({ ...a, tracker: true }));
}
