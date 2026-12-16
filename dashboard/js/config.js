// Settings and the few values every part of the page shares.

// Small values kept in this browser, all under the "vt." prefix.
export const store = {
  get(k, d) {
    try {
      const v = localStorage.getItem("vt." + k);
      return v === null ? d : JSON.parse(v);
    } catch {
      return d;
    }
  },
  set(k, v) {
    try {
      localStorage.setItem("vt." + k, JSON.stringify(v));
    } catch {}
  },
};

// Where the API is and which vehicle is open.
export const cfg = { api: store.get("api", ""), device: store.get("device", "") };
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
  if (link.get("t") && link.get("api") && link.get("v")) {
    sessionStorage.setItem("vt.ticket", link.get("t"));
    cfg.api = link.get("api");
    cfg.device = link.get("v");
    store.set("api", cfg.api);
    store.set("device", cfg.device);
    window.history.replaceState(null, "", location.pathname + location.search);
  }
  session.ticket = sessionStorage.getItem("vt.ticket") || "";
} catch {}

// ---------- Timing ----------
export const POLL_MS = 3000,
  TRIP_MS = 60000; // how often to ask for the open vehicle's status, and for its latest trip
export const FRESH_S = 90; // a reading newer than this counts as "now"
export const QUIET_MS = 30000; // while the live stream is up, only check in with the API this often

// Where the live stream comes from: this account's AWS IoT address and the name of its gatekeeper. Public values, like the sign-in address.
export const IOT_HOST = "a10ma67nqqc61m-ats.iot.us-east-1.amazonaws.com",
  LIVE_AUTH = "sammy-live";
