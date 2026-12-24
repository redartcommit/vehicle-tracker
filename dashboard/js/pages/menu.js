// The frame around the pages: the menu, the pop-up sheets and the Settings sheet.

import { VEHICLE_POLL_MS, rememberApiUrl, rememberVehicle, session, settings } from "../config.js";
import { CarScene } from "../drawing/car3d.js";
import { $ } from "../drawing/dom.js";
import { resizeMap } from "../drawing/vehicle_map.js";
import { callApi } from "../services/api.js";
import { Fleet } from "../services/fleet.js";
import { LiveUpdates } from "../services/live_updates.js";
import { Account } from "../services/sign_in.js";
import { Admin } from "./admin.js";
import { drawOpenFleetPage } from "./fleet.js";
import { frameEveryVehicle, resizeFleetMap } from "./overview.js";
import { loadTrip, startUpdating, stopUpdating } from "./vehicle.js";

// ---------- Pop-up sheets ----------

export function openSheet(sheetId) {
  document.querySelectorAll(".sheet").forEach((sheet) => sheet.classList.toggle("on", sheet.id === sheetId));
  $("scrim").classList.add("on");
}
export function closeSheets() {
  document.querySelectorAll(".sheet").forEach((sheet) => sheet.classList.remove("on"));
  $("scrim").classList.remove("on");
}
function openTripSheet() {
  loadTrip();
  openSheet("trip");
}
$("scrim").onclick = closeSheets;
document.querySelectorAll("[data-close]").forEach((button) => (button.onclick = closeSheets));

// ---------- Pages ----------

export function showPage(page) {
  $("phone").dataset.view = page; // the desktop layout reads this to decide which columns show
  document.querySelectorAll(".view").forEach((view) => view.classList.toggle("on", view.id === page));
  document.querySelectorAll("nav button[data-go]").forEach((button) => button.classList.toggle("on", button.dataset.go === page));
  if (page === "home") setTimeout(resizeMap, 50);
  if (page === "home" || page === "live") CarScene.paint();
  if (page === "fleet") frameEveryVehicle();
  if (page === "fuel") Fleet.loadTripsAndUsage().catch(() => {});
  if (page === "maint") Fleet.loadFaults().catch(() => {});
  if (page === "admin") Admin.load();
  drawOpenFleetPage();
}
window.addEventListener("resize", () => {
  resizeMap();
  resizeFleetMap();
});

// ---------- What each button opens ----------

document.querySelectorAll("nav button[data-go]").forEach((button) => (button.onclick = () => showPage(button.dataset.go)));
document.querySelectorAll("nav button[data-sheet]").forEach((button) => {
  button.onclick = button.dataset.sheet === "trip" ? openTripSheet : () => openSheet(button.dataset.sheet);
});
document.querySelectorAll("[data-more]").forEach((button) => {
  button.onclick = () => {
    const choice = button.dataset.more;
    closeSheets();
    if (choice === "trip") openTripSheet();
    else if (choice === "setup") openSettings();
    else showPage(choice);
  };
});
$("fuelCard").onclick = openTripSheet;
$("alert").onclick = () => openSheet("faults");
$("liveCard").onclick = () => showPage("live");
$("btnVehicles").onclick = () => showPage("fleet");

// The fleet pages and the Admin page show only for people who have them.
$("phone").classList.add("solo"); // until the API says otherwise
export function showMenuFor(fleet) {
  $("phone").classList.toggle("solo", !fleet.hasFleetPages);
  $("phone").classList.toggle("isadmin", fleet.isAdmin);
}

export function showStreamStatus() {
  const pollSeconds = VEHICLE_POLL_MS / 1000;
  let inMenu = "";
  let inSettings = "";
  if (Account.signedIn && LiveUpdates.isOn) {
    inMenu = "Live stream on";
    inSettings = "Live updates: streaming. New readings arrive the moment the car sends them.";
  } else if (Account.signedIn) {
    inMenu = session.ticket ? "" : `Checking every ${pollSeconds} seconds`;
    inSettings = `Live updates: checking every ${pollSeconds} seconds. The live stream connects by itself when it can.`;
  }
  $("navLive").textContent = inMenu;
  $("navLive").classList.toggle("on", LiveUpdates.isOn);
  $("liveNote").textContent = inSettings;
}

