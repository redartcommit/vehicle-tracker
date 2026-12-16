// The 3D model of the actual car: download it, keep it in this browser, and hand it to the 3D scene. One model per VIN.

import { cfg, store } from "./config.js";
import { $ } from "./util.js";
import { api, forCar } from "./api.js";
import { reloadHere } from "./shell.js";
import { findModels } from "./pick.js";
import { Splash } from "./car3d.js";

export const CarModel = (() => {
  let current = "",
    job = null,
    loaded = false,
    busy = false;
  const CACHE = "sammy-car-models",
    slot = (vin) => "/sammy-car-model/" + vin;
  const cached = async (vin) => {
    try {
      const hit = await (await caches.open(CACHE)).match(slot(vin));
      return hit ? await hit.arrayBuffer() : null;
    } catch {
      return null;
    }
  };
  const keep = async (vin, buf) => {
    try {
      await (await caches.open(CACHE)).put(slot(vin), new Response(buf));
    } catch {}
  };
  const forget = async (vin) => {
    try {
      await (await caches.open(CACHE)).delete(slot(vin));
    } catch {}
  };
  async function getJson(url) {
    const res = await fetch(url);
    if (!res.ok) {
      const e = new Error("HTTP " + res.status);
      e.status = res.status;
      throw e;
    }
    return res.json();
  }
  async function download(pick, onPercent) {
    // Searching Sketchfab is public, but downloading needs a token. The tracker API holds it and hands back a temporary link.
    const link = await api(forCar(cfg.device, "model-link?uid=" + pick.uid));
    if (!link) throw new Error("no archive");
    const res = await fetch(link.url);
    if (!res.ok) throw new Error("HTTP " + res.status);
    const total = link.size || +res.headers.get("content-length") || 0,
      reader = res.body.getReader(),
      parts = [];
    let got = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parts.push(value);
      got += value.length;
      if (total) onPercent(Math.min(99, Math.round((got / total) * 100)));
    }
    return new Blob(parts).arrayBuffer();
  }
  // A download is either one .glb file or a zip holding scene.gltf with its buffers and textures
  function parse(buf) {
    return new Promise((resolve, reject) => {
      if (!window.THREE || !THREE.GLTFLoader) return reject(new Error("no loader"));
      const head = new Uint8Array(buf, 0, 4),
        done = (gltf) => resolve(gltf.scene);
      if (head[0] !== 0x50 || head[1] !== 0x4b) return new THREE.GLTFLoader().parse(buf, "", done, reject);
      const files = fflate.unzipSync(new Uint8Array(buf)),
        urls = {},
        tidy = (path) => decodeURIComponent(path).replace(/^\.?\//, "");
      const main = Object.keys(files).find((name) => /\.gltf$/i.test(name));
      if (!main) return reject(new Error("no gltf in zip"));
      const base = main.includes("/") ? main.slice(0, main.lastIndexOf("/") + 1) : "";
      for (const name in files) if (name !== main) urls[name] = URL.createObjectURL(new Blob([files[name]]));
      const manager = new THREE.LoadingManager();
      manager.setURLModifier((u) => urls[base + tidy(u)] || urls[tidy(u)] || u);
      new THREE.GLTFLoader(manager).parse(fflate.strFromU8(files[main]), "", done, reject);
    });
  }
  function credit(meta) {
    // model names come from strangers, so build this with text nodes only
    const pick = meta.picks[meta.at],
      box = $("credit");
    box.textContent = "";
    box.hidden = false;
    const link = document.createElement("a");
    link.href = pick.url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = pick.name;
    box.append("3D model: ", link, ` by ${pick.author}. ${pick.license}. Provided by Sketchfab.`, document.createElement("br"));
    const chip = (label, run) => {
      const b = document.createElement("button");
      b.className = "chip";
      b.textContent = label;
      b.onclick = run;
      box.append(b);
    };
    if (meta.picks.length > 1)
      chip("Try another model", async () => {
        meta.at = (meta.at + 1) % meta.picks.length;
        meta.flip = false;
        store.set("model." + current, meta);
        await forget(current);
        reloadHere();
      });
    chip("Flip the car around", () => {
      meta.flip = !meta.flip;
      store.set("model." + current, meta);
      reloadHere();
    });
    $("splashCredit").textContent = `${pick.name} by ${pick.author} · Sketchfab`;
  }
  async function load(vin, info) {
    let meta = store.get("model." + vin, null),
      buf = meta && (await cached(vin));
    if (!buf) {
      if (!info.make || !cfg.api) return;
      if (!meta) {
        Splash.note("Finding your car");
        const picks = await findModels(info, getJson);
        if (!picks.length) return;
        meta = { picks, at: 0, flip: false };
      }
      for (let tries = 0; !buf && tries < meta.picks.length; tries++) {
        // if one model won't download, move to the next best
        const pick = meta.picks[meta.at];
        try {
          buf = await download(pick, (pct) => Splash.note(`Downloading ${pick.name} · ${pct}%`));
        } catch (e) {
          if ([401, 403, 404, 503].includes(e.status)) return; // not signed in, or the API has no Sketchfab token: keep the built-in car
          meta.at = (meta.at + 1) % meta.picks.length;
        }
      }
      if (!buf) return;
      await keep(vin, buf);
      store.set("model." + vin, meta);
    }
    Splash.note("Building the car");
    const root = await parse(buf);
    if (current !== vin) return; // another car was picked while this one's model was loading
    Splash.setModel(root, meta.flip, info.body);
    credit(meta);
    loaded = true;
  }
  return {
    reset() {
      current = "";
      loaded = false;
    }, // another car is being shown: its model has to be loaded fresh
    ensure(vin, info) {
      // safe to call on every reading
      if (current === vin && (busy || loaded)) return job;
      current = vin;
      loaded = false;
      busy = true;
      return (job = load(vin, info || {})
        .catch((e) => console.warn("3D car model:", e))
        .then(() => {
          busy = false;
        }));
    },
  };
})();
