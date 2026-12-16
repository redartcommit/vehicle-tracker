// Talking to the tracker API, and decoding a VIN into make, model and year.

import { store, session, cfg } from "./config.js";
import { Auth } from "./auth.js";

// ---------- Maker from the VIN ----------
// The first 3 VIN characters name the maker. Used until NHTSA's decoder answers.

const WMI = {
  W1K: "Mercedes-Benz",
  W1N: "Mercedes-Benz",
  WDD: "Mercedes-Benz",
  WDC: "Mercedes-Benz",
  "4JG": "Mercedes-Benz",
  "55S": "Mercedes-Benz",
  WBA: "BMW",
  WBS: "BMW",
  "5UX": "BMW",
  WAU: "Audi",
  WA1: "Audi",
  WP0: "Porsche",
  WP1: "Porsche",
  WVW: "Volkswagen",
  "3VW": "Volkswagen",
  "5YJ": "Tesla",
  "7SA": "Tesla",
  "1FA": "Ford",
  "1FT": "Ford",
  "1FM": "Ford",
  "1G1": "Chevrolet",
  "1GC": "Chevrolet",
  "2T1": "Toyota",
  "4T1": "Toyota",
  JTD: "Toyota",
  "5TD": "Toyota",
  "1HG": "Honda",
  "2HG": "Honda",
  "5FN": "Honda",
  JHM: "Honda",
  "1N4": "Nissan",
  JN1: "Nissan",
  KMH: "Hyundai",
  "5NP": "Hyundai",
  KNA: "Kia",
  "5XY": "Kia",
  JF1: "Subaru",
  "4S3": "Subaru",
  JM1: "Mazda",
  "1C4": "Jeep",
  "1C6": "Ram",
  "2C3": "Dodge",
  SAL: "Land Rover",
  ZFF: "Ferrari",
  ZHW: "Lamborghini",
  YV1: "Volvo",
  "19U": "Acura",
  JTH: "Lexus",
  "2T2": "Lexus",
};

// Ask NHTSA's free VIN decoder for year, model and body style. Cached per VIN.
export async function decodeVin(vin) {
  const cached = store.get("car." + vin, null);
  if (cached) return cached;
  const info = { make: WMI[vin.slice(0, 3)] || "", model: "", family: "", series: "", year: "", body: "" };
  try {
    const r = await fetch(`https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/${vin}?format=json`);
    const v = (await r.json()).Results[0];
    const nice = (s) =>
      (s || "")
        .toLowerCase()
        .replace(/\b[a-z]/g, (c) => c.toUpperCase())
        .replace(/\bBmw\b/, "BMW")
        .replace(/-benz/i, "-Benz");
    info.make = nice(v.Make) || info.make;
    info.year = v.ModelYear || "";
    info.family = v.Model || "";
    info.series = v.Series || "";
    info.model = info.series || info.family;
    info.body = (v.BodyClass || "").split(/[/(]/)[0].trim();
    if (info.model) store.set("car." + vin, info);
  } catch {}
  return info;
}

// ---------- API ----------
export async function api(path, send) {
  // Who's asking: a ticket from a link, or your sign-in token.
  const token = session.ticket || (await Auth.fresh());
  const headers = token ? { Authorization: "Bearer " + token } : {};
  // Reading is a plain GET. The admin console also sends changes: send = { method, body }.
  const options = send
    ? { method: send.method, headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(send.body) }
    : { headers };
  const r = await fetch(cfg.api.replace(/\/+$/, "") + path, options);
  if (!r.ok) {
    const e = new Error("HTTP " + r.status);
    e.status = r.status;
    e.detail = await r.json().then(
      (j) => j.detail,
      () => null,
    );
    throw e;
  }
  return (await r.json()).data;
}
// The address of one vehicle's data, e.g. forCar("my-car", "status") is /vehicles/my-car/status
export const forCar = (id, what) => `/vehicles/${encodeURIComponent(id)}/${what}`;
