// Every vehicle you may see, with its latest reading. The pages draw from here.

import { FLEET_POLL_MS, STREAMING_POLL_MS, session, settings } from "../config.js";
import { isOlder } from "../logic/readings.js";
import { callApi, vehiclePath } from "./api.js";
import { fillInLastKnown } from "./last_known.js";
import { LiveUpdates } from "./live_updates.js";
import { Account } from "./sign_in.js";
import { decodeVin } from "./vin_decoder.js";

export const Fleet = {
  vehicles: [],
  isAdmin: false,
  failed: false,
  // Each of these is kept per vehicle ID.
  readings: {},
  cars: {}, // make, model and year, decoded from the VIN
  trips: {},
  usage: {},
  faults: {},
  timer: 0,
  refreshedAt: 0,
  onChange() {}, // the fleet pages redraw on this
  get hasFleetPages() {
    return !session.ticket && (this.isAdmin || this.vehicles.length > 1);
  }, // they're for admins and people with several vehicles

  async load() {
    // A link from Claude covers one vehicle, so the fleet is that vehicle. Signed in, the API lists the ones your account may see.
    this.vehicles = session.ticket ? [{ id: settings.vehicleId }] : (await callApi("/vehicles")).vehicles;
    this.isAdmin = session.ticket
      ? false
      : await callApi("/me").then(
          (me) => !!me.admin,
          () => false,
        );
    this.onLoad();
  },
  onLoad() {},
  async refresh() {
    this.refreshedAt = Date.now();
    await Promise.all(this.vehicles.map((vehicle) => this.refreshVehicle(vehicle)));
    this.onChange();
  },
  async refreshVehicle(vehicle) {
    const { id } = vehicle;
    try {
      const reading = fillInLastKnown(await callApi(vehiclePath(id, "status")));
      if (!isOlder(reading, this.readings[id])) this.readings[id] = reading;
    } catch (error) {
      if (error.status === 404) this.readings[id] = null; // registered, but no readings yet
    }
    const vin = this.readings[id]?.vin || vehicle.vin;
    if (vin && !this.cars[id]) {
      this.cars[id] = {};
      decodeVin(vin).then((car) => {
        this.cars[id] = car;
        this.onChange();
      });
    }
  },
  async start() {
    this.stop();
    this.failed = false;
    try {
      await this.load();
    } catch {
      this.failed = true;
      this.vehicles = settings.vehicleId ? [{ id: settings.vehicleId }] : [];
    }
    await this.refresh();
    this.timer = setInterval(() => {
      const checkedRecently = Date.now() - this.refreshedAt < STREAMING_POLL_MS * 2;
      if (LiveUpdates.isOn && checkedRecently) return;
      this.refresh().catch(() => {});
    }, FLEET_POLL_MS);
  },
  stop() {
    clearInterval(this.timer);
  },
  // Loaded only when their page is opened: a request or two per vehicle is fine for a small fleet.
  async loadTripsAndUsage() {
    await Promise.all(
      this.vehicles.flatMap(({ id }) => [
        callApi(vehiclePath(id, "trips/latest")).then(
          (answer) => {
            this.trips[id] = answer.trip;
          },
          (error) => {
            if (error.status === 404) this.trips[id] = null;
          },
        ),
        callApi(vehiclePath(id, "usage?days=7")).then(
          (answer) => {
            this.usage[id] = answer.usage;
          },
          () => {},
        ),
      ]),
    );
    this.onChange();
  },
  async loadFaults() {
    await Promise.all(
      this.vehicles.map(async ({ id }) => {
        try {
          this.faults[id] = (await callApi(vehiclePath(id, "faults?limit=20"))).faults;
        } catch {}
      }),
    );
    this.onChange();
  },
  // Say why there's nothing to show, so "no vehicles" never hides "not signed in".
  whyEmpty() {
    if (!session.ticket && !Account.signedIn) return "Sign in to see your vehicles. Open Settings to sign in.";
    if (this.failed) return "Couldn't load your vehicles. Check the API URL in Settings, then try again.";
    return "No vehicles are assigned to your account yet.";
  },
};
