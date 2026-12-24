// Every vehicle you may see, and the pages built from them: Fleet Overview, Alerts, Maintenance and Fuel.

import { trackerOf, trackerBattery, isNow } from "./tracker.js";
import { session, cfg, QUIET_MS, store } from "./config.js";
import { $, esc, fmt, dateTime } from "./util.js";
import { Auth } from "./auth.js";
import { api, forCar, decodeVin } from "./api.js";
import { stateOf, alertsFor, alertRow, explain, asOf, batteryWord, cToF, tempWord, LOW_FUEL_PCT } from "./readings.js";
import { withKnown, older, start } from "./vehicle.js";
import { Live } from "./live.js";
import { go } from "./shell.js";

// ---------- The fleet: every vehicle you may see, with its latest reading ----------

const FLEET_MS = 10000;
export const Fleet = {
  cars: [],
  status: {},
  info: {},
  trips: {},
  usage: {},
  faults: {},
  timer: 0,
  admin: false,
  async load() {
    // A link from Claude covers one vehicle, so the fleet is that car. Signed in, the API lists the cars your account may see.
    this.cars = session.ticket ? [{ id: cfg.device }] : (await api("/vehicles")).vehicles;
    this.admin = session.ticket
      ? false
      : await api("/me").then(
          (me) => !!me.admin,
          () => false,
        );
    $("phone").classList.toggle("solo", !this.hasFleet);
    $("phone").classList.toggle("isadmin", this.admin); // admins get the Admin page
  },
  get hasFleet() {
    return !session.ticket && (this.admin || this.cars.length > 1);
  }, // the fleet pages are for admins and people with several cars
  async refresh() {
    this.refreshedAt = Date.now();
    await Promise.all(
      this.cars.map(async (car) => {
        try {
          const s = withKnown(await api(forCar(car.id, "status")));
          if (!older(s, this.status[car.id])) this.status[car.id] = s;
        } catch (e) {
          if (e.status === 404) this.status[car.id] = null;
        } // registered, but no readings yet
        const vin = this.status[car.id]?.vin || car.vin;
        if (vin && !this.info[car.id]) {
          this.info[car.id] = {};
          decodeVin(vin).then((i) => {
            this.info[car.id] = i;
            drawPages();
          });
        }
      }),
    );
    drawPages();
  },
  async start() {
    this.stop();
    this.failed = false;
    try {
      await this.load();
    } catch {
      this.failed = true;
      this.cars = cfg.device ? [{ id: cfg.device }] : [];
    }
    await this.refresh();
    this.timer = setInterval(() => {
      if (!Live.up || Date.now() - this.refreshedAt >= QUIET_MS * 2) this.refresh().catch(() => {});
    }, FLEET_MS);
  },
  stop() {
    clearInterval(this.timer);
  },
  // Loaded only when their page is opened: one request per vehicle is fine for a small fleet.
  async loadTrips() {
    await Promise.all(
      this.cars.flatMap((car) => [
        api(forCar(car.id, "trips/latest")).then(
          (d) => {
            this.trips[car.id] = d.trip;
          },
          (e) => {
            if (e.status === 404) this.trips[car.id] = null;
          },
        ),
        api(forCar(car.id, "usage?days=7")).then(
          (d) => {
            this.usage[car.id] = d.usage;
          },
          () => {},
        ),
      ]),
    );
    drawPages();
  },
  async loadFaults() {
    await Promise.all(
      this.cars.map(async (car) => {
        try {
          this.faults[car.id] = (await api(forCar(car.id, "faults?limit=20"))).faults;
        } catch {}
      }),
    );
    drawPages();
  },
};

