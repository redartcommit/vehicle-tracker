// Where the page starts: connect the parts, finish a sign-in if one is in progress, then load your vehicles.

import { browserStorage, rememberVehicle, session, settings } from "./config.js";
import { CarScene } from "./drawing/car3d.js";
import { $, reloadOnThisScreen } from "./drawing/dom.js";
import { Admin } from "./pages/admin.js";
import { drawOpenFleetPage } from "./pages/fleet.js";
import { closeSheets, openSettings, openSheet, showAccount, showMenuFor, showPage, showStreamStatus } from "./pages/menu.js";
import { buildVehiclePage, openVehicle, showLiveReading, startUpdating } from "./pages/vehicle.js";
import { callApi } from "./services/api.js";
import { CarModel } from "./services/car_model.js";
import { Fleet } from "./services/fleet.js";
import { LiveUpdates } from "./services/live_updates.js";
import { Account } from "./services/sign_in.js";

const WIDE_SCREEN_PX = 1024;

// For the browser console and the tests: the page's main parts under one name, e.g. sammy.showPage("fleet")
window.sammy = {
  settings,
  session,
  Account,
  Admin,
  CarModel,
  CarScene,
  Fleet,
  LiveUpdates,
  closeSheets,
  openSettings,
  openSheet,
  openVehicle,
  reloadOnThisScreen,
  showPage,
  startUpdating,
};

// The services don't know about the pages. This is where news from one reaches the other.
Fleet.onLoad = () => showMenuFor(Fleet);
Fleet.onChange = drawOpenFleetPage;
LiveUpdates.onStatusChange = showStreamStatus;
LiveUpdates.onReading = (reading) => {
  if (reading.id === settings.vehicleId) showLiveReading(reading);
  drawOpenFleetPage();
};

// The car's own 3D model, if this browser already has it, so it's on the loading screen from the start.
function showRememberedCar() {
  const vin = browserStorage.get("lastVin." + settings.vehicleId, "");
  if (!vin || !browserStorage.get("model." + vin, null)) return;
  CarScene.holdLoading();
  CarModel.ensure(vin, browserStorage.get("car." + vin, {})).then(() => CarScene.releaseLoading());
}

// Just signed in: a link's ticket no longer applies, and the vehicle that was open may not be yours.
async function pickVehicleAfterSignIn() {
  session.dropTicket();
  try {
    const vehicleIds = (await callApi("/vehicles")).vehicles.map((vehicle) => vehicle.id);
    if (!vehicleIds.includes(settings.vehicleId)) rememberVehicle(vehicleIds[0] || "");
  } catch {}
}

// Reloading for another 3D model brings you back to the screen you were on. Otherwise a fleet on a wide screen opens on
// the overview, like a fleet manager's desk, and a phone, a single vehicle or a link opens on the vehicle.
function showFirstPage() {
  let pageBeforeReload = "";
  try {
    pageBeforeReload = sessionStorage.getItem("vt.back") || "";
    sessionStorage.removeItem("vt.back");
  } catch {}
  if (pageBeforeReload && $(pageBeforeReload)?.classList.contains("view")) showPage(pageBeforeReload);
  else if (Fleet.hasFleetPages && innerWidth >= WIDE_SCREEN_PX) showPage("fleet");
}

async function openDashboard() {
  let signInProblem = "";
  try {
    const justSignedIn = await Account.finishSignIn();
    if (justSignedIn) await pickVehicleAfterSignIn();
  } catch (error) {
    signInProblem = error.message;
  }
  showAccount();

  const mayAsk = settings.apiUrl && (session.ticket || Account.signedIn);
  if (!mayAsk) {
    CarScene.dataIsReady();
    openSettings(signInProblem);
    return;
  }
  if (settings.vehicleId) startUpdating();
  await Fleet.start();
  LiveUpdates.start(); // now that we know which vehicles are yours
  showFirstPage();
  if (settings.vehicleId) return;
  if (Fleet.vehicles.length) {
    rememberVehicle(Fleet.vehicles[0].id);
    startUpdating();
  } else {
    CarScene.dataIsReady();
    openSettings("Signed in, but no vehicles are assigned to your account yet.");
  }
}

buildVehiclePage();
showRememberedCar();
openDashboard();
