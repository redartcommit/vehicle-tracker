// The 3D model of the actual car: find one on Sketchfab, download it, keep it in this browser, and hand it to the 3D scene.
// One model per VIN.

import { browserStorage, settings } from "../config.js";
import { CarScene } from "../drawing/car3d.js";
import { $, reloadOnThisScreen } from "../drawing/dom.js";
import { findModels } from "../logic/model_match.js";
import { callApi, vehiclePath } from "./api.js";

const CACHE_NAME = "sammy-car-models";
const KEEP_BUILT_IN_CAR = [401, 403, 404, 503]; // not signed in, or the API has no Sketchfab token

// ---------- Kept in this browser ----------

const cacheAddress = (vin) => "/sammy-car-model/" + vin;
async function readFromCache(vin) {
  try {
    const cached = await (await caches.open(CACHE_NAME)).match(cacheAddress(vin));
    return cached ? await cached.arrayBuffer() : null;
  } catch {
    return null;
  }
}
async function saveToCache(vin, file) {
  try {
    await (await caches.open(CACHE_NAME)).put(cacheAddress(vin), new Response(file));
  } catch {}
}
async function removeFromCache(vin) {
  try {
    await (await caches.open(CACHE_NAME)).delete(cacheAddress(vin));
  } catch {}
}
// Which models matched this car, best first, and which one is in use: { picks, at, flip }
const readChoice = (vin) => browserStorage.get("model." + vin, null);
const saveChoice = (vin, choice) => browserStorage.set("model." + vin, choice);
const useNextPick = (choice) => (choice.at = (choice.at + 1) % choice.picks.length);

// ---------- Download ----------

async function getJson(address) {
  const response = await fetch(address);
  if (!response.ok) {
    const error = new Error("HTTP " + response.status);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

// Searching Sketchfab is public, but downloading needs a token. The tracker API holds it and hands back a temporary link.
async function download(pick, onPercent) {
  const link = await callApi(vehiclePath(settings.vehicleId, "model-link?uid=" + pick.uid));
  if (!link) throw new Error("no archive");
  const response = await fetch(link.url);
  if (!response.ok) throw new Error("HTTP " + response.status);
  const totalBytes = link.size || +response.headers.get("content-length") || 0;
  const reader = response.body.getReader();
  const chunks = [];
  let receivedBytes = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    receivedBytes += value.length;
    if (totalBytes) onPercent(Math.min(99, Math.round((receivedBytes / totalBytes) * 100)));
  }
  return new Blob(chunks).arrayBuffer();
}

// If one model won't download, move to the next best. Null when none did.
async function downloadFirstThatWorks(choice) {
  for (let tries = 0; tries < choice.picks.length; tries++) {
    const pick = choice.picks[choice.at];
    try {
      return await download(pick, (percent) => CarScene.setLoadingText(`Downloading ${pick.name} · ${percent}%`));
    } catch (error) {
      if (KEEP_BUILT_IN_CAR.includes(error.status)) return null;
      useNextPick(choice);
    }
  }
  return null;
}

// ---------- Open the file ----------

// A download is either one .glb file or a zip holding scene.gltf with its buffers and textures.
function isZip(file) {
  const [first, second] = new Uint8Array(file, 0, 2);
  return first === 0x50 && second === 0x4b; // "PK"
}
function openModel(file) {
  return new Promise((resolve, reject) => {
    if (!window.THREE || !THREE.GLTFLoader) return reject(new Error("no loader"));
    const onLoad = (gltf) => resolve(gltf.scene);
    if (!isZip(file)) return new THREE.GLTFLoader().parse(file, "", onLoad, reject);

    const files = fflate.unzipSync(new Uint8Array(file));
    const mainFile = Object.keys(files).find((name) => /\.gltf$/i.test(name));
    if (!mainFile) return reject(new Error("no gltf in zip"));
    const folder = mainFile.includes("/") ? mainFile.slice(0, mainFile.lastIndexOf("/") + 1) : "";
    const addresses = {}; // each file from the zip, as an address the loader can fetch
    for (const name in files) if (name !== mainFile) addresses[name] = URL.createObjectURL(new Blob([files[name]]));
    const tidyPath = (path) => decodeURIComponent(path).replace(/^\.?\//, "");
    const manager = new THREE.LoadingManager();
    manager.setURLModifier((path) => addresses[folder + tidyPath(path)] || addresses[tidyPath(path)] || path);
    new THREE.GLTFLoader(manager).parse(fflate.strFromU8(files[mainFile]), "", onLoad, reject);
  });
}

// ---------- The credit line under the map, which Sketchfab's terms require ----------

// Model names come from strangers, so this is built with text nodes only.
function showCredit(vin, choice) {
  const pick = choice.picks[choice.at];
  const link = document.createElement("a");
  link.href = pick.url;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = pick.name;

  const creditLine = $("credit");
  creditLine.textContent = "";
  creditLine.hidden = false;
  creditLine.append("3D model: ", link, ` by ${pick.author}. ${pick.license}. Provided by Sketchfab.`, document.createElement("br"));
  const addButton = (label, onClick) => {
    const button = document.createElement("button");
    button.className = "chip";
    button.textContent = label;
    button.onclick = onClick;
    creditLine.append(button);
  };
  if (choice.picks.length > 1)
    addButton("Try another model", async () => {
      useNextPick(choice);
      choice.flip = false;
      saveChoice(vin, choice);
      await removeFromCache(vin);
      reloadOnThisScreen();
    });
  addButton("Flip the car around", () => {
    choice.flip = !choice.flip;
    saveChoice(vin, choice);
    reloadOnThisScreen();
  });
  const loadingScreenCredit = $("splashCredit"); // gone if the loading screen was skipped
  if (loadingScreenCredit) loadingScreenCredit.textContent = `${pick.name} by ${pick.author} · Sketchfab`;
}

// ---------- Putting it together ----------

let currentVin = "";
let isLoading = false;
let isLoaded = false;
let loading = null;

async function findAndDownload(vin, car, choice) {
  if (!car.make || !settings.apiUrl) return null;
  if (!choice) {
    CarScene.setLoadingText("Finding your car");
    const picks = await findModels(car, getJson);
    if (!picks.length) return null;
    choice = { picks, at: 0, flip: false };
  }
  const file = await downloadFirstThatWorks(choice);
  if (!file) return null;
  await saveToCache(vin, file);
  saveChoice(vin, choice);
  return { file, choice };
}

async function load(vin, car) {
  const savedChoice = readChoice(vin);
  const savedFile = savedChoice && (await readFromCache(vin));
  const found = savedFile ? { file: savedFile, choice: savedChoice } : await findAndDownload(vin, car, savedChoice);
  if (!found) return;
  CarScene.setLoadingText("Building the car");
  const model = await openModel(found.file);
  if (currentVin !== vin) return; // another vehicle was picked while this one's model was loading
  CarScene.setModel(model, found.choice.flip, car.body);
  showCredit(vin, found.choice);
  isLoaded = true;
}

export const CarModel = {
  // Another vehicle is being shown: its model has to be loaded fresh.
  reset() {
    currentVin = "";
    isLoaded = false;
  },
  // Safe to call on every reading.
  ensure(vin, car) {
    if (currentVin === vin && (isLoading || isLoaded)) return loading;
    currentVin = vin;
    isLoaded = false;
    isLoading = true;
    loading = load(vin, car || {})
      .catch((error) => console.warn("3D car model:", error))
      .then(() => {
        isLoading = false;
      });
    return loading;
  },
};
