// The vehicle page: one car's readings, map, gauge and latest trip, and the timers that keep them current.

import { trackerOf, trackerBattery, trackerAlerts, isNow } from "./tracker.js";
import { store, cfg, QUIET_MS, session, POLL_MS, TRIP_MS } from "./config.js";
import { $, LINE_ART, toast, ago, tween, pct, fmt } from "./util.js";
import { Auth } from "./auth.js";
import { decodeVin, api, forCar } from "./api.js";
import { METRICS, stateOf, alertsFor, alertRow, LOW_FUEL_PCT, asOf } from "./readings.js";
import { Fleet, drawPages } from "./fleet.js";
import { Live } from "./live.js";
import { openSheet, openSetup } from "./shell.js";
import { CarModel } from "./models.js";
import { Splash } from "./car3d.js";

// ---------- The top of the vehicle page: a stage kept clear for the 3D car, or the outline car where 3D can't be drawn ----------

export function showCar() {
  if (Splash.flat) $("car").innerHTML = LINE_ART;
  else $("hero").classList.add("has3d");
}

// The four readings on the vehicle page. "Customize" changes which four.
let tiles = store
  .get("tiles", ["speed", "rpm", "coolant", "battery"])
  .filter((k) => METRICS[k])
  .slice(0, 4);
$("btnCustomize").onclick = (e) => {
  e.stopPropagation();
  buildOpts();
  openSheet("customize");
};
$("opts").onclick = (e) => {
  const b = e.target.closest(".opt");
  if (!b) return;
  const k = b.dataset.k;
  if (tiles.includes(k)) {
    if (tiles.length === 1) return;
    tiles = tiles.filter((x) => x !== k);
  } else {
    if (tiles.length >= 4) {
      toast("Four at most. Turn one off first.");
      return;
    }
    tiles.push(k);
  }
  store.set("tiles", tiles);
  buildOpts();
  buildTiles();
  if (last) render(last);
};

// ---------- Build the static parts ----------
const C = 2 * Math.PI * 42,
  ARC = 0.75; // tile rings show 270 degrees
export function buildTiles() {
  $("tiles").innerHTML = tiles
    .map(
      (k) => `<div class="tile" data-k="${k}"><div class="ring">
    <svg viewBox="0 0 100 100"><circle class="track" cx="50" cy="50" r="42" stroke-dasharray="${C * ARC} ${C}"/>
    <circle class="val" cx="50" cy="50" r="42" stroke-dasharray="${C * ARC} ${C}" stroke-dashoffset="${C * ARC}"/></svg>
    <div class="n num">—</div></div><small>${METRICS[k].label}<em>${METRICS[k].unit}</em></small></div>`,
    )
    .join("");
}
function buildOpts() {
  $("opts").innerHTML = Object.entries(METRICS)
    .map(
      ([k, m]) =>
        `<button class="opt ${tiles.includes(k) ? "on" : ""}" data-k="${k}"><span>${m.label} <small class="label" style="color:var(--dim);margin-left:6px">${m.unit}</small></span><i>✓</i></button>`,
    )
    .join("");
}
function arcPath(r, a0, a1) {
  // arc on the big gauge, angles in degrees, 0 = up
  const p = (a) => [150 + r * Math.sin((a * Math.PI) / 180), 150 - r * Math.cos((a * Math.PI) / 180)];
  const [x0, y0] = p(a0),
    [x1, y1] = p(a1);
  return `M${x0} ${y0}A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1} ${y1}`;
}
const G0 = -125,
  G1 = 125,
  LEN_S = 2 * Math.PI * 128 * (250 / 360),
  LEN_R = 2 * Math.PI * 108 * (250 / 360);
