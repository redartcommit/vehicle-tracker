// What the car reports, and what it means in plain words: the readings, the fault codes, and when a reading becomes an alert.

import { isNow, trackerAlerts, trackerOf, wasActive } from "./tracker.js";
import { ageOf, fmt, dateTime, clock, ago, esc } from "./util.js";

// ---------- Readings the dashboard can show ----------

export const cToF = (c) => (c * 9) / 5 + 32;
export const METRICS = {
  speed: { label: "Speed", unit: "mph", min: 0, max: 120, dec: 0, get: (s) => s.speedMph },
  rpm: { label: "Engine", unit: "rpm", min: 0, max: 7000, dec: 0, get: (s) => s.rpm },
  coolant: { label: "Coolant", unit: "°F", min: 100, max: 260, dec: 0, get: (s) => (s.coolantC == null ? null : cToF(s.coolantC)) },
  battery: { label: "Battery", unit: "V", min: 11, max: 15.5, dec: 1, get: (s) => s.batteryVolts },
  fuel: { label: "Fuel", unit: "%", min: 0, max: 100, dec: 0, get: (s) => s.fuelPercent },
  fuelRate: { label: "Fuel flow", unit: "gal/h", min: 0, max: 6, dec: 2, get: (s) => s.fuelRateGph },
};

// ---------- Plain words for what the car reports ----------
// Fault codes (DTCs) are the car's own codes, like P0301. Each gets a plain name, how serious it is, and what to do.
const DTC = {
  P0300: ["Engine is misfiring", "high", "Avoid hard driving and have it checked soon. A misfire can damage the catalytic converter."],
  P0171: [
    "Engine is running lean (too much air, not enough fuel)",
    "med",
    "Often a vacuum leak or a dirty air-flow sensor. Have it checked at the next service.",
  ],
  P0172: [
    "Engine is running rich (too much fuel)",
    "med",
    "Often a leaking injector or a bad sensor. Have it checked at the next service.",
  ],
  P0174: ["Engine is running lean on one side", "med", "Often a vacuum leak. Have it checked at the next service."],
  P0101: ["Air-flow sensor reading is off", "med", "The sensor may be dirty or failing. Have it cleaned or replaced."],
  P0113: ["Intake air temperature sensor fault", "med", "A sensor or wiring problem. Safe to drive; have it checked."],
  P0128: ["Engine isn't warming up properly", "med", "Usually a thermostat stuck open. Fuel economy suffers until it's replaced."],
  P0131: ["Oxygen sensor reading low", "med", "A worn sensor or an exhaust leak. Have it checked."],
  P0135: ["Oxygen sensor heater fault", "med", "The sensor needs replacing. Fuel economy may drop."],
  P0217: ["Engine overheated", "high", "Stop when it's safe and let it cool. Don't drive it until the cooling system is checked."],
  P0325: ["Knock sensor fault", "med", "Have the sensor and wiring checked."],
  P0335: ["Crankshaft position sensor fault", "high", "The engine may stall or not start. Have it checked before relying on the car."],
  P0340: ["Camshaft position sensor fault", "high", "The engine may stall or be hard to start. Have it checked soon."],
  P0401: ["Exhaust gas recirculation flow is low", "med", "Often a clogged EGR valve. Have it cleaned or replaced."],
  P0420: [
    "Catalytic converter isn't cleaning the exhaust well enough",
    "med",
    "Safe to drive for now. Have it inspected; it may fail an emissions test.",
  ],
  P0430: [
    "Catalytic converter isn't cleaning the exhaust well enough (second side)",
    "med",
    "Safe to drive for now. Have it inspected; it may fail an emissions test.",
  ],
  P0440: ["Fuel vapor system fault", "med", "Check that the gas cap is tight. If the code returns, have the system tested."],
  P0442: ["Small fuel vapor leak", "med", "Check that the gas cap clicks shut. If the code returns, have the system tested."],
  P0455: ["Large fuel vapor leak", "med", "Most often a loose or missing gas cap. Tighten it and see if the code clears."],
  P0456: ["Very small fuel vapor leak", "med", "Check the gas cap seal. If the code returns, have the system tested."],
  P0500: ["Vehicle speed sensor fault", "med", "The speedometer or shifting may act up. Have it checked."],
  P0507: ["Idle speed is higher than expected", "med", "Often a vacuum leak or a dirty throttle body. Have it checked."],
  P0562: ["System voltage is low", "med", "The battery or alternator may be failing. Have the charging system tested."],
  P0700: ["Transmission control fault", "high", "The transmission computer logged a problem. Have it read by a shop before long trips."],
};
const DTC_FAMILY = [
  [/^P0[0-2]/, "Fuel or air system problem"],
  [/^P03/, "Ignition problem or misfire"],
  [/^P04/, "Emissions system problem"],
  [/^P05/, "Speed or idle control problem"],
  [/^P06/, "Engine computer problem"],
  [/^P0[7-9]/, "Transmission problem"],
  [/^P/, "Engine or transmission problem (maker-specific code)"],
  [/^B/, "Body system problem"],
  [/^C/, "Chassis or brake system problem"],
  [/^U/, "Communication problem between the car's computers"],
];
export function explain(code) {
  const misfire = /^P030([1-9])$/.exec(code); // P0301 to P0309: the last digit is the cylinder
  if (misfire) return { title: `Cylinder ${misfire[1]} is misfiring`, sev: "high", todo: DTC.P0300[2] };
  if (DTC[code]) return { title: DTC[code][0], sev: DTC[code][1], todo: DTC[code][2] };
  const family = DTC_FAMILY.find(([pattern]) => pattern.test(code));
  return {
    title: family ? family[1] : "Fault code stored",
    sev: "med",
    todo: "The car's computer stored this code. Have a shop read it and inspect the car.",
  };
}

