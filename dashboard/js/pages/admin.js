// The Admin page: invite people, register vehicles, set owners and mileage, and assign trackers.
// Each action is one call to the admin API, which checks again that you're an admin. This page only asks; it decides nothing.

import { settings } from "../config.js";
import { CarScene } from "../drawing/car3d.js";
import { emptyMessage, pill } from "../drawing/cards.js";
import { $, escapeHtml } from "../drawing/dom.js";
import { formatNumber, plural, shortTime } from "../logic/format.js";
import { reportsOdometer } from "../logic/readings.js";
import { describeTrackerBattery, trackerStatus } from "../logic/tracker_status.js";
import { callApi } from "../services/api.js";
import { Fleet } from "../services/fleet.js";

const card = (title, subtitle, body, attributes = "") =>
  `<div class="vcard"${attributes}><div class="row"><h3 class="grow">${title}<small>${subtitle}</small></h3></div>${body}</div>`;
const CARD_TITLES = {
  people: ["People", "Who can sign in"],
  vehicles: ["Vehicles", "Each has one owner and one tracker"],
  trackers: ["Trackers", "The boards, and the car each one is in"],
};
const option = (value, text, isSelected) => `<option value="${escapeHtml(value)}" ${isSelected ? "selected" : ""}>${text}</option>`;

// Gray bars that stand in for the rows the first time the page loads.
function skeletonHtml() {
  const row = (width) =>
    `<div class="prow"><span class="grow"><i class="bone" style="width:${width}%"></i><i class="bone thin" style="width:${Math.round(width * 0.7)}%"></i></span><i class="bone pillbone"></i></div>`;
  const box = `<i class="bone box"></i>`;
  const firstBox = `<i class="bone box" style="margin-top:2px"></i>`;
  const busy = ` aria-busy="true"`;
  return (
    card(...CARD_TITLES.people, row(58) + row(46) + row(52) + box, busy) +
    card(...CARD_TITLES.vehicles, firstBox + row(40) + box, busy) +
    card(...CARD_TITLES.trackers, row(34) + row(30), busy)
  );
}

function failureText(error) {
  if (typeof error.detail === "string") return error.detail[0].toUpperCase() + error.detail.slice(1) + ".";
  return error.status === 403 ? "Admins only." : "That didn't go through. Check the values and try again.";
}

const saveVehicle = (vehicleId, changes) => callApi("/admin/vehicles/" + encodeURIComponent(vehicleId), { method: "PUT", body: changes });