// Why a fleet page has nothing to show: say which it is, so "no vehicles" never hides "not signed in"
function emptyFleet() {
  if (!session.ticket && !Auth.signedIn) return "Sign in to see your vehicles. Open Settings to sign in.";
  if (Fleet.failed) return "Couldn't load your vehicles. Check the API URL in Settings, then try again.";
  return "No vehicles are assigned to your account yet.";
}
function fleetRows() {
  return Fleet.cars
    .map((car) => {
      const s = Fleet.status[car.id],
        i = Fleet.info[car.id] || {};
      return { id: car.id, s, state: stateOf(s), alerts: alertsFor(s), model: [i.year, i.make, i.model].filter(Boolean).join(" ") };
    })
    .sort((a, b) => a.state.rank - b.state.rank || b.alerts.length - a.alerts.length || a.id.localeCompare(b.id));
}
export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const cardHead = (r, pill) =>
  `<div class="row"><span class="mk ${r.state.k}"></span><h3 class="grow">${esc(r.id)}<small>${esc(r.model || r.state.text)}</small></h3>${pill}</div>`;
const kv = (k, v, note = "") =>
  `<div class="kv"><span>${k}</span><b class="num">${v}${note ? `<small>${esc(note)}</small>` : ""}</b></div>`;

// Draw whichever fleet page is open. Called whenever a reading arrives.
export function drawPages() {
  const view = $("phone").dataset.view,
    rows = fleetRows();
  $("navBadge").textContent = rows.reduce((n, r) => n + r.alerts.length, 0) || "";
  if (view === "fleet") drawFleet(rows);
  else if (view === "alerts") drawAlerts(rows);
  else if (view === "maint") drawMaint(rows);
  else if (view === "fuel") drawFuel(rows);
}
function drawFleet(rows) {
  const count = (k) => rows.filter((r) => r.state.k === k).length,
    attention = rows.filter((r) => r.alerts.length).length;
  $("fleetNote").textContent = rows.length ? `${plural(rows.length, "vehicle")} · updates every ${FLEET_MS / 1000} seconds` : emptyFleet();
  $("kpis").innerHTML = [
    ["Vehicles", rows.length, ""],
    ["Driving", count("moving"), count("moving") ? "go" : ""],
    ["Idling", count("idle"), ""],
    ["Flagged", attention, attention ? "bad" : ""],
  ]
    .map(([label, n, cls]) => `<div class="kpi ${cls}"><b class="num">${n}</b><small>${label}</small></div>`)
    .join("");
  const q = $("fleetSearch").value.trim().toLowerCase();
  const found = rows.filter((r) => !q || `${r.id} ${r.model} ${r.s?.vin || ""}`.toLowerCase().includes(q));
  $("vrows").innerHTML =
    found
      .map(
        (r) => `<button class="vrow ${r.id === cfg.device ? "sel" : ""}" data-id="${esc(r.id)}"><span class="mk ${r.state.k}"></span>
    <span class="grow"><b>${esc(r.id)}</b><small>${esc(r.state.text)}${r.model ? " · " + esc(r.model) : ""}</small></span>
    <span class="vr">${r.s?.fuelPercent == null ? "" : `<span class="num">${Math.round(r.s.fuelPercent)}% fuel</span>`}<i class="badge">${r.alerts.length || ""}</i></span></button>`,
      )
      .join("") || `<div class="empty">${rows.length ? "No vehicle matches that search." : emptyFleet()}</div>`;
  drawFleetMap(found);
}
let fmap,
  fmarks = {},
  fitted = "";
