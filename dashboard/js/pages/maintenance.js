// Maintenance: engine health per vehicle.

import { alertRow, detailRow, emptyMessage, noReadingsCard, openVehicleLink, pill, vehicleCardHeader } from "../drawing/cards.js";
import { $, escapeHtml } from "../drawing/dom.js";
import { faultCodeAlert } from "../logic/alerts.js";
import { explainFaultCode } from "../logic/fault_codes.js";
import { celsiusToFahrenheit, dateAndTime, formatNumber, plural } from "../logic/format.js";
import { describeBattery, describeEngineTemperature, measuredAsOf } from "../logic/readings.js";
import { describeTrackerBattery, isCurrent, trackerStatus } from "../logic/tracker_status.js";
import { Fleet } from "../services/fleet.js";

export function drawMaintenance(rows) {
  $("maintRows").innerHTML = rows.map(maintenanceCard).join("") || emptyMessage(Fleet.whyEmpty());
}

function healthPill(alerts) {
  const carAlerts = alerts.filter((alert) => !alert.isTracker); // a tracker going offline doesn't mean the car needs service
  if (!carAlerts.length) return pill("Healthy");
  return pill(carAlerts.some((alert) => alert.severity === "high") ? "Service needed" : "Needs attention", "bad");
}

// Codes in recent readings that aren't active now: useful to a mechanic, so keep them visible. Newest first, each once.
function pastFaultCodes(vehicleId, activeCodes) {
  const lastSeen = new Map();
  for (const { time, codes } of Fleet.faults[vehicleId] || [])
    for (const code of codes) if (!activeCodes.includes(code) && !lastSeen.has(code)) lastSeen.set(code, time);
  if (!lastSeen.size) return "";
  const rows = [...lastSeen].map(([code, time]) =>
    detailRow(`${escapeHtml(explainFaultCode(code).title)} (${escapeHtml(code)})`, dateAndTime(time)),
  );
  return `<h4>Seen earlier, not active now</h4>` + rows.join("");
}

function maintenanceCard(row) {
  const { id, reading, alerts } = row;
  if (!reading) return noReadingsCard(row);
  const { odometerMiles, batteryVolts, coolantC } = reading;
  const faultCodes = reading.faultCodes || [];
  const tracker = trackerStatus(reading);
  const batteryNote = [describeBattery(reading), measuredAsOf(reading, "batteryVolts")].filter(Boolean).join(" · ");
  return `<div class="vcard">${vehicleCardHeader(row, healthPill(alerts))}
      ${detailRow("Check engine", faultCodes.length ? plural(faultCodes.length, "fault code") : "No fault codes")}
      ${faultCodes.map((code) => alertRow(faultCodeAlert(code))).join("")}
      ${detailRow("Odometer", odometerMiles == null ? "—" : formatNumber(odometerMiles, 0) + " mi", measuredAsOf(reading, "odometerMiles"))}
      ${detailRow("Battery", batteryVolts == null ? "—" : formatNumber(batteryVolts, 1) + " V", batteryNote)}
      ${detailRow("Engine temperature", coolantC == null ? "—" : formatNumber(celsiusToFahrenheit(coolantC), 0) + " °F", describeEngineTemperature(reading))}
      ${tracker ? detailRow("Tracker", escapeHtml(tracker.text), describeTrackerBattery(reading)) : ""}
      ${detailRow("Last reading", isCurrent(reading) ? "Just now" : dateAndTime(reading.time))}
      ${pastFaultCodes(id, faultCodes)}
      ${openVehicleLink(row)}</div>`;
}
