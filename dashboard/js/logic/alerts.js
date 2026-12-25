// When a reading turns into an alert. One place, so the vehicle page, the Alerts page and the badges always agree.

import { explainFaultCode } from "./fault_codes.js";
import { ageInSeconds, celsiusToFahrenheit, dateAndTime, formatNumber } from "./format.js";
import { HOT_COOLANT_C, LOW_FUEL_PERCENT, NOT_CHARGING_VOLTS, SILENT_SECONDS, WEAK_BATTERY_VOLTS } from "./readings.js";
import { hasNoTracker, isCurrent, trackerAlerts } from "./tracker_status.js";

export function faultCodeAlert(code) {
  const { title, severity, advice } = explainFaultCode(code);
  return { severity, title: `${title} (${code})`, detail: advice };
}

export const mostSeriousFirst = (a, b) => (a.severity === "high" ? 0 : 1) - (b.severity === "high" ? 0 : 1);

export function findAlerts(reading) {
  if (!reading) return [];
  const { coolantC, batteryVolts, fuelPercent } = reading;
  const engineOn = reading.rpm > 0;
  const alerts = (reading.faultCodes || []).map(faultCodeAlert);

  if (isCurrent(reading) && coolantC != null && coolantC >= HOT_COOLANT_C)
    alerts.push({
      severity: "high",
      title: "Engine is running hot",
      detail: `Coolant is at ${Math.round(celsiusToFahrenheit(coolantC))} °F. Pull over when it's safe and let the engine cool before driving on.`,
    });
  if (batteryVolts != null && engineOn && batteryVolts < NOT_CHARGING_VOLTS)
    alerts.push({
      severity: "med",
      title: "Battery isn't charging properly",
      detail: `${formatNumber(batteryVolts, 1)} V with the engine running. A healthy charging system shows about 13.5 to 14.8 V. Have the alternator and belt checked.`,
    });
  if (batteryVolts != null && !engineOn && batteryVolts < WEAK_BATTERY_VOLTS)
    alerts.push({
      severity: "med",
      title: "Battery is low",
      detail: `${formatNumber(batteryVolts, 1)} V with the engine off. It may not start the car. Drive it or charge it, and test the battery if this keeps happening.`,
    });
  if (fuelPercent != null && fuelPercent < LOW_FUEL_PERCENT)
    alerts.push({ severity: "med", title: "Low fuel", detail: `About ${Math.round(fuelPercent)}% left. Refuel soon.` });

  alerts.push(...trackerAlerts(reading));
  const trackerStatusUnknown = !hasNoTracker(reading) && reading.tracker?.online == null;
  if (ageInSeconds(reading) > SILENT_SECONDS && trackerStatusUnknown)
    alerts.push({
      severity: "med",
      title: "Not reporting",
      detail: `No readings since ${dateAndTime(reading.time)}. The car may be parked without coverage, or the tracker may be off.`,
      isTracker: true,
    });
  return alerts.sort(mostSeriousFirst);
}
