// Show which Sketchfab model the dashboard would pick for a VIN.
// Usage (from the dashboard folder):  node pick_model.mjs W1KAF4GB3NR060350
//
// It runs the dashboard's own picker code, copied out of index.html,
// so what you see here is exactly what the page would choose.

import { readFileSync } from "node:fs";

const vin = (process.argv[2] || "").trim().toUpperCase();
if (vin.length !== 17) {
  console.log("Give it a 17-character VIN, e.g.  node pick_model.mjs W1KAF4GB3NR060350");
  process.exit(1);
}

// 1. Load the picker straight from index.html (findModels, scoreModel and the word lists).
const html = readFileSync(new URL("./index.html", import.meta.url), "utf8");
const start = html.indexOf("// ---------- Pick the closest free Sketchfab model");
const end = html.indexOf("// ---------- Download, cache and load that model");
if (start < 0 || end < 0) throw new Error("Couldn't find the picker in index.html");
const { findModels, scoreModel, norm, MAKE_ALIASES } = new Function(html.slice(start, end) + "\nreturn { findModels, scoreModel, norm, MAKE_ALIASES };")();

// 2. Decode the VIN with NHTSA, the same way the page does.
const v = (await (await fetch(`https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/${vin}?format=json`)).json()).Results[0];
const title = s => (s || "").toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase());
const car = { make: title(v.Make), family: v.Model || "", series: v.Series || "", year: Number(v.ModelYear) || "", body: (v.BodyClass || "").split(/[/(]/)[0].trim() };
console.log(`\nVIN ${vin} decodes to: ${car.year} ${car.make} ${car.family} ${car.series} (${car.body || "body unknown"})\n`);
if (!car.make) process.exit(1);

// 3. Search Sketchfab, keeping every result so we can show the ones that lost too.
const everything = new Map(), searches = [];
const getJson = async url => {
  searches.push(decodeURIComponent(new URL(url).searchParams.get("q")));
  const page = await (await fetch(url)).json();
  for (const m of page.results || []) everything.set(m.uid, m);
  return page;
};
const picks = await findModels(car, getJson);
console.log("Searched for:", searches.map(q => `"${q}"`).join(", "));

// 4. Score every result the same way the page does. 90 or more makes the shortlist; -1 means ruled out.
const makeText = norm(car.make);
const full = { ...car, makes: [makeText, ...(MAKE_ALIASES[makeText] || [])], models: [car.series, car.family].filter(Boolean) };   // same as findModels
const rows = [...everything.values()]
  .map(m => ({ score: Math.round(scoreModel(m, full)), name: m.name.slice(0, 50), faces: m.faceCount, license: m.license?.label || "", link: m.viewerUrl }))
  .sort((a, b) => b.score - a.score);

console.log(`\nShortlist (the dashboard uses #1, and "Try another model" moves down the list):`);
picks.forEach((p, i) => console.log(`  ${i + 1}. [${p.score}] ${p.name}  (${p.license})\n      ${p.url}`));
if (!picks.length) console.log("  (nothing scored 90 or more, so the page keeps its built-in car)");

console.log(`\nAll ${rows.length} results it looked at, best first:`);
console.table(rows.slice(0, 25).map(({ link, ...r }) => r));
