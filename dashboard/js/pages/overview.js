// Fleet Overview: the counts, a searchable list, and one map with every vehicle.

import { FLEET_POLL_MS, settings } from "../config.js";
import { emptyMessage } from "../drawing/cards.js";
import { $, escapeHtml } from "../drawing/dom.js";
import { plural } from "../logic/format.js";
import { Fleet } from "../services/fleet.js";
import { openVehicle } from "./vehicle.js";

const WIDE_SCREEN_PX = 1024;
const WHOLE_COUNTRY = [39.5, -98.35];

export function drawOverview(rows) {
  $("fleetNote").textContent = rows.length
    ? `${plural(rows.length, "vehicle")} · updates every ${FLEET_POLL_MS / 1000} seconds`
    : Fleet.whyEmpty();
  drawCounts(rows);

  const searchText = $("fleetSearch").value.trim().toLowerCase();
  const matches = rows.filter((row) => `${row.id} ${row.modelName} ${row.reading?.vin || ""}`.toLowerCase().includes(searchText));
  $("vrows").innerHTML =
    matches.map(vehicleRow).join("") || emptyMessage(rows.length ? "No vehicle matches that search." : Fleet.whyEmpty());
  drawMap(matches);
}

function drawCounts(rows) {
  const countOf = (kind) => rows.filter((row) => row.state.kind === kind).length;
  const driving = countOf("moving");
  const flagged = rows.filter((row) => row.alerts.length).length;
  const count = (label, number, style = "") => `<div class="kpi ${style}"><b class="num">${number}</b><small>${label}</small></div>`;
  $("kpis").innerHTML =
    count("Vehicles", rows.length) +
    count("Driving", driving, driving ? "go" : "") +
    count("Idling", countOf("idle")) +
    count("Flagged", flagged, flagged ? "bad" : "");
}

function vehicleRow(row) {
  const { id, reading, state, alerts, modelName } = row;
  const fuel = reading?.fuelPercent == null ? "" : `<span class="num">${Math.round(reading.fuelPercent)}% fuel</span>`;
  return `<button class="vrow ${id === settings.vehicleId ? "sel" : ""}" data-id="${escapeHtml(id)}"><span class="mk ${state.kind}"></span>
    <span class="grow"><b>${escapeHtml(id)}</b><small>${escapeHtml(state.text)}${modelName ? " · " + escapeHtml(modelName) : ""}</small></span>
    <span class="vr">${fuel}<i class="badge">${alerts.length || ""}</i></span></button>`;
}

// ---------- The map ----------
let map;
const markers = {}; // by vehicle ID
let framedVehicles = ""; // the set of vehicles the map was last framed around

export function resizeFleetMap() {
  if (map) map.invalidateSize();
}
// Fit them all in view again the next time the map is drawn.
export function frameEveryVehicle() {
  framedVehicles = "";
}

function buildMap() {
  const canDrag = innerWidth >= WIDE_SCREEN_PX; // phones scroll the page instead
  map = L.map("fleetMap", { dragging: canDrag, zoomControl: true }).setView(WHOLE_COUNTRY, 4);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(map);
}

const positionOf = (row) => [row.reading.latitude, row.reading.longitude];

function placeMarker(row) {
  const icon = L.divIcon({
    className: "",
    iconSize: [0, 0],
    html: `<div class="fm ${row.alerts.length ? "hot" : ""} ${row.id === settings.vehicleId ? "sel" : ""}"><span class="mk ${row.state.kind}"></span>${escapeHtml(row.id)}</div>`,
  });
  if (markers[row.id]) markers[row.id].setLatLng(positionOf(row)).setIcon(icon);
  else
    markers[row.id] = L.marker(positionOf(row), { icon })
      .addTo(map)
      .on("click", () => openVehicle(row.id));
}

function drawMap(rows) {
  if (!window.L) return;
  if (!map) buildMap();
  map.invalidateSize();

  const rowsWithPosition = rows.filter((row) => row.reading);
  rowsWithPosition.forEach(placeMarker);
  for (const id of Object.keys(markers))
    if (!rowsWithPosition.some((row) => row.id === id)) {
      markers[id].remove();
      delete markers[id];
    }

  // Re-frame only when the set of vehicles changes, not on every reading.
  const vehiclesOnMap = rowsWithPosition
    .map((row) => row.id)
    .sort()
    .join(",");
  if (vehiclesOnMap && vehiclesOnMap !== framedVehicles) {
    framedVehicles = vehiclesOnMap;
    map.fitBounds(L.latLngBounds(rowsWithPosition.map(positionOf)).pad(0.3), { maxZoom: 15 });
  }
}
