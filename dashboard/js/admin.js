// The Admin page: invite people, register vehicles, set owners and assign trackers.
// Each action is one call to the admin API, which checks again that you're an admin. This page only asks; it decides nothing.

import { trackerOf, trackerBattery } from "./tracker.js";
import { cfg } from "./config.js";
import { esc, $ } from "./util.js";
import { api } from "./api.js";
import { Fleet, plural } from "./fleet.js";
import { Splash } from "./car3d.js";

// "Online · Battery 4.0 V, good", from the readings of the car it's in.
function trackerLine(t) {
  const s = Fleet.status[t.vehicleId],
    now = trackerOf(s);
  return now ? `<small>${[now.word, trackerBattery(s)].filter(Boolean).map(esc).join(" · ")}</small>` : "";
}

export const Admin = {
  data: null,
  problem: "",
  said: null, // said: the result of the last action, shown under the form it came from
  picked: "",
  adding: false, // the vehicle open in the Vehicles card, and whether its Add form is showing
  loading: 0,
  stopCar: null,
  // The page takes a couple of seconds to answer. The first time, gray bars stand in for the rows. After that, what you saw last time
  // shows at once and is brought up to date behind the scenes. Either way the small car turns in the corner until the answer is in.
  async load(redraw = false) {
    // redraw: always draw the answer, e.g. to show how an action went
    const had = this.data;
    this.problem = "";
    this.busy(true, had ? "Updating" : "Loading");
    if (!had) this.draw();
    try {
      this.data = await api("/admin/overview");
    } catch (e) {
      if (!had)
        this.problem =
          e.status === 403
            ? "This page is for admins."
            : "Couldn't load the admin console. Check that the API is deployed, then open this page again.";
    }
    this.busy(false);
    const typing = had && (this.adding || $("adminBody").contains(document.activeElement)); // don't redraw a form out from under your hands
    if (redraw || (!typing && !(had && JSON.stringify(had) === JSON.stringify(this.data)))) this.draw();
  },
  busy(on, text) {
    this.loading = Math.max(0, this.loading + (on ? 1 : -1));
    if (text) $("adminLoadText").textContent = text;
    $("adminLoad").hidden = !this.loading;
    if (this.loading && !this.stopCar) this.stopCar = Splash.mini($("adminCar"));
    if (!this.loading && this.stopCar) {
      this.stopCar();
      this.stopCar = null;
    }
  },
  skeleton() {
    const row = (w) =>
      `<div class="prow"><span class="grow"><i class="bone" style="width:${w}%"></i><i class="bone thin" style="width:${Math.round(w * 0.7)}%"></i></span><i class="bone pillbone"></i></div>`;
    const card = (title, sub, body) =>
      `<div class="vcard" aria-busy="true"><div class="row"><h3 class="grow">${title}<small>${sub}</small></h3></div>${body}</div>`;
    return (
      card("People", "Who can sign in", row(58) + row(46) + row(52) + `<i class="bone box"></i>`) +
      card(
        "Vehicles",
        "Each has one owner and one tracker",
        `<i class="bone box" style="margin-top:2px"></i>` + row(40) + `<i class="bone box"></i>`,
      ) +
      card("Trackers", "The boards, and the car each one is in", row(34) + row(30))
    );
  },
  draw() {
    const d = this.data;
    if (!d) {
      $("adminBody").innerHTML = this.problem ? `<div class="empty">${this.problem}</div>` : this.skeleton();
      return;
    }
    const said = (key) =>
      this.said && this.said.key === key ? `<div class="said ${this.said.ok ? "" : "bad"}">${esc(this.said.text)}</div>` : "";
    const ownerOptions = (chosen) =>
      `<option value="">No owner (admins only)</option>` +
      d.people.map((p) => `<option value="${esc(p.userId)}" ${p.userId === chosen ? "selected" : ""}>${esc(p.email)}</option>`).join("");
    const trackerOptions = (chosen) =>
      (chosen ? "" : `<option value="">No tracker</option>`) +
      d.trackers
        .map(
          (t) =>
            `<option value="${esc(t.id)}" ${t.id === chosen ? "selected" : ""}>${esc(t.id)}${t.vehicleId && t.id !== chosen ? ` (moves from ${esc(t.vehicleId)})` : ""}</option>`,
        )
        .join("");

    const people = d.people
      .map((p) => {
        const cars = d.vehicles.filter((v) => v.ownerId === p.userId).map((v) => v.id);
        const state = p.status === "FORCE_CHANGE_PASSWORD" ? "Invited, hasn't signed in yet" : p.enabled === false ? "Disabled" : "Active";
        return `<div class="prow"><span class="grow"><b>${esc(p.email)}</b><small>${state} · ${cars.length ? "Owns " + esc(cars.join(", ")) : "No vehicles"}</small></span>
        <span class="pill ${p.admin ? "" : "dim"}">${p.admin ? "Admin" : "Owner"}</span></div>`;
      })
      .join("");
    // Vehicles: one at a time. Search to find it, pick it, change it. Adding is a small form behind the Add button.
    if (!d.vehicles.some((v) => v.id === this.picked))
      this.picked = (d.vehicles.find((v) => v.id === cfg.device) || d.vehicles[0] || {}).id || "";
    const v = d.vehicles.find((v) => v.id === this.picked);
    const editCar = !v
      ? `<p class="note">No vehicles yet. Add the first one.</p>`
      : `<form class="carform" data-form="car" data-id="${esc(v.id)}" data-owner="${esc(v.ownerId || "")}" data-tracker="${esc(v.deviceId || "")}">
        <b>${esc(v.id)}</b><small>${v.vin ? "VIN " + esc(v.vin) : "VIN not known yet: it's learned from the tracker's first reading"}</small>
        <div class="two"><div><label>Owner</label><select name="owner">${ownerOptions(v.ownerId)}</select></div>
          <div><label>Tracker</label><select name="tracker">${trackerOptions(v.deviceId)}</select></div></div>
        <button class="ghost">Save changes</button>${said("car:" + v.id)}</form>`;
    const addCar = `<form data-form="newcar" class="mini"><h4>Add a vehicle</h4>
          <label>Name</label><input name="id" required pattern="[A-Za-z0-9_.\\-]{1,64}" placeholder="drivers-car" autocomplete="off" spellcheck="false" title="Letters, numbers, dots, dashes and underscores">
          <div class="two"><div><label>Owner</label><select name="owner">${ownerOptions("")}</select></div>
            <div><label>Tracker</label><select name="tracker">${trackerOptions("")}</select></div></div>
          <div class="two"><button class="primary">Add vehicle</button><button type="button" class="ghost" data-act="cancel">Cancel</button></div>${said("newcar")}</form>`;
    const cars = this.adding
      ? addCar
      : `<div class="findrow"><div class="finder" id="carFinder"><input id="carSearch" type="search" placeholder="Search ${plural(d.vehicles.length, "vehicle")}" autocomplete="off" spellcheck="false" aria-label="Search vehicles by name, VIN or owner">
          <div class="results" id="carResults"></div></div><button type="button" class="ghost addbtn" data-act="add">+ Add</button></div>${said("newcar")}${editCar}`;
    const trackers = d.trackers
      .map(
        (
          t,
        ) => `<div class="prow"><span class="grow"><b>${esc(t.id)}</b><small>${t.vin ? "Last reported VIN " + esc(t.vin) : "Hasn't reported a VIN"}</small>${trackerLine(t)}</span>
        <span class="pill ${t.vehicleId ? "" : "dim"}">${t.vehicleId ? "In " + esc(t.vehicleId) : "Not in a vehicle"}</span></div>`,
      )
      .join("");

    $("adminBody").innerHTML = `
      <div class="vcard"><div class="row"><h3 class="grow">People<small>Who can sign in</small></h3></div>${people || `<p class="note">Nobody yet.</p>`}
        <form data-form="invite"><h4>Invite someone</h4>
          <label>Email</label><input name="email" type="email" required placeholder="driver@example.com" autocomplete="off" spellcheck="false">
          <label class="check"><input name="admin" type="checkbox"> Admin: sees every vehicle and can use this page</label>
          <button class="primary">Send invite</button>${said("invite")}
          <p class="note">They get an email with a temporary password and choose their own when they first sign in.</p></form></div>
      <div class="vcard"><div class="row"><h3 class="grow">Vehicles<small>Each has one owner and one tracker</small></h3></div>${cars}</div>
      <div class="vcard"><div class="row"><h3 class="grow">Trackers<small>The boards, and the car each one is in</small></h3></div>${trackers || `<p class="note">No trackers yet.</p>`}
        <p class="note" style="padding:10px 0 12px">A new tracker is provisioned with scripts/provision_device.py, because that makes the certificate flashed onto the board. It shows up here afterward.</p></div>`;
  },
  // The matches under the search box. Drawn on their own, so typing never loses its place.
  results() {
    const box = $("carResults");
    if (!box) return;
    const q = $("carSearch").value.trim().toLowerCase(),
      email = (id) => (this.data.people.find((p) => p.userId === id) || {}).email || "";
    const found = this.data.vehicles.filter(
      (v) => !q || `${v.id} ${v.vin || ""} ${email(v.ownerId)} ${v.deviceId || ""}`.toLowerCase().includes(q),
    );
    box.innerHTML =
      found
        .map(
          (v) => `<button type="button" data-pick="${esc(v.id)}" class="${v.id === this.picked ? "on" : ""}"><b>${esc(v.id)}</b>
      <small>${esc(email(v.ownerId) || "No owner")} · ${v.deviceId ? "Tracker " + esc(v.deviceId) : "No tracker"}</small></button>`,
        )
        .join("") || `<p class="note">No vehicle matches.</p>`;
  },
  // Run one change, say how it went under the form it came from, then show the fresh state.
  async run(key, done, call) {
    try {
      await call();
      this.said = { key, ok: true, text: done };
    } catch (e) {
      this.said = {
        key,
        ok: false,
        text:
          typeof e.detail === "string"
            ? e.detail[0].toUpperCase() + e.detail.slice(1) + "."
            : e.status === 403
              ? "Admins only."
              : "That didn't go through. Check the values and try again.",
      };
    }
    await this.load(true);
    Fleet.load()
      .then(() => Fleet.refresh())
      .catch(() => {}); // a new vehicle or tracker should show on the fleet pages too
  },
  submit(form) {
    const f = Object.fromEntries(new FormData(form)),
      kind = form.dataset.form;
    if (kind === "invite")
      return this.run("invite", `Invite sent to ${f.email}.`, () =>
        api("/admin/people", { method: "POST", body: { email: f.email, admin: !!f.admin } }),
      );
    const id = kind === "car" ? form.dataset.id : f.id,
      body = {};
    // Send only what changed. An emptied owner goes as null, which takes the owner away.
    if (kind === "newcar" ? f.owner : f.owner !== form.dataset.owner) body.owner_id = f.owner || null;
    if (f.tracker && f.tracker !== form.dataset.tracker) body.device_id = f.tracker;
    if (kind === "car" && !Object.keys(body).length) {
      this.said = { key: "car:" + id, ok: true, text: "Nothing to change." };
      return this.draw();
    }
    // A vehicle just added becomes the one that's open, and the Add form closes
    return this.run(kind === "car" ? "car:" + id : "newcar", kind === "car" ? "Saved." : `Added ${id}.`, () =>
      api("/admin/vehicles/" + encodeURIComponent(id), { method: "PUT", body }).then(() => {
        if (kind === "newcar") {
          this.picked = id;
          this.adding = false;
        }
      }),
    );
  },
};
$("adminBody").addEventListener("submit", (e) => {
  e.preventDefault();
  const b = e.target.querySelector("button");
  b.disabled = true;
  Admin.submit(e.target);
});
$("adminBody").addEventListener("click", (e) => {
  const act = e.target.closest("[data-act]");
  if (act) {
    Admin.adding = act.dataset.act === "add";
    Admin.said = null;
    Admin.draw();
    if (Admin.adding) $("adminBody").querySelector('form[data-form="newcar"] input').focus();
  }
});
// The search box: matches show while it has focus. Picking one uses pointerdown, which fires before the box loses focus.
$("adminBody").addEventListener("focusin", (e) => {
  if (e.target.id === "carSearch") {
    Admin.results();
    $("carFinder").classList.add("open");
  }
});
$("adminBody").addEventListener("focusout", (e) => {
  if (e.target.id === "carSearch") $("carFinder").classList.remove("open");
});
$("adminBody").addEventListener("input", (e) => {
  if (e.target.id === "carSearch") Admin.results();
});
$("adminBody").addEventListener("pointerdown", (e) => {
  const pick = e.target.closest("[data-pick]");
  if (pick) {
    Admin.picked = pick.dataset.pick;
    Admin.said = null;
    Admin.draw();
  }
});
$("adminBody").addEventListener("keydown", (e) => {
  // Enter in the search box opens the first match
  if (e.target.id !== "carSearch" || e.key !== "Enter") return;
  e.preventDefault();
  const first = $("carResults").querySelector("[data-pick]");
  if (first) {
    Admin.picked = first.dataset.pick;
    Admin.said = null;
    Admin.draw();
  }
});
