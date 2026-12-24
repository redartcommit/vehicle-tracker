// The 3D car: the loading screen, the car on the vehicle page, and the small car shown while a page loads.

import { $, OUTLINE_CAR } from "./dom.js";

// ---------- Loading screen: the car turns in a photo studio, then the picture cuts to a wet city road at night and it drives off ----------

export const CarScene = (() => {
  const el = $("splash"),
    blink = $("blink"),
    FACE = -0.5; // the car's heading on the road: nose toward the camera and off to its right
  const MSGS = ["Starting up", "Contacting the API", "Reading vehicle data", "Syncing location", "Ready"];
  let isReady = false,
    waits = 0,
    noteText = "",
    phase = "load",
    phaseT = performance.now(),
    t0 = phaseT,
    lastT = t0,
    g = null,
    done = false,
    onRoad = false;

  // Smooth curve through a list of numbers, t from 0 to 1
  function curve(v, t) {
    const n = v.length - 1,
      f = Math.min(n - 1e-6, t * n),
      i = Math.floor(f),
      u = f - i;
    const p0 = v[Math.max(0, i - 1)],
      p1 = v[i],
      p2 = v[i + 1],
      p3 = v[Math.min(n, i + 2)];
    return 0.5 * (2 * p1 + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u * u * u);
  }
  // Skin a surface over a row of cross-sections (each one a closed ring of [x, y, z] points)
  function loft(T, rings, mat) {
    const n = rings[0].length,
      pos = [],
      idx = [];
    rings.forEach((r) => r.forEach((p) => pos.push(p[0], p[1], p[2])));
    for (let i = 0; i < rings.length - 1; i++)
      for (let j = 0; j < n; j++) {
        const a = i * n + j,
          b = i * n + ((j + 1) % n);
        idx.push(a, b, a + n, b, b + n, a + n);
      }
    [rings[0], rings[rings.length - 1]].forEach((r) => {
      // close both ends
      const k = pos.length / 3,
        cy = r.reduce((sum, p) => sum + p[1], 0) / n;
      r.forEach((p) => pos.push(p[0], p[1], p[2]));
      pos.push(r[0][0], cy, 0);
      for (let j = 0; j < n; j++) idx.push(k + n, k + j, k + ((j + 1) % n));
    });
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    return new T.Mesh(geo, mat);
  }
  const mirror = (x, half) =>
    half
      .map((p) => [x, p[1], p[0]])
      .concat(
        half
          .slice(1, -1)
          .reverse()
          .map((p) => [x, p[1], -p[0]]),
      );
  function blob(T, stops) {
    // soft round gradient, used for the shadow and the horizon glow
    const cv = document.createElement("canvas");
    cv.width = cv.height = 128;
    const c = cv.getContext("2d");
    const gr = c.createRadialGradient(64, 64, 0, 64, 64, 64);
    stops.forEach((col, i) => gr.addColorStop(i / (stops.length - 1), col));
    c.fillStyle = gr;
    c.fillRect(0, 0, 128, 128);
    return new T.CanvasTexture(cv);
  }

  // A soft glow. A little noise is mixed in so its dark edge fades out without visible rings.
  function softGlow(T) {
    const cv = document.createElement("canvas");
    cv.width = cv.height = 256;
    const c = cv.getContext("2d"),
      img = c.createImageData(256, 256);
    for (let y = 0; y < 256; y++)
      for (let x = 0; x < 256; x++) {
        const d = Math.hypot(x - 127.5, y - 127.5) / 127.5,
          v = d >= 1 ? 0 : Math.pow(1 - d, 2.6) * 255 + (Math.random() - 0.5) * 2.2,
          i = (y * 256 + x) * 4;
        img.data[i] = img.data[i + 1] = img.data[i + 2] = Math.max(0, Math.min(255, v));
        img.data[i + 3] = 255;
      }
    c.putImageData(img, 0, 0);
    return new T.CanvasTexture(cv);
  }

  // A city skyline at night, painted once onto a wide strip: three rows of buildings, nearer ones darker, with some windows lit.
  function skyline(T) {
    const W = 4096,
      H = 640,
      cv = document.createElement("canvas");
    cv.width = W;
    cv.height = H;
    const c = cv.getContext("2d"),
      sky = c.createLinearGradient(0, 0, 0, H);
    let seed = 11;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647; // the same city every time
    [
      [0, "#04060b"],
      [0.5, "#0a1120"],
      [0.8, "#1c2742"],
      [1, "#3a3a52"],
    ].forEach(([at, color]) => sky.addColorStop(at, color));
    c.fillStyle = sky;
    c.fillRect(0, 0, W, H);
    // each row: wall color, shortest and tallest building, and the share of windows lit
    for (const [wall, low, high, lit] of [
      ["#111a2c", 60, 170, 0.14],
      ["#0a101d", 40, 130, 0.26],
      ["#05080f", 24, 90, 0.36],
    ]) {
      for (let x = -20; x < W;) {
        const wide = 22 + rnd() * 46,
          tall = low + rnd() * rnd() * (high - low) * 1.5,
          top = H - tall;
        c.fillStyle = wall;
        c.fillRect(x, top, wide, tall);
        if (rnd() < 0.18) c.fillRect(x + wide * 0.4, top - 16, 2, 16); // a roof mast
        const warm = rnd() < 0.7; // most buildings have warm light, some cool office light
        for (let wy = top + 5; wy < H - 4; wy += 6)
          for (let wx = x + 3; wx < x + wide - 4; wx += 5)
            if (rnd() < lit) {
              c.fillStyle = warm ? (rnd() < 0.8 ? "#ffd596" : "#ffb04a") : "#bcd3ff";
              c.globalAlpha = 0.35 + rnd() * 0.65;
              c.fillRect(wx, wy, 2, 2.5);
              c.globalAlpha = 1;
            }
        x += wide + (rnd() < 0.3 ? rnd() * 26 : 1);
      }
    }
    const texture = new T.CanvasTexture(cv);
    texture.encoding = T.sRGBEncoding;
    return texture;
  }

  function build() {
    const T = window.THREE;
    if (!T) return null;
    const col = (hex) => new T.Color(hex).convertSRGBToLinear();
    const flatMat = (hex, extra) => new T.MeshBasicMaterial(Object.assign({ color: col(hex), toneMapped: false }, extra));
    const canvas = $("gl"),
      renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.outputEncoding = T.sRGBEncoding;
    renderer.toneMapping = T.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.8;
    const scene = new T.Scene();
    const STUDIO_BG = 0x0d0c0b,
      ROAD_BG = 0x0a0e17;
    scene.background = col(STUDIO_BG);
    scene.fog = new T.Fog(col(STUDIO_BG), 16, 46);
    const camera = new T.PerspectiveCamera(30, 1, 0.1, 400);

    // What the paint reflects. While loading: a photo studio made of light panels, built here in code.
    const pm = new T.PMREMGenerator(renderer),
      room = new T.Scene();
    room.background = col(0x050505);
    const lightPanel = (w, h, x, y, z, rx, ry, hex, power) => {
      const m = new T.Mesh(
        new T.PlaneGeometry(w, h),
        new T.MeshBasicMaterial({ color: col(hex).multiplyScalar(power), side: T.DoubleSide }),
      );
      m.position.set(x, y, z);
      m.rotation.set(rx, ry, 0);
      room.add(m);
    };
    lightPanel(14, 5, 0, 9, 0, Math.PI / 2, 0, 0xffffff, 0.15); // overhead softbox
    lightPanel(18, 1.2, 0, 3.2, -11, 0, 0, 0xfff1dc, 0.8); // long strip behind
    lightPanel(18, 1.0, 0, 2.2, 11, 0, 0, 0xffffff, 0.2); // long strip in front
    lightPanel(1.4, 7, -12, 4, 0, 0, Math.PI / 2, 0xfeae0f, 1.75); // amber side
    lightPanel(1.4, 7, 12, 4, 0, 0, Math.PI / 2, 0xcfe0ff, 0.6); // cool side
    const studioEnv = pm.fromScene(room, 0.03).texture;
    scene.environment = studioEnv;
    // On the road and on the vehicle page: night. A dark sky with a low band of city light all round and a faint glow overhead.
    const night = new T.Scene();
    night.background = col(0x04060b);
    const cityLight = new T.MeshBasicMaterial({ color: col(0x9db4e6).multiplyScalar(0.9), side: T.DoubleSide });
    for (const [x, z, turn] of [
      [0, -14, 0],
      [0, 14, 0],
      [-14, 0, Math.PI / 2],
      [14, 0, Math.PI / 2],
    ]) {
      const band = new T.Mesh(new T.PlaneGeometry(28, 1.6), cityLight);
      band.position.set(x, 1.2, z);
      band.rotation.y = turn;
      night.add(band);
    }
    const overhead = new T.Mesh(
      new T.PlaneGeometry(20, 20),
      new T.MeshBasicMaterial({ color: col(0x8fa8d8).multiplyScalar(0.12), side: T.DoubleSide }),
    );
    overhead.rotation.x = Math.PI / 2;
    overhead.position.y = 10;
    night.add(overhead);
    const nightEnv = pm.fromScene(night, 0.03).texture;
    pm.dispose();
    scene.add(new T.AmbientLight(0xffffff, 0.12));
    const key = new T.DirectionalLight(0xfff4e0, 0.45);
    key.position.set(4, 7, 6);
    scene.add(key);
    const rim = new T.PointLight(col(0xfeae0f), 1.6, 26);
    rim.position.set(-5, 3, -5);
    scene.add(rim);

    const paint = new T.MeshStandardMaterial({
      color: col(0x5c574f),
      metalness: 0.8,
      roughness: 0.3,
      envMapIntensity: 1.5,
      side: T.DoubleSide,
    });
    const glass = new T.MeshStandardMaterial({
      color: col(0x0b0a09),
      metalness: 1,
      roughness: 0.05,
      envMapIntensity: 1.6,
      side: T.DoubleSide,
    });
    const rubber = new T.MeshStandardMaterial({ color: col(0x121110), roughness: 0.9, metalness: 0 });
    const alloy = new T.MeshStandardMaterial({ color: col(0xd8d5cd), metalness: 1, roughness: 0.28 });
    const black = flatMat(0x060505),
      signal = flatMat(0xfeae0f);
    const edge = new T.LineBasicMaterial({ color: col(0xfeae0f), toneMapped: false });
    const car = new T.Group(),
      stock = new T.Group();
    car.add(stock); // stock = the car drawn in code: the fallback, and the small car on loading pages
    stock.visible = false;

    // Body: cross-sections from the tail (x = -2.3) to the nose (x = 2.3), smoothed into many thin slices.
    // Over each axle the lower side lifts into a wheel arch.
    const AXLES = [1.4, -1.4],
      R = 0.34,
      RA = 0.41;
    const archAt = (x) => {
      let y = 0;
      for (const ax of AXLES) {
        const dx = Math.abs(x - ax);
        if (dx < RA) y = Math.max(y, R + Math.sqrt(RA * RA - dx * dx));
      }
      return y;
    };
    const B = {
      x: [-2.33, -2.3, -2.22, -2.05, -1.4, -0.5, 0.6, 1.4, 1.95, 2.18, 2.27, 2.315, 2.335],
      w: [0.66, 0.76, 0.85, 0.9, 0.92, 0.92, 0.92, 0.915, 0.89, 0.86, 0.81, 0.73, 0.64], // half width
      lo: [0.46, 0.38, 0.31, 0.27, 0.24, 0.22, 0.22, 0.24, 0.25, 0.25, 0.27, 0.31, 0.36], // underside
      hi: [0.86, 0.91, 0.94, 0.955, 0.955, 0.95, 0.94, 0.9, 0.84, 0.79, 0.75, 0.71, 0.67], // trunk, shoulder and hood height
      cr: [0.01, 0.02, 0.03, 0.03, 0.03, 0.03, 0.04, 0.06, 0.06, 0.05, 0.03, 0.02, 0.01],
    }; // crown across the middle
    const bodyRings = [],
      N = 200;
    for (let i = 0; i <= N; i++) {
      const t = i / N,
        x = curve(B.x, t),
        w = Math.min(0.925, curve(B.w, t)),
        lo = curve(B.lo, t),
        hi = curve(B.hi, t),
        cr = curve(B.cr, t);
      const sill = Math.max(lo, archAt(x)),
        round = sill > lo + 0.1 ? 0.03 : 0.17 - 1.4 * (sill - lo);
      const mid = Math.max((lo + hi) / 2 + 0.05, sill + round + 0.03);
      bodyRings.push(
        mirror(x, [
          [0, lo],
          [0.56 * w, lo],
          [0.57 * w, sill],
          [0.92 * w, sill + 0.3 * round],
          [w, sill + round],
          [w, mid],
          [0.985 * w, Math.max(mid + 0.01, hi - 0.07)],
          [0.9 * w, hi - 0.01],
          [0.5 * w, hi + 0.7 * cr],
          [0, hi + cr],
        ]),
      );
    }
    stock.add(loft(T, bodyRings, paint));
    // Cabin: dark glass, narrower at the roof than at the shoulder
    const G = {
      x: [-1.5, -1.25, -0.8, -0.25, 0.25, 0.75, 1.02],
      top: [0.94, 1.12, 1.37, 1.43, 1.41, 1.12, 0.9],
      wt: [0.76, 0.72, 0.62, 0.61, 0.61, 0.68, 0.76],
      wb: [0.82, 0.83, 0.84, 0.84, 0.84, 0.84, 0.82],
    };
    const cabRings = [],
      M = 40;
    for (let i = 0; i <= M; i++) {
      const t = i / M,
        x = curve(G.x, t),
        top = Math.max(0.9, curve(G.top, t)),
        wt = curve(G.wt, t),
        wb = curve(G.wb, t);
      cabRings.push(
        mirror(x, [
          [0, 0.8],
          [wb, 0.8],
          [wb, 0.9],
          [wt, Math.max(0.9, top - 0.05)],
          [0.8 * wt, top],
          [0, top + 0.012],
        ]),
      );
    }
    stock.add(loft(T, cabRings, glass));
    // Hi-vis lines along the shoulders and the roof
    const trace = (rings, j, lift) => {
      const pts = rings.map((r) => new T.Vector3(r[j][0], r[j][1] + lift, r[j][2] * 1.006));
      stock.add(new T.Line(new T.BufferGeometry().setFromPoints(pts), edge));
    };
    trace(bodyRings, 6, 0.004);
    trace(bodyRings, 12, 0.004);
    trace(cabRings, 3, 0.006);
    trace(cabRings, 7, 0.006);

    // Wheels, each in front of a dark liner that fills its arch
    const wheels = [];
    const liner = new T.Shape();
    liner.moveTo(-R, -0.1);
    liner.lineTo(-R, 0);
    liner.lineTo(-RA + 0.004, 0);
    liner.absarc(0, 0, RA - 0.004, Math.PI, 0, true);
    liner.lineTo(R, 0);
    liner.lineTo(R, -0.1);
    liner.lineTo(-R, -0.1);
    const linerGeo = new T.ExtrudeGeometry(liner, { depth: 0.25, bevelEnabled: false, curveSegments: 24 });
    const dishMat = new T.MeshStandardMaterial({ color: col(0x1c1917), metalness: 0.7, roughness: 0.45 });
    for (const x of AXLES)
      for (const side of [1, -1]) {
        const well = new T.Mesh(linerGeo, black);
        well.position.set(x, R, side > 0 ? 0.45 : -0.7);
        stock.add(well);
        const w = new T.Group();
        w.position.set(x, R, side * 0.795);
        const tire = new T.CylinderGeometry(R, R, 0.24, 36);
        tire.rotateX(Math.PI / 2);
        w.add(new T.Mesh(tire, rubber));
        const dish = new T.CylinderGeometry(0.235, 0.235, 0.25, 30);
        dish.rotateX(Math.PI / 2);
        w.add(new T.Mesh(dish, dishMat));
        for (let k = 0; k < 5; k++) {
          const sp = new T.Mesh(new T.BoxGeometry(0.21, 0.045, 0.02), alloy);
          const a = (k * Math.PI * 2) / 5;
          sp.position.set(Math.cos(a) * 0.115, Math.sin(a) * 0.115, side * 0.128);
          sp.rotation.z = a;
          w.add(sp);
        }
        const hub = new T.CylinderGeometry(0.05, 0.05, 0.27, 12);
        hub.rotateX(Math.PI / 2);
        w.add(new T.Mesh(hub, alloy));
        const ringGlow = new T.Mesh(new T.TorusGeometry(0.238, 0.007, 6, 40), signal);
        ringGlow.position.z = side * 0.126;
        w.add(ringGlow);
        stock.add(w);
        wheels.push(w);
      }
    // A gloss panel covers each end, and carries the lights
    const panel = (ring, dir) => {
      const n = ring.length,
        cy = ring.reduce((sum, q) => sum + q[1], 0) / n;
      const shrink = (k, dx) => ring.map((q) => [q[0] + dir * dx, cy + (q[1] - cy) * k, q[2] * k]);
      stock.add(loft(T, [shrink(0.97, -0.02), shrink(0.93, 0.012)], glass));
      return cy;
    };
    const noseY = panel(bodyRings[N], 1),
      tailY = panel(bodyRings[0], -1);
    const white = flatMat(0xffffff),
      red = flatMat(0xee2b35);
    const bar = (m, x, y, len, h) => {
      const o = new T.Mesh(new T.BoxGeometry(0.02, h, len), m);
      o.position.set(x, y, 0);
      stock.add(o);
      return o;
    };
    bar(white, 2.345, noseY + 0.085, 1.02, 0.022); // light bar
    for (const side of [1, -1]) bar(signal, 2.345, noseY + 0.05, 0.3, 0.012).position.z = side * 0.36; // hi-vis running lights
    bar(red, -2.34, tailY + 0.1, 1.1, 0.026);
    const shadowTex = blob(T, ["rgba(0,0,0,.9)", "rgba(0,0,0,.55)", "rgba(0,0,0,0)"]);
    const shadow = new T.Mesh(
      new T.PlaneGeometry(6.4, 3.1),
      new T.MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false, toneMapped: false }),
    );
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = 0.006;
    shadow.renderOrder = 3;
    car.add(shadow);
    car.rotation.y = 0.7;
    scene.add(car);

    // Turntable, shown while loading
    const table = new T.Group();
    scene.add(table);
    const tableMat = flatMat(0xfeae0f, { transparent: true, opacity: 1, side: T.DoubleSide, depthWrite: false });
    const discMat = flatMat(0xf5f4f1, { transparent: true, opacity: 0.05, side: T.DoubleSide, depthWrite: false });
    const flatOn = (geo, m, y) => {
      const o = new T.Mesh(geo, m);
      o.rotation.x = -Math.PI / 2;
      o.position.y = y;
      table.add(o);
      return o;
    };
    flatOn(new T.RingGeometry(3.55, 3.6, 160), tableMat, 0.002);
    flatOn(new T.RingGeometry(3.9, 3.915, 160), discMat, 0.002);
    table.userData.ticks = [];
    for (let i = 0; i < 72; i++) {
      const tick = flatOn(new T.PlaneGeometry(i % 6 ? 0.14 : 0.34, 0.022), discMat.clone(), 0.002);
      const a = (i * Math.PI) / 36;
      tick.position.set(Math.cos(a) * 4.2, 0.002, Math.sin(a) * 4.2);
      tick.rotation.z = -a;
      tick.material.userData.to = i % 6 ? 0.4 : 0.9; // every sixth tick is a bright one
      table.userData.ticks.push(tick.material);
    }

    // The floor: a mirror under a dark sheet, so reflections stay soft and never as bright as the real thing.
    // The studio and the wet road both stand on it.
    let wetFloor = null;
    if (T.Reflector) {
      wetFloor = new T.Reflector(new T.PlaneGeometry(400, 400), {
        textureWidth: 1024,
        textureHeight: 1024,
        color: 0x8a8884,
        clipBias: 0.003,
      });
      wetFloor.rotation.x = -Math.PI / 2;
      wetFloor.position.y = -0.004;
      scene.add(wetFloor);
    }
    const sheetMat = flatMat(STUDIO_BG, { transparent: true, opacity: wetFloor ? 0.8 : 1, depthWrite: false });
    const sheet = new T.Mesh(new T.PlaneGeometry(400, 400), sheetMat);
    sheet.rotation.x = -Math.PI / 2;
    sheet.position.y = -0.002;
    sheet.renderOrder = -3;
    scene.add(sheet);

    const glowTex = softGlow(T);
    const sprite = (parent, hex, x, y, z, w, h, opacity) => {
      const m = new T.Sprite(
        new T.SpriteMaterial({
          map: glowTex,
          color: col(hex),
          transparent: true,
          opacity,
          blending: T.AdditiveBlending,
          fog: false,
          depthWrite: false,
          toneMapped: false,
        }),
      );
      m.position.set(x, y, z);
      m.scale.set(w, h, 1);
      parent.add(m);
      return m;
    };
    // The studio: a line of light along the back wall, haze above it, and a pool of light on the floor
    const studio = new T.Group();
    scene.add(studio);
    const ledBar = new T.Mesh(new T.BoxGeometry(26, 0.07, 0.07), flatMat(0xfeae0f));
    ledBar.position.set(0, 0.45, -17);
    studio.add(ledBar);
    sprite(studio, 0xfeae0f, 0, 0.45, -17, 34, 1.6, 0.32);
    sprite(studio, 0x8a7a66, 0, 3.2, -16, 30, 30, 0.16);
    // The city behind the road: the skyline on a wide wall far away, soft points of light in front of it, and traffic passing
    const city = new T.Group();
    city.visible = false;
    scene.add(city);
    const wall = new T.Mesh(
      new T.PlaneGeometry(660, 103),
      new T.MeshBasicMaterial({ map: skyline(T), fog: false, toneMapped: false, depthWrite: false }),
    );
    wall.position.set(0, 51.2, -185);
    wall.renderOrder = -8;
    city.add(wall);
    let seed = 7;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647; // the same "random" lights every time
    for (let i = 0; i < 110; i++) {
      const a = rnd(),
        size = 0.7 + rnd() * 1.3;
      sprite(
        city,
        [0xffb44a, 0xffe2b0, 0xff7a3a, 0x9fc0ff][i % 4],
        -170 + rnd() * 340,
        0.5 + a * a * 7,
        -120 - rnd() * 60,
        size,
        size,
        0.75,
      );
    }
    const trails = [
      [-34, 26, 0xff3a22, 9],
      [9, 34, 0xff3a22, 13],
      [38, 18, 0xfff0d0, -16],
      [-12, 14, 0xfff0d0, -11],
    ].map(([x, len, hex, speed]) => Object.assign(sprite(city, hex, x, 0.7, -9, len, 0.22, 0.9), { userData: { speed } }));
    // Headlight glow for the built-in car, switched on when it reaches the road
    const beams = new T.Group();
    beams.visible = false;
    car.add(beams);
    for (const z of [0.36, -0.36]) {
      sprite(beams, 0xfff3d6, 2.37, 0.6, z, 0.8, 0.8, 0.85);
      sprite(beams, 0xfff3d6, 2.37, 0.6, z, 2.6, 2.6, 0.18);
    }

    // Road, hidden until loading finishes. It runs along the car's heading.
    const road = new T.Group();
    road.rotation.y = FACE;
    road.visible = false;
    scene.add(road);
    const fade = [],
      moving = [];
    const mat = (hex, to, extra) => {
      const m = flatMat(hex, Object.assign({ transparent: true, opacity: 0, depthWrite: false }, extra));
      fade.push([m, to]);
      return m;
    };
    const strip = (len, wid, m, x, y, z, order) => {
      const o = new T.Mesh(new T.PlaneGeometry(len, wid), m);
      o.rotation.x = -Math.PI / 2;
      o.position.set(x, y, z);
      o.renderOrder = order;
      road.add(o);
      return o;
    };
    // Plain asphalt, used only on the vehicle page. On the loading screen the wet floor shows through instead.
    const asphalt = flatMat(0x161412, { transparent: true, opacity: 0, depthWrite: false });
    strip(240, 10.4, asphalt, 0, 0, 0, 0);
    const sided = []; // things on one side of the road: its edge lines, lane marks and street lights
    sided.push(strip(240, 0.11, mat(0xfeae0f, 1), 0, 0.002, -5.0, 1));
    sided.push(strip(240, 0.11, mat(0xf5f4f1, 0.9), 0, 0.002, 5.0, 1)); // yellow on the driver's left, white on the right
    const dashMat = mat(0xf5f4f1, 0.85);
    for (let i = 0; i < 30; i++)
      for (const z of [1.75, -1.75]) {
        const dash = strip(1.7, 0.1, dashMat, -60 + i * 4, 0.003, z, 1);
        moving.push(dash);
        sided.push(dash);
      }
    const postMat = mat(0x403d37, 1),
      lampMat = mat(0xffc24a, 1),
      posts = [];
    for (let i = 0; i < 12; i++)
      for (const z of [6.3, -6.3]) {
        const post = new T.Group();
        post.position.set(-60 + i * 10, 0, z);
        const pole = new T.Mesh(new T.CylinderGeometry(0.035, 0.05, 3.2, 6), postMat);
        pole.position.y = 1.6;
        post.add(pole);
        const arm = new T.Mesh(new T.BoxGeometry(0.05, 0.05, 0.8), postMat);
        arm.position.set(0, 3.2, z > 0 ? -0.38 : 0.38);
        post.add(arm);
        const lamp = new T.Mesh(new T.BoxGeometry(0.12, 0.04, 0.34), lampMat);
        lamp.position.set(0, 3.17, z > 0 ? -0.62 : 0.62);
        post.add(lamp);
        road.add(post);
        moving.push(post);
        posts.push(post);
        sided.push(post);
      }
    const glow = new T.Sprite(
      new T.SpriteMaterial({
        map: blob(T, ["rgba(255,255,255,.9)", "rgba(255,255,255,.22)", "rgba(255,255,255,0)"]),
        color: col(0xfeae0f),
        transparent: true,
        opacity: 0,
        blending: T.AdditiveBlending,
        fog: false,
        depthWrite: false,
        toneMapped: false,
      }),
    );
    glow.position.set(-Math.cos(FACE) * 90, 0.5, Math.sin(FACE) * 90);
    glow.scale.set(60, 9, 1);
    glow.renderOrder = -1;
    scene.add(glow);
    fade.push([glow.material, 0.55]);

    let cw = 0,
      ch = 0,
      fit = 13.2;
    const size = () => {
      const w = canvas.clientWidth,
        h = canvas.clientHeight;
      if (!w || !h || (w === cw && h === ch)) return;
      cw = w;
      ch = h;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      fit = Math.max(13.2, 3.3 / (Math.tan((camera.fov * Math.PI) / 360) * camera.aspect)); // far enough back to fit the car on a tall phone screen
    };
    // Where the camera stands. In the studio it looks down a little at the turntable; on the road it sits lower.
    // k runs 0 to 1 through each scene, and the camera drifts in as it does.
    const view = (road, k) => {
      size();
      const d = fit * (road ? 1 - 0.12 * k : 1.03 - 0.03 * k);
      if (road) camera.position.set(0.09 * d, 0.104 * d - 0.02 * d * k, d);
      else camera.position.set(0.03 * d, 0.13 * d, d);
      camera.lookAt(0, road ? 0.6 : 0.55, 0);
      scene.fog.near = d + 3;
      scene.fog.far = d + (road ? 140 : 34);
    };
    const tableFade = (k) => {
      tableMat.opacity = k;
      discMat.opacity = 0.45 * k;
      table.userData.ticks.forEach((m) => (m.opacity = m.userData.to * k));
    };
    tableFade(1);
    view(false, 0);
    // Two bodies can stand on the turntable: your own car's model and the built-in car drawn in code (stock).
    // One is shown at a time, and the change from one to the other is animated while the loading screen is up.
    let shown = null,
      leaving = null,
      morphAt = 0;
    stock.userData.full = { scale: 1, at: new T.Vector3() };
    // Get a downloaded model ready: stand it up, lay it along the car's length, point its nose forward, and size it like the stock car
    function prepare(root, body) {
      // holder: size and place.  turn: point the nose forward.  stand: stand the car up.
      const holder = new T.Group(),
        turn = new T.Group(),
        stand = new T.Group();
      holder.add(turn);
      turn.add(stand);
      stand.add(root);
      const measure = () => {
        holder.updateMatrixWorld(true);
        const box = new T.Box3().setFromObject(turn);
        return { box, size: box.getSize(new T.Vector3()), mid: box.getCenter(new T.Vector3()) };
      };
      const tip = (axis, angle) => stand.quaternion.premultiply(new T.Quaternion().setFromAxisAngle(axis, angle));
      const X = new T.Vector3(1, 0, 0),
        Z = new T.Vector3(0, 0, 1);
      let m = measure();
      if (!isFinite(m.size.x) || m.size.x + m.size.y + m.size.z <= 0) return null;

      // 1. Stand it up. A car is lower than it is long or wide, so its shortest side must point up.
      //    Some creators save models with a different "up", so they load lying on their side.
      if (m.size.x < m.size.y && m.size.x <= m.size.z)
        tip(Z, Math.PI / 2); // height was along x
      else if (m.size.z < m.size.y && m.size.z < m.size.x) tip(X, -Math.PI / 2); // height was along z
      m = measure();

      // 2. Right way up? The roof is shorter than the body, so the narrow end belongs on top.
      const pts = [],
        p = new T.Vector3();
      root.traverse((o) => {
        const pos = o.isMesh && o.geometry.attributes.position;
        if (!pos) return;
        for (let i = 0, step = Math.max(1, Math.floor(pos.count / 300)); i < pos.count; i += step)
          pts.push(p.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld).clone());
      });
      const spread = (list) => {
        // the longest horizontal extent of these points
        const lo = { x: Infinity, z: Infinity },
          hi = { x: -Infinity, z: -Infinity };
        for (const q of list)
          for (const k of ["x", "z"]) {
            lo[k] = Math.min(lo[k], q[k]);
            hi[k] = Math.max(hi[k], q[k]);
          }
        return list.length ? Math.max(hi.x - lo.x, hi.z - lo.z) : 0;
      };
      const slab = 0.2 * m.size.y;
      const top = spread(pts.filter((q) => q.y > m.box.max.y - slab)),
        bottom = spread(pts.filter((q) => q.y < m.box.min.y + slab));
      if (top > bottom * 1.15) {
        tip(X, Math.PI);
        m = measure();
      } // upside down: roll it over

      // 3. Lay it along the road (the x axis).
      if (m.size.z > m.size.x) {
        turn.rotation.y = Math.PI / 2;
        m = measure();
      }
      // Which end is the front? Part names say so on many models ("wheel_front_left"). Failing that, the cabin sits behind the middle on most cars.
      const front = [],
        rear = [],
        high = [],
        point = new T.Vector3(),
        roofLine = m.box.min.y + 0.72 * m.size.y;
      root.traverse((o) => {
        const name = (o.name || "").toLowerCase();
        if (o !== root && /front|hood|bonnet|headlight|grill|windshield|(^|[^a-z])f[lr]([^a-z]|$)/.test(name))
          front.push(new T.Box3().setFromObject(o).getCenter(point).x);
        else if (o !== root && /rear|back|trunk|tail|boot|exhaust|(^|[^a-z])r[lr]([^a-z]|$)/.test(name))
          rear.push(new T.Box3().setFromObject(o).getCenter(point).x);
        const pos = o.isMesh && o.geometry.attributes.position;
        if (!pos) return;
        for (let i = 0, step = Math.max(1, Math.floor(pos.count / 300)); i < pos.count; i += step) {
          point.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld);
          if (point.y > roofLine) high.push(point.x);
        }
      });
      const avg = (list) => list.reduce((sum, x) => sum + x, 0) / list.length;
      let nose = 1;
      if (front.length && rear.length && Math.abs(avg(front) - avg(rear)) > 0.05 * m.size.x) nose = Math.sign(avg(front) - avg(rear));
      else if (high.length > 8 && Math.abs(avg(high) - m.mid.x) > 0.015 * m.size.x)
        nose = (/pickup|truck/i.test(body || "") ? 1 : -1) * Math.sign(avg(high) - m.mid.x);
      if (nose < 0) {
        turn.rotation.y += Math.PI;
        m = measure();
      }
      const k = 4.6 / m.size.x;
      holder.scale.setScalar(k);
      holder.position.set(-m.mid.x * k, -m.box.min.y * k, -m.mid.z * k);
      holder.userData.full = { scale: k, at: holder.position.clone() };
      holder.visible = false;
      return holder;
    }
    // A body at a fraction of its full size, growing out of (or shrinking into) the middle of the turntable
    const place = (o, grown) => {
      o.scale.setScalar(o.userData.full.scale * Math.max(0.001, grown));
      o.position.copy(o.userData.full.at).multiplyScalar(grown);
    };
    const putAway = (o) => {
      o.visible = false;
      place(o, 1);
      if (o !== stock) car.remove(o); // an old model of your car isn't needed again
    };
    const settle = () => {
      if (leaving) putAway(leaving);
      leaving = null;
      morphAt = 0;
      if (shown) place(shown, 1);
    };
    function show(next, animate) {
      if (next === shown) return;
      settle(); // finish any change still under way
      if (!next.parent) car.add(next);
      next.visible = true;
      leaving = shown;
      shown = next;
      beams.visible = road.visible && !asphalt.opacity && shown === stock;
      if (animate) {
        morphAt = performance.now();
        morph(morphAt);
      } else settle();
    }
    // The change itself: over most of a second the old body shrinks away as the new one grows out of it.
    const MORPH_MS = 900;
    function morph(now) {
      if (!morphAt) return 0;
      const k = Math.min(1, (now - morphAt) / MORPH_MS),
        grown = 1 - Math.pow(1 - k, 3);
      place(shown, grown);
      if (leaving) place(leaving, 1 - grown);
      if (k === 1) {
        settle();
        return 0;
      }
      return Math.sin(k * Math.PI); // 0 at both ends, 1 in the middle: how much extra spin to add
    }
    function setModel(root, body, animate) {
      const next = prepare(root, body);
      if (!next) return;
      show(next, animate);
    }
    const clearModel = () => {
      show(stock, false);
    }; // back to the built-in car

    show(stock, false); // the built-in car is there from the first frame; your own car's model grows out of it when it arrives
    // Turn the wheels for a distance driven, in meters
    const spin = (meters) => wheels.forEach((w) => (w.rotation.z -= meters / 0.34));
    // Leave the studio for the road: other lighting, other floor, the turntable gone
    function toRoad(heading) {
      studio.visible = table.visible = false;
      road.visible = city.visible = true;
      road.rotation.y = car.rotation.y = heading;
      sided.forEach((o) => (o.visible = o.position.z * Math.cos(heading) < 0)); // only the far side of the road: nothing crosses in front of the car
      fade.forEach(([m, to]) => (m.opacity = to));
      scene.environment = nightEnv;
      scene.background.copy(col(ROAD_BG));
      scene.fog.color.copy(col(ROAD_BG));
      sheetMat.color.copy(col(ROAD_BG));
      if (wetFloor) sheetMat.opacity = 0.5; // a wet road reflects more than a studio floor
      beams.visible = shown === stock;
    }
    // Onto the vehicle page: plain asphalt, no mirror, no backdrop, and the page's own color showing through behind
    function toPage() {
      studio.visible = table.visible = city.visible = sheet.visible = beams.visible = false;
      if (wetFloor) wetFloor.visible = false;
      road.visible = true;
      sided.forEach((o) => (o.visible = true));
      asphalt.opacity = 1;
      fade.forEach(([m, to]) => (m.opacity = to));
      scene.environment = studioEnv; // neutral light again, so the car's own color shows on the page
      scene.background = null;
    }
    // A small copy of the built-in car, turning on the spot, for pages that are waiting on data. It's drawn by this same renderer into a
    // little off-screen picture and copied to the page, so it costs no second 3D context and nothing to download.
    function mini(cv) {
      const W = 224,
        H = 140,
        target = new T.WebGLRenderTarget(W, H);
      target.texture.encoding = T.sRGBEncoding;
      const small = new T.Scene(),
        turn = new T.Group(),
        copy = stock.clone(true),
        eye = new T.PerspectiveCamera(30, W / H, 0.1, 50);
      copy.visible = true;
      copy.scale.setScalar(1);
      turn.add(copy);
      const sun = new T.DirectionalLight(0xfff4e0, 1.6);
      sun.position.set(4, 7, 6);
      small.add(turn, new T.AmbientLight(0xffffff, 0.5), sun, rim.clone());
      small.environment = studioEnv;
      eye.position.set(0, 2.0, 7.6);
      eye.lookAt(0, 0.68, 0);
      const raw = new Uint8Array(W * H * 4),
        img = new ImageData(W, H),
        pen = cv.getContext("2d");
      cv.width = W;
      cv.height = H;
      let on = true;
      const step = (now) => {
        if (!on) return;
        turn.rotation.y = now / 650;
        const alpha = renderer.getClearAlpha();
        renderer.setClearAlpha(0);
        renderer.setRenderTarget(target);
        renderer.clear();
        renderer.render(small, eye);
        renderer.readRenderTargetPixels(target, 0, 0, W, H, raw);
        renderer.setRenderTarget(null);
        renderer.setClearAlpha(alpha);
        for (let y = 0; y < H; y++) img.data.set(raw.subarray((H - 1 - y) * W * 4, (H - y) * W * 4), y * W * 4); // the picture comes back upside down
        pen.putImageData(img, 0, 0);
        requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
      return () => {
        on = false;
        target.dispose();
      };
    }
    return {
      renderer,
      scene,
      camera,
      car,
      moving,
      trails,
      view,
      setModel,
      clearModel,
      morph,
      spin,
      toRoad,
      toPage,
      road,
      glow,
      posts,
      mini,
    };
  }
  try {
    g = build();
  } catch (e) {
    console.warn("3D loading screen unavailable:", e);
    g = null;
  }
  if (!g) {
    $("gl").remove();
    $("stage").insertAdjacentHTML("beforeend", `<div class="flat">${OUTLINE_CAR}</div>`);
  }

  // "Flip the car around" turns the car and its road round together, so you see the car from the other end and it still drives nose-first.
  // The camera stays put: flipped, the car shows its tail and drives away from you instead of toward you.
  let flipped = false,
    flipNext = null;
  const face = () => FACE + (flipped ? Math.PI : 0);
  function turnScene(on) {
    if (!g) return;
    if (!done) {
      flipNext = !!on; // takes effect when the picture cuts to the road, or when the car lands on the page
      return;
    }
    flipped = !!on;
    g.road.rotation.y = g.car.rotation.y = face();
  }
  function to(next) {
    phase = next;
    phaseT = performance.now();
  }
  const ease = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
  // The cut from the studio to the road happens behind a quick dip to black
  function leaveStudio() {
    if (onRoad) return;
    onRoad = true;
    if (flipNext !== null) {
      flipped = flipNext;
      flipNext = null;
    }
    if (g) g.toRoad(face());
  }
  function frame(now) {
    if (done) return;
    const dt = Math.min(0.05, (now - lastT) / 1000),
      k = (ms) => Math.min(1, (now - phaseT) / ms);
    lastT = now;
    let speed = 0,
      cam = 0; // road speed under the car, and how far the camera has drifted in
    const changing = g ? g.morph(now) : 0; // one car is turning into another (finishes in any phase)
    if (phase === "load") {
      const p = Math.min(0.9, ((now - t0) / 2800) * 0.9);
      $("lbar").style.width = p * 100 + "%";
      $("lpct").textContent = Math.round(p * 100) + "%";
      $("lmsg").textContent = noteText || MSGS[Math.min(3, Math.floor(p * 4.4))];
      cam = Math.min(1, (now - t0) / 6000);
      if (g) {
        g.car.rotation.y += dt * (0.55 + 9 * changing); // it spins up through a change of car
      }
      // Leave when the first reading is in and the car is built and in place. Don't wait forever: 7 s with no model coming, 45 s for a download.
      const carReady = !changing;
      if ((isReady && !waits && carReady && now - t0 > 2800) || now - t0 > (waits ? 45000 : 7000)) {
        $("lbar").style.width = "100%";
        $("lpct").textContent = "100%";
        $("lmsg").textContent = MSGS[4];
        el.classList.add("drive");
        to("cut");
      }
    } else if (phase === "cut") {
      // dip to black, swap the studio for the road at the darkest moment, and come back up already rolling
      const e = k(560);
      blink.style.opacity = e < 0.5 ? e * 2 : 2 - e * 2;
      if (e >= 0.5) leaveStudio();
      cam = onRoad ? 0 : 1;
      speed = onRoad ? 6 : 0;
      if (e === 1) to("drive");
    } else if (phase === "drive") {
      // pick up speed as the camera closes in
      cam = ease(k(1900));
      speed = 6 + 16 * k(1900);
      if (g) g.car.position.y = Math.sin(now / 60) * 0.004;
      if (k(1900) === 1) {
        el.classList.add("gone");
        to("exit");
      }
    } else if (phase === "exit") {
      // pull away past the camera as the dashboard fades in
      cam = 1;
      speed = 24;
      const e = k(750) * k(750);
      if (g) {
        g.car.position.x = Math.cos(face()) * e * 8;
        g.car.position.z = -Math.sin(face()) * e * 8;
      } // always nose-first: toward the camera, or away from it when flipped
      if (k(750) === 1) {
        done = true;
        toHero();
        return;
      }
    }
    if (g) {
      g.view(onRoad, cam);
      g.spin(speed * dt);
      g.moving.forEach((o) => {
        o.position.x -= speed * dt;
        if (o.position.x < -60) o.position.x += 120;
      });
      if (onRoad) g.trails.forEach((trail) => (trail.position.x += trail.userData.speed * dt)); // distant traffic drifts by
      g.renderer.render(g.scene, g.camera);
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
  el.onclick = () => {
    if (phase === "exit") return;
    el.classList.add("drive", "gone");
    blink.style.opacity = 0;
    leaveStudio();
    to("exit");
  }; // tap to skip

  // ---------- After loading: the same 3D car moves onto the vehicle page ----------
  // It stands on its road. Drag sideways to look around it. While the car is driving, the road runs under it at the car's real speed.
  // Nothing is drawn while everything is still: a frame is drawn only when something moves, changes or resizes.
  const HERO_HEADING = -0.42; // nose to the right, turned a little toward you
  let hero = false,
    rig = null,
    spin = 0,
    dragX = null,
    frameId = 0,
    heroW = 0,
    heroH = 0,
    roadSpeed = 0,
    lastFrame = 0,
    carTall = 1.45;
  function frameCamera(w, h) {
    // Far enough back that the whole car fits at any angle and stands about a third of the picture tall,
    // with the tires low in the frame so the name and status above stay clear of it.
    heroW = w;
    heroH = h;
    g.renderer.setSize(w, h, false);
    const cam = g.camera;
    cam.fov = 24;
    cam.aspect = w / h;
    const half = Math.tan((cam.fov * Math.PI) / 360),
      d = Math.max(3.0 / (half * cam.aspect), carTall / (0.56 * half));
    const tall = 2 * d * half; // how much height the camera sees at the car
    cam.position.set(0, 0.27 * tall + 0.16 * d, d);
    cam.lookAt(0, 0.27 * tall, 0);
    cam.updateProjectionMatrix();
    g.scene.fog.near = d + 5;
    g.scene.fog.far = d + 55;
  }
  function heroFrame(now) {
    frameId = 0;
    const box = g.renderer.domElement.getBoundingClientRect(),
      w = Math.round(box.width),
      h = Math.round(box.height);
    if (!w || !h) {
      lastFrame = 0;
      return;
    } // the vehicle page isn't on screen
    if (w !== heroW || h !== heroH) frameCamera(w, h);
    const dt = lastFrame ? Math.min(0.05, (now - lastFrame) / 1000) : 0;
    lastFrame = now;
    if (dragX === null) {
      rig.rotation.y += spin;
      spin *= 0.93;
    } // keeps turning a moment after you let go
    if (roadSpeed) {
      g.spin(roadSpeed * dt);
      g.moving.forEach((o) => {
        o.position.x -= roadSpeed * dt;
        if (o.position.x < -60) o.position.x += 120;
      });
    }
    g.renderer.render(g.scene, g.camera);
    if (dragX !== null || Math.abs(spin) > 0.0004 || roadSpeed) paint();
    else lastFrame = 0;
  }
  function paint() {
    if (hero && !frameId) frameId = requestAnimationFrame(heroFrame);
  }
  function measureCar() {
    // a van is taller than a coupe: the camera backs off to suit
    const T = window.THREE,
      box = new T.Box3().setFromObject(g.car);
    carTall = Math.max(1.2, Math.min(3, box.max.y));
    heroW = 0;
  }
  function toHero() {
    el.remove();
    if (!g) return;
    const T = window.THREE,
      box = $("car"),
      canvas = g.renderer.domElement;
    // One group holds the car and its road, so turning it looks like walking around the car
    rig = new T.Group();
    g.scene.add(rig);
    rig.add(g.car, g.road, g.glow);
    if (flipNext !== null) {
      flipped = flipNext;
      flipNext = null;
    }
    g.toPage();
    g.car.position.set(0, 0, 0);
    g.car.rotation.y = g.road.rotation.y = face();
    rig.rotation.y = HERO_HEADING - FACE;
    g.posts.forEach((post) => (post.visible = false)); // no street lights here
    g.scene.fog.color.set(0x1c1917).convertSRGBToLinear(); // far road fades into the page's own color
    measureCar();
    box.textContent = "";
    box.classList.add("three");
    $("hero").classList.add("has3d");
    box.appendChild(canvas);
    box.onpointerdown = (e) => {
      dragX = e.clientX;
      spin = 0;
      box.setPointerCapture(e.pointerId);
      paint();
    };
    box.onpointermove = (e) => {
      if (dragX === null) return;
      spin = (e.clientX - dragX) * 0.011;
      dragX = e.clientX;
      rig.rotation.y += spin;
    };
    box.onpointerup = box.onpointercancel = () => {
      dragX = null;
    };
    hero = true;
    new ResizeObserver(paint).observe(box);
    paint();
  }

  return {
    isFlat: !g, // no 3D in this browser: the page draws the outline car instead
    paint, // draw the car again, e.g. after its page comes back on screen
    // The small turning car for a page that's loading. Returns a function that stops it.
    showSmallCar(canvas) {
      try {
        if (g) return g.mini(canvas);
      } catch (error) {
        console.warn("Small 3D car:", error);
      }
      const flatCar = document.createElement("div");
      flatCar.className = "flatcar";
      flatCar.innerHTML = OUTLINE_CAR;
      canvas.hidden = true;
      canvas.after(flatCar); // no 3D here: the line drawing turns instead
      return () => {
        flatCar.remove();
        canvas.hidden = false;
      };
    },
    clearModel() {
      if (g) {
        g.clearModel();
        turnScene(false);
        if (hero) measureCar();
        paint();
      }
    },
    // The road runs under the car at the car's own speed, in meters a second.
    drive(speedMph) {
      roadSpeed = Math.min(24, (speedMph || 0) * 0.447);
      paint();
    },
    // The loading screen ends once the first reading is in and nothing is holding it, like a car model still loading.
    dataIsReady() {
      isReady = true;
    },
    holdLoading() {
      waits++;
    },
    releaseLoading() {
      waits = Math.max(0, waits - 1);
      if (!waits) noteText = "";
    },
    setLoadingText(text) {
      if (phase === "load") noteText = text;
    },
    // On the loading screen the built-in car turns into the model. Later it's swapped in place.
    setModel(model, isFlipped, body) {
      if (!g) return;
      try {
        g.setModel(model, body, !done && phase === "load");
        turnScene(isFlipped);
        if (hero) measureCar();
        paint();
      } catch (error) {
        console.warn("3D car model:", error);
      }
    },
  };
})();
