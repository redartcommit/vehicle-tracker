// The vehicle page: one vehicle's readings, map, gauge and latest trip, and the timers that keep them current.

import { STREAMING_POLL_MS, TRIP_POLL_MS, VEHICLE_POLL_MS, browserStorage, rememberVehicle, session, settings } from "../config.js";
import { CarScene } from "../drawing/car3d.js";
import { alertRow, detailRow } from "../drawing/cards.js";
import { $, OUTLINE_CAR, countTo, showToast } from "../drawing/dom.js";
import { buildGauge, buildRoad, buildStats, buildTiles, drawSpeedHistory, showGauge, showStats, showTiles } from "../drawing/live_data.js";
import { clearMap, showOnMap } from "../drawing/vehicle_map.js";
import { findAlerts } from "../logic/alerts.js";
import { ageInSeconds, formatNumber, timeAgo, timeOfDay } from "../logic/format.js";
import { LOW_FUEL_PERCENT, METRICS, isOlder, metricValue, valueNote, vehicleState } from "../logic/readings.js";
import { describeTrackerBattery, isCurrent, trackerAlerts, trackerStatus } from "../logic/tracker_status.js";
import { callApi, vehiclePath } from "../services/api.js";
import { CarModel } from "../services/car_model.js";
import { Fleet } from "../services/fleet.js";
import { fillInLastKnown } from "../services/last_known.js";
import { LiveUpdates } from "../services/live_updates.js";
import { Account } from "../services/sign_in.js";
import { decodeVin } from "../services/vin_decoder.js";
import { drawOpenFleetPage } from "./fleet.js";
import { openSettings, openSheet, showPage } from "./menu.js";

const SPEEDS_KEPT = 40;
const FAILURES_BEFORE_SAYING_SO = 2;

let latestReading = null;
let speedHistory = []; // one per new reading: { time, speed }
let shownVin = null; // null = no identity shown yet
let shownTrackerState;
let problem = ""; // shown instead of how fresh the data is, e.g. "Can't reach the API, retrying…"

const setText = (id, text) => ($(id).textContent = text);

// ---------- The four live readings. "Customize" changes which four ----------
const TILE_COUNT = 4;
let tiles = browserStorage
  .get("tiles", ["speed", "rpm", "coolant", "battery"])
  .filter((name) => METRICS[name])
  .slice(0, TILE_COUNT);

function drawTileChoices() {
  $("opts").innerHTML = Object.entries(METRICS)
    .map(
      ([name, metric]) =>
        `<button class="opt ${tiles.includes(name) ? "on" : ""}" data-k="${name}"><span>${metric.label} <small class="label" style="color:var(--dim);margin-left:6px">${metric.unit}</small></span><i>✓</i></button>`,
    )
    .join("");
}
function toggleTile(name) {
  if (tiles.includes(name)) {
    if (tiles.length === 1) return;
    tiles = tiles.filter((other) => other !== name);
  } else {
    if (tiles.length >= TILE_COUNT) return showToast("Four at most. Turn one off first.");
    tiles.push(name);
  }
  browserStorage.set("tiles", tiles);
  drawTileChoices();
  buildTiles(tiles);
  if (latestReading) showReading(latestReading);
}
$("btnCustomize").onclick = (event) => {
  event.stopPropagation();
  drawTileChoices();
  openSheet("customize");
};
$("opts").onclick = (event) => {
  const choice = event.target.closest(".opt");
  if (choice) toggleTile(choice.dataset.k);
};

// The parts that never change.
export function buildVehiclePage() {
  buildRoad();
  buildTiles(tiles);
  buildGauge();
  buildStats();
  if (CarScene.isFlat) $("car").innerHTML = OUTLINE_CAR;
  else $("hero").classList.add("has3d");
}

