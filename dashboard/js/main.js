// Where the page starts: build the fixed parts, finish a sign-in if one is in progress, then load your vehicles.

import { cfg, session, store } from "./config.js";
import { $ } from "./util.js";
import { Auth } from "./auth.js";
import { api } from "./api.js";
import { start, buildRoad, buildTiles, buildGauge, buildStats, showCar } from "./vehicle.js";
import { Fleet, openVehicle } from "./fleet.js";
import { Live } from "./live.js";
import { Admin } from "./admin.js";
import { go, openSheet, closeSheets, openSetup, reloadHere, showSignIn } from "./shell.js";
import { CarModel } from "./models.js";
import { Splash } from "./car3d.js";

// For the browser console and the tests: the page's main parts under one name, e.g. sammy.go("fleet")
window.sammy = {
  cfg,
  session,
  Auth,
  Fleet,
  Live,
  Admin,
  Splash,
  CarModel,
  go,
  openSheet,
  closeSheets,
  openSetup,
  openVehicle,
  reloadHere,
  start,
};

// Build the parts of the vehicle page that never change, then start.
buildRoad();
buildTiles();
buildGauge();
buildStats();
showCar();
const lastVin = store.get("lastVin." + cfg.device, "");
if (lastVin && store.get("model." + lastVin, null)) {
  Splash.wait();
  CarModel.ensure(lastVin, store.get("car." + lastVin, {})).then(() => Splash.done());
}
(async () => {
  let cameBack = false,
    problem = "";
  try {
    cameBack = await Auth.finishSignIn();
  } catch (e) {
    problem = e.message;
  }
  if (cameBack) {
    // just signed in: a link's ticket no longer applies, and pick a car if there's only one
    session.dropTicket();
    try {
      const cars = (await api("/vehicles")).vehicles.map((v) => v.id);
      if (!cars.includes(cfg.device)) {
        cfg.device = cars[0] || "";
        store.set("device", cfg.device);
      }
    } catch {}
  }
  showSignIn();
  if (cfg.api && (session.ticket || Auth.signedIn)) {
    if (cfg.device) start();
    await Fleet.start();
    Live.start(); // open the live stream now that we know which vehicles are yours
    // A fleet on a wide screen opens on the overview, like a fleet manager's desk. A phone, a single car, or a link to one car opens on the car.
    // After "Flip the car around" or "Try another model" reloads the page, you come back to the screen you were on instead.
    let back = "";
    try {
      back = sessionStorage.getItem("vt.back") || "";
      sessionStorage.removeItem("vt.back");
    } catch {}
    if (back && $(back)?.classList.contains("view")) go(back);
    else if (Fleet.hasFleet && innerWidth >= 1024) go("fleet");
    if (!cfg.device && Fleet.cars.length) {
      cfg.device = Fleet.cars[0].id;
      store.set("device", cfg.device);
      start();
    } else if (!cfg.device) {
      Splash.ready();
      openSetup();
      $("setupErr").textContent = "Signed in, but no vehicles are assigned to your account yet.";
    }
  } else {
    Splash.ready();
    openSetup();
    if (problem) $("setupErr").textContent = problem;
  }
})();