export const Admin = {
  data: null, // the API's last answer: { people, vehicles, trackers }
  problem: "",
  outcome: null, // how the last action went: { form, ok, text }, shown under the form it came from
  pickedVehicleId: "", // the vehicle open in the Vehicles card
  isAdding: false, // is the Add form showing instead?
  requestsRunning: 0,
  stopSmallCar: null,

  // The page takes a couple of seconds to answer. The first time, gray bars stand in for the rows. After that, what you saw last time
  // shows at once and is brought up to date behind the scenes. Either way the small car turns in the corner until the answer is in.
  async load(alwaysRedraw = false) {
    const previous = this.data;
    this.problem = "";
    this.showLoading(+1, previous ? "Updating" : "Loading");
    if (!previous) this.draw();
    try {
      this.data = await callApi("/admin/overview");
    } catch (error) {
      if (!previous)
        this.problem =
          error.status === 403
            ? "This page is for admins."
            : "Couldn't load the admin console. Check that the API is deployed, then open this page again.";
    }
    this.showLoading(-1);
    const isTyping = previous && (this.isAdding || $("adminBody").contains(document.activeElement)); // don't redraw a form out from under your hands
    const isUnchanged = previous && JSON.stringify(previous) === JSON.stringify(this.data);
    if (alwaysRedraw || (!isTyping && !isUnchanged)) this.draw();
  },
  showLoading(change, text) {
    this.requestsRunning = Math.max(0, this.requestsRunning + change);
    if (text) $("adminLoadText").textContent = text;
    $("adminLoad").hidden = !this.requestsRunning;
    if (this.requestsRunning && !this.stopSmallCar) this.stopSmallCar = CarScene.showSmallCar($("adminCar"));
    if (!this.requestsRunning && this.stopSmallCar) {
      this.stopSmallCar();
      this.stopSmallCar = null;
    }
  },

  // ---------- Drawing ----------

  draw() {
    if (!this.data) {
      $("adminBody").innerHTML = this.problem ? emptyMessage(this.problem) : skeletonHtml();
      return;
    }
    const { vehicles } = this.data;
    const isListed = (vehicleId) => vehicles.some((vehicle) => vehicle.id === vehicleId);
    if (!isListed(this.pickedVehicleId)) this.pickedVehicleId = isListed(settings.vehicleId) ? settings.vehicleId : vehicles[0]?.id || "";

    $("adminBody").innerHTML = `
      ${card(...CARD_TITLES.people, this.peopleHtml())}
      ${card(...CARD_TITLES.vehicles, this.isAdding ? this.addVehicleHtml() : this.findVehicleHtml() + this.editVehicleHtml())}
      ${card(...CARD_TITLES.trackers, this.trackersHtml())}`;
  },
  outcomeHtml(form) {
    if (this.outcome?.form !== form) return "";
    return `<div class="said ${this.outcome.ok ? "" : "bad"}">${escapeHtml(this.outcome.text)}</div>`;
  },
  emailOf(userId) {
    return this.data.people.find((person) => person.userId === userId)?.email || "";
  },

  peopleHtml() {
    const { people, vehicles } = this.data;
    const statusOf = (person) => {
      if (person.status === "FORCE_CHANGE_PASSWORD") return "Invited, hasn't signed in yet";
      return person.enabled === false ? "Disabled" : "Active";
    };
    const rows = people.map((person) => {
      const owned = vehicles.filter((vehicle) => vehicle.ownerId === person.userId).map((vehicle) => vehicle.id);
      return `<div class="prow"><span class="grow"><b>${escapeHtml(person.email)}</b><small>${statusOf(person)} · ${owned.length ? "Owns " + escapeHtml(owned.join(", ")) : "No vehicles"}</small></span>
        ${person.admin ? pill("Admin") : pill("Owner", "dim")}</div>`;
    });
    return `${rows.join("") || `<p class="note">Nobody yet.</p>`}
        <form data-form="invite"><h4>Invite someone</h4>
          <label>Email</label><input name="email" type="email" required placeholder="driver@example.com" autocomplete="off" spellcheck="false">
          <label class="check"><input name="admin" type="checkbox"> Admin: sees every vehicle and can use this page</label>
          <button class="primary">Send invite</button>${this.outcomeHtml("invite")}
          <p class="note">They get an email with a temporary password and choose their own when they first sign in.</p></form>`;
  },

  ownerAndTrackerHtml(ownerId, trackerId) {
    const owners = this.data.people.map((person) => option(person.userId, escapeHtml(person.email), person.userId === ownerId));
    const trackers = this.data.trackers.map(({ id, vehicleId }) => {
      const wouldMove = vehicleId && id !== trackerId ? ` (moves from ${escapeHtml(vehicleId)})` : "";
      return option(id, escapeHtml(id) + wouldMove, id === trackerId);
    });
    const noTracker = trackerId ? "" : `<option value="">No tracker</option>`;
    return `<div class="two"><div><label>Owner</label><select name="owner"><option value="">No owner (admins only)</option>${owners.join("")}</select></div>
          <div><label>Tracker</label><select name="tracker">${noTracker}${trackers.join("")}</select></div></div>`;
  },
  mileageHtml(vehicle) {
    const reading = Fleet.readings[vehicle?.id];
    if (reportsOdometer(reading)) return `<p class="note">Mileage: ${formatNumber(reading.odometerMiles)} mi, reported by the car.</p>`;
    const note =
      vehicle?.mileage == null
        ? "Only needed if the car doesn't report its own. The tracker adds the miles it drives from here."
        : `${formatNumber(vehicle.mileage)} mi as of ${shortTime(vehicle.mileageAt)}. The tracker adds the miles it drives from there.`;
    return `<label>Current mileage</label><input name="mileage" type="number" min="0" max="599999.9" step="0.1" placeholder="From the dash" autocomplete="off">
        <p class="note">${note}</p>`;
  },
  findVehicleHtml() {
    return `<div class="findrow"><div class="finder" id="carFinder"><input id="carSearch" type="search" placeholder="Search ${plural(this.data.vehicles.length, "vehicle")}" autocomplete="off" spellcheck="false" aria-label="Search vehicles by name, VIN or owner">
          <div class="results" id="carResults"></div></div><button type="button" class="ghost addbtn" data-act="add">+ Add</button></div>${this.outcomeHtml("newcar")}`;
  },
  editVehicleHtml() {
    const vehicle = this.data.vehicles.find(({ id }) => id === this.pickedVehicleId);
    if (!vehicle) return `<p class="note">No vehicles yet. Add the first one.</p>`;
    const { id, vin, ownerId, deviceId } = vehicle;
    return `<form class="carform" data-form="car" data-id="${escapeHtml(id)}" data-owner="${escapeHtml(ownerId || "")}" data-tracker="${escapeHtml(deviceId || "")}">
        <b>${escapeHtml(id)}</b><small>${vin ? "VIN " + escapeHtml(vin) : "VIN not known yet: it's learned from the tracker's first reading"}</small>
        ${this.ownerAndTrackerHtml(ownerId, deviceId)}
        ${this.mileageHtml(vehicle)}
        <button class="ghost">Save changes</button>${this.outcomeHtml("car:" + id)}</form>`;
  },
  addVehicleHtml() {
    return `<form data-form="newcar" class="mini"><h4>Add a vehicle</h4>
          <label>Name</label><input name="id" required pattern="[A-Za-z0-9_.\\-]{1,64}" placeholder="drivers-car" autocomplete="off" spellcheck="false" title="Letters, numbers, dots, dashes and underscores">
          ${this.ownerAndTrackerHtml("", "")}
          ${this.mileageHtml(null)}
          <div class="two"><button class="primary">Add vehicle</button><button type="button" class="ghost" data-act="cancel">Cancel</button></div>${this.outcomeHtml("newcar")}</form>`;
  },

  trackersHtml() {
    // "Online · Battery 4.0 V, good", from the readings of the vehicle it's in.
    const statusLine = (vehicleId) => {
      const reading = Fleet.readings[vehicleId];
      const status = trackerStatus(reading);
      return status ? `<small>${[status.text, describeTrackerBattery(reading)].filter(Boolean).map(escapeHtml).join(" · ")}</small>` : "";
    };
    const rows = this.data.trackers.map(
      ({ id, vin, vehicleId }) =>
        `<div class="prow"><span class="grow"><b>${escapeHtml(id)}</b><small>${vin ? "Last reported VIN " + escapeHtml(vin) : "Hasn't reported a VIN"}</small>${statusLine(vehicleId)}</span>
        ${vehicleId ? pill("In " + escapeHtml(vehicleId)) : pill("Not in a vehicle", "dim")}</div>`,
    );
    return `${rows.join("") || `<p class="note">No trackers yet.</p>`}
        <p class="note" style="padding:10px 0 12px">A new tracker is provisioned with scripts/provision_device.py, because that makes the certificate flashed onto the board. It shows up here afterward.</p>`;
  },

  // The matches under the search box. Drawn on their own, so typing never loses its place.
  drawSearchResults() {
    const resultsList = $("carResults");
    if (!resultsList) return;
    const searchText = $("carSearch").value.trim().toLowerCase();
    const matches = this.data.vehicles.filter(({ id, vin, ownerId, deviceId }) =>
      `${id} ${vin || ""} ${this.emailOf(ownerId)} ${deviceId || ""}`.toLowerCase().includes(searchText),
    );
    resultsList.innerHTML =
      matches
        .map(
          ({ id, ownerId, deviceId }) =>
            `<button type="button" data-pick="${escapeHtml(id)}" class="${id === this.pickedVehicleId ? "on" : ""}"><b>${escapeHtml(id)}</b>
      <small>${escapeHtml(this.emailOf(ownerId) || "No owner")} · ${deviceId ? "Tracker " + escapeHtml(deviceId) : "No tracker"}</small></button>`,
        )
        .join("") || `<p class="note">No vehicle matches.</p>`;
  },
  pickVehicle(vehicleId) {
    this.pickedVehicleId = vehicleId;
    this.outcome = null;
    this.draw();
  },

  // ---------- Actions ----------

  // Run one action, say how it went under the form it came from, then show the fresh state.
  async run(form, successText, action) {
    try {
      await action();
      this.outcome = { form, ok: true, text: successText };
    } catch (error) {
      this.outcome = { form, ok: false, text: failureText(error) };
    }
    await this.load(true);
    Fleet.load()
      .then(() => Fleet.refresh())
      .catch(() => {}); // a new vehicle or tracker should show on the fleet pages too
  },
  invitePerson({ email, admin }) {
    return this.run("invite", `Invite sent to ${email}.`, () =>
      callApi("/admin/people", { method: "POST", body: { email, admin: !!admin } }),
    );
  },
  addVehicle({ id, owner, tracker, mileage }) {
    const changes = {};
    if (owner) changes.owner_id = owner;
    if (tracker) changes.device_id = tracker;
    if (mileage) changes.mileage = Number(mileage);
    return this.run("newcar", `Added ${id}.`, async () => {
      await saveVehicle(id, changes);
      this.pickedVehicleId = id;
      this.isAdding = false;
    });
  },
  editVehicle({ owner, tracker, mileage }, before) {
    const changes = {}; // only what changed. An emptied owner goes as null, which takes the owner away
    if (owner !== before.owner) changes.owner_id = owner || null;
    if (tracker && tracker !== before.tracker) changes.device_id = tracker;
    if (mileage) changes.mileage = Number(mileage);
    const form = "car:" + before.id;
    if (!Object.keys(changes).length) {
      this.outcome = { form, ok: true, text: "Nothing to change." };
      return this.draw();
    }
    return this.run(form, "Saved.", () => saveVehicle(before.id, changes));
  },
  submit(form) {
    const values = Object.fromEntries(new FormData(form));
    if (form.dataset.form === "invite") return this.invitePerson(values);
    if (form.dataset.form === "newcar") return this.addVehicle(values);
    return this.editVehicle(values, form.dataset);
  },
};

