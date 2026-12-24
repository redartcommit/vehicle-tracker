// Picks the closest free Sketchfab model for a car: the make must match, then the model counts most, then the closest year.
// Nothing here touches the page, so pick_model.mjs can run the same code from the command line.

const SKETCHFAB = "https://api.sketchfab.com/v3";
const RULED_OUT = -1;
const LOWEST_USABLE_SCORE = 90;
const MAX_CHOICES = 6;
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

const simplify = (text) =>
  (text || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

// Does the text mention this word or phrase? Short ones must stand alone, longer ones may be run together ("f150").
function mentions(text, phrase) {
  const wanted = simplify(phrase);
  if (!wanted) return false;
  if ((" " + text + " ").includes(" " + wanted + " ")) return true;
  const runTogether = wanted.replace(/ /g, "");
  return runTogether.length >= 4 && text.replace(/ /g, "").includes(runTogether);
}

// The names a car may go by in a model's title: every spelling of its make, and its series and model family.
export function namesToMatch(car) {
  const make = simplify(car.make);
  return { ...car, makes: [make, ...(MAKE_ALIASES[make] || [])], models: [car.series, car.family || car.model].filter(Boolean) };
}

export function scoreModel(model, car) {
  const name = simplify(model.name);
  const nameAndTags = simplify(model.name + " " + (model.tags || []).map((tag) => tag.name).join(" "));
  const file = model.archives && (model.archives.glb || model.archives.gltf);
  const faces = model.faceCount || 0;
  if (!model.isDownloadable || !file || faces < 2500 || faces > 1500000 || file.size > 60e6) return RULED_OUT;
  if (!car.makes.some((make) => mentions(nameAndTags, make))) return RULED_OUT;

  let score = 100;
  if (car.models.some((carModel) => mentions(name, carModel))) score += 60;
  else if (car.models.some((carModel) => mentions(nameAndTags, carModel))) score += 50;
  const years = (model.name.match(/\b(19[5-9]\d|20[0-4]\d)\b/g) || []).map(Number);
  if (car.year && years.length) {
    const yearsOff = Math.min(...years.map((year) => Math.abs(year - car.year)));
    score += Math.max(0, 20 - 4 * yearsOff);
  }
  if (NOT_A_CAR.test(name)) score -= 70;
  if (!OTHER_BODY.test(simplify(car.body)) && OTHER_BODY.test(name)) score -= 30;
  if (MODIFIED.test(name)) score -= 12; // prefer the stock car

  // Quality: models other people liked and looked at, with real textures, tend to be the well-made ones.
  score += Math.min(10, Math.log10(1 + (model.likeCount || 0)) * 4); // 9 likes ≈ +4, 99 likes ≈ +8
  score += Math.min(6, Math.log10(1 + (model.viewCount || 0)) * 1.5); // 1,000 views ≈ +4.5
  if (file.textureCount > 0) score += 4; // painted, not just flat colors
  if (model.staffpickedAt) score += 5;
  if (file.size > 40e6) score -= 3;
  return score;
}

function searchPhrases(car) {
  const make = simplify(car.make);
  const shortMake = (MAKE_ALIASES[make] || [make])[0];
  const family = car.family || car.model || "";
  const phrases = [`${shortMake} ${car.series || ""}`, `${shortMake} ${family}`, `${shortMake} ${family} ${car.year || ""}`, shortMake];
  return [...new Set(phrases.map((phrase) => phrase.replace(/\s+/g, " ").trim()))];
}

// The best matches, closest first.
export async function findModels(car, getJson) {
  const found = new Map();
  for (const phrase of searchPhrases(car)) {
    try {
      const page = await getJson(`${SKETCHFAB}/search?type=models&downloadable=true&count=24&q=${encodeURIComponent(phrase)}`);
      for (const model of page.results || []) if (!found.has(model.uid)) found.set(model.uid, model);
    } catch {}
  }
  const wanted = namesToMatch(car);
  return [...found.values()]
    .map((model) => ({ model, score: scoreModel(model, wanted) }))
    .filter(({ score }) => score >= LOWEST_USABLE_SCORE)
    .sort((a, b) => b.score - a.score)
    .slice(0, MAX_CHOICES)
    .map(({ model, score }) => ({
      uid: model.uid,
      name: model.name,
      author: model.user.displayName || model.user.username,
      authorUrl: model.user.profileUrl,
      url: model.viewerUrl,
      license: (model.license && model.license.label) || "Creative Commons",
      faces: model.faceCount,
      score: Math.round(score),
    }));
}
