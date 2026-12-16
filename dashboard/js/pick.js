// Picks the closest free Sketchfab model for a car: the make must match, then the model counts most, then the closest year.
// Nothing here touches the page, so pick_model.mjs can run the same code from the command line.

const SKETCHFAB = "https://api.sketchfab.com/v3";
const norm = (s) =>
  (s || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
const MAKE_ALIASES = {
  "mercedes benz": ["mercedes", "benz"],
  chevrolet: ["chevy"],
  volkswagen: ["vw"],
  "land rover": ["range rover", "landrover"],
  "alfa romeo": ["alfa"],
  "rolls royce": ["rolls"],
  "aston martin": ["aston"],
};
const NOT_A_CAR =
  /\b(sign|logo|emblem|badge|key|keys|keychain|wheel|wheels|rim|rims|tire|tires|tyre|engine|motor|interior|seat|seats|steering|dashboard|cockpit|exhaust|brake|caliper|spoiler|bodykit|kit|grille|grill|mirror|door|bumper|headlight|headlights|taillight|plate|chassis|frame|diorama|garage|showroom|scene|pack|collection|set|track|city|crash|crashed|wreck|wrecked|destroyed|abandoned|rusty|burnt|damaged|broken|concept|formula|f1|kart|bike|motorcycle|bicycle|scooter|helmet|star|trophy)\b/;
const MODIFIED = /\b(nascar|race|racing|rally|drift|custom|tuned|widebody|police|taxi|lowrider|monster)\b/;
const OTHER_BODY = /\b(truck|bus|van|tractor|trailer|lorry|ambulance|limo|limousine|unimog|actros|sprinter)\b/;

// Does the text mention this word or phrase? Short ones must stand alone, longer ones may be run together ("f150").
function mentions(text, phrase) {
  const p = norm(phrase);
  if (!p) return false;
  if ((" " + text + " ").includes(" " + p + " ")) return true;
  const tight = p.replace(/ /g, "");
  return tight.length >= 4 && text.replace(/ /g, "").includes(tight);
}
function scoreModel(m, car) {
  const name = norm(m.name),
    text = norm(m.name + " " + (m.tags || []).map((t) => t.name).join(" "));
  const glb = m.archives && (m.archives.glb || m.archives.gltf),
    faces = m.faceCount || 0;
  if (!m.isDownloadable || !glb || faces < 2500 || faces > 1500000 || glb.size > 60e6) return -1;
  if (!car.makes.some((a) => mentions(text, a))) return -1; // wrong make: never
  let s = 100;
  if (car.models.some((a) => mentions(name, a))) s += 60;
  else if (car.models.some((a) => mentions(text, a))) s += 50;
  const years = (m.name.match(/\b(19[5-9]\d|20[0-4]\d)\b/g) || []).map(Number);
  if (car.year && years.length) s += Math.max(0, 20 - 4 * Math.min(...years.map((y) => Math.abs(y - car.year)))); // each year off costs 4
  if (NOT_A_CAR.test(name)) s -= 70;
  if (!OTHER_BODY.test(norm(car.body)) && OTHER_BODY.test(name)) s -= 30;
  if (MODIFIED.test(name)) s -= 12; // prefer the stock car
  // Quality: models other people liked and looked at, with real textures, tend to be the well-made ones.
  s += Math.min(10, Math.log10(1 + (m.likeCount || 0)) * 4); // 9 likes ≈ +4, 99 likes ≈ +8
  s += Math.min(6, Math.log10(1 + (m.viewCount || 0)) * 1.5); // 1,000 views ≈ +4.5
  if (glb.textureCount > 0) s += 4; // painted, not just flat colors
  if (m.staffpickedAt) s += 5; // Sketchfab staff chose it
  if (glb.size > 40e6) s -= 3; // only very large files lose points
  return s;
}
export async function findModels(car, getJson) {
  const makeText = norm(car.make),
    family = car.family || car.model || "",
    series = car.series || "";
  car = Object.assign({}, car, { makes: [makeText].concat(MAKE_ALIASES[makeText] || []), models: [series, family].filter(Boolean) });
  const short = (MAKE_ALIASES[makeText] || [makeText])[0];
  const queries = [
    ...new Set(
      [`${short} ${series}`, `${short} ${family}`, `${short} ${family} ${car.year || ""}`, short].map((q) => q.replace(/\s+/g, " ").trim()),
    ),
  ];
  const seen = new Map();
  for (const q of queries) {
    try {
      const page = await getJson(`${SKETCHFAB}/search?type=models&downloadable=true&count=24&q=${encodeURIComponent(q)}`);
      for (const m of page.results || []) if (!seen.has(m.uid)) seen.set(m.uid, m);
    } catch (e) {}
  }
  return [...seen.values()]
    .map((m) => ({ m, score: scoreModel(m, car) }))
    .filter((x) => x.score >= 90)
    .sort((a, b) => b.score - a.score)
    .slice(0, 6)
    .map(({ m, score }) => ({
      uid: m.uid,
      name: m.name,
      author: m.user.displayName || m.user.username,
      authorUrl: m.user.profileUrl,
      url: m.viewerUrl,
      license: (m.license && m.license.label) || "Creative Commons",
      faces: m.faceCount,
      score: Math.round(score),
    }));
}