// ---------- How fresh the data is: runs on every reading and once a second in between ----------
function showFreshness() {
  if (problem) {
    setText("upd", problem);
    $("dot").classList.remove("live");
    return;
  }
  if (!latestReading) return;
  const reading = latestReading;
  const tracker = trackerStatus(reading);
  if (tracker?.state !== shownTrackerState) {
    showReading(reading); // the tracker went quiet or came back since the last drawing: stop the needles and the road, or start them
    return;
  }
  showTracker(reading, tracker);

  const current = isCurrent(reading);
  const moving = current && reading.speedMph > 1;
  const engineOn = current && reading.rpm > 0;
  const age = ageInSeconds(reading);
  const secondsAgo = Math.max(0, Math.round(age));
  if (current) {
    setText("upd", `${moving ? "Driving now" : engineOn ? "Engine running" : "Live"} · updated ${secondsAgo}s ago`);
    setText("liveState", `${moving ? "Driving" : engineOn ? "Engine running" : "Connected"} · ${secondsAgo}s ago`);
  } else {
    const lastSeen = new Date(reading.time).toLocaleString("en-US", {
      month: "numeric",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
    setText("upd", (tracker?.state === "checking" ? "Connection lost" : "Last seen " + timeAgo(age)) + " · " + lastSeen);
    setText("liveState", vehicleState(reading).text);
  }
  $("dot").classList.toggle("live", current);
  $("dot2").classList.toggle("live", current);
}
setInterval(showFreshness, 1000);

// The tracker's own line, above the car's cards: online or not, and its battery.
function showTracker(reading, tracker) {
  $("trackerCard").hidden = !tracker;
  if (!tracker) return;
  const onlineWithProblem = tracker.state === "online" && trackerAlerts(reading).length;
  $("trackerCard").dataset.k = onlineWithProblem ? "low" : tracker.state;
  setText("trackerWord", tracker.text);
  setText("trackerNote", tracker.detail || describeTrackerBattery(reading));
}

// ---------- Show a reading ----------
async function showReading(reading) {
  latestReading = reading;
  shownTrackerState = trackerStatus(reading)?.state;
  const current = isCurrent(reading);
  const speed = current ? (reading.speedMph ?? 0) : 0;
  const rpm = current ? (reading.rpm ?? 0) : 0;
  const moving = speed > 1;

  if ((reading.vin || "") !== shownVin) showIdentity(reading);
  countTo($("odo"), reading.odometerMiles, 0);
  setText("odoNote", reading.odometerIsEstimated ? " (est.)" : "");
  showFreshness();
  showMovement(moving, reading.speedMph);
  showHealth(reading, current);
  showFuel(reading);

  const valueOf = (metricName) => metricValue(metricName, reading);
  showTiles(valueOf);
  showGauge(speed, rpm);
  $("gauge").classList.toggle("pulse", moving);
  showStats(valueOf);
  addToSpeedHistory(reading);
  showTripOverview(reading);
  showOnMap(reading.latitude, reading.longitude);
}

// Which car this is. Only when the VIN changes.
function showIdentity(reading) {
  const { id, vin } = reading;
  shownVin = vin || "";
  setText("vin6", vin ? vin.slice(0, 6) : id.toUpperCase());
  if (!vin) {
    setText("make", "SAMMY");
    showName(id);
    return;
  }
  browserStorage.set("lastVin." + id, vin);
  CarScene.holdLoading();
  decodeVin(vin)
    .then((car) => {
      const switchedAway = shownVin !== vin || settings.vehicleId !== id;
      if (switchedAway) return;
      setText("make", car.make || "SAMMY");
      showName([car.model, car.body].filter(Boolean).join(" ") || id);
      return CarModel.ensure(vin, car);
    })
    .catch(() => {})
    .then(() => CarScene.releaseLoading());
}
function showName(name) {
  setText("title", name);
  setText("liveTitle", name);
}

function showMovement(moving, speedMph) {
  const hero = $("hero");
  hero.classList.toggle("moving", moving);
  hero.style.setProperty("--play", moving ? "running" : "paused");
  hero.style.setProperty("--flow", moving ? Math.max(0.45, 3.2 - speedMph / 28) + "s" : "3s");
  CarScene.drive(moving ? speedMph : 0);
}

// Fault codes and anything else that needs attention, in plain words. The tracker's own problems have their own card.
function showHealth(reading, current) {
  const alerts = findAlerts(reading).filter((alert) => !alert.isTracker);
  const count = alerts.length;
  $("alert").classList.toggle("bad", count > 0);
  if (count) {
    setText("alertText", alerts[0].title + (count > 1 ? ` +${count - 1} more` : ""));
    $("faultRows").innerHTML = alerts.map((alert) => alertRow(alert)).join("");
  } else {
    setText("alertText", current && reading.carLink !== false ? "No problems found" : "No problems at last reading");
    $("faultRows").innerHTML =
      `<div class="kv"><span>No fault codes, and every reading looks normal</span><b style="color:var(--ok)">OK</b></div>`;
  }
}

const isLowOnFuel = (reading) => reading.fuelPercent != null && reading.fuelPercent < LOW_FUEL_PERCENT;

function showFuel(reading) {
  const { fuelPercent } = reading;
  const low = isLowOnFuel(reading);
  $("fuelCard").classList.toggle("low", low);
  setText("fuelLabel", low ? "Low fuel" : "Fuel");
  setText("fuelPct", fuelPercent == null ? "—" : Math.round(fuelPercent) + "%");
  $("fuelBar").style.width = (fuelPercent ?? 0) + "%";
  setText("fuelAsOf", valueNote(reading, "fuelPercent"));
}

function addToSpeedHistory(reading) {
  if (speedHistory.at(-1)?.time === reading.time) return;
  speedHistory.push({ time: reading.time, speed: reading.speedMph ?? 0 });
  if (speedHistory.length > SPEEDS_KEPT) speedHistory.shift();
  drawSpeedHistory(speedHistory.map((point) => point.speed));
}

// The overview at the top of the Trip Data sheet.
function showTripOverview(reading) {
  const show = (id, field, text) => {
    setText(id, reading[field] == null ? "—" : text);
    setText(id + "At", valueNote(reading, field));
  };
  show("tFuel", "fuelPercent", Math.round(reading.fuelPercent) + "%");
  $("tFuel").classList.toggle("warn", isLowOnFuel(reading));
  show("tOdo", "odometerMiles", formatNumber(reading.odometerMiles, 0) + " mi");
  show("tBat", "batteryVolts", formatNumber(reading.batteryVolts, 1) + " V");
}

// A different vehicle was picked. Wipe the last one's details straight away, so none of them show while this one's first reading loads,
// or stay on screen for good when this one has no VIN or no readings yet.
function clearPage() {
  shownVin = null;
  setText("make", "SAMMY");
  showName(settings.vehicleId);
  setText("vin6", settings.vehicleId.toUpperCase());
  countTo($("odo"), null);
  setText("odoNote", "");
  setText("upd", "Loading…");
  setText("liveState", "—");
  $("dot").classList.remove("live");
  $("dot2").classList.remove("live");
  $("hero").classList.remove("moving");
  $("hero").style.setProperty("--play", "paused");
  CarScene.drive(0);
  $("alert").classList.remove("bad");
  setText("alertText", "Waiting for a reading");
  $("faultRows").innerHTML = "";
  $("fuelCard").classList.remove("low");
  setText("fuelLabel", "Fuel");
  setText("fuelPct", "—");
  $("fuelBar").style.width = "0%";
  $("trackerCard").hidden = true;
  for (const id of ["fuelAsOf", "tFuelAt", "tOdoAt", "tBatAt"]) setText(id, "");
  for (const id of ["tFuel", "tOdo", "tBat", "tWhen"]) setText(id, "—");
  $("tFuel").classList.remove("warn");
  $("tripRows").innerHTML = "";
  showTiles(() => null);
  showGauge(0, 0);
  $("gauge").classList.remove("pulse");
  showStats(() => null);
  drawSpeedHistory([]);
  clearMap();
}

// ---------- The latest trip ----------
function showTrip(trip) {
  if (!trip) {
    setText("tWhen", "No trips in the last 24 hours.");
    $("tripRows").innerHTML = "";
    return;
  }
  const minutes = trip.drivingMinutes;
  const day = new Date(trip.startTime).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  setText("tWhen", `${day}, ${timeOfDay(trip.startTime)} to ${timeOfDay(trip.endTime)}`);
  $("tripRows").innerHTML =
    detailRow("Distance Traveled", formatNumber(trip.distanceMiles, 1) + " mi") +
    detailRow("Driving Time", minutes >= 60 ? `${Math.floor(minutes / 60)}hr ${minutes % 60}min` : `${minutes} min`) +
    detailRow("Average Speed", formatNumber(trip.averageSpeedMph, 0) + " mph") +
    detailRow("Top Speed", trip.maxSpeedMph == null ? "—" : formatNumber(trip.maxSpeedMph, 0) + " mph") +
    detailRow("Fuel Used", trip.fuelUsedGallons == null ? "—" : formatNumber(trip.fuelUsedGallons, 2) + " gal") +
    detailRow("Average Consumption", trip.averageMpg == null ? "—" : formatNumber(trip.averageMpg, 1) + " mpg (US)");
}
export async function loadTrip() {
  const vehicleId = settings.vehicleId;
  const stillOpen = () => vehicleId === settings.vehicleId;
  try {
    const { trip } = await callApi(vehiclePath(vehicleId, "trips/latest"));
    if (stillOpen()) showTrip(trip);
  } catch (error) {
    if (error.status === 404 && stillOpen()) showTrip(null);
  }
}

// ---------- Asking the API ----------
let pollTimer;
let tripTimer;
let failuresInARow = 0;
let lastPollAt = 0;

function streamIsDelivering() {
  const polledRecently = Date.now() - lastPollAt < STREAMING_POLL_MS;
  return LiveUpdates.isOn && latestReading && trackerStatus(latestReading)?.state !== "checking" && polledRecently;
}

async function poll() {
  if (streamIsDelivering()) return;
  lastPollAt = Date.now();
  const vehicleId = settings.vehicleId;
  try {
    const reading = fillInLastKnown(await callApi(vehiclePath(vehicleId, "status")));
    if (vehicleId !== settings.vehicleId) return; // you picked another vehicle while this was on its way
    problem = "";
    failuresInARow = 0;
    if (!isOlder(reading, latestReading)) {
      // a live reading may have beaten this answer
      Fleet.readings[vehicleId] = reading;
      await showReading(reading);
    }
    drawOpenFleetPage();
    CarScene.dataIsReady();
  } catch (error) {
    CarScene.dataIsReady();
    if (vehicleId === settings.vehicleId) handlePollError(error);
  }
}

function handlePollError(error) {
  const { status } = error;
  if (status === 401 && session.ticket) {
    stopUpdating();
    session.dropTicket();
    problem = "This link has expired";
    showFreshness();
    showToast("Link expired. Ask Claude for a new one.");
  } else if (status === 401 || status === 503) {
    stopUpdating();
    Fleet.stop();
    LiveUpdates.stop();
    openSettings(Account.signedIn ? "Your sign-in ran out. Sign in again." : "Sign in to see your vehicles.");
  } else if (status === 403) {
    stopUpdating();
    openSettings("Your account can't see that vehicle. Pick one of yours.");
  } else {
    failuresInARow = status === 404 ? failuresInARow : failuresInARow + 1;
    if (status === 404) problem = "No readings from this vehicle yet";
    else if (failuresInARow >= FAILURES_BEFORE_SAYING_SO) problem = "Can't reach the API, retrying…";
    showFreshness();
    if (latestReading) showReading(latestReading); // keep "last seen" ticking
  }
}

// A reading for the open vehicle arrived over the live stream.
export function showLiveReading(reading) {
  problem = "";
  failuresInARow = 0;
  return showReading(reading);
}

export function stopUpdating() {
  clearInterval(pollTimer);
  clearInterval(tripTimer);
}

let startedVehicleId;
export function startUpdating() {
  stopUpdating();
  speedHistory = [];
  latestReading = null;
  problem = "";
  shownVin = null;
  const switchedVehicle = startedVehicleId && settings.vehicleId !== startedVehicleId;
  if (switchedVehicle) {
    CarScene.clearModel();
    CarModel.reset();
    $("credit").hidden = true;
    clearPage();
  }
  startedVehicleId = settings.vehicleId;
  poll();
  loadTrip();
  pollTimer = setInterval(poll, VEHICLE_POLL_MS);
  tripTimer = setInterval(loadTrip, TRIP_POLL_MS);
}

// Open one vehicle's own page. Picking a different one restarts the live readings for it.
export function openVehicle(vehicleId) {
  if (vehicleId !== settings.vehicleId) {
    rememberVehicle(vehicleId);
    startUpdating();
  }
  showPage("home");
}
