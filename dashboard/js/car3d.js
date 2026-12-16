// The 3D car: the loading screen, the car on the vehicle page, and the small car shown while a page loads.

import { $, LINE_ART } from "./util.js";

// ---------- Loading screen: the car spins on a turntable, then faces front and drives off down a road ----------

export const Splash = (() => {
  const el = $("splash"),
    FACE = -Math.PI / 2 + 0.1; // final heading: front toward the camera, a touch off-center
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
    spinFrom = 0,
    spinTo = 0;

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
    const scene = new T.Scene();
    scene.fog = new T.Fog(col(0x292521), 12, 44);
    const camera = new T.PerspectiveCamera(46, 1, 0.1, 200);

    // Studio reflections: a dark room with a bright horizon and three light panels
    const cv = document.createElement("canvas");
    cv.width = 512;
    cv.height = 256;
    const c = cv.getContext("2d");
    const gr = c.createLinearGradient(0, 0, 0, 256);
    [
      [0, "#6b655c"],
      [0.4, "#26221e"],
      [0.5, "#fff6e0"],
      [0.58, "#141210"],
      [1, "#050505"],
    ].forEach((q) => gr.addColorStop(q[0], q[1]));
    c.fillStyle = gr;
    c.fillRect(0, 0, 512, 256);
    c.fillStyle = "#fffdf6";
    [
      [30, 40, 130, 34],
      [220, 26, 110, 30],
      [370, 46, 110, 32],
    ].forEach((q) => c.fillRect(q[0], q[1], q[2], q[3]));
    const envTex = new T.CanvasTexture(cv);
    envTex.mapping = T.EquirectangularReflectionMapping;
    envTex.encoding = T.sRGBEncoding;
    const pm = new T.PMREMGenerator(renderer);
    scene.environment = pm.fromEquirectangular(envTex).texture;
    pm.dispose();
    scene.add(new T.AmbientLight(0xffffff, 0.3));
    const key = new T.DirectionalLight(0xfff4e0, 1.6);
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
    car.add(stock); // stock = the built-in car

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
    flatOn(new T.CircleGeometry(2.9, 72), discMat, 0.001);
    flatOn(new T.RingGeometry(2.87, 2.93, 96), tableMat, 0.002);
    for (let i = 0; i < 36; i++) {
      const tick = flatOn(new T.PlaneGeometry(i % 3 ? 0.1 : 0.22, 0.02), discMat.clone(), 0.002);
      tick.material.opacity = 0.5;
      const a = (i * Math.PI) / 18;
      tick.position.set(Math.cos(a) * 3.14, 0.002, Math.sin(a) * 3.14);
      tick.rotation.z = -a;
      table.userData.ticks = (table.userData.ticks || []).concat(tick.material);
    }

    // Road, hidden until loading finishes. It runs along the car's final heading.
    const road = new T.Group();
    road.rotation.y = FACE;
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
    strip(240, 10.4, mat(0x161412, 1), 0, 0, 0, 0);
    strip(240, 0.11, mat(0xfeae0f, 1), 0, 0.002, -5.0, 1);
    strip(240, 0.11, mat(0xf5f4f1, 0.9), 0, 0.002, 5.0, 1); // yellow on the driver's left, white on the right
    const dashMat = mat(0xf5f4f1, 0.85);
    for (let i = 0; i < 30; i++) for (const z of [1.75, -1.75]) moving.push(strip(1.7, 0.1, dashMat, -60 + i * 4, 0.003, z, 1));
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
      fit = 12;
    const size = () => {
      const w = canvas.clientWidth,
        h = canvas.clientHeight;
      if (!w || !h || (w === cw && h === ch)) return;
      cw = w;
      ch = h;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      fit = Math.max(9, 2.7 / (Math.tan((camera.fov * Math.PI) / 360) * camera.aspect));
    }; // far enough back to fit the car side-on
    const view = (k) => {
      size();
      const d = fit + (8.7 - fit) * k,
        h = 2.7 + (1.35 - 2.7) * k,
        look = 0.3 + (0.95 - 0.3) * k;
      camera.position.set(0, h, d);
      camera.lookAt(0, look, 0);
      scene.fog.near = d + 4;
      scene.fog.far = d + 46;
    };
    const tableFade = (k) => {
      tableMat.opacity = k;
      discMat.opacity = 0.05 * k;
      table.userData.ticks.forEach((m) => (m.opacity = 0.5 * k));
    };
    view(0);
    // Swap in a downloaded model: lay it along the car's length, point its nose forward, and size it like the stock car
    let custom = null,
      full = null,
      morphAt = 0;
    function setModel(root, body, animate) {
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
      if (!isFinite(m.size.x) || m.size.x + m.size.y + m.size.z <= 0) return;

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
      if (custom) car.remove(custom);
      custom = holder;
      car.add(holder);
      full = { scale: k, at: holder.position.clone() };
      if (animate) {
        morphAt = performance.now();
        morph(morphAt);
      } else {
        morphAt = 0;
        stock.visible = false;
        stock.scale.setScalar(1);
      }
    }
    // Turning the built-in car into the real model: over most of a second the built-in car shrinks away as the model grows out of it.
    const MORPH_MS = 900;
    function morph(now) {
      if (!morphAt || !custom) return 0;
      const k = Math.min(1, (now - morphAt) / MORPH_MS),
        grown = 1 - Math.pow(1 - k, 3);
      custom.scale.setScalar(full.scale * Math.max(0.001, grown));
      custom.position.copy(full.at).multiplyScalar(grown);
      stock.scale.setScalar(Math.max(0.001, 1 - grown));
      if (k === 1) {
        stock.visible = false;
        stock.scale.setScalar(1);
        morphAt = 0;
        return 0;
      }
      return Math.sin(k * Math.PI); // 0 at both ends, 1 in the middle: how much extra spin to add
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
      small.add(turn, new T.AmbientLight(0xffffff, 0.5), key.clone(), rim.clone());
      small.environment = scene.environment;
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
    const clearModel = () => {
      if (custom) car.remove(custom);
      custom = null;
      morphAt = 0;
      stock.visible = true;
      stock.scale.setScalar(1);
    }; // back to the built-in car
    return {
      renderer,
      scene,
      camera,
      car,
      wheels,
      moving,
      fade,
      tableFade,
      view,
      setModel,
      clearModel,
      morph,
      table,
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
    $("stage").insertAdjacentHTML("beforeend", `<div class="flat">${LINE_ART}</div>`);
  }

  // "Flip the car around" turns the car and its road round together, so you see the car from the other end and it still drives nose-first.
  // The camera stays put: flipped, the car shows its tail and drives away from you instead of toward you.
  let flipped = false,
    flipNext = null;
  const face = () => FACE + (flipped ? Math.PI : 0);
  function turnScene(on) {
    if (!g) return;
    if (!done && phase !== "load") {
      flipNext = !!on;
      return;
    } // mid-takeoff: wait until the car has landed on the page
    flipped = !!on;
    g.road.rotation.y = face();
    if (hero) g.car.rotation.y = face();
  }
  function to(next) {
    phase = next;
    phaseT = performance.now();
  }
  const ease = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
  function frame(now) {
    if (done) return;
    const dt = Math.min(0.05, (now - lastT) / 1000),
      k = (ms) => Math.min(1, (now - phaseT) / ms);
    lastT = now;
    let speed = 0,
      cam = 0; // road speed under the car, and how far the camera has moved in
    const changing = g ? g.morph(now) : 0; // the built-in car is turning into the real model (finishes in any phase)
    if (phase === "load") {
      const p = Math.min(0.9, ((now - t0) / 2800) * 0.9);
      $("lbar").style.width = p * 100 + "%";
      $("lpct").textContent = Math.round(p * 100) + "%";
      $("lmsg").textContent = noteText || MSGS[Math.min(3, Math.floor(p * 4.4))];
      if (g) g.car.rotation.y += dt * (0.95 + 9 * changing); // it spins up through the change
      // Leave when the first reading is in and the car's model is built and in place. Don't wait forever: 7 s with no model coming, 45 s for a download.
      if ((isReady && !waits && !changing && now - t0 > 2800) || now - t0 > (waits ? 45000 : 7000)) {
        $("lbar").style.width = "100%";
        $("lpct").textContent = "100%";
        $("lmsg").textContent = MSGS[4];
        if (g) {
          const f = face();
          spinFrom = g.car.rotation.y;
          spinTo = f + Math.ceil((spinFrom - f) / (2 * Math.PI)) * 2 * Math.PI;
          if (spinTo - spinFrom < 1.5) spinTo += 2 * Math.PI;
        }
        el.classList.add("drive");
        to("turn");
      }
    } else if (phase === "turn") {
      // swing round to face front while the road fades in
      const e = ease(k(1500));
      cam = e;
      if (g) {
        g.car.rotation.y = spinFrom + (spinTo - spinFrom) * e;
        g.fade.forEach(([m, o]) => (m.opacity = o * e));
        g.tableFade(1 - e);
      }
      speed = 5 * e;
      if (k(1500) === 1) to("drive");
    } else if (phase === "drive") {
      // pick up speed
      cam = 1;
      speed = 5 + 17 * k(1900);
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
      g.view(cam);
      g.wheels.forEach((w) => (w.rotation.z -= (speed * dt) / 0.34));
      g.moving.forEach((o) => {
        o.position.x -= speed * dt;
        if (o.position.x < -60) o.position.x += 120;
      });
      g.renderer.render(g.scene, g.camera);
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
  el.onclick = () => {
    if (phase !== "exit") {
      el.classList.add("drive", "gone");
      to("exit");
    }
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
      g.wheels.forEach((wheel) => (wheel.rotation.z -= (roadSpeed * dt) / 0.34));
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
    g.car.position.set(0, 0, 0);
    g.car.rotation.y = g.road.rotation.y = face();
    rig.rotation.y = HERO_HEADING - FACE;
    g.table.visible = false;
    g.posts.forEach((post) => (post.visible = false)); // no turntable or street lights here
    g.fade.forEach(([m, to]) => (m.opacity = to));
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
    paint, // draw the car again, e.g. after its page comes back on screen
    mini(cv) {
      // the small turning car for a page that's loading; returns a function that stops it
      try {
        if (g) return g.mini(cv);
      } catch (e) {
        console.warn("Small 3D car:", e);
      }
      const flat = document.createElement("div");
      flat.className = "flatcar";
      flat.innerHTML = LINE_ART;
      cv.hidden = true;
      cv.after(flat); // no 3D here: the line drawing turns instead
      return () => {
        flat.remove();
        cv.hidden = false;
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
    drive(mph) {
      roadSpeed = Math.min(24, (mph || 0) * 0.447);
      paint();
    }, // the road's speed under the car, in meters a second
    ready() {
      isReady = true;
    },
    wait() {
      waits++;
    },
    done() {
      waits = Math.max(0, waits - 1);
      if (!waits) noteText = "";
    }, // hold the loading screen while the car model loads
    note(text) {
      if (phase === "load") noteText = text;
    },
    setModel(root, flip, body) {
      // on the loading screen the built-in car turns into the model; later it's swapped in place
      if (g)
        try {
          g.setModel(root, body, !done && phase === "load");
          turnScene(flip);
          if (hero) measureCar();
          paint();
        } catch (e) {
          console.warn("3D car model:", e);
        }
    },
  };
})();