export function resizeFleetMap() {
  if (fmap) fmap.invalidateSize();
}
export function reframe() {
  fitted = "";
} // frame every vehicle again the next time the map is drawn
function drawFleetMap(rows) {
  if (!window.L) return;
  if (!fmap) {
    fmap = L.map("fleetMap", { dragging: innerWidth >= 1024, zoomControl: true }).setView([39.5, -98.35], 4); // phones scroll the page instead of dragging the map
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(fmap);
  }
  fmap.invalidateSize();
  const placed = rows.filter((r) => r.s);
  for (const r of placed) {
    const at = [r.s.latitude, r.s.longitude];
    const icon = L.divIcon({
      className: "",
      iconSize: [0, 0],
      html: `<div class="fm ${r.alerts.length ? "hot" : ""} ${r.id === cfg.device ? "sel" : ""}"><span class="mk ${r.state.k}"></span>${esc(r.id)}</div>`,
    });
    if (fmarks[r.id]) fmarks[r.id].setLatLng(at).setIcon(icon);
    else
      fmarks[r.id] = L.marker(at, { icon })
        .addTo(fmap)
        .on("click", () => openVehicle(r.id));
  }
  for (const id of Object.keys(fmarks))
    if (!placed.some((r) => r.id === id)) {
      fmarks[id].remove();
      delete fmarks[id];
    }
  const key = placed
    .map((r) => r.id)
    .sort()
    .join(","); // re-frame the map only when the set of vehicles changes, not on every reading
  if (key && key !== fitted) {
    fitted = key;
    fmap.fitBounds(L.latLngBounds(placed.map((r) => [r.s.latitude, r.s.longitude])).pad(0.3), { maxZoom: 15 });
  }
}
function drawAlerts(rows) {
  const all = rows
    .flatMap((r) => r.alerts.map((a) => ({ a, r })))
    .sort((x, y) => (x.a.sev === "high" ? 0 : 1) - (y.a.sev === "high" ? 0 : 1));
  const cars = rows.filter((r) => r.alerts.length).length;
  $("alertsNote").textContent = all.length
    ? `${plural(all.length, "alert")} across ${plural(cars, "vehicle")}`
    : rows.length
      ? `${plural(rows.length, "vehicle")} checked`
      : "—";
  $("alertRows").innerHTML =
    all
      .map(({ a, r }) => alertRow(a, "button", ` data-id="${esc(r.id)}"`, `<small>${esc(r.id)} · ${esc(r.state.text)}</small>`))
      .join("") ||
    `<div class="empty">${rows.length ? "Nothing needs attention. No fault codes, and every reading looks normal." : emptyFleet()}</div>`;
}
function drawMaint(rows) {
  $("maintRows").innerHTML =
    rows
      .map((r) => {
        const s = r.s;
        if (!s)
          return `<div class="vcard">${cardHead(r, `<span class="pill dim">No data</span>`)}<p class="note" style="padding-bottom:10px">This vehicle hasn't sent a reading yet.</p></div>`;
        const codes = s.faultCodes || [],
          tracker = trackerOf(s),
          problems = r.alerts.filter((a) => !a.tracker), // the car's own: a tracker going offline doesn't mean the car needs service
          active = problems.some((a) => a.sev === "high");
        // Codes seen in recent readings that aren't active now: useful to a mechanic, so keep them visible
        const past = new Map();
        for (const f of Fleet.faults[r.id] || []) for (const c of f.codes) if (!codes.includes(c) && !past.has(c)) past.set(c, f.time);
        return `<div class="vcard">${cardHead(r, problems.length ? `<span class="pill bad">${active ? "Service needed" : "Needs attention"}</span>` : `<span class="pill">Healthy</span>`)}
      ${kv("Check engine", codes.length ? plural(codes.length, "fault code") : "No fault codes")}
      ${codes
        .map((c) => {
          const d = explain(c);
          return alertRow({ sev: d.sev, title: `${d.title} (${c})`, detail: d.todo });
        })
        .join("")}
      ${kv("Odometer", s.odometerMiles == null ? "—" : fmt(s.odometerMiles, 0) + " mi", asOf(s, "odometerMiles"))}
      ${kv("Battery", s.batteryVolts == null ? "—" : fmt(s.batteryVolts, 1) + " V", [batteryWord(s), asOf(s, "batteryVolts")].filter(Boolean).join(" · "))}
      ${kv("Engine temperature", s.coolantC == null ? "—" : fmt(cToF(s.coolantC), 0) + " °F", tempWord(s))}
      ${tracker ? kv("Tracker", esc(tracker.word), trackerBattery(s)) : ""}
      ${kv("Last reading", isNow(s) ? "Just now" : dateTime(s.time))}
      ${past.size ? `<h4>Seen earlier, not active now</h4>` + [...past].map(([c, t]) => kv(`${esc(explain(c).title)} (${esc(c)})`, dateTime(t))).join("") : ""}
      <div class="kv"><button class="link" data-id="${esc(r.id)}">Open vehicle</button></div></div>`;
      })
      .join("") || `<div class="empty">${emptyFleet()}</div>`;
}
function drawFuel(rows) {
  $("fuelRows").innerHTML =
    rows
      .map((r) => {
        const s = r.s;
        if (!s)
          return `<div class="vcard">${cardHead(r, `<span class="pill dim">No data</span>`)}<p class="note" style="padding-bottom:10px">This vehicle hasn't sent a reading yet.</p></div>`;
        const low = s.fuelPercent != null && s.fuelPercent < LOW_FUEL_PCT,
          t = Fleet.trips[r.id],
          burning = isNow(s) && s.rpm > 0;
        return `<div class="vcard ${low ? "low" : ""}">${cardHead(r, s.fuelPercent == null ? `<span class="pill dim">No fuel reading</span>` : low ? `<span class="pill bad">Low fuel</span>` : `<span class="pill">OK</span>`)}
      ${kv("Fuel level", s.fuelPercent == null ? "—" : `<span class="fuelval">${Math.round(s.fuelPercent)}%</span>`, asOf(s, "fuelPercent"))}
      <div class="fuelbar"><i style="width:${Math.max(0, Math.min(100, s.fuelPercent ?? 0))}%"></i></div>
      ${kv("Using now", burning && s.fuelRateGph != null ? fmt(s.fuelRateGph, 2) + " gal/h" : burning ? "—" : "Engine off", burning && !(s.speedMph > 1) ? "Idling: burning fuel without moving" : "")}
      ${weekRows(Fleet.usage[r.id])}
      <h4>Latest trip</h4>
      ${
        t === undefined
          ? kv("Loading…", "")
          : !t
            ? kv("No trips in the last 24 hours", "")
            : kv("When", dateTime(t.startTime)) +
              kv("Distance", fmt(t.distanceMiles, 1) + " mi") +
              kv("Fuel used", t.fuelUsedGallons == null ? "—" : fmt(t.fuelUsedGallons, 2) + " gal") +
              kv("Fuel economy", t.averageMpg == null ? "—" : fmt(t.averageMpg, 1) + " mpg")
      }
      <div class="kv"><button class="link" data-id="${esc(r.id)}">Open vehicle</button></div></div>`;
      })
      .join("") || `<div class="empty">${emptyFleet()}</div>`;
}
const hoursMins = (m) => (m >= 60 ? `${Math.floor(m / 60)} hr ${m % 60} min` : `${m} min`);
function weekRows(u) {
  if (!u) return "";
  if (!u.trips) return `<h4>Last 7 days</h4>` + kv("No driving this week", "");
  const wasted = u.idleFuelGallons ? `About ${fmt(u.idleFuelGallons, 2)} gal burned standing still` : "";
  return (
    `<h4>Last 7 days</h4>` +
    kv("Distance", fmt(u.distanceMiles, 1) + " mi", plural(u.trips, "trip")) +
    kv("Driving time", hoursMins(u.drivingMinutes)) +
    kv("Idle time", hoursMins(u.idleMinutes), u.idlePercent == null ? "" : `${u.idlePercent}% of engine time`) +
    kv("Fuel used", u.fuelUsedGallons == null ? "—" : fmt(u.fuelUsedGallons, 2) + " gal", wasted) +
    kv("Fuel economy", u.averageMpg == null ? "—" : fmt(u.averageMpg, 1) + " mpg")
  );
}
// A tracker going quiet is the absence of news, so nothing arrives to redraw the page. Look once a second instead.
let seen = "";
setInterval(() => {
  const now = Fleet.cars.map((car) => trackerOf(Fleet.status[car.id])?.k).join();
  if (now !== seen) {
    seen = now;
    drawPages();
  }
}, 1000);
// Open one vehicle's own page. Picking a different car restarts the live readings for it.
export function openVehicle(id) {
  if (id !== cfg.device) {
    cfg.device = id;
    store.set("device", id);
    start();
  }
  go("home");
}
for (const box of ["vrows", "alertRows", "maintRows", "fuelRows"])
  $(box).onclick = (e) => {
    const b = e.target.closest("[data-id]");
    if (b) openVehicle(b.dataset.id);
  };
$("fleetSearch").oninput = drawPages;