// ---------- Settings ----------

const SIGN_IN_WORKS_FROM = ["https://sammy-telematics.surge.sh", "http://localhost:8000"]; // the addresses Cognito and the API accept
const isWebAddress = (text) => /^https:\/\//.test(text);
const sayInSettings = (message) => ($("setupErr").textContent = message);

export function showAccount() {
  $("signedOut").hidden = Account.signedIn;
  $("signedIn").hidden = !Account.signedIn;
  $("who").textContent = Account.email || "your account";
  $("navWho").textContent = Account.signedIn ? Account.email : "";
}

// Fill the Vehicle list, and return the vehicles in it.
async function listVehicles(selectedId) {
  const { vehicles } = await callApi("/vehicles");
  const picker = $("inDev");
  picker.textContent = "";
  for (const { id, vin } of vehicles) {
    const option = new Option(vin ? `${id} · ${vin}` : id, id); // built with text, never HTML, since names come from the API
    option.selected = id === selectedId;
    picker.add(option);
  }
  if (!vehicles.length) picker.add(new Option("No vehicles yet", ""));
  return vehicles.map((vehicle) => vehicle.id);
}

export function openSettings(message) {
  $("inApi").value = settings.apiUrl;
  showAccount();
  openSheet("setup");
  const canSignInHere = SIGN_IN_WORKS_FROM.includes(location.origin) || Account.signedIn;
  sayInSettings(
    message || (canSignInHere ? "" : `Sign-in won't work from ${location.origin}. Open this page at http://localhost:8000 instead.`),
  );
  if (settings.apiUrl && Account.signedIn) listVehicles(settings.vehicleId).catch(() => {});
}
$("btnSetup").onclick = () => openSettings();
$("btnNavSetup").onclick = () => openSettings();

$("btnSignIn").onclick = () => {
  const apiUrl = $("inApi").value.trim();
  if (!isWebAddress(apiUrl)) return sayInSettings("Enter the API URL (https://…) first.");
  rememberApiUrl(apiUrl); // so the page knows where to ask when you come back
  Account.signIn().catch(() => sayInSettings("Couldn't start sign-in in this browser."));
};
$("btnSignOut").onclick = () => {
  stopUpdating();
  Fleet.stop();
  LiveUpdates.stop();
  Account.signOut();
};

function connectionProblem(error) {
  if (error.status === 401) return "Your sign-in ran out. Sign in again.";
  if (error.status) return "The API answered with an error (" + error.status + ").";
  return "Couldn't reach that API URL.";
}
$("btnSave").onclick = async () => {
  const apiUrl = $("inApi").value.trim();
  const pickedId = $("inDev").value;
  if (!isWebAddress(apiUrl) || !Account.signedIn) return sayInSettings("Enter the API URL (https://…), then sign in.");
  settings.apiUrl = apiUrl;
  session.dropTicket();
  try {
    const vehicleIds = await listVehicles(pickedId);
    if (!vehicleIds.length)
      return sayInSettings(
        Account.signedIn ? "Signed in, but no vehicles are assigned to your account yet." : "Connected, but there are no vehicles yet.",
      );
    const onlyId = vehicleIds.length === 1 ? vehicleIds[0] : "";
    const vehicleId = vehicleIds.includes(pickedId) ? pickedId : onlyId;
    if (!vehicleId) return sayInSettings("Connected. Pick a vehicle, then tap Connect again.");

    rememberApiUrl(apiUrl);
    rememberVehicle(vehicleId);
    closeSheets();
    startUpdating();
    Fleet.start().then(() => {
      if (!Fleet.hasFleetPages && $("phone").dataset.view === "fleet") showPage("home");
      LiveUpdates.start();
    });
  } catch (error) {
    sayInSettings(connectionProblem(error));
  }
};
