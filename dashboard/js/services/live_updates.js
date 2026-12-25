// The live stream: readings sent by AWS IoT Core over one open connection, instead of asked for on a timer.
// The page connects with the same sign-in token the API takes. A gatekeeper on the AWS side checks it and allows
// listening only to your own vehicles (every vehicle for an admin). Asking the API stays as the fallback:
// if the stream drops, the page goes back to asking every few seconds until the stream returns.

import { IOT_HOST, LIVE_AUTHORIZER, session, settings } from "../config.js";
import { isOlder } from "../logic/readings.js";
import { Fleet } from "./fleet.js";
import { fillInLastKnown } from "./last_known.js";
import { Account, randomText } from "./sign_in.js";

const FIRST_RETRY_MS = 5000;
const LONGEST_RETRY_MS = 60000;
const SAFE_VEHICLE_ID = /^[A-Za-z0-9_.-]{1,64}$/;

export const LiveUpdates = {
  isOn: false,
  client: null,
  retryMs: 0,
  retryTimer: 0,
  onReading() {}, // the pages show it
  onStatusChange() {}, // the menu says whether the stream is on

  async start() {
    this.disconnect();
    if (session.ticket || !window.mqtt) return; // a link's ticket can't open the stream; that page keeps asking
    const token = await Account.accessToken().catch(() => "");
    if (!token) return;
    let client;
    try {
      client = this.client = mqtt.connect(`wss://${IOT_HOST}/mqtt?x-amz-customauthorizer-name=${LIVE_AUTHORIZER}`, {
        clientId: "web-" + randomText().slice(0, 16), // the gatekeeper only lets browsers connect under a web- name
        username: "dashboard",
        password: token,
        protocolVersion: 4,
        keepalive: 30,
        connectTimeout: 10000,
        reconnectPeriod: 0, // reconnecting is done below, with a fresh token
      });
    } catch {
      return; // this browser can't open the stream: asking on a timer carries on
    }
    client.on("connect", () => {
      if (client !== this.client) return;
      this.isOn = true;
      this.retryMs = 0;
      this.subscribe();
      this.onStatusChange();
    });
    client.on("message", (topic, payload) => {
      try {
        this.receive(JSON.parse(payload.toString()));
      } catch {}
    });
    client.on("error", () => {});
    client.on("close", () => {
      // dropped, refused, or the hour-long session ended: try again, slower each time
      if (client !== this.client) return;
      this.client = null;
      this.isOn = false;
      client.end(true);
      this.onStatusChange();
      this.retryMs = this.retryMs ? Math.min(LONGEST_RETRY_MS, this.retryMs * 2) : FIRST_RETRY_MS;
      this.retryTimer = setTimeout(() => this.start(), this.retryMs);
    });
  },
  // One topic per vehicle you may hear, or everything at once for an admin.
  subscribe() {
    const vehicleIds = Fleet.vehicles.map((vehicle) => vehicle.id).filter((id) => SAFE_VEHICLE_ID.test(id));
    const topics = Fleet.isAdmin ? ["live/#"] : vehicleIds.map((id) => "live/" + id);
    for (const topic of topics) this.client.subscribe(topic, { qos: 0 });
  },
  // A message is either a reading, in the same shape as the API's status answer, or only the tracker's own status.
  receive(message) {
    const previous = message && Fleet.readings[message.id];
    const isTrackerStatus = message?.tracker && !message.time;
    let reading;
    if (isTrackerStatus) {
      if (!previous) return;
      reading = { ...previous, tracker: message.tracker };
    } else {
      if (!message || !message.id || !message.time || isOlder(message, previous)) return;
      const tracker = message.tracker || previous?.tracker || undefined; // a live reading doesn't repeat it, but does prove there is one
      reading = fillInLastKnown({ ...message, tracker });
    }
    Fleet.readings[reading.id] = reading;
    this.onReading(reading);
  },
  stop() {
    this.retryMs = 0;
    this.disconnect();
  },
  disconnect() {
    clearTimeout(this.retryTimer);
    const client = this.client;
    this.client = null;
    this.isOn = false;
    if (client) client.end(true);
    this.onStatusChange();
  },
};
window.addEventListener("online", () => {
  if (!LiveUpdates.isOn && Account.signedIn && settings.apiUrl) LiveUpdates.start();
});