const page = $("adminBody");
page.addEventListener("submit", (event) => {
  event.preventDefault();
  event.target.querySelector("button").disabled = true;
  Admin.submit(event.target);
});
page.addEventListener("click", (event) => {
  const button = event.target.closest("[data-act]");
  if (!button) return;
  Admin.isAdding = button.dataset.act === "add";
  Admin.outcome = null;
  Admin.draw();
  if (Admin.isAdding) page.querySelector('form[data-form="newcar"] input').focus();
});

// The search box: matches show while it has focus. Picking one uses pointerdown, which fires before the box loses focus.
const isSearchBox = (event) => event.target.id === "carSearch";
page.addEventListener("focusin", (event) => {
  if (!isSearchBox(event)) return;
  Admin.drawSearchResults();
  $("carFinder").classList.add("open");
});
page.addEventListener("focusout", (event) => {
  if (isSearchBox(event)) $("carFinder").classList.remove("open");
});
page.addEventListener("input", (event) => {
  if (isSearchBox(event)) Admin.drawSearchResults();
});
page.addEventListener("pointerdown", (event) => {
  const match = event.target.closest("[data-pick]");
  if (match) Admin.pickVehicle(match.dataset.pick);
});
page.addEventListener("keydown", (event) => {
  if (!isSearchBox(event) || event.key !== "Enter") return;
  event.preventDefault();
  const firstMatch = $("carResults").querySelector("[data-pick]");
  if (firstMatch) Admin.pickVehicle(firstMatch.dataset.pick);
});