export function buildGauge() {
  let ticks = "";
  for (let i = 0; i <= 24; i++) {
    const a = ((G0 + ((G1 - G0) * i) / 24) * Math.PI) / 180,
      big = i % 4 === 0,
      r0 = big ? 140 : 143,
      r1 = 148;
    ticks += `<line x1="${150 + r0 * Math.sin(a)}" y1="${150 - r0 * Math.cos(a)}" x2="${150 + r1 * Math.sin(a)}" y2="${150 - r1 * Math.cos(a)}" stroke="${big ? "#9c9890" : "#403d37"}" stroke-width="${big ? 2 : 1.5}"/>`;
    if (big)
      ticks += `<text x="${150 + 160 * Math.sin(a)}" y="${154 - 160 * Math.cos(a)}" fill="#9c9890" font-size="9.5" font-family="JetBrains Mono, ui-monospace, monospace" text-anchor="middle">${i * 5}</text>`;
  }
  $("gaugeSvg").innerHTML = `${ticks}
    <path d="${arcPath(128, G0, G1)}" stroke="#403d37" stroke-width="14" fill="none"/>
    <path id="arcSpeed" d="${arcPath(128, G0, G1)}" stroke="#feae0f" stroke-width="14" fill="none" stroke-dasharray="${LEN_S}" stroke-dashoffset="${LEN_S}"/>
    <path d="${arcPath(108, G0, G1)}" stroke="#2b2723" stroke-width="5" fill="none"/>
    <path d="${arcPath(108, G1 - 36, G1)}" stroke="#ee2b35" stroke-width="5" fill="none" opacity=".7"/>
    <path id="arcRpm" d="${arcPath(108, G0, G1)}" stroke="#f5f4f1" stroke-width="5" fill="none" stroke-dasharray="${LEN_R}" stroke-dashoffset="${LEN_R}"/>`;
}
export function buildStats() {
  $("stats").innerHTML = ["coolant", "battery", "fuelRate", "fuel"]
    .map(
      (k) =>
        `<div class="stat" data-k="${k}"><small>${METRICS[k].label}</small><b><span class="num v">—</span><em>${METRICS[k].unit}</em></b><i class="lvl"></i></div>`,
    )
    .join("");
}
export function buildRoad() {
  $("road").innerHTML = Array.from(
    { length: 9 },
    (_, i) => `<i style="top:${8 + i * 16}px;animation-delay:${-(i * 0.37) % 3}s;width:${30 + ((i * 17) % 34)}%"></i>`,
  ).join("");
}

