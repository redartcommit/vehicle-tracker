// The live stream: readings pushed from AWS IoT Core over one open connection, instead of asked for on a timer.
// The page connects with the same sign-in token the API takes. A gatekeeper on the AWS side checks it and allows
// listening only to your own vehicles (every vehicle for an admin). Asking the API stays as the fallback:
// if the stream drops, the page goes back to asking every few seconds until the stream returns.

import { session, IOT_HOST, LIVE_AUTH, cfg, POLL_MS } from "./config.js";
import { $ } from "./util.js";
import { Auth, randomText } from "./auth.js";
import { older, withKnown, showPushed } from "./vehicle.js";
import { Fleet, drawPages } from "./fleet.js";

export const Live = {
  client: null,
  up: false,
  wait: 0,
  timer: 0,
  async start() {
    this.stop();
    if (session.ticket || !window.mqtt) return; // a link's pass can't open the stream; that page keeps asking
    const token = await Auth.fresh().catch(() => "");
    if (!token) return;
    let client;
    try {
      client = this.client = mqtt.connect(`wss://${IOT_HOST}/mqtt?x-amz-customauthorizer-name=${LIVE_AUTH}`, {
        clientId: "web-" + randomText().slice(0, 16), // the gatekeeper only lets browsers connect under a web- name
        username: "dashboard",
        password: token, // the token rides as the password
        protocolVersion: 4,
        keepalive: 30,
        connectTimeout: 10000,
        reconnectPeriod: 0,
      }); // reconnecting is done below, with a fresh token
    } catch {
      return;
    } // this browser can't open the stream: asking on a timer carries on
    client.on("connect", () => {
      if (client !== this.client) return;
      this.up = true;
      this.wait = 0;
      this.listen();
      showLive();
    });
    client.on("message", (topic, payload) => {
      try {
        this.got(JSON.parse(payload.toString()));
      } catch {}
    });
    client.on("error", () => {});
    client.on("close", () => {
      // dropped, refused, or the hour-long session ended: try again, slower each time
      if (client !== this.client) return;
      this.client = null;
      this.up = false;
      client.end(true);
      showLive();
      this.wait = Math.min(60000, (this.wait || 2500) * 2);
      this.timer = setTimeout(() => this.start(), this.wait);
    });
  },
  // Ask for the vehicles you may hear: one topic per car, or everything at once for an admin.
  listen() {
    const topics = Fleet.admin
      ? ["live/#"]
      : Fleet.cars
          .map((car) => car.id)
          .filter((id) => /^[A-Za-z0-9_.-]{1,64}$/.test(id))
          .map((id) => "live/" + id);
    for (const topic of topics) this.client.subscribe(topic, { qos: 0 });
  },
  // A reading arrived. It has the same shape as the API's status answer, so it goes down the same path.
  got(s) {
    const before = s && Fleet.status[s.id];
    if (s?.tracker && !s.time) {
      if (!before) return;
      s = { ...before, tracker: s.tracker }; // not a reading: the tracker itself came online or dropped
    } else {
      if (!s || !s.id || !s.time || older(s, before)) return; // ignore a late, out-of-order one
      s = withKnown({ ...s, tracker: s.tracker || before?.tracker }); // a pushed reading doesn't repeat the tracker's status
    }
    Fleet.status[s.id] = s;
    if (s.id === cfg.device) showPushed(s);
    drawPages();
  },
  stop() {
    clearTimeout(this.timer);
    const client = this.client;
    this.client = null;
    this.up = false;
    this.wait = 0;
    if (client) client.end(true);
    showLive();
  },
};
function showLive() {
  const text = Live.up ? "Live stream on" : session.ticket ? "" : `Checking every ${POLL_MS / 1000} seconds`;
  $("navLive").textContent = Auth.signedIn ? text : "";
  $("navLive").classList.toggle("on", Live.up);
  $("liveNote").textContent = !Auth.signedIn
    ? ""
    : Live.up
      ? "Live updates: streaming. New readings arrive the moment the car sends them."
      : `Live updates: checking every ${POLL_MS / 1000} seconds. The live stream connects by itself when it can.`;
}
window.addEventListener("online", () => {
  if (!Live.up && Auth.signedIn && cfg.api) Live.start();
});
