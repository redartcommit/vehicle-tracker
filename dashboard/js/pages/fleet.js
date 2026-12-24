// What the four fleet pages share: Fleet Overview, Alerts, Maintenance and Fuel each draw the same rows, one per vehicle.

import { $ } from "../drawing/dom.js";
import { findAlerts } from "../logic/alerts.js";
import { vehicleState } from "../logic/readings.js";
import { trackerStatus } from "../logic/tracker_status.js";
import { Fleet } from "../services/fleet.js";
import { drawAlerts } from "./alerts.js";
import { drawFuel } from "./fuel.js";
import { drawMaintenance } from "./maintenance.js";
import { drawOverview } from "./overview.js";
import { openVehicle } from "./vehicle.js";

const DRAW_PAGE = { fleet: drawOverview, alerts: drawAlerts, maint: drawMaintenance, fuel: drawFuel };

function fleetRow({ id }) {
  const reading = Fleet.readings[id];
  const car = Fleet.cars[id] || {};
  return {
    id,
    reading,
    state: vehicleState(reading),
    alerts: findAlerts(reading),
    modelName: [car.year, car.make, car.model].filter(Boolean).join(" "),
  };
}
const busiestFirst = (a, b) => a.state.rank - b.state.rank || b.alerts.length - a.alerts.length || a.id.localeCompare(b.id);

// Called whenever a reading arrives. Does nothing much when another page is open: only the menu's alert count changes.
export function drawOpenFleetPage() {
  const rows = Fleet.vehicles.map(fleetRow).sort(busiestFirst);
  $("navBadge").textContent = rows.reduce((count, row) => count + row.alerts.length, 0) || "";
  DRAW_PAGE[$("phone").dataset.view]?.(rows);
}

// A tracker going quiet is the absence of news, so nothing arrives to redraw the page. Look once a second instead.
let shownTrackerStates = "";
setInterval(() => {
  const trackerStates = Fleet.vehicles.map(({ id }) => trackerStatus(Fleet.readings[id])?.state).join();
  if (trackerStates === shownTrackerStates) return;
  shownTrackerStates = trackerStates;
  drawOpenFleetPage();
}, 1000);

for (const listId of ["vrows", "alertRows", "maintRows", "fuelRows"])
  $(listId).onclick = (event) => {
    const row = event.target.closest("[data-id]");
    if (row) openVehicle(row.dataset.id);
  };
$("fleetSearch").oninput = drawOpenFleetPage;
