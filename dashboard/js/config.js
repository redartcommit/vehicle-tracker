// Settings kept in this browser, and the few values every part of the page shares.

// Small values kept in this browser, all under the "vt." prefix.
export const browserStorage = {
  get(key, fallback) {
    try {
      const saved = localStorage.getItem("vt." + key);
      return saved === null ? fallback : JSON.parse(saved);
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem("vt." + key, JSON.stringify(value));
    } catch {}
  },
};

// The tracker API. The address is public: what protects it is signing in.
const API_URL = "https://y6ds7de8bj.execute-api.us-east-1.amazonaws.com";
// Your sign-in is sent to this address, so a link may only name our own API. The tests use a pretend one on localhost.
const isOurApi = (address) => address.replace(/\/+$/, "") === API_URL || location.hostname === "localhost";

export const settings = {
  apiUrl: browserStorage.get("api", "") || API_URL,
  vehicleId: browserStorage.get("device", ""), // the vehicle that's open
};
export function rememberApiUrl(apiUrl) {
  settings.apiUrl = apiUrl;
  browserStorage.set("api", apiUrl);
}
export function rememberVehicle(vehicleId) {
  settings.vehicleId = vehicleId;
  browserStorage.set("device", vehicleId);
}
try {
  localStorage.removeItem("vt.key");
  localStorage.removeItem("vt.sketchfab");
} catch {} // older versions kept keys here; the page holds none now

// ---------- Opened from a link? ----------
// A link from Claude looks like  .../#api=<API URL>&v=<vehicle>&t=<ticket>.  The ticket is a short-lived pass for one vehicle.
// It rides after the # so it never reaches a server, it is wiped from the address bar right away, and it is kept only for this tab.
export const session = {
  ticket: "",
  dropTicket() {
    this.ticket = "";
    try {
      sessionStorage.removeItem("vt.ticket");
    } catch {}
  },
};
try {
  const link = new URLSearchParams(location.hash.slice(1));
  if (link.get("t") && link.get("v") && isOurApi(link.get("api") || "")) {
    sessionStorage.setItem("vt.ticket", link.get("t"));
    rememberApiUrl(link.get("api"));
    rememberVehicle(link.get("v"));
    window.history.replaceState(null, "", location.pathname + location.search);
  }
  session.ticket = sessionStorage.getItem("vt.ticket") || "";
} catch {}

// ---------- How often to ask the API ----------
export const VEHICLE_POLL_MS = 3000; // the open vehicle's status
export const TRIP_POLL_MS = 60000; // its latest trip
export const FLEET_POLL_MS = 10000; // every vehicle's status
export const STREAMING_POLL_MS = 30000; // while the live stream is on, only check in this often

// Where the live stream comes from: this account's AWS IoT address and the name of its gatekeeper. Public values, like the sign-in address.
export const IOT_HOST = "a10ma67nqqc61m-ats.iot.us-east-1.amazonaws.com";
export const LIVE_AUTHORIZER = "sammy-live";