// ---------- Map ----------
let map, pin;
function showMap(lat, lon) {
  if (lat == null || lon == null) return;
  const moved = $("map").classList.contains("nowhere");
  $("map").classList.remove("nowhere"); // a different car: jump to it, don't glide across town
  const apple = /iPhone|iPad|Macintosh/.test(navigator.userAgent);
  $("mapLink").href = apple ? `https://maps.apple.com/?q=${lat},${lon}` : `https://www.google.com/maps?q=${lat},${lon}`;
  if (!window.L) return;
  if (!map) {
    map = L.map("map", {
      zoomControl: false,
      dragging: false,
      scrollWheelZoom: false,
      doubleClickZoom: false,
      touchZoom: false,
      keyboard: false,
    }).setView([lat, lon], 15);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(map);
    pin = L.marker([lat, lon], {
      icon: L.divIcon({ className: "", html: '<div class="pin"></div>', iconSize: [16, 16], iconAnchor: [8, 8] }),
    }).addTo(map);
  } else if (moved) {
    glideId++;
    pin.setLatLng([lat, lon]);
    map.setView([lat, lon], map.getZoom(), { animate: false });
  } else glide(pin.getLatLng(), L.latLng(lat, lon));
}
export function resizeMap() {
  if (map) map.invalidateSize();
} // the map's box changed size or came back on screen
// Slide the pin from its old spot to the new one, with the map following, so the car moves instead of jumping.
let glideId = 0;
function glide(from, to) {
  const id = ++glideId,
    t0 = performance.now(),
    ms = 2500;
  const step = (now) => {
    if (id !== glideId) return; // a newer position arrived: that glide takes over
    const k = Math.min(1, (now - t0) / ms),
      e = k * (2 - k); // ease out
    const at = L.latLng(from.lat + (to.lat - from.lat) * e, from.lng + (to.lng - from.lng) * e);
    pin.setLatLng(at);
    map.setView(at, map.getZoom(), { animate: false });
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---------- How fresh the data is: runs on every reading and once a second in between ----------
let notice = ""; // a problem to show instead, e.g. "Can't reach the API"
function showAge() {
  if (notice) {
    $("upd").textContent = notice;
    $("dot").classList.remove("live");
    return;
  }
  if (!last) return;
  const s = last,
    age = (Date.now() - new Date(s.time).getTime()) / 1000,
    fresh = isNow(s),
    tracker = trackerOf(s);
  if (tracker?.k !== shownTracker) {
    render(s); // the tracker went quiet or came back since the last drawing: stop the needles and the road, or start them
    return;
  }
  showTracker(s, tracker);
  const moving = fresh && s.speedMph > 1,
    engineOn = fresh && s.rpm > 0;
  const state = moving ? "Driving now" : engineOn ? "Engine running" : "Live";
  const secs = Math.max(0, Math.round(age)),
    when = new Date(s.time);
  $("upd").textContent = fresh
    ? `${state} · updated ${secs}s ago`
    : (tracker?.k === "checking" ? "Connection lost" : "Last seen " + ago(age)) +
      " · " +
      when.toLocaleString("en-US", { month: "numeric", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
  $("dot").classList.toggle("live", fresh);
  $("dot2").classList.toggle("live", fresh);
  $("liveState").textContent = fresh ? `${moving ? "Driving" : engineOn ? "Engine running" : "Connected"} · ${secs}s ago` : stateOf(s).text;
}
// The tracker's own line, above the car's cards: online or not, and its battery.
let shownTracker;
function showTracker(s, tracker) {
  $("trackerCard").hidden = !tracker;
  if (!tracker) return;
  $("trackerCard").dataset.k = tracker.k === "online" && trackerAlerts(s).length ? "low" : tracker.k; // online, but its battery needs charging
  $("trackerWord").textContent = tracker.word;
  $("trackerNote").textContent = tracker.detail || trackerBattery(s);
}
setInterval(showAge, 1000);

// ---------- Render a status ----------
let last = null,
  history = [],
  currentVin = "";
async function render(s) {
  last = s;
  shownTracker = trackerOf(s)?.k;
  const fresh = isNow(s),
    moving = fresh && s.speedMph > 1;

  // Car identity and theme (only when the VIN changes)
  if ((s.vin || "") !== currentVin || !render.themed) {
    currentVin = s.vin || "";
    render.themed = true;
    $("vin6").textContent = s.vin ? s.vin.slice(0, 6) : s.id.toUpperCase();
    if (s.vin) {
      store.set("lastVin." + s.id, s.vin);
      Splash.wait();
      decodeVin(s.vin)
        .then((i) => {
          if (currentVin !== s.vin || cfg.device !== s.id) return; // you've moved on to another car since
          $("make").textContent = i.make || "SAMMY";
          const name = [i.model, i.body].filter(Boolean).join(" ") || s.id;
          $("title").textContent = name;
          $("liveTitle").textContent = name;
          return CarModel.ensure(s.vin, i);
        })
        .catch(() => {})
        .then(() => Splash.done());
    } else {
      $("make").textContent = "SAMMY";
      $("title").textContent = s.id;
      $("liveTitle").textContent = s.id;
    }
  }

  // Hero
  tween($("odo"), s.odometerMiles, 0);
  showAge();
  const hero = $("hero");
  hero.classList.toggle("moving", moving);
  hero.style.setProperty("--play", moving ? "running" : "paused");
  hero.style.setProperty("--flow", moving ? Math.max(0.45, 3.2 - s.speedMph / 28) + "s" : "3s");
  Splash.drive(moving ? s.speedMph : 0);

  // Health: fault codes and anything else that needs attention, in plain words
  const issues = alertsFor(s).filter((a) => !a.tracker), // the tracker's own problems have their own card
    n = issues.length;
  $("alert").classList.toggle("bad", n > 0);
  $("alertText").textContent = n
    ? issues[0].title + (n > 1 ? ` +${n - 1} more` : "")
    : fresh && s.carLink !== false
      ? "No problems found"
      : "No problems at last reading";
  $("faultRows").innerHTML = n
    ? issues.map((a) => alertRow(a)).join("")
    : `<div class="kv"><span>No fault codes, and every reading looks normal</span><b style="color:var(--ok)">OK</b></div>`;

  // Fuel
  const low = s.fuelPercent != null && s.fuelPercent < LOW_FUEL_PCT;
  $("fuelCard").classList.toggle("low", low);
  $("fuelLabel").textContent = low ? "Low fuel" : "Fuel";
  $("fuelPct").textContent = s.fuelPercent == null ? "—" : Math.round(s.fuelPercent) + "%";
  $("fuelBar").style.width = (s.fuelPercent ?? 0) + "%";
  $("fuelAsOf").textContent = asOf(s, "fuelPercent");

  // Tiles
  document.querySelectorAll("#tiles .tile").forEach((t) => {
    const m = METRICS[t.dataset.k],
      v = fresh || !["speed", "rpm", "fuelRate"].includes(t.dataset.k) ? m.get(s) : 0;
    t.querySelector(".val").style.strokeDashoffset = C * ARC * (1 - pct(v, m));
    tween(t.querySelector(".n"), v, m.dec);
  });

  // Big gauge and stats
  const sp = fresh ? s.speedMph : 0,
    rp = fresh ? s.rpm : 0;
  tween($("gSpeed"), sp ?? 0, 0);
  tween($("gRpm"), rp ?? 0, 0);
  $("arcSpeed").style.strokeDashoffset = LEN_S * (1 - pct(sp, METRICS.speed));
  $("arcRpm").style.strokeDashoffset = LEN_R * (1 - pct(rp, METRICS.rpm));
  $("gauge").classList.toggle("pulse", moving);
  document.querySelectorAll("#stats .stat").forEach((el) => {
    const m = METRICS[el.dataset.k],
      v = el.dataset.k === "fuelRate" && !fresh ? 0 : m.get(s);
    tween(el.querySelector(".v"), v, m.dec);
    el.querySelector(".lvl").style.width = pct(v, m) * 100 + "%";
  });

  // Speed history: one point per new reading
  if (!history.length || history[history.length - 1].t !== s.time) {
    history.push({ t: s.time, v: s.speedMph ?? 0 });
    if (history.length > 40) history.shift();
    drawSpark();
  }

  // Trip sheet overview
  const kept = (id, field, value) => {
    $(id).textContent = s[field] == null ? "—" : value;
    $(id + "At").textContent = asOf(s, field);
  };
  kept("tFuel", "fuelPercent", Math.round(s.fuelPercent) + "%");
  $("tFuel").classList.toggle("warn", low);
  kept("tOdo", "odometerMiles", fmt(s.odometerMiles, 0) + " mi");
  kept("tBat", "batteryVolts", fmt(s.batteryVolts, 1) + " V");

  showMap(s.latitude, s.longitude);
}
// A different car was picked. Wipe the last car's details straight away, so none of them show while this car's first reading loads,
// or stay on screen for good when this car has no VIN or no readings yet.
function blank() {
  const dash = (id) => ($(id).textContent = "—");
  currentVin = "";
  $("make").textContent = "SAMMY";
  $("title").textContent = $("liveTitle").textContent = cfg.device;
  $("vin6").textContent = cfg.device.toUpperCase();
  tween($("odo"), null);
  $("upd").textContent = "Loading…";
  $("liveState").textContent = "—";
  $("dot").classList.remove("live");
  $("dot2").classList.remove("live");
  $("hero").classList.remove("moving");
  $("hero").style.setProperty("--play", "paused");
  Splash.drive(0);
  $("alert").classList.remove("bad");
  $("alertText").textContent = "Waiting for a reading";
  $("faultRows").innerHTML = "";
  $("fuelCard").classList.remove("low");
  $("fuelLabel").textContent = "Fuel";
  dash("fuelPct");
  $("fuelBar").style.width = "0%";
  $("trackerCard").hidden = true;
  for (const id of ["fuelAsOf", "tFuelAt", "tOdoAt", "tBatAt"]) $(id).textContent = "";
  document.querySelectorAll("#tiles .tile").forEach((t) => {
    t.querySelector(".val").style.strokeDashoffset = C * ARC;
    tween(t.querySelector(".n"), null);
  });
  tween($("gSpeed"), 0);
  tween($("gRpm"), 0);
  $("arcSpeed").style.strokeDashoffset = LEN_S;
  $("arcRpm").style.strokeDashoffset = LEN_R;
  $("gauge").classList.remove("pulse");
  document.querySelectorAll("#stats .stat").forEach((el) => {
    tween(el.querySelector(".v"), null);
    el.querySelector(".lvl").style.width = "0%";
  });
  dash("tFuel");
  $("tFuel").classList.remove("warn");
  dash("tOdo");
  dash("tBat");
  $("tWhen").textContent = "—";
  $("tripRows").innerHTML = "";
  drawSpark();
  $("map").classList.add("nowhere");
  $("mapLink").removeAttribute("href"); // no pin until this car reports where it is
}
function drawSpark() {
  const n = history.length,
    max = Math.max(20, ...history.map((p) => p.v));
  $("sparkNote").textContent = n + (n === 1 ? " reading" : " readings");
  if (n < 2) {
    $("spark").innerHTML = `<text x="150" y="36" fill="#9c9890" font-size="11" text-anchor="middle">Fills in as new readings arrive</text>`;
    return;
  }
  const pts = history.map((p, i) => [(i / (n - 1)) * 300, 60 - (p.v / max) * 54]);
  const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join("");
  $("spark").innerHTML =
    `<path d="${line}L300 64L0 64Z" fill="#feae0f" opacity=".14"/><path d="${line}" fill="none" stroke="#feae0f" stroke-width="2.5" stroke-linejoin="round"/>`;
}
function renderTrip(t) {
  const rows = $("tripRows");
  if (!t) {
    $("tWhen").textContent = "No trips in the last 24 hours.";
    rows.innerHTML = "";
    return;
  }
  const time = (d) => new Date(d).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const mins = t.drivingMinutes,
    dur = mins >= 60 ? `${Math.floor(mins / 60)}hr ${mins % 60}min` : `${mins} min`;
  $("tWhen").textContent =
    `${new Date(t.startTime).toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time(t.startTime)} to ${time(t.endTime)}`;
  const kv = (k, v) => `<div class="kv"><span>${k}</span><b class="num">${v}</b></div>`;
  rows.innerHTML =
    kv("Distance Traveled", fmt(t.distanceMiles, 1) + " mi") +
    kv("Driving Time", dur) +
    kv("Average Speed", fmt(t.averageSpeedMph, 0) + " mph") +
    kv("Top Speed", t.maxSpeedMph == null ? "—" : fmt(t.maxSpeedMph, 0) + " mph") +
    kv("Fuel Used", t.fuelUsedGallons == null ? "—" : fmt(t.fuelUsedGallons, 2) + " gal") +
    kv("Average Consumption", t.averageMpg == null ? "—" : fmt(t.averageMpg, 1) + " mpg (US)");
}

// ---------- Last known values ----------
// With the engine off, the car's computer stops answering. The tracker still reports where the car is,
// but that reading has no fuel, battery or odometer in it. The API fills in the last value the car gave, and when (see asOf).
// This is the backstop for readings saved before the API did that, and for the VIN: the last value this browser saw.
const KEPT = ["vin", "fuelPercent", "batteryVolts", "odometerMiles"];
export function withKnown(s) {
  if (!s || !s.id) return s;
  const key = "known." + s.id,
    known = store.get(key, {}),
    filled = { ...s };
  let learned = false;
  for (const field of KEPT) {
    if (s[field] != null) {
      if (known[field] !== s[field]) {
        known[field] = s[field];
        learned = true;
      }
    } else if (known[field] != null) filled[field] = known[field];
  }
  if (learned) store.set(key, known);
  return filled;
}

// ---------- Polling ----------
let pollTimer,
  tripTimer,
  failures = 0,
  polledAt = 0;
export const older = (a, b) => !!(a && b && new Date(a.time) < new Date(b.time)); // is reading a older than reading b?
async function poll() {
  if (Live.up && last && trackerOf(last)?.k !== "checking" && Date.now() - polledAt < QUIET_MS) return; // the live stream is delivering: asking too would be wasted
  polledAt = Date.now();
  const id = cfg.device;
  try {
    const s = withKnown(await api(forCar(id, "status")));
    if (id !== cfg.device) return; // you picked another car while this was on its way
    notice = "";
    failures = 0;
    if (!older(s, last)) {
      Fleet.status[id] = s;
      await render(s);
    } // a pushed reading may have beaten this answer
    drawPages();
    Splash.ready();
  } catch (e) {
    Splash.ready();
    if (id !== cfg.device) return;
    if (e.status === 401 && session.ticket) {
      // the pass ran out: drop it and say so
      stop();
      session.dropTicket();
      notice = "This link has expired";
      showAge();
      toast("Link expired. Ask Claude for a new one.");
      return;
    }
    if (e.status === 401 || e.status === 503) {
      stop();
      Fleet.stop();
      Live.stop();
      openSetup();
      $("setupErr").textContent = Auth.signedIn ? "Your sign-in ran out. Sign in again." : "Sign in to see your vehicles.";
      return;
    }
    if (e.status === 403) {
      stop();
      openSetup();
      $("setupErr").textContent = "Your account can't see that vehicle. Pick one of yours.";
      return;
    }
    if (e.status === 404) notice = "No readings from this vehicle yet";
    else if (++failures >= 2) notice = "Can't reach the API, retrying…";
    showAge();
    if (last) render(last); // keep "last seen" ticking
  }
}
// A reading for the open vehicle arrived over the live stream.
export function showPushed(s) {
  notice = "";
  failures = 0;
  return render(s);
}
export async function pollTrip() {
  const id = cfg.device,
    mine = () => id === cfg.device; // drop the answer if you've moved on to another car
  try {
    const trip = (await api(forCar(id, "trips/latest"))).trip;
    if (mine()) renderTrip(trip);
  } catch (e) {
    if (e.status === 404 && mine()) renderTrip(null);
  }
}
export function stop() {
  clearInterval(pollTimer);
  clearInterval(tripTimer);
}
export function start() {
  stop();
  history = [];
  last = null;
  notice = "";
  render.themed = false;
  if (start.shown && cfg.device !== start.shown) {
    Splash.clearModel();
    CarModel.reset();
    $("credit").hidden = true;
    blank();
  } // switched to a different car: drop the last one's 3D model and details
  start.shown = cfg.device;
  poll();
  pollTrip();
  pollTimer = setInterval(poll, POLL_MS);
  tripTimer = setInterval(pollTrip, TRIP_MS);
}
