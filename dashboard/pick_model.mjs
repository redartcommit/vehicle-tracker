// Show which Sketchfab model the dashboard would pick for a VIN.
// Usage (from the dashboard folder):  node pick_model.mjs W1KAF4GB3NR060350
//
// It runs the dashboard's own matching code (js/logic/model_match.js),
// so what you see here is exactly what the page would choose.

import { readFileSync } from "node:fs";

const vin = (process.argv[2] || "").trim().toUpperCase();
if (vin.length !== 17) {
  console.log("Give it a 17-character VIN, e.g.  node pick_model.mjs W1KAF4GB3NR060350");
  process.exit(1);
}

// 1. Load the matching code the page uses. The file is read as text, with its "export" words taken off,
//    so this works on any version of Node without extra setup.
const matchingCode = readFileSync(new URL("./js/logic/model_match.js", import.meta.url), "utf8").replace(/^export /gm, "");
const { findModels, namesToMatch, scoreModel } = new Function(matchingCode + "\nreturn { findModels, namesToMatch, scoreModel };")();

// 2. Decode the VIN with NHTSA, the same way the page does.
const nhtsa = await fetch(`https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/${vin}?format=json`);
const decoded = (await nhtsa.json()).Results[0];
const titleCase = (text) => (text || "").toLowerCase().replace(/\b[a-z]/g, (letter) => letter.toUpperCase());
const car = {
  make: titleCase(decoded.Make),
  family: decoded.Model || "",
  series: decoded.Series || "",
  year: Number(decoded.ModelYear) || "",
  body: (decoded.BodyClass || "").split(/[/(]/)[0].trim(),
};
console.log(`\nVIN ${vin} decodes to: ${car.year} ${car.make} ${car.family} ${car.series} (${car.body || "body unknown"})\n`);
if (!car.make) process.exit(1);

// 3. Search Sketchfab, keeping every result so we can show the ones that lost too.
const everyResult = new Map();
const searches = [];
const getJson = async (address) => {
  searches.push(decodeURIComponent(new URL(address).searchParams.get("q")));
  const page = await (await fetch(address)).json();
  for (const model of page.results || []) everyResult.set(model.uid, model);
  return page;
};
const picks = await findModels(car, getJson);
console.log("Searched for:", searches.map((phrase) => `"${phrase}"`).join(", "));

// 4. Score every result the same way the page does. 90 or more makes the shortlist; -1 means ruled out.
const wanted = namesToMatch(car);
const rows = [...everyResult.values()]
  .map((model) => ({
    score: Math.round(scoreModel(model, wanted)),
    name: model.name.slice(0, 50),
    faces: model.faceCount,
    license: model.license?.label || "",
  }))
  .sort((a, b) => b.score - a.score);

console.log(`\nShortlist (the dashboard uses #1, and "Try another model" moves down the list):`);
picks.forEach((pick, i) => console.log(`  ${i + 1}. [${pick.score}] ${pick.name}  (${pick.license})\n      ${pick.url}`));
if (!picks.length) console.log("  (nothing scored 90 or more, so the page keeps its built-in car)");

console.log(`\nAll ${rows.length} results it looked at, best first:`);
console.table(rows.slice(0, 25));
