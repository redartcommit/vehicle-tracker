// The frame around the pages: the menu, the pop-up sheets and the Settings sheet.

import { cfg, store, session } from "./config.js";
import { $ } from "./util.js";
import { Auth } from "./auth.js";
import { api } from "./api.js";
import { resizeMap, pollTrip, stop, start } from "./vehicle.js";
import { reframe, Fleet, drawPages, resizeFleetMap } from "./fleet.js";
import { Live } from "./live.js";
import { Admin } from "./admin.js";
import { Splash } from "./car3d.js";

// ---------- Sheets and navigation ----------

export function openSheet(id) {
  document.querySelectorAll(".sheet").forEach((s) => s.classList.toggle("on", s.id === id));
  $("scrim").classList.add("on");
}
export function closeSheets() {
  document.querySelectorAll(".sheet").forEach((s) => s.classList.remove("on"));
  $("scrim").classList.remove("on");
}
// Reload the page and come back to the screen you were on. Without the note, a fleet account would land on Fleet Overview.
export function reloadHere() {
  try {
    sessionStorage.setItem("vt.back", $("phone").dataset.view || "home");
  } catch {}
  location.reload();
}
export function go(view) {
  $("phone").dataset.view = view; // the desktop layout reads this to decide which columns show
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("on", v.id === view));
  document.querySelectorAll("nav button[data-go]").forEach((b) => b.classList.toggle("on", b.dataset.go === view));
  if (view === "home") setTimeout(resizeMap, 50);
  if (view === "home" || view === "live") Splash.paint();
  if (view === "fleet") reframe(); // frame every vehicle again each time the map is opened
  if (view === "fuel") Fleet.loadTrips().catch(() => {});
  if (view === "maint") Fleet.loadFaults().catch(() => {});
  if (view === "admin") Admin.load();
  drawPages();
}
$("scrim").onclick = closeSheets;
document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = closeSheets));
window.addEventListener("resize", () => {
  resizeMap();
  resizeFleetMap();
});
document.querySelectorAll("nav button[data-go], nav button[data-sheet]").forEach(
  (b) =>
    (b.onclick = () => {
      if (b.dataset.go) return go(b.dataset.go);
      if (b.dataset.sheet === "trip") pollTrip();
      openSheet(b.dataset.sheet);
    }),
);
document.querySelectorAll("[data-more]").forEach(
  (b) =>
    (b.onclick = () => {
      const k = b.dataset.more;
      closeSheets();
      if (k === "trip") {
        pollTrip();
        openSheet("trip");
      } else if (k === "setup") openSetup();
      else go(k);
    }),
);
$("fuelCard").onclick = () => {
  pollTrip();
  openSheet("trip");
};
$("alert").onclick = () => openSheet("faults");
$("liveCard").onclick = () => go("live");

// ---------- Setup ----------
async function loadVehicles(select) {
  // The API lists vehicles newest first, each as { id, createdAt, vin }. Older API versions sent plain IDs.
  const cars = (await api("/vehicles")).vehicles.map((v) => (typeof v === "string" ? { id: v } : v)),
    picker = $("inDev");
  picker.textContent = "";
  for (const car of cars) {
    // built with text, never HTML, since names come from the API
    const option = new Option(car.vin ? `${car.id} · ${car.vin}` : car.id, car.id);
    option.selected = car.id === select;
    picker.add(option);
  }
  if (!cars.length) picker.add(new Option("No vehicles yet", ""));
  return cars.map((car) => car.id);
}
export function showSignIn() {
  $("signedOut").hidden = Auth.signedIn;
  $("signedIn").hidden = !Auth.signedIn;
  $("who").textContent = Auth.email || "your account";
  $("navWho").textContent = Auth.signedIn ? Auth.email : "";
}
const SIGN_IN_FROM = ["https://sammy-telematics.surge.sh", "http://localhost:8000"]; // the addresses Cognito and the API accept
export function openSetup() {
  $("inApi").value = cfg.api;
  showSignIn();
  openSheet("setup");
  $("setupErr").textContent =
    SIGN_IN_FROM.includes(location.origin) || Auth.signedIn
      ? ""
      : `Sign-in won't work from ${location.origin}. Open this page at http://localhost:8000 instead.`;
  if (cfg.api && Auth.signedIn) loadVehicles(cfg.device).catch(() => {});
}
$("btnSetup").onclick = openSetup;
$("btnNavSetup").onclick = openSetup;
$("btnVehicles").onclick = () => go("fleet");
$("phone").classList.add("solo"); // until the API says otherwise
$("btnSignIn").onclick = () => {
  const api0 = $("inApi").value.trim();
  if (!/^https:\/\//.test(api0)) {
    $("setupErr").textContent = "Enter the API URL (https://…) first.";
    return;
  }
  cfg.api = api0;
  store.set("api", cfg.api); // remembered, so the page knows where to ask when you come back
  Auth.signIn().catch(() => {
    $("setupErr").textContent = "Couldn't start sign-in in this browser.";
  });
};
$("btnSignOut").onclick = () => {
  stop();
  Fleet.stop();
  Live.stop();
  Auth.signOut();
};
$("btnSave").onclick = async () => {
  const api0 = $("inApi").value.trim(),
    dev0 = $("inDev").value;
  if (!/^https:\/\//.test(api0) || !Auth.signedIn) {
    $("setupErr").textContent = "Enter the API URL (https://…), then sign in.";
    return;
  }
  cfg.api = api0;
  session.dropTicket();
  try {
    const list = await loadVehicles(dev0);
    if (!list.length) {
      $("setupErr").textContent = Auth.signedIn
        ? "Signed in, but no vehicles are assigned to your account yet."
        : "Connected, but there are no vehicles yet.";
      return;
    }
    // One vehicle: use it. Several: use the one picked, or ask.
    const pick = list.includes(dev0) ? dev0 : list.length === 1 ? list[0] : "";
    if (!pick) {
      $("setupErr").textContent = "Connected. Pick a vehicle, then tap Connect again.";
      return;
    }
    cfg.device = pick;
    store.set("api", cfg.api);
    store.set("device", cfg.device);
    closeSheets();
    start();
    Fleet.start().then(() => {
      if (!Fleet.hasFleet && $("phone").dataset.view === "fleet") go("home");
      Live.start();
    });
  } catch (e) {
    $("setupErr").textContent =
      e.status === 401
        ? "Your sign-in ran out. Sign in again."
        : e.status
          ? "The API answered with an error (" + e.status + ")."
          : "Couldn't reach that API URL.";
  }
};
