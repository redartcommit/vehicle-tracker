// Fuel, per vehicle: the level now, this week's driving and idling, and the latest trip.

import { detailRow, emptyMessage, noReadingsCard, openVehicleLink, pill, vehicleCardHeader } from "../drawing/cards.js";
import { $ } from "../drawing/dom.js";
import { dateAndTime, formatNumber, plural } from "../logic/format.js";
import { LOW_FUEL_PERCENT, measuredAsOf } from "../logic/readings.js";
import { isCurrent } from "../logic/tracker_status.js";
import { Fleet } from "../services/fleet.js";

const gallons = (value) => (value == null ? "—" : formatNumber(value, 2) + " gal");
const milesPerGallon = (value) => (value == null ? "—" : formatNumber(value, 1) + " mpg");
const hoursAndMinutes = (minutes) => (minutes >= 60 ? `${Math.floor(minutes / 60)} hr ${minutes % 60} min` : `${minutes} min`);

export function drawFuel(rows) {
  $("fuelRows").innerHTML = rows.map(fuelCard).join("") || emptyMessage(Fleet.whyEmpty());
}

function usingNow(reading) {
  const burningFuel = isCurrent(reading) && reading.rpm > 0;
  if (!burningFuel) return detailRow("Using now", "Engine off");
  const rate = reading.fuelRateGph == null ? "—" : formatNumber(reading.fuelRateGph, 2) + " gal/h";
  return detailRow("Using now", rate, reading.speedMph > 1 ? "" : "Idling: burning fuel without moving");
}

function lastSevenDays(usage) {
  if (!usage) return "";
  const heading = `<h4>Last 7 days</h4>`;
  if (!usage.trips) return heading + detailRow("No driving this week", "");
  const idleShare = usage.idlePercent == null ? "" : `${usage.idlePercent}% of engine time`;
  const wasted = usage.idleFuelGallons ? `About ${formatNumber(usage.idleFuelGallons, 2)} gal burned standing still` : "";
  return (
    heading +
    detailRow("Distance", formatNumber(usage.distanceMiles, 1) + " mi", plural(usage.trips, "trip")) +
    detailRow("Driving time", hoursAndMinutes(usage.drivingMinutes)) +
    detailRow("Idle time", hoursAndMinutes(usage.idleMinutes), idleShare) +
    detailRow("Fuel used", gallons(usage.fuelUsedGallons), wasted) +
    detailRow("Fuel economy", milesPerGallon(usage.averageMpg))
  );
}

function latestTrip(trip) {
  if (trip === undefined) return detailRow("Loading…", "");
  if (!trip) return detailRow("No trips in the last 24 hours", "");
  return (
    detailRow("When", dateAndTime(trip.startTime)) +
    detailRow("Distance", formatNumber(trip.distanceMiles, 1) + " mi") +
    detailRow("Fuel used", gallons(trip.fuelUsedGallons)) +
    detailRow("Fuel economy", milesPerGallon(trip.averageMpg))
  );
}

function fuelCard(row) {
  const { id, reading } = row;
  if (!reading) return noReadingsCard(row);
  const { fuelPercent } = reading;
  const isLow = fuelPercent != null && fuelPercent < LOW_FUEL_PERCENT;
  const level = fuelPercent == null ? pill("No fuel reading", "dim") : isLow ? pill("Low fuel", "bad") : pill("OK");
  const percentText = fuelPercent == null ? "—" : `<span class="fuelval">${Math.round(fuelPercent)}%</span>`;
  return `<div class="vcard ${isLow ? "low" : ""}">${vehicleCardHeader(row, level)}
      ${detailRow("Fuel level", percentText, measuredAsOf(reading, "fuelPercent"))}
      <div class="fuelbar"><i style="width:${Math.max(0, Math.min(100, fuelPercent ?? 0))}%"></i></div>
      ${usingNow(reading)}
      ${lastSevenDays(Fleet.usage[id])}
      <h4>Latest trip</h4>
      ${latestTrip(Fleet.trips[id])}
      ${openVehicleLink(row)}</div>`;
}