// When a reading turns into an alert. One place, so the vehicle page, the Alerts page and the badges always agree.
export const LOW_FUEL_PCT = 15,
  HOT_C = 110,
  WEAK_V = 12.0,
  NOT_CHARGING_V = 13.0,
  SILENT_S = 86400;
export function alertsFor(s) {
  if (!s) return [];
  const out = [],
    age = ageOf(s),
    running = s.rpm > 0,
    volts = s.batteryVolts;
  for (const code of s.faultCodes || []) {
    const d = explain(code);
    out.push({ sev: d.sev, title: `${d.title} (${code})`, detail: d.todo });
  }
  if (isNow(s) && s.coolantC != null && s.coolantC >= HOT_C)
    out.push({
      sev: "high",
      title: "Engine is running hot",
      detail: `Coolant is at ${Math.round(cToF(s.coolantC))} °F. Pull over when it's safe and let the engine cool before driving on.`,
    });
  if (volts != null && running && volts < NOT_CHARGING_V)
    out.push({
      sev: "med",
      title: "Battery isn't charging properly",
      detail: `${fmt(volts, 1)} V with the engine running. A healthy charging system shows about 13.5 to 14.8 V. Have the alternator and belt checked.`,
    });
  if (volts != null && !running && volts < WEAK_V)
    out.push({
      sev: "med",
      title: "Battery is low",
      detail: `${fmt(volts, 1)} V with the engine off. It may not start the car. Drive it or charge it, and test the battery if this keeps happening.`,
    });
  if (s.fuelPercent != null && s.fuelPercent < LOW_FUEL_PCT)
    out.push({ sev: "med", title: "Low fuel", detail: `About ${Math.round(s.fuelPercent)}% left. Refuel soon.` });
  out.push(...trackerAlerts(s));
  if (age > SILENT_S && s.tracker?.online == null)
    out.push({
      sev: "med",
      title: "Not reporting",
      detail: `No readings since ${dateTime(s.time)}. The car may be parked without coverage, or the tracker may be off.`,
      tracker: true,
    });
  return out.sort((a, b) => (a.sev === "high" ? 0 : 1) - (b.sev === "high" ? 0 : 1));
}
// What the vehicle is doing right now, in two or three words.
export function stateOf(s) {
  if (!s) return { k: "none", rank: 4, text: "No readings yet" };
  const age = ageOf(s),
    fresh = isNow(s),
    tracker = trackerOf(s)?.k;
  if (tracker === "checking") return { k: "lost", rank: 0, text: "Connection lost, checking…" };
  if (tracker === "offline")
    return wasActive(s) // it was running when we lost it, so "Parked" would be a guess
      ? { k: "off", rank: 0, text: "Tracker offline since " + clock(s.tracker.since) }
      : { k: "parked", rank: 2, text: "Parked · tracker offline since " + clock(s.tracker.since) };
  if (fresh && s.speedMph > 1) return { k: "moving", rank: 0, text: `Driving · ${Math.round(s.speedMph)} mph` };
  if (fresh && s.rpm > 0) return { k: "idle", rank: 1, text: "Idling" };
  if (tracker === "nocar") return { k: "off", rank: 2, text: "Tracker can't reach the car" };
  if (fresh) return { k: "parked", rank: 2, text: "Parked" };
  if (age < SILENT_S) return { k: "parked", rank: 2, text: "Parked · last seen " + ago(age) };
  return { k: "off", rank: 3, text: "Not reporting · last seen " + ago(age) };
}
// Fuel, battery and odometer stop with the engine, so the API repeats the last value the car gave, with the time it was measured.
// This says so when that was more than a couple of minutes before the reading itself.
export function asOf(s, field) {
  const measured = s[field] == null ? null : s.statTimes?.[field];
  return measured && new Date(s.time) - new Date(measured) > 120000 ? "As of " + clock(measured) : "";
}
export const batteryWord = (s) =>
  s.batteryVolts == null
    ? ""
    : s.rpm > 0
      ? s.batteryVolts >= NOT_CHARGING_V
        ? "Charging normally"
        : "Not charging properly"
      : s.batteryVolts >= 12.4
        ? "Good"
        : s.batteryVolts >= WEAK_V
          ? "Fair"
          : "Low";
export const tempWord = (s) =>
  s.coolantC == null ? "" : !(s.rpm > 0) ? "Engine off" : s.coolantC >= HOT_C ? "Hot" : s.coolantC < 70 ? "Warming up" : "Normal";
export const alertRow = (a, tag = "div", extra = "", foot = "") =>
  `<${tag} class="arow ${a.sev}"${extra}><span class="tri"></span><span class="grow"><b>${esc(a.title)}</b><p>${esc(a.detail)}</p>${foot}</span></${tag}>`;
