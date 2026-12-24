// Alerts: everything that needs attention across the fleet, most serious first.

import { alertRow, emptyMessage } from "../drawing/cards.js";
import { $, escapeHtml } from "../drawing/dom.js";
import { mostSeriousFirst } from "../logic/alerts.js";
import { plural } from "../logic/format.js";
import { Fleet } from "../services/fleet.js";

function summary(rows, alertCount) {
  if (!rows.length) return "—";
  if (!alertCount) return `${plural(rows.length, "vehicle")} checked`;
  const vehiclesWithAlerts = rows.filter((row) => row.alerts.length).length;
  return `${plural(alertCount, "alert")} across ${plural(vehiclesWithAlerts, "vehicle")}`;
}

export function drawAlerts(rows) {
  const found = rows.flatMap((row) => row.alerts.map((alert) => ({ alert, row }))).sort((a, b) => mostSeriousFirst(a.alert, b.alert));
  $("alertsNote").textContent = summary(rows, found.length);
  $("alertRows").innerHTML =
    found
      .map(({ alert, row }) =>
        alertRow(
          alert,
          "button",
          ` data-id="${escapeHtml(row.id)}"`,
          `<small>${escapeHtml(row.id)} · ${escapeHtml(row.state.text)}</small>`,
        ),
      )
      .join("") ||
    emptyMessage(rows.length ? "Nothing needs attention. No fault codes, and every reading looks normal." : Fleet.whyEmpty());
}
