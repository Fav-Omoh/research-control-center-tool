// Research Control Center — isometric office tower (Kenney CC0 assets, three.js).
// The building is static; people, papers, lights, tags, sounds and the side panel follow
// ui/state.json, which hub/server.py keeps fresh. ?demo previews a full inbox.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { boardHTML, boardMeta, itemsHTML, itemsMeta, wireBoard } from "./board.js?v=20261207a";
import { openDeck, openDeckPicker, armed } from "./deck.js?v=20261207a";
import { openLibrary } from "./library.js?v=20261207a";
import { openGallery } from "./gallery.js?v=20261207a";
import { openUsage, usageChip } from "./usage.js?v=20261207a";
import { openFock, unseen as fockUnseen } from "./fock.js?v=20261207a";
import { openHartree } from "./hartree.js?v=20261207a";
import { openBuilder } from "./builder.js?v=20261208b";
import { openMemory } from "./memory.js?v=20261207a";
import { openOutline } from "./outline.js?v=20261207a";
import { startMath } from "./math.js?v=20261207a";
import { startAttach } from "./attach.js?v=20261207a";
startMath();                                                      // $...$ in any text becomes a formula (KaTeX)
startAttach();                                                    // 📎 images in messages to Fock, Hartree and the lab master
import { projectsHTML, projectsMeta, wireProjects, refreshOpenProject } from "./projects.js?v=20261207a";
import { yaleLobby, yaleHQ } from "./yale.js?v=20261208a";
import { handsomeDan, notices } from "./cartoon.js?v=20261208a";
import { SITE, isOwner } from "./site.js?v=20261207a";                  // the owner's name and the clusters (site.env)
const YALE = SITE.theme === "yale";                                       // site.env RCC_THEME: the Yale touches
const LOCAL = SITE.local ? await import("./local.js?v=" + Date.now()).catch(() => null) : null;   // the lab's own (ui/local.js)

const KIT = {
  furniture: "/assets/kenney-furniture-kit/Models/GLTF format/",
  nature: "/assets/kenney-nature-kit/Models/GLTF format/",
  people: "/assets/kenney-mini-characters/Models/GLB format/",
  city: "/assets/kenney-city-kit-suburban/Models/GLB format/",
  cars: "/assets/kenney-car-kit/Models/GLB format/",
  pets: "/assets/kenney-cube-pets/Models/GLB format/",
};
const SOUND = "/assets/sfx/";   // Kenney CC0 sounds, converted to MP3 so Safari can play them
const MUSIC = {
  lofi: ["holizna-tokyo-sunset", "holizna-calm-currents", "holizna-peaceful-drift", "holizna-still-life",
         "holizna-waiting-around", "holizna-into-the-mist", "holizna-theta-frequency", "holizna-down-time",
         "holizna-2-hour-delay", "holizna-winter-blues", "holizna-first-snow", "holizna-snow-drift",
         "holizna-fire-place", "holizna-kids", "holizna-spring-at-last", "holizna-sense-of-purpose",
         "holizna-april-showers", "holizna-ocean-memory", "holizna-washed-up", "holizna-cold-salt-water",
         "holizna-currents-we-used-to-know", "holizna-i-dont-understand-a-thing", "holizna-roof-tops",
         "holizna-summer-felt-longer-then", "holizna-the-last-long-day", "holizna-august-never-lasts",
         "holizna-faded-in-the-sunlight", "holizna-one-night-in-france", "holizna-when-time-called-me-darling",
         "holizna-bubbles", "holizna-moon-unit", "holizna-lucid", "holizna-walking-away"],
  piano: ["chopin-nocturne-op37-no2", "chopin-nocturne-op55-no1", "chopin-nocturne-b108", "bach-goldberg-aria",
          "bach-wtc1-prelude-01-c-major", "bach-wtc1-prelude-08-e-flat-minor", "chopin-waltz-a-minor-posth",
          "bach-goldberg-var-13", "bach-goldberg-var-25", "bach-goldberg-var-21", "schubert-sonata-d960-andante",
          "mozart-sonata-k333-andante", "beethoven-pastoral-andante", "ondrosik-whispered",
          "ondrosik-sunday-evening", "ondrosik-a-bedtime-confession", "ondrosik-swaying"],
  jazz: ["holizna-busted-guitar-jazz-1", "holizna-busted-guitar-jazz-2", "holizna-busted-guitar-jazz-3",
         "holizna-busted-guitar-jazz-4", "zane-little-drive", "zane-little-empty-stretch",
         "zane-little-midnight-cruiser", "zane-little-freeway-fumes", "zane-little-barriers", "zane-little-detour",
         "schellekens-sax-and-piano", "army-blues-stardust", "army-blues-barbara", "army-blues-bayou-farewell",
         "army-blues-dance-of-the-stargazer", "army-blues-kellis-number", "art-flower-another-life",
         "art-flower-find-your-dreams", "art-flower-daisy-flower"],
};
// Files are AAC (.m4a, 128 kbps; 160 for the quiet classical ones the player turns up), re-encoded from the published
// MP3s to keep the folder small (2026-12-05: "520mb is alot"). These stay MP3: published at 128-173 kbps already.
const MUSIC_MP3 = new Set(["bach-goldberg-aria", "bach-wtc1-prelude-01-c-major", "bach-wtc1-prelude-08-e-flat-minor",
  "beethoven-pastoral-andante", "chopin-nocturne-b108", "chopin-nocturne-op37-no2", "chopin-nocturne-op55-no1",
  "chopin-waltz-a-minor-posth", "mozart-sonata-k333-andante"]);
// Integrated loudness of each track (LUFS, ffmpeg ebur128): the player evens them out to MUSIC_TARGET.
const MUSIC_LUFS = {
  "army-blues-barbara": -12.6, "army-blues-bayou-farewell": -14.6, "army-blues-dance-of-the-stargazer": -12.9,
  "army-blues-kellis-number": -11.7, "army-blues-stardust": -10.6, "art-flower-another-life": -16.1,
  "art-flower-daisy-flower": -17.4, "art-flower-find-your-dreams": -17.6, "bach-goldberg-aria": -26.6,
  "bach-goldberg-var-13": -24.5, "bach-goldberg-var-21": -24.6, "bach-goldberg-var-25": -26.2,
  "bach-wtc1-prelude-01-c-major": -31.1, "bach-wtc1-prelude-08-e-flat-minor": -26.8,
  "beethoven-pastoral-andante": -23.5, "chopin-nocturne-b108": -15.9, "chopin-nocturne-op37-no2": -16.0,
  "chopin-nocturne-op55-no1": -15.9, "chopin-waltz-a-minor-posth": -16.0, "holizna-2-hour-delay": -9.8,
  "holizna-april-showers": -10.7, "holizna-august-never-lasts": -12.0, "holizna-bubbles": -13.7,
  "holizna-busted-guitar-jazz-1": -9.2, "holizna-busted-guitar-jazz-2": -9.6, "holizna-busted-guitar-jazz-3": -10.7,
  "holizna-busted-guitar-jazz-4": -10.4, "holizna-calm-currents": -15.0, "holizna-cold-salt-water": -14.1,
  "holizna-currents-we-used-to-know": -11.7, "holizna-down-time": -10.6, "holizna-faded-in-the-sunlight": -15.8,
  "holizna-fire-place": -14.5, "holizna-first-snow": -16.1, "holizna-i-dont-understand-a-thing": -13.2,
  "holizna-into-the-mist": -13.1, "holizna-kids": -13.2, "holizna-lucid": -10.3, "holizna-moon-unit": -12.7,
  "holizna-ocean-memory": -13.9, "holizna-one-night-in-france": -14.6, "holizna-peaceful-drift": -15.8,
  "holizna-roof-tops": -14.9, "holizna-sense-of-purpose": -14.3, "holizna-snow-drift": -8.4,
  "holizna-spring-at-last": -14.4, "holizna-still-life": -12.1, "holizna-summer-felt-longer-then": -20.2,
  "holizna-the-last-long-day": -14.3, "holizna-theta-frequency": -13.2, "holizna-tokyo-sunset": -15.5,
  "holizna-waiting-around": -10.9, "holizna-walking-away": -13.2, "holizna-washed-up": -11.7,
  "holizna-when-time-called-me-darling": -9.7, "holizna-winter-blues": -12.3, "mozart-sonata-k333-andante": -29.3,
  "ondrosik-a-bedtime-confession": -20.5, "ondrosik-sunday-evening": -18.0, "ondrosik-swaying": -18.0,
  "ondrosik-whispered": -21.6, "schellekens-sax-and-piano": -15.2, "schubert-sonata-d960-andante": -30.4,
  "zane-little-barriers": -12.0, "zane-little-detour": -10.6, "zane-little-drive": -11.5,
  "zane-little-empty-stretch": -12.2, "zane-little-freeway-fumes": -13.7, "zane-little-midnight-cruiser": -13.0
};
const W = 10, D = 7;             // floor size in furniture-kit units (~2 m each)
const FLOOR_H = 2.3;             // tall floors, so the overview can see into each one
const WALL_H = 1.29;
const GROUND_Y = -0.2;
const PARAMS = new URLSearchParams(location.search);
const STATUS_COLOR = { new: 0x9aa3b2, queued: 0x9aa3b2, working: 0x4f8ef7, job_running: 0xf5b942,
                       waiting_owner: 0xef5b5b, done: 0x46c37b, cancelled: 0x6b7280 };
const STATUS_TEXT = { new: "new", queued: "queued", working: "researcher working",
                      job_running: "job on the cluster", waiting_owner: "waiting on you", done: "done", cancelled: "cancelled" };
const closed = (t) => t.status === "done" || t.status === "cancelled";   // finished either way: no desk, not active
// Active means something is happening right now: a researcher working or queued, or a job still queued or running
// on the cluster. The floor tags, the lobby directory and the panel all count this way (2026-12-05: the floor
// said "1 active" while the panel said idle). A task left at "job on the cluster" after its jobs ended is stuck.
// The same states as hub/timeline.py's LIVE. SUBMITTED: just approved, before the station's next check (up to 3 min)
// has Slurm's first report; a record with no state yet counts too (the station reads it as PENDING). Leaving SUBMITTED
// out showed "job check failed" for the minutes after each approval (2026-12-06).
const LIVE_JOB = new Set(["SUBMITTED", "PENDING", "CONFIGURING", "RUNNING", "COMPLETING", "REQUEUED", "SUSPENDED"]);
const liveJobs = (d, t) => (d?.jobs || []).filter((j) => j.task === t.id && (!j.state || LIVE_JOB.has(j.state)));
// Stuck: hub/ui_state.py mark_stuck (a check error, or no live job for 10 min, past the station's 3-min checks).
const stuckJob = (d, t) => t.status === "job_running" && (!!t.check_error || !!t.stuck);
const isActive = (d, t) => t.researcher_active || ["working", "queued"].includes(t.status) || (t.status === "job_running" && !stuckJob(d, t));
const MODELS = ["character-female-a", "character-male-b", "character-female-c", "character-male-d",
                "character-female-e", "character-male-f", "character-female-b", "character-male-c"];
// Researchers are named after DFT pioneers; each floor keeps the same team at the same desks (the same teams as
// hub/notebooks.py, by the cluster's place in site.env).
const TEAMS = [["Kohn", "Sham", "Perdew", "Burke", "Ernzerhof", "Becke", "Hohenberg", "Blöchl"],
               ["Kresse", "Hafner", "Vanderbilt", "Payne", "Car", "Parrinello", "Hedin", "Furthmüller"],
               ["Slater", "Wigner", "Seitz", "Bloch", "Mott", "Hubbard", "Anderson", "Pople"]];
const NAMES = Object.fromEntries(SITE.clusters.map((c, n) => [c.id, TEAMS[n % TEAMS.length]]));
const hex = (c) => "#" + c.toString(16).padStart(6, "0");
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Bottom to top: the lobby, a floor per cluster (site.env's first cluster just under HQ), HQ. A cluster floor's style
// sets its city mood: brick (New England: wood, a library corner, fall) or stucco (California: bright, plants, palms).
const STYLES = {
  brick: { wall: 0x9b4d3c, floor: 0xa8744a, band: 0x8a3f31, rug: 0x1f3f6e, step: "wood" },
  stucco: { wall: 0xf3eee4, floor: 0xe6d3ad, band: 0xf1ede4, rug: 0x7fc8c4, step: "concrete" },
};
const FLOORS = [
  { id: "lobby", name: "Lobby", sub: "Street level · reception · games", wall: 0xe9e4da, floor: 0xd9d4c9,
    band: 0x6b7383, step: "concrete" },
  ...SITE.clusters.map((c, n) => ({ id: c.id, name: c.name, sub: c.place || "", style: STYLES[c.style] ? c.style : "brick",
                                     team: n, ...(STYLES[c.style] || STYLES.brick), cluster: true })).reverse(),
  { id: "hq", name: "HQ", sub: "Your desk · lab master · Hartree · Fock", wall: 0xdfe3ea, floor: 0x8d96a6,
    band: 0x3b4352, rug: 0x5b6b8c, step: "carpet" },
];
FLOORS.forEach((f, n) => { f.level = n; f.y = n * FLOOR_H; });
const byId = Object.fromEntries(FLOORS.map((f) => [f.id, f]));
const TOP = FLOORS.at(-1).y + WALL_H;

// ---------- renderer, camera, light ----------
const host = document.getElementById("scene");
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
host.appendChild(renderer.domElement);
const labels = new CSS2DRenderer();
// zIndex 1: the labels get their own layer, so a tag's depth order (and an open tag on top) stays under the side panel
// and the windows.
Object.assign(labels.domElement.style, { position: "absolute", top: "0", pointerEvents: "none", zIndex: "1" });
host.appendChild(labels.domElement);
function resize() {
  renderer.setSize(host.clientWidth, host.clientHeight);
  labels.setSize(host.clientWidth, host.clientHeight);
}
resize();
addEventListener("resize", () => { resize(); measureSide(); });

// The side panel folds away to a small "Desk" tab (remembered), giving the office the whole window. The office fills
// the window either way; while the panel shows, the view centres on the part left of it (sideWidth, updateCamera).
const panelToggle = document.getElementById("panel-toggle");
let sideW = 0;                                                  // measured on resize and fold, not every frame
const sideWidth = () => sideW;
const measureSide = () => { sideW = document.body.classList.contains("panel-min") ? 0 : document.getElementById("panel").offsetWidth; };
function setPanel(min) {
  document.body.classList.toggle("panel-min", min);
  localStorage.setItem("rcc-panel", min ? "min" : "open");
  panelToggle.title = min ? "Show the panel" : "Hide the panel";
  updatePanelToggle();
  resize();
  measureSide();
}
function updatePanelToggle(n = updatePanelToggle.n || 0) {
  updatePanelToggle.n = n;
  panelToggle.innerHTML = document.body.classList.contains("panel-min")
    ? `‹ Desk${n ? `<span class="count">${n}</span>` : ""}` : "›";
}
panelToggle.onclick = () => setPanel(!document.body.classList.contains("panel-min"));
setPanel((new URLSearchParams(location.search).get("panel") || localStorage.getItem("rcc-panel")) === "min");

// When the office code changes on disk, reload (unless the user is typing), so updates arrive without ⌘R.
const typing = () => { const el = document.activeElement;           // a text box, date or menu has focus
  return el?.tagName === "TEXTAREA" || el?.tagName === "SELECT" || (el?.tagName === "INPUT" && ["text", "date"].includes(el.type)); };
const uiStamp = async () => (await Promise.all(["/ui/office.js", "/ui/office.html", "/ui/night.css", "/ui/board.js", "/ui/projects.js", "/ui/deck.js", "/ui/library.js", "/ui/gallery.js", "/ui/usage.js", "/ui/fock.js", "/ui/hartree.js", "/ui/builder.js", "/ui/metro.js", "/ui/structure.js", "/ui/yale.js", "/ui/constellation.js", "/ui/cartoon.js"].map((u) =>
  fetch(u, { method: "HEAD", cache: "no-store" }).then((r) => r.headers.get("Last-Modified")).catch(() => null)))).join("|");
uiStamp().then((first) => setInterval(async () => {
  const now = await uiStamp();
  if (now && first && now !== first && !typing()) location.reload();
}, 30000));

const scene = new THREE.Scene();
const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, -300, 400);
const view = { target: new THREE.Vector3(), height: 14, elev: 22 };
const goal = { target: new THREE.Vector3(), fit: [19, 15], elev: 22 };
// Turning the view (2026-12-05: "rotate and see different view points and angles"): drag to orbit, scroll or
// pinch to zoom, double-click or Reset view to go back. az: the camera's compass angle (π/4 is the usual front-right
// corner); tilt: added to each view's elevation; zoom: a factor on how much it shows.
const ORBIT0 = { az: Math.PI / 4, tilt: 0, zoom: 1 };
const orbit = { ...ORBIT0 }, orbitGoal = { ...ORBIT0 };
const backdrop = [];                                             // houses and trees around the lot
let focus = "all";

const hemi = new THREE.HemisphereLight(0xe6efff, 0x6a5d4a, 1.7);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xfff4e0, 2.3);
sun.position.set(18, 34, 22);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -30, right: 30, top: 30, bottom: -30, near: 1, far: 120 });
sun.target.position.set(W / 2, 4, D / 2);
scene.add(sun, sun.target);

// ---------- night and day (2026-12-04): the Mac's Light or Dark setting sets the time of day ----------
// Dark: a night sky (ui/office.html), moonlight instead of sun, and the street lamps and every lamp in the building on.
// It follows the setting live (the app passes it on as prefers-color-scheme) and
// fades over a few seconds; ?theme=day or ?theme=night overrides it (the guide's screenshots use day).
const night = { t: 0, target: 0, lamps: [], glow: [] };          // t: 0 day ... 1 night, eased toward target
let warmMat = null;                                              // the lamps' halos (warmGlow), faded with the night
const DAYLIGHT = { sky: new THREE.Color(0xe6efff), ground: new THREE.Color(0x6a5d4a), hemi: 1.7, sun: new THREE.Color(0xfff4e0), sunI: 2.3 };
const MOONLIGHT = { sky: new THREE.Color(0x7385bd), ground: new THREE.Color(0x1d1b27), hemi: 0.45, sun: new THREE.Color(0xa9bcff), sunI: 0.55 };
const darkScheme = matchMedia("(prefers-color-scheme: dark)");
// the user's night switch (🌗 at the foot of the side panel): auto follows the Mac, on and off pin it. ?theme= overrides both.
const NIGHT_MODES = ["auto", "on", "off"];
const nightMode = () => (NIGHT_MODES.includes(localStorage.getItem("rcc-night")) ? localStorage.getItem("rcc-night") : "auto");
const wantNight = () => (PARAMS.get("theme") === "night" ? 1 : PARAMS.get("theme") === "day" ? 0 :
                         nightMode() === "on" ? 1 : nightMode() === "off" ? 0 : darkScheme.matches ? 1 : 0);
function applyNight() {
  const t = night.t;
  hemi.color.copy(DAYLIGHT.sky).lerp(MOONLIGHT.sky, t);
  hemi.groundColor.copy(DAYLIGHT.ground).lerp(MOONLIGHT.ground, t);
  hemi.intensity = DAYLIGHT.hemi + (MOONLIGHT.hemi - DAYLIGHT.hemi) * t;
  sun.color.copy(DAYLIGHT.sun).lerp(MOONLIGHT.sun, t);
  sun.intensity = DAYLIGHT.sunI + (MOONLIGHT.sunI - DAYLIGHT.sunI) * t;
  for (const l of night.lamps) l.light.intensity = l.on * t;
  for (const g of night.glow) g.mat.emissiveIntensity = g.on * t;
  if (warmMat) { warmMat.opacity = 0.85 * t; warmMat.visible = t > 0.01; }
}
function setNight(on, now = false) {
  night.target = on;
  document.body.classList.toggle("night", !!on);
  if (now) { night.t = on; applyNight(); }
}
function stepNight(dt) {                                         // about three seconds from day to night
  const gap = night.target - night.t;
  if (Math.abs(gap) < 0.002) return;
  night.t += Math.sign(gap) * Math.min(Math.abs(gap), dt / 3);
  applyNight();
}
// A light that is on only at night (intensity `on` at full night), and a material that glows only at night.
function nightLight(light, on) { light.intensity = on * night.t; night.lamps.push({ light, on }); return light; }
function nightGlow(mat, color, on) {
  mat.emissive = new THREE.Color(color);
  mat.emissiveIntensity = on * night.t;
  if (!night.glow.some((g) => g.mat === mat)) night.glow.push({ mat, on });
  return mat;
}
(() => {                                                         // the stars, drawn once: the same sky every night
  const c = Object.assign(document.createElement("canvas"), { width: 1600, height: 900 });
  const ctx = c.getContext("2d");
  let seed = 11;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 240; i++) {
    const x = rnd() * 1600, y = rnd() ** 1.5 * 640, big = rnd() < 0.07;
    ctx.fillStyle = `rgba(255, 250, 235, ${0.3 + rnd() * 0.6})`;
    ctx.beginPath(); ctx.arc(x, y, big ? 1.6 : 0.85, 0, 2 * Math.PI); ctx.fill();
  }
  document.body.style.setProperty("--stars", `url(${c.toDataURL()})`);
})();
setNight(wantNight(), true);
darkScheme.addEventListener("change", () => setNight(wantNight()));

// ---------- loading and placement ----------
const loader = new GLTFLoader();
const cache = new Map();
function matte(gltf) {
  // Nature-kit materials are metallic, which renders black without an environment map.
  gltf.scene.traverse((o) => {
    if (o.isMesh) for (const m of [].concat(o.material)) { m.metalness = 0; m.roughness = 0.85; }
  });
  return gltf;
}
function load(kit, name) {
  const url = encodeURI(KIT[kit] + name + ".glb");
  if (!cache.has(url)) cache.set(url, loader.loadAsync(url).then(matte));
  return cache.get(url);
}
// A model for one scene only, outside the cache, so the scene can dispose of it afterwards (the fire truck).
const fresh = (kit, name) => loader.loadAsync(encodeURI(KIT[kit] + name + ".glb")).then(matte);
function tint(object, color) {
  object.traverse((o) => { if (o.isMesh) { o.material = o.material.clone(); o.material.color.set(color); } });
}
// Place a model so its footprint's min corner sits at (x, z), y above the parent's base height.
async function put(parent, kit, name, { x = 0, z = 0, y = 0, rot = 0, scale = 1, color, center = false } = {}) {
  const gltf = await load(kit, name);
  const obj = kit === "people" ? SkeletonUtils.clone(gltf.scene) : gltf.scene.clone(true);
  obj.scale.setScalar(scale);
  obj.rotation.y = rot;
  obj.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  if (color !== undefined) tint(obj, color);
  const b = new THREE.Box3().setFromObject(obj);
  const ax = center ? (b.min.x + b.max.x) / 2 : b.min.x, az = center ? (b.min.z + b.max.z) / 2 : b.min.z;
  obj.position.set(x - ax, parent.userData.y + y - b.min.y, z - az);
  parent.add(obj);
  return { obj, gltf };
}
function box(parent, [sx, sy, sz], [x, y, z], color, extra = {}) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz),
                              new THREE.MeshStandardMaterial({ color, roughness: 0.8, ...extra }));
  mesh.position.set(x, parent.userData.y + y, z);
  mesh.castShadow = mesh.receiveShadow = !extra.transparent;
  parent.add(mesh);
  return mesh;
}
function group(y, parent = scene) {
  const g = new THREE.Group();
  g.userData.y = y;
  parent.add(g);
  return g;
}

// In-scene tags: a short head, and details that open on click (the choice survives refreshes).
const openTags = new Set();
function tag(parent, key, head, more, [x, y, z], cls = "") {
  const div = document.createElement("div");
  div.className = "tag " + cls;
  const t = new CSS2DObject(div);
  t.position.set(x, parent.userData.y + y, z);
  t.userData = { key, detail: !cls.includes("floor") && !cls.includes("master") };
  div.onclick = (e) => {
    e.stopPropagation();
    openTags.has(key) ? openTags.delete(key) : openTags.add(key);
    div.classList.toggle("open", openTags.has(key));
  };
  setTag(t, head, more);
  parent.add(t);
  return t;
}
function setTag(t, head, more) {
  t.element.innerHTML = `<div class="head">${head}</div>` + (more ? `<div class="more">${more}</div>` : "");
  t.element.classList.toggle("open", openTags.has(t.userData.key));
}
const dot = (c) => `<span class="dot" style="background:${hex(c)}"></span>`;

const mixers = new Set();
async function person(parent, name, pose, opts) {
  const { obj, gltf } = await put(parent, "people", name, { scale: 1.15, ...opts });
  const mixer = new THREE.AnimationMixer(obj);
  const actions = Object.fromEntries(gltf.animations.map((c) => [c.name, mixer.clipAction(c)]));
  actions.type = mixer.clipAction(typingClip(gltf));
  obj.userData = { mixer, actions, pose };
  actions[pose]?.play();
  mixers.add(mixer);
  return obj;
}
// Typing at a desk: seated legs and body from "sit", busy arms from "interact", played faster.
function typingClip(gltf) {
  gltf.userData.typing ??= (() => {
    const find = (n) => THREE.AnimationClip.findByName(gltf.animations, n);
    const sit = find("sit"), hands = find("interact-right");
    const tracks = [...sit.tracks.filter((t) => !t.name.startsWith("arm-")).map((t) => t.clone()),
                    ...hands.tracks.filter((t) => t.name.startsWith("arm-")).map((t) => t.clone())];
    return new THREE.AnimationClip("type", hands.duration, tracks);
  })();
  return gltf.userData.typing;
}
// Carrying papers: walking legs and body, arms from "holding-right" (Fock's note, Hartree's reading list).
function carryClip(gltf) {
  gltf.userData.carry ??= (() => {
    const find = (n) => THREE.AnimationClip.findByName(gltf.animations, n);
    const walk = find("walk"), hold = find("holding-right");
    return new THREE.AnimationClip("carry", walk.duration, [...walk.tracks.filter((t) => !t.name.startsWith("arm-")).map((t) => t.clone()),
                                                          ...hold.tracks.filter((t) => t.name.startsWith("arm-")).map((t) => t.clone())]);
  })();
  return gltf.userData.carry;
}
async function addCarry(p, model) { p.userData.actions.carry = p.userData.mixer.clipAction(carryClip(await load("people", model))); }
function setPose(p, pose) {
  const { actions } = p.userData;
  if (p.userData.pose === pose || !actions[pose]) return;
  actions[p.userData.pose]?.fadeOut(0.25);
  actions[pose].reset().fadeIn(0.25).play();
  p.userData.pose = pose;
}

// ---------- sound effects (off until you turn them on; browsers need a click first) ----------
const audio = { on: localStorage.getItem("rcc-sound") === "on", ctx: null, buffers: new Map() };
async function sound(name, volume = 0.5) {
  if (!audio.on) return;
  audio.ctx ??= new AudioContext();
  if (audio.ctx.state === "suspended") audio.ctx.resume().catch(() => {});
  const url = SOUND + name + ".mp3";
  if (!audio.buffers.has(url))
    audio.buffers.set(url, fetch(url).then((r) => r.arrayBuffer()).then((b) => audio.ctx.decodeAudioData(b)));
  try {
    const src = audio.ctx.createBufferSource();
    src.buffer = await audio.buffers.get(url);
    const gain = audio.ctx.createGain();
    gain.gain.value = volume;
    src.connect(gain).connect(audio.ctx.destination);
    src.start();
  } catch { /* a missing or undecodable file just stays silent */ }
}

// Browsers keep audio muted until the page is clicked; unlock it on the first click anywhere.
document.addEventListener("pointerdown", () => {
  audio.ctx ??= new AudioContext();
  audio.ctx.resume().catch(() => {});
}, { capture: true });

// The office dog (Handsome Dan in the Yale theme) brings each status line into the scene (ui/cartoon.js); his switch is in the left menu. His model
// loads now, in the background, so he's ready for the first click.
const dan = handsomeDan({ scene, camera, renderer, model: load("pets", "animal-dog"), route: danRoute, view: () => focus, sound });

// ---------- background music (public-domain lofi, piano and jazz; see assets/music/CREDITS.md) ----------
// 2026-12-05: "I don't like the ambient collection": the ambient mode became jazz (a saved "ambient" plays jazz).
const MUSIC_MODES = ["off", "lofi", "piano", "jazz", "mix"];
const MUSIC_TARGET = -14.5;      // LUFS: the first tracks' average, so the level that suited them still does
const music = { mode: (localStorage.getItem("rcc-music") || "off").replace("ambient", "jazz"), el: new Audio(), list: [], i: 0, level: 0.16, gain: 0.16 };
function shuffle(a) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }
// What's really in assets/music/ (GET /api/music; the repository ships two tracks, CREDITS.md says where the rest come
// from): a file in assets/music/<mode>/ plays in that mode, one MUSIC lists in its mode, any other file in every mode.
// Without the hub (ui/serve.sh) the MUSIC lists are tried as they are.
let musicFiles = null;
fetch("/api/music", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).then((j) => { musicFiles = j?.files || null; }).catch(() => {});
function tracks(mode) {
  const modes = mode === "mix" ? ["lofi", "piano", "jazz"] : [MUSIC[mode] ? mode : "lofi"];
  const url = (file) => "/assets/music/" + file.split("/").map(encodeURIComponent).join("/");
  if (!musicFiles) return modes.flatMap((m) => MUSIC[m]).map((name) => ({ name, src: url(`${name}.${MUSIC_MP3.has(name) ? "mp3" : "m4a"}`) }));
  const listed = (name) => Object.keys(MUSIC).filter((m) => MUSIC[m].includes(name));
  return musicFiles.filter((f) => f.mode ? mode === "mix" || modes.includes(f.mode)
                                         : !listed(f.name).length || listed(f.name).some((m) => modes.includes(m)))
                   .map((f) => ({ name: f.name, src: url(f.file) }));
}
function nextTrack() {
  if (music.mode === "off") return;
  if (music.i >= music.list.length) {
    music.list = shuffle(tracks(music.mode));
    music.i = 0;
    if (!music.list.length) return;                               // no music files for this mode
  }
  const { name, src } = music.list[music.i++];
  music.el.src = src;
  // Quiet recordings (the Bach is ~15 dB below the lofi) are raised and loud ones lowered to one level.
  music.gain = Math.min(1, music.level * 10 ** ((MUSIC_TARGET - (MUSIC_LUFS[name] ?? MUSIC_TARGET)) / 20));
  music.el.volume = 0;
  music.el.play().then(() => fade(music.gain)).catch(() => {
    document.addEventListener("pointerdown", () => { music.el.play().then(() => fade(music.gain)); }, { once: true });
  });
}
function fade(to, ms = 2500) {
  const from = music.el.volume, t0 = performance.now();
  const step = () => {
    const k = Math.min((performance.now() - t0) / ms, 1);
    music.el.volume = from + (to - from) * k;
    if (k < 1) requestAnimationFrame(step); else if (to === 0) music.el.pause();
  };
  step();
}
music.el.onended = nextTrack;
music.el.onerror = () => {                                          // a missing or unreadable file: the next one, once per list
  if ((music.errors = (music.errors || 0) + 1) <= music.list.length) nextTrack();
};
music.el.onplaying = () => { music.errors = 0; };
function setMusic(mode) {
  music.mode = mode;
  localStorage.setItem("rcc-music", mode);
  music.list = [];
  music.i = 0;
  if (mode === "off") fade(0, 800); else nextTrack();
}

// ---------- the street, with traffic ----------
const cars = [];
async function street() {
  const g = group(GROUND_Y), jobs = [];
  const flat = (sx, sz, x, z, color, y = 0) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(sx, sz), new THREE.MeshStandardMaterial({ color, roughness: 1 }));
    m.rotation.x = -Math.PI / 2;
    m.position.set(x, GROUND_Y + y, z);
    m.receiveShadow = true;
    g.add(m);
  };
  flat(160, 160, W / 2, D / 2, 0x8fb56a);                      // lawns
  flat(W + 7, D + 5.5, W / 2 + 1, D / 2 + 0.6, 0xd6d0c2, 0.005); // plaza
  flat(160, 3.2, W / 2, D + 5.3, 0x4a4f57, 0.01);                // road
  for (let x = -50; x < 60; x += 2.4) flat(1.1, 0.1, x, D + 5.3, 0xf2efe6, 0.015);
  flat(160, 0.25, W / 2, D + 3.6, 0xe9e5dc, 0.012);             // curb
  const trees = ["tree_default", "tree_detailed", "tree_oak", "tree_default", "tree_detailed"];
  [-4.5, -1.2, W + 2.2, W + 5.5].forEach((x, n) => jobs.push(put(g, "nature", trees[n], { x, z: D + 2.1, scale: 2.2 })));
  [[-4, 1], [-4.5, 4.5], [W + 3.2, -1.5]].forEach(([x, z], n) => jobs.push(put(g, "nature", trees[n + 1], { x, z, scale: 2.6 }).then(({ obj }) => backdrop.push(obj))));
  for (const x of [-2.6, 4.0, W + 3.8]) {                       // street lamps, lit at night
    box(g, [0.07, 1.7, 0.07], [x, 0.85, D + 3.2], 0x3b4352);
    box(g, [0.34, 0.08, 0.14], [x - 0.12, 1.72, D + 3.2], 0x3b4352);
    nightGlow(box(g, [0.18, 0.03, 0.1], [x - 0.2, 1.665, D + 3.2], 0xfff3d6).material, 0xffd27a, 2.2);
    const l = nightLight(new THREE.PointLight(0xffd28a, 0, 7, 1.5), 7);
    l.position.set(x - 0.2, GROUND_Y + 1.55, D + 3.2);
    g.add(l);
  }
  for (const bx of [-1.5, W + 0.8]) {                              // two benches, each between two flower beds
    parkBench(g, bx, D + 2.6);
    for (const side of [-1, 1]) jobs.push(...flowerBed(g, bx + side * 0.7, D + 2.6, side > 0));
  }
  const houses = ["building-type-a", "building-type-c", "building-type-e", "building-type-g", "building-type-j",
                  "building-type-l", "building-type-n", "building-type-q", "building-type-s"];
  const scenery = ({ obj }) => backdrop.push(obj);
  houses.forEach((h, n) => jobs.push(put(g, "city", h, { x: -14 + n * 4.3, z: -9 - (n % 2) * 2.5, scale: 3.1 }).then(scenery)));
  [0, 1, 2].forEach((n) => jobs.push(put(g, "city", houses[n + 4], { x: -13, z: -3 + n * 4.2, scale: 3.1, rot: Math.PI / 2 }).then(scenery)));
  // Cars in both lanes; they loop past the building. The delivery truck comes only with good news (ui/cartoon.js).
  const fleet = [["sedan", 1, 0], ["taxi", 1, 14], ["sedan-sports", 1, 30], ["van", -1, 6], ["suv", -1, 22], ["hatchback-sports", -1, 38]];
  for (const [name, dir, offset] of fleet) {
    jobs.push(put(g, "cars", name, { x: 0, z: dir > 0 ? D + 4.1 : D + 5.8, scale: 0.55, rot: dir * Math.PI / 2 }).then(({ obj }) => {
      cars.push({ obj, dir, speed: 2.2 + Math.random() * 1.4, x: -22 + offset * (dir > 0 ? 1 : -1) + (dir > 0 ? 0 : 44) });
    }));
  }
  await Promise.all(jobs);
}
function driveCars(dt) {
  for (const c of cars) {
    c.x += c.dir * c.speed * dt;
    if (c.x > 34) c.x = -24;
    if (c.x < -24) c.x = 34;
    c.obj.position.x = c.x;
  }
}

// ---------- the tower (static) ----------
// One checkered surface per floor (instead of 70 tile models): same look, far fewer draw calls.
function floorSurface(f) {
  const canvas = document.createElement("canvas");
  canvas.width = W * 32; canvas.height = D * 32;
  const ctx = canvas.getContext("2d");
  const a = new THREE.Color(f.floor), b = a.clone().multiplyScalar(0.94);
  for (let i = 0; i < W; i++) for (let k = 0; k < D; k++) {
    ctx.fillStyle = "#" + ((i + k) % 2 ? a : b).getHexString();
    ctx.fillRect(i * 32, k * 32, 32, 32);
    ctx.fillStyle = "rgba(0,0,0,0.06)";
    ctx.fillRect(i * 32, k * 32, 32, 1); ctx.fillRect(i * 32, k * 32, 1, 32);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.magFilter = THREE.NearestFilter;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(W, D), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.9 }));
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(W / 2, f.y + 0.05, D / 2);
  mesh.receiveShadow = true;
  return mesh;
}

async function shell(f) {
  const g = f.group, jobs = [];
  box(g, [W + 0.3, 0.25, D + 0.3], [W / 2, -0.125, D / 2], f.band);   // slab, with a city-coloured edge
  g.add(floorSurface(f));
  // Cutaway: walls only on the two back sides, with a glass band above them up to the next slab.
  f.backZ = f.backZ || []; f.backX = f.backX || [];                // the two back walls (camera: hideWalls)
  const keep = (list) => ({ obj }) => { list.push(obj); return obj; };
  for (let i = 0; i < W; i++)
    jobs.push(put(g, "furniture", i % 3 === 1 ? "wallWindow" : "wall", { x: i, z: -0.05, color: f.wall }).then(keep(f.backZ)));
  for (let k = 0; k < D; k++)
    jobs.push(put(g, "furniture", k % 3 === 1 ? "wallWindow" : "wall", { x: -0.05, z: k, rot: Math.PI / 2, color: f.wall }).then(keep(f.backX)));
  for (const [wall, along, power] of WALL_LAMPS[f.id] || WALL_LAMPS[f.style] || [])
    jobs.push(lamp(g, "lampWall", wall === "z" ? { x: along - WALL_LAMP.w / 2, z: 0, y: WALL_LAMP.y, scale: WALL_LAMP.scale }
      : { x: 0, z: along - WALL_LAMP.w / 2, y: WALL_LAMP.y, rot: Math.PI / 2, scale: WALL_LAMP.scale }, power, 6)
      .then((obj) => (wall === "z" ? f.backZ : f.backX).push(obj)));
  const band = FLOOR_H - 0.25 - WALL_H;
  const glass = { transparent: true, opacity: 0.16, depthWrite: false };
  f.backZ.push(box(g, [W, band, 0.04], [W / 2, WALL_H + band / 2, 0.0], 0xcfeaf6, glass), box(g, [W, 0.04, 0.06], [W / 2, WALL_H, 0.0], f.wall));
  f.backX.push(box(g, [0.04, band, D], [0.0, WALL_H + band / 2, D / 2], 0xcfeaf6, glass), box(g, [0.06, 0.04, D], [0.0, WALL_H, D / 2], f.wall));
  // This floor's stretch of the glass elevator shaft, outside the right edge.
  box(g, [0.95, FLOOR_H, 0.95], [W + 0.6, FLOOR_H / 2 - 0.25, 0.8], 0xbfe3f2, { transparent: true, opacity: 0.2, depthWrite: false });
  box(g, [0.05, FLOOR_H, 0.05], [W + 0.13, FLOOR_H / 2 - 0.25, 0.33], 0x6b7383);
  box(g, [0.05, FLOOR_H, 0.05], [W + 1.07, FLOOR_H / 2 - 0.25, 1.27], 0x6b7383);
  f.tag = tag(g, "floor-" + f.id, f.name, esc(f.sub), [W + 1.45, 0.35, 2.2], "floor");
  await Promise.all(jobs);
}

// A park bench by the street (2026-12-05: the furniture kit's bench looked like a kitchen chair): wooden slats
// on dark iron ends with armrests, the back leaning away from the street it faces.
function parkBench(g, x, z) {
  const L = 0.86, iron = 0x2b3530, wood = 0x9c6b3c, lean = -0.24;
  for (const dz of [0.08, 0, -0.08]) box(g, [L, 0.018, 0.06], [x, 0.245, z + dz], wood);            // the seat
  for (const y of [0.34, 0.43]) {                                                                   // the back
    const slat = box(g, [L, 0.065, 0.018], [x, y, z - 0.125 - (y - 0.25) * 0.24], wood);
    slat.rotation.x = lean;
  }
  for (const sx of [-1, 1]) {                                                                       // the iron ends
    const ex = x + sx * (L / 2 - 0.07);
    box(g, [0.03, 0.235, 0.03], [ex, 0.118, z + 0.1], iron);                                        // front leg
    box(g, [0.03, 0.48, 0.03], [ex, 0.24, z - 0.15], iron).rotation.x = lean;                       // back leg and post
    box(g, [0.03, 0.03, 0.27], [ex, 0.222, z - 0.02], iron);                                        // under the seat
    box(g, [0.035, 0.02, 0.25], [ex, 0.345, z - 0.01], iron);                                       // armrest
    box(g, [0.025, 0.1, 0.025], [ex, 0.295, z + 0.1], iron);                                        // its front post
  }
  box(g, [0.03, 0.03, 0.25], [x, 0.222, z - 0.02], iron);                                           // middle support
}

// A flower bed beside a bench (2026-12-05): a low stone planter with soil and a mix of flowers.
const BED_FLOWERS = [["flower_redA", "flower_yellowB", "flower_purpleC", "flower_yellowA"], ["flower_purpleA", "flower_redC", "flower_yellowC", "flower_redB"]];
function flowerBed(g, x, z, alt) {
  box(g, [0.34, 0.12, 0.3], [x, 0.06, z], 0xb9b2a6);                                                // the planter
  box(g, [0.3, 0.02, 0.26], [x, 0.115, z], 0x5a3e2b).castShadow = false;                            // soil
  return BED_FLOWERS[alt ? 1 : 0].map((name, n) => put(g, "nature", name,
    { x: x + (n % 2 ? 0.07 : -0.07), z: z + (n < 2 ? -0.06 : 0.06), y: 0.12, scale: 0.85, rot: n * 1.7, center: true }));
}

// The building's name, drawn on the facade (not a floating label).
function sign(g) {
  const canvas = document.createElement("canvas");
  canvas.width = 1024; canvas.height = 128;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#1f2530"; ctx.fillRect(0, 0, 1024, 128);
  ctx.fillStyle = "#f6e7c1"; ctx.font = "bold 64px Georgia, serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText("RESEARCH CONTROL CENTER", 512, 68);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const board = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 0.52), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.6 }));
  board.position.set(3.8, g.userData.y + 1.62, D + 0.04);
  g.add(board);
}

const lobbyUI = {};
async function lobby(f) {
  const g = f.group, jobs = [];
  for (const [x0, x1] of [[0, 3.1], [4.5, W]])             // glass storefront with the entrance gap
    box(g, [x1 - x0, 1.25, 0.04], [(x0 + x1) / 2, 0.62, D - 0.02], 0xd8eef7, { transparent: true, opacity: 0.18, depthWrite: false });
  box(g, [W, 0.03, 0.04], [W / 2, 1.25, D - 0.02], 0xd5dbe3);
  sign(g);
  if (YALE) yaleLobby(g);                                   // Harkness model, Handsome Dan, banners
  jobs.push(put(g, "furniture", "rugDoormat", { x: 3.3, z: 6.1, y: 0.05 }));
  // Reception, directory, lobby screen.
  jobs.push(put(g, "furniture", "deskCorner", { x: 2.0, z: 2.0 }));
  jobs.push(put(g, "furniture", "computerScreen", { x: 2.3, z: 2.05, y: 0.38 }));
  jobs.push(lamp(g, "lampRoundTable", { x: 3.1, z: 2.1, y: 0.38 }, 0, 0, 0.55));
  box(g, [1.8, 0.9, 0.04], [4.9, 0.75, 0.06], 0x2f3746);
  lobbyUI.directory = tag(g, "directory", "Directory", "", [4.9, 1.4, 0.25]);
  jobs.push(put(g, "furniture", "cabinetTelevision", { x: 0.1, z: 3.0, rot: Math.PI / 2 }));
  jobs.push(put(g, "furniture", "televisionModern", { x: 0.15, z: 3.15, y: 0.3, rot: Math.PI / 2 }));
  lobbyUI.screen = tag(g, "lobby-screen", "Today in the lab", "", [0.6, 1.2, 3.5]);
  jobs.push(put(g, "furniture", "loungeSofaLong", { x: 0.5, z: 5.0 }));
  jobs.push(put(g, "furniture", "tableCoffeeGlassSquare", { x: 0.9, z: 4.2 }));
  // Game corner: ping-pong, arcade, foosball, bean bags.
  box(g, [1.5, 0.05, 0.85], [7.4, 0.42, 3.8], 0x2f7d5a);
  box(g, [1.5, 0.01, 0.02], [7.4, 0.45, 3.8], 0xffffff);
  box(g, [0.02, 0.1, 0.85], [7.4, 0.5, 3.8], 0xf4f4f4, { transparent: true, opacity: 0.8 });
  for (const [dx, dz] of [[-0.65, -0.35], [0.65, -0.35], [-0.65, 0.35], [0.65, 0.35]]) box(g, [0.05, 0.4, 0.05], [7.4 + dx, 0.2, 3.8 + dz], 0x2a2f38);
  box(g, [0.5, 1.0, 0.45], [8.8, 0.5, 0.35], 0x6a3fb3);                                    // arcade cabinet
  box(g, [0.36, 0.28, 0.02], [8.8, 0.78, 0.58], 0x7ff0ff, { emissive: 0x43c7ff, emissiveIntensity: 1.1 });
  box(g, [0.5, 0.06, 0.2], [8.8, 0.5, 0.62], 0x2a2f38);
  box(g, [1.0, 0.32, 0.55], [6.2, 0.4, 6.0], 0x8a5a33);                                    // foosball
  box(g, [0.92, 0.02, 0.47], [6.2, 0.57, 6.0], 0x3d8b4f);
  for (let n = 0; n < 4; n++) box(g, [0.02, 0.02, 0.75], [5.85 + n * 0.23, 0.62, 6.0], 0xc9ced6);
  for (const [x, z, c] of [[9.1, 5.4, 0xef8354], [9.3, 6.3, 0x4f8ef7]]) {                // bean bags
    const bag = new THREE.Mesh(new THREE.SphereGeometry(0.28, 16, 12), new THREE.MeshStandardMaterial({ color: c, roughness: 0.9 }));
    bag.scale.y = 0.6;
    bag.position.set(x, f.y + 0.17, z);
    bag.castShadow = true;
    g.add(bag);
  }
  tag(g, "games", "Game corner", "Ping-pong, arcade and foosball. Researchers come down here while their jobs run on the cluster.", [8.8, 1.35, 0.5]);
  for (const [x, z, p] of [[0.2, 0.2, "pottedPlant"], [7.6, 0.2, "pottedPlant"], [0.2, 6.3, "plantSmall1"], [4.6, 6.4, "pottedPlant"]])
    jobs.push(put(g, "furniture", p, { x, z }));
  f.live = group(f.y, f.group);
  await Promise.all(jobs);
}
// Where researchers on a break go: [x, z, facing, pose]
// Centres, with clearance: ping-pong ends at x 6.65 / 8.15, arcade front at z 0.58, foosball x 5.7-6.7.
const BREAK_SPOTS = [[6.1, 3.8, Math.PI / 2, "interact-right"], [8.7, 3.8, -Math.PI / 2, "interact-left"],
                     [8.8, 1.1, Math.PI, "interact-right"], [5.2, 6.0, Math.PI / 2, "interact-right"],
                     [7.2, 6.0, -Math.PI / 2, "interact-left"], [9.1, 5.4, -Math.PI / 4, "sit"], [9.3, 6.3, -Math.PI / 4, "sit"],
                     [1.3, 5.4, 0, "sit"]];

// Desk spots on cluster floors; researchers sit behind them facing the viewer.
const DESKS = [[1.4, 1.5], [3.2, 1.5], [5.0, 1.5], [6.8, 1.5], [1.4, 4.3], [3.2, 4.3], [5.0, 4.3], [6.8, 4.3]];

async function clusterFloor(f) {
  const g = f.group, jobs = [];
  for (const [x, z] of DESKS) {
    jobs.push(put(g, "furniture", "desk", { x, z }));
    jobs.push(put(g, "furniture", "computerScreen", { x: x + 0.25, z: z + 0.32, y: 0.38, rot: Math.PI }));
    jobs.push(put(g, "furniture", "computerKeyboard", { x: x + 0.25, z: z + 0.08, y: 0.38, rot: Math.PI }));
    jobs.push(put(g, "furniture", "chairDesk", { x: x + 0.14, z: z - 0.5 }));
  }
  for (let n = 0; n < 3; n++)                               // server room: racks, job lights are live
    jobs.push(put(g, "furniture", "bookcaseClosedDoors", { x: 8.35, z: 1.9 + n * 0.62, rot: -Math.PI / 2, color: 0x2a2f38 })
      .then(({ obj }) => { f.rackTop = new THREE.Box3().setFromObject(obj).max.y - f.y; }));
  jobs.push(put(g, "furniture", "kitchenBar", { x: 0.15, z: 0.1 }));
  jobs.push(put(g, "furniture", "kitchenCoffeeMachine", { x: 0.25, z: 0.2, y: 0.44 }));
  jobs.push(put(g, "furniture", "rugRectangle", { x: 2.2, z: 5.6, y: 0.05, color: f.rug }));
  jobs.push(put(g, "furniture", "trashcan", { x: 7.9, z: 6.4 }));
  const pot = (x, z) => box(g, [0.34, 0.26, 0.34], [x, 0.13, z], 0x8a6b52);
  if (f.style === "brick") {         // New England: library corner, coat rack, reading nook, fall
    jobs.push(put(g, "furniture", "bookcaseClosedWide", { x: 0.1, z: 2.5, rot: Math.PI / 2 }));
    jobs.push(put(g, "furniture", "books", { x: 0.25, z: 2.65, y: 0.52, rot: Math.PI / 2 }));
    jobs.push(put(g, "furniture", "coatRackStanding", { x: 8.6, z: 5.2 }));
    jobs.push(put(g, "furniture", "loungeChairRelax", { x: 0.3, z: 5.4, rot: Math.PI / 2 }));
    jobs.push(lamp(g, "lampRoundFloor", { x: 0.2, z: 6.4 }, 3.5, 4));       // the reading lamp
    jobs.push(put(g, "furniture", "radio", { x: 0.55, z: 0.25, y: 0.44 }));
    pot(9.2, 6.2);
    jobs.push(put(g, "nature", "tree_oak_fall", { x: 8.95, z: 5.95, y: 0.26, scale: 0.75 }));
    if (LOCAL?.floor) jobs.push(LOCAL.floor(g, f, { put }));       // the lab's own touches for this floor (ui/local.js)
    for (const [x, z] of [[8.2, 6.4], [8.5, 6.6]]) box(g, [0.18, 0.14, 0.18], [x, 0.12, z], 0xe07a2e); // pumpkins
  } else {                           // California: bright lounge, plants, palms, surfboard, smoothie bar
    jobs.push(put(g, "furniture", "loungeDesignSofa", { x: 0.2, z: 5.1, rot: Math.PI / 2 }));
    jobs.push(put(g, "furniture", "pillowBlue", { x: 0.35, z: 5.5, y: 0.25 }));
    jobs.push(put(g, "furniture", "kitchenBlender", { x: 0.6, z: 0.2, y: 0.44 }));
    for (const [x, z, p] of [[0.2, 2.6, "pottedPlant"], [0.25, 3.5, "plantSmall1"], [7.7, 0.25, "plantSmall3"]])
      jobs.push(put(g, "furniture", p, { x, z }));
    pot(9.2, 6.2);
    jobs.push(put(g, "nature", "tree_palmShort", { x: 8.85, z: 5.85, y: 0.26, scale: 0.8 }));
    jobs.push(put(g, "nature", "cactus_short", { x: 8.3, z: 6.3, scale: 0.9 }));
    const board = new THREE.Mesh(new THREE.CapsuleGeometry(0.12, 0.9, 4, 12), new THREE.MeshStandardMaterial({ color: 0xf28c6b, roughness: 0.6 }));
    board.scale.set(1, 1, 0.25);
    board.position.set(9.2, f.y + 0.62, 0.3);
    board.rotation.z = 0.15;
    board.castShadow = true;
    g.add(board);
  }
  f.live = group(f.y, f.group);
  // Screen glow as cheap additive sprites (real lights would slow every material down).
  f.glows = DESKS.map(([x, z]) => {
    const glow = new THREE.Sprite(glowMaterial());
    glow.scale.set(0.9, 0.9, 1);
    glow.position.set(x + 0.38, f.y + 0.72, z + 0.28);
    glow.visible = false;
    g.add(glow);
    return glow;
  });
  await Promise.all(jobs);
}

let glowMat = null;
function glowMaterial() {
  if (!glowMat) {
    const c = document.createElement("canvas");
    c.width = c.height = 64;
    const ctx = c.getContext("2d");
    const grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    grad.addColorStop(0, "rgba(160,215,255,0.9)");
    grad.addColorStop(1, "rgba(160,215,255,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 64, 64);
    glowMat = new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), blending: THREE.AdditiveBlending,
                                         transparent: true, depthWrite: false });
  }
  return glowMat;
}

// Lamps (2026-12-05: "why is the light appearing to come from the ground with no source"): at night each
// floor is lit by lamps you can see, not one hidden light. Their shades glow and a soft halo sits around each;
// some carry a real light (`power`), the rest only glow, since every real light costs each material a little.
// Their halos share warmMat (declared with the night module, which fades it).
function warmGlow() {
  if (!warmMat) {
    const c = document.createElement("canvas");
    c.width = c.height = 64;
    const ctx = c.getContext("2d");
    const grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    grad.addColorStop(0, "rgba(255,214,150,0.75)");
    grad.addColorStop(0.35, "rgba(255,196,120,0.28)");
    grad.addColorStop(1, "rgba(255,190,110,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 64, 64);
    warmMat = new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), blending: THREE.AdditiveBlending,
                                         transparent: true, depthWrite: false, opacity: 0.85 * night.t });
    warmMat.visible = night.t > 0.01;
  }
  return warmMat;
}
async function lamp(g, name, at, power = 0, reach = 5, halo = 0.75) {
  const { obj } = await put(g, "furniture", name, at);
  obj.updateMatrixWorld(true);
  const shade = new THREE.Box3();
  obj.traverse((o) => {                                     // the kit's lamps: a "lamp" shade on a "metal" stand
    if (!o.isMesh || o.material.name !== "lamp") return;
    o.material = nightGlow(o.material.clone(), 0xffd27a, 1.5);
    shade.expandByObject(o);
  });
  const at3 = shade.getCenter(new THREE.Vector3());
  const glow = new THREE.Sprite(warmGlow());
  glow.scale.set(halo, halo, 1);
  glow.position.copy(at3);
  g.add(glow);
  if (power) {
    const light = nightLight(new THREE.PointLight(0xffd9a6, 0, reach, 1.4), power);
    light.position.copy(at3);
    g.add(light);
  }
  return obj;
}
// Wall lamps on each floor's two back walls, between the windows and clear of what hangs there:
// [wall ("z": the long back wall, "x": the short one), position along it, power].
const WALL_LAMPS = {
  lobby: [["z", 2.3, 4], ["z", 6.4, 4], ["x", 2.5, 4]],
  stucco: [["z", 3.0, 4], ["z", 6.0, 4], ["x", 5.85, 4]],    // cluster floors, by style
  brick: [["z", 3.45, 4], ["z", 6.0, 4]],                  // its reading lamp is the third
  hq: [["z", 0.75, 4], ["z", 6.6, 4], ["x", 6.45, 4]],     // kitchenette, the lab master's office, Fock's office
};
const WALL_LAMP = { scale: 1.8, w: 0.391 * 0.58 * 1.8, y: 0.95 };

const hq = {};
// HQ's plan (2026-12-05: "three people share this office floor ... formal partitions with doors"): an office
// each behind glass partitions with a door (Fock front left, Hartree front right, the lab master back right), the
// lounge and kitchenette back left, a corridor to the lift along the right edge, and your desk, the task board and the
// binder shelf in the shared middle. Everyone walks door to door (hqPath).
const HARTREE = { x: 7.55, z: 5.3 };                             // the literature researcher's desk (its corner)
const FOCK = { x: 1.75, z: 4.97 };                               // the thinking partner's seat, facing his round table
const FOCK_TABLE = { x: 1.75, z: 5.75 };
// On his table: his laptop on his side, facing him; the papers on yours (offsets from the table's centre, [x, y, z]).
const FOCK_LAPTOP = [0, 0.445, -0.28];
const FOCK_PAPERS = { notes: [-0.2, 0.45, 0.07], results: [0.1, 0.45, 0.1], back: [0.28, 0.455, -0.12] };
const onFockTable = ([dx, y, dz], lift = 0) => [FOCK_TABLE.x + dx, y + lift, FOCK_TABLE.z + dz];
const LM_SEAT = { x: 7.25, z: 1.35 };                            // the lab master at his desk, back to the room
const LM_DROP = { x: 6.72, z: 1.0 };                             // beside his desk, where Fock leaves a note
const FOCK_VISIT = { x: 2.45, z: 5.6 };                          // where a visitor stands at Fock's table (facing -x)
const HART_VISIT = { x: 7.15, z: 5.55 };                         // beside Hartree's desk (facing +x)
// The lab's memory: a binder shelf on the back wall, right of the task board (x0..x1, back against the wall).
const SHELF = { x0: 4.95, x1: 5.9, z: 0.03, h: 0.92, d: 0.3 };
// Rooms and doors. A door is a gap in a partition along x at depth z; "in" and "out" are the points either side of it.
const HQ_HALL_Z = 3.3;                                           // the walkway across the middle, left to right
const HALL_PT = (x) => ({ x, z: HQ_HALL_Z });
const HQ_DOORS = {
  fock: { x: 2.8, z: 4.3, swing: 1, in: { x: 2.8, z: 4.65 }, out: { x: 2.8, z: 3.95 } },
  hartree: { x: 6.85, z: 4.0, swing: 1, in: { x: 6.85, z: 4.4 }, out: { x: 6.85, z: 3.6 } },
  lm: { x: 6.85, z: 2.6, swing: -1, in: { x: 6.85, z: 2.25 }, out: { x: 6.85, z: 2.95 } },
};
const HQ_HALL = [HALL_PT(3.4), HALL_PT(5.9), HALL_PT(6.85), HALL_PT(9.55)];   // stops along the walkway
const HQ_ROOMS = {                                               // [x0, x1, z0, z1] and the way out to the walkway
  fock: { box: [0, 3.4, 4.3, 7], out: [HQ_DOORS.fock.in, HQ_DOORS.fock.out, HQ_HALL[0]] },
  hartree: { box: [6.3, 10, 4.0, 7], out: [HQ_DOORS.hartree.in, HQ_DOORS.hartree.out, HQ_HALL[2]] },
  lm: { box: [6.2, 9.1, 0, 2.6], out: [HQ_DOORS.lm.in, HQ_DOORS.lm.out, HQ_HALL[2]] },
  lounge: { box: [0, 2.4, 0, 4.3], out: [{ x: 1.5, z: 2.0 }, HQ_HALL[0]] },
  lift: { box: [9.1, 11.2, 0, 2.6], out: [HQ_HALL[3]] },
};
const roomOf = (p) => Object.keys(HQ_ROOMS).find((k) => { const [x0, x1, z0, z1] = HQ_ROOMS[k].box; return p.x >= x0 && p.x <= x1 && p.z >= z0 && p.z <= z1; }) || "hall";
// The way from one spot on HQ to another: out of the room by its door, along the walkway, in by the other door.
// A lounge spot is approached the way its break says (HQ_BREAKS' via), so nobody walks through the sofa.
function hqPath(from, to) {
  const a = roomOf(from), b = roomOf(to);
  const approach = (p) => HQ_BREAKS.find((k) => Math.abs(k.x - p.x) < 0.01 && Math.abs(k.z - p.z) < 0.01)?.via || [];
  let pts;
  if (a === b && a !== "hall") pts = [...approach(from).slice().reverse(), ...approach(to), to];
  else {
    const near = (p) => HQ_HALL.reduce((m, q) => (Math.abs(q.x - p.x) < Math.abs(m.x - p.x) ? q : m));
    const up = a === "hall" ? [near(from)] : HQ_ROOMS[a].out, down = b === "hall" ? [near(to)] : HQ_ROOMS[b].out;
    const i = HQ_HALL.indexOf(up.at(-1)), j = HQ_HALL.indexOf(down.at(-1));
    const hall = i <= j ? HQ_HALL.slice(i, j + 1) : HQ_HALL.slice(j, i + 1).reverse();
    pts = [...approach(from).slice().reverse(), ...up.slice(0, -1), ...hall, ...down.slice(0, -1).reverse(), ...approach(to), to];
  }
  return pts.filter((q, n) => n === 0 || Math.hypot(q.x - pts[n - 1].x, q.z - pts[n - 1].z) > 0.02);
}
const walks = (pts) => pts.map((q) => ({ type: "walk", x: q.x, z: q.z }));
// A glass partition along x (depth z, from x0 to x1) or along z (x, from z0 to z1): a low wooden base, glass above,
// a frame; door gaps get jambs, a header and a wooden door that swings open when someone comes near (stepDoors).
const GLASS = { base: 0.22, h: 1.05, t: 0.05 };
const hqDoors = [];
function glassWall(g, along, at, from, to, doors = []) {
  const seg = (a, b) => {
    const len = b - a, mid = (a + b) / 2, sz = (w, h, d) => (along === "x" ? [w, h, d] : [d, h, w]);
    const pos = (u, y) => (along === "x" ? [u, y, at] : [at, y, u]);
    if (len <= 0.01) return;
    box(g, sz(len, GLASS.base, GLASS.t + 0.02), pos(mid, GLASS.base / 2), 0xb08a5e);
    box(g, sz(len, GLASS.h - GLASS.base, 0.02), pos(mid, (GLASS.h + GLASS.base) / 2), 0xd6eef8,
        { transparent: true, opacity: 0.22, depthWrite: false, roughness: 0.1 });
    box(g, sz(len, 0.03, GLASS.t), pos(mid, GLASS.h), 0x6f7a88);
    const posts = Math.max(1, Math.round(len / 1.1));
    for (let n = 0; n <= posts; n++) box(g, sz(0.03, GLASS.h, GLASS.t), pos(a + (len * n) / posts, GLASS.h / 2), 0x6f7a88);
  };
  let cur = from;
  for (const d of doors.slice().sort((p, q) => p.at - q.at)) {
    const w = 0.5;
    seg(cur, d.at - w / 2);
    cur = d.at + w / 2;
    box(g, [w + 0.06, 0.05, GLASS.t], [d.at, GLASS.h, at], 0x6f7a88);                       // the header
    const pivot = new THREE.Group();                                                        // hinge at the left jamb
    pivot.position.set(d.at - w / 2 + 0.02, g.userData.y, at);
    const leaf = new THREE.Mesh(new THREE.BoxGeometry(w - 0.05, GLASS.h - 0.07, 0.03), new THREE.MeshStandardMaterial({ color: 0xa0764a, roughness: 0.7 }));
    leaf.position.set((w - 0.05) / 2, (GLASS.h - 0.07) / 2, 0);
    leaf.castShadow = leaf.receiveShadow = true;
    const knob = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.02, 0.06), new THREE.MeshStandardMaterial({ color: 0xd8b04a, metalness: 0.4, roughness: 0.4 }));
    knob.position.set(w - 0.12, 0.5, 0);
    pivot.add(leaf, knob);
    g.add(pivot);
    hqDoors.push({ pivot, x: d.at, z: at, swing: d.swing, open: 0 });
  }
  seg(cur, to);
}
function stepDoors(dt) {                                           // open while someone is within reach of the doorway
  if (!hqDoors.length) return;
  const near = [fockMan, errands.get("hartree"), lab.floor === "hq" ? lab : null].filter((w) => w?.p);
  for (const d of hqDoors) {
    const want = near.some((w) => Math.hypot(w.x - d.x, w.z - d.z) < 0.8) ? 1 : 0;
    d.open += Math.sign(want - d.open) * Math.min(Math.abs(want - d.open), dt * 2.5);
    d.pivot.rotation.y = -d.swing * d.open * 1.45;
  }
}
async function hqFloor(f) {
  const g = f.group, jobs = [];
  // Your desk, in the shared middle.
  jobs.push(put(g, "furniture", "deskCorner", { x: 4.2, z: 3.8 }));
  jobs.push(put(g, "furniture", "laptop", { x: 4.55, z: 4.0, y: 0.38 }));
  jobs.push(put(g, "furniture", "chairDesk", { x: 4.7, z: 4.75, rot: Math.PI }));
  // Your desk lamp, on at night like every lamp (2026-12-05: it no longer signals what waits on you; the papers
  // on the desk and its tag do).
  jobs.push(lamp(g, "lampSquareTable", { x: 5.55, z: 3.9, y: 0.38 }, 0, 0, 0.5));
  const page = new THREE.MeshStandardMaterial({ color: 0xf6f0de, roughness: 0.9 });
  for (const side of [-1, 1]) {                                                  // the open lab notebook
    const leaf = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.012, 0.21), page);
    leaf.position.set(4.95 + side * 0.075, f.y + 0.395, 4.35);
    leaf.rotation.z = side * 0.08;
    g.add(leaf);
  }
  hq.deskTag = tag(g, "your-desk", "Your desk", "", [5.5, 1.1, 4.3]);
  hq.notebookTag = tag(g, "notebook", "Lab notebook", "", [4.4, 0.7, 4.9]);
  f.backZ = f.backZ || [];
  f.backZ.push(box(g, [2.6, 0.9, 0.04], [3.4, 0.8, 0.06], 0xfafafa), box(g, [2.7, 0.04, 0.06], [3.4, 0.33, 0.08], 0x9aa3b2));   // task board
  tag(g, "task-board", "Task board", "One sticky note per task, coloured by status.", [3.4, 1.4, 0.2]);
  binderShelf(g);
  jobs.push(put(g, "furniture", "plantSmall3", { x: 1.75, z: 0.3 }));
  // The partitions and their doors.
  glassWall(g, "x", 4.3, 0, 3.4, [{ at: HQ_DOORS.fock.x, swing: 1 }]);           // Fock's office
  glassWall(g, "z", 3.4, 4.3, 7);
  glassWall(g, "x", 4.0, 6.3, 10, [{ at: HQ_DOORS.hartree.x, swing: 1 }]);       // Hartree's office
  glassWall(g, "z", 6.3, 4.0, 7);
  glassWall(g, "x", 2.6, 6.2, 9.1, [{ at: HQ_DOORS.lm.x, swing: -1 }]);          // the lab master's office
  glassWall(g, "z", 6.2, 0, 2.6);
  glassWall(g, "z", 9.1, 0, 2.6);
  // The lab master's office, back right.
  jobs.push(put(g, "furniture", "desk", { x: 7.1, z: 0.9 }));
  jobs.push(put(g, "furniture", "computerScreen", { x: 7.4, z: 0.95, y: 0.38 }));
  jobs.push(lamp(g, "lampRoundTable", { x: 7.12, z: 0.98, y: 0.38 }, 0, 0, 0.55));   // his desk lamp
  jobs.push(put(g, "furniture", "chairDesk", { x: 7.2, z: 1.55, rot: Math.PI }));
  jobs.push(put(g, "furniture", "bookcaseOpen", { x: 8.35, z: 0.3, rot: -Math.PI / 2 }));
  jobs.push(put(g, "furniture", "books", { x: 8.5, z: 0.45, y: 0.52 }));
  jobs.push(put(g, "furniture", "loungeDesignChair", { x: 8.2, z: 1.75 }));
  jobs.push(put(g, "furniture", "rugSquare", { x: 6.6, z: 0.6, y: 0.05, color: f.rug }));
  jobs.push(put(g, "furniture", "plantSmall2", { x: 6.35, z: 0.25 }));
  // The lounge and kitchenette, back left and open to the middle: a sofa facing the TV, the coffee bar by the window.
  jobs.push(put(g, "furniture", "kitchenBar", { x: 0.15, z: 0.2 }));
  jobs.push(put(g, "furniture", "kitchenCoffeeMachine", { x: 0.25, z: 0.3, y: 0.44 }));
  jobs.push(put(g, "furniture", "stoolBar", { x: 0.3, z: 0.95 }));
  jobs.push(put(g, "furniture", "rugRounded", { x: 0.55, z: 2.55, y: 0.05, rot: Math.PI / 2, color: f.rug }));
  jobs.push(put(g, "furniture", "cabinetTelevision", { x: 0.1, z: 2.9, rot: Math.PI / 2 }));
  jobs.push(put(g, "furniture", "televisionModern", { x: 0.15, z: 3.05, y: 0.3, rot: Math.PI / 2 }));
  jobs.push(put(g, "furniture", "speaker", { x: 0.15, z: 3.85 }));
  jobs.push(put(g, "furniture", "tableCoffee", { x: 0.7, z: 2.98, rot: Math.PI / 2 }));
  jobs.push(put(g, "furniture", "loungeSofa", { x: 1.55, z: 2.82, rot: -Math.PI / 2 }));
  // Hartree's office, front right: his desk facing the room, bookshelves, reading lamp.
  const { x: hx, z: hz } = HARTREE;
  jobs.push(put(g, "furniture", "desk", { x: hx, z: hz }));
  jobs.push(put(g, "furniture", "computerScreen", { x: hx + 0.25, z: hz + 0.32, y: 0.38, rot: Math.PI }));
  jobs.push(put(g, "furniture", "computerKeyboard", { x: hx + 0.25, z: hz + 0.08, y: 0.38, rot: Math.PI }));
  jobs.push(put(g, "furniture", "chairDesk", { x: hx + 0.14, z: hz - 0.5 }));
  jobs.push(put(g, "furniture", "bookcaseOpen", { x: 9.6, z: 4.3, rot: -Math.PI / 2 }));
  jobs.push(put(g, "furniture", "books", { x: 9.75, z: 4.45, y: 0.52 }));
  jobs.push(put(g, "furniture", "bookcaseOpenLow", { x: 9.6, z: 4.85, rot: -Math.PI / 2 }));
  jobs.push(put(g, "furniture", "books", { x: 9.7, z: 5.0, y: 0.3 }));
  jobs.push(put(g, "furniture", "rugRectangle", { x: 7.0, z: 4.6, y: 0.05, color: 0xb9c7d9 }));
  jobs.push(lamp(g, "lampRoundFloor", { x: 9.5, z: 6.3 }, 3.5, 4));          // Hartree's reading lamp
  hq.hartreeGlow = new THREE.Sprite(glowMaterial());
  hq.hartreeGlow.scale.set(0.9, 0.9, 1);
  hq.hartreeGlow.position.set(hx + 0.38, f.y + 0.72, hz + 0.28);
  hq.hartreeGlow.visible = false;
  g.add(hq.hartreeGlow);
  hq.hartreeTag = tag(g, "hartree", "Hartree · literature", "", [hx + 0.35, 1.0, hz - 0.2], "person");
  hq.hartreeTagAt = hq.hartreeTag.position.clone();
  // Fock's office, front left: a round table with his laptop, a chair for you, a whiteboard, a plant.
  const { x: tx, z: tz } = FOCK_TABLE;
  jobs.push(put(g, "furniture", "rugRound", { x: tx, z: tz, y: 0.05, center: true, scale: 1.6, color: 0xcdb8d8 }));
  jobs.push(put(g, "furniture", "tableRound", { x: tx, z: tz, center: true, scale: 1.2 }));
  jobs.push(put(g, "furniture", "chairCushion", { x: FOCK.x, z: FOCK.z - 0.04, center: true }));
  const [lx, ly, lz] = onFockTable(FOCK_LAPTOP);                                 // his laptop; it glows while he thinks
  jobs.push(put(g, "furniture", "laptop", { x: lx, z: lz, y: ly, rot: Math.PI, center: true }));
  jobs.push(put(g, "furniture", "chairCushion", { x: tx + 0.12, z: tz + 0.7, center: true, rot: Math.PI }));
  jobs.push(put(g, "furniture", "pottedPlant", { x: 2.9, z: 6.45 }));
  whiteboard(g, 0.15, 5.75);
  hq.fockGlow = new THREE.Sprite(glowMaterial());
  hq.fockGlow.scale.set(0.55, 0.55, 1);
  hq.fockGlow.position.set(tx, f.y + 0.57, tz - 0.25);                          // his laptop's screen
  hq.fockGlow.visible = false;
  g.add(hq.fockGlow);
  if (YALE) jobs.push(yaleHQ(g, { put }));                     // Yale pennant, print and rug
  hq.live = group(f.y, f.group);
  await Promise.all(jobs);
}

// The lab's memory, shared by the lab master, Fock, Hartree, the researchers and you (2026-12-05: a binder
// shelf instead of the glowing card catalog). A wooden bookcase on the back wall with a lever-arch binder for the
// standards and one for each system page (binders() fills it from state.memory.systems), box files and archive boxes
// below. Today's suggestions sit as index cards in the tray on top; each change waiting for you is a loose page
// stacked on top, like the papers on your desk; a click on its tag opens the Memory window.
function binderShelf(g) {
  const { x0, x1, z, h, d } = SHELF, w = x1 - x0, cx = (x0 + x1) / 2, wood = 0x7a4a2c, dark = 0x5e3a22;
  box(g, [w, h, 0.02], [cx, h / 2, z + 0.01], 0x4f3420);                                   // the back
  for (const sx of [x0 + 0.015, x1 - 0.015]) box(g, [0.03, h, d], [sx, h / 2, z + d / 2], wood);
  box(g, [w + 0.02, 0.03, d + 0.02], [cx, h - 0.015, z + d / 2], dark);                     // the top
  box(g, [w, 0.06, d], [cx, 0.03, z + d / 2], dark);                                       // the plinth
  for (let k = 1; k < 3; k++) box(g, [w - 0.06, 0.025, d - 0.02], [cx, shelfY(k) - 0.0125, z + d / 2 - 0.01], wood);
  const front = z + d - 0.02;
  for (let n = 0; n < 4; n++) {                                                            // box files, middle shelf (right)
    const bx = x1 - 0.06 - n * 0.09;
    box(g, [0.08, 0.2, 0.24], [bx, shelfY(1) + 0.1, front - 0.12], 0xc8a978);
    box(g, [0.05, 0.04, 0.004], [bx, shelfY(1) + 0.15, front + 0.002], 0xf6f0de).castShadow = false;
    box(g, [0.02, 0.02, 0.004], [bx, shelfY(1) + 0.06, front + 0.002], 0x3b2a1a).castShadow = false;
  }
  for (const [bx, bw] of [[x0 + 0.24, 0.4], [x1 - 0.24, 0.4]]) {                          // archive boxes, bottom shelf
    box(g, [bw, 0.19, 0.25], [bx, shelfY(0) + 0.095, front - 0.125], 0xb08d5a);
    box(g, [bw + 0.01, 0.035, 0.255], [bx, shelfY(0) + 0.19, front - 0.125], 0x9c7a4a);
    box(g, [0.12, 0.05, 0.004], [bx, shelfY(0) + 0.1, front + 0.002], 0xf6f0de).castShadow = false;
  }
  box(g, [0.22, 0.035, 0.16], [x1 - 0.16, h + 0.0175, z + d / 2], 0x4a2e1b);                // the tray for index cards
  hq.shelf = { binders: group(g.userData.y, g), key: null };
  hq.memoryTag = tag(g, "lab-memory", "Lab memory", "", [cx, 1.42, z + 0.25]);
  hq.memoryTag.element.onclick = (e) => { e.stopPropagation(); openMemoryWindow(); };
}
const shelfY = (k) => 0.06 + k * 0.277;                                                   // the floor of shelf k (0 = bottom)
const BINDER_COLORS = [0x2f4a7a, 0x8a3a3a, 0x2f7a6e, 0x6b7a35, 0xb8892e, 0x5a4a7a, 0x3d5a6b];
// The binders: the standards (dark, thicker) and one per system page, left to right on the top shelf, then the middle
// one. Rebuilt only when the list of pages changes.
function binders(slugs) {
  const key = slugs.join(",");
  if (!hq.shelf || hq.shelf.key === key) return;
  hq.shelf.key = key;
  const g = hq.shelf.binders;
  while (g.children.length) { const m = g.children.pop(); m.geometry.dispose(); m.material.dispose(); }
  const { x0, x1, z, d } = SHELF, front = z + d - 0.02, hole = 0x15171c;
  let k = 2, at = x0 + 0.035;
  for (const slug of ["standards", ...slugs]) {
    const t = slug === "standards" ? 0.075 : 0.055;
    if (at + t > (k === 1 ? x1 - 0.4 : x1 - 0.03)) {                                       // the row is full
      if (k === 1) break;
      k = 1; at = x0 + 0.035;
    }
    const hash = [...slug].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
    const color = slug === "standards" ? 0x1f2a3a : BINDER_COLORS[hash % BINDER_COLORS.length];
    const bx = at + t / 2, y = shelfY(k);
    box(g, [t - 0.004, 0.22, 0.24], [bx, y + 0.11, front - 0.12], color);
    box(g, [t * 0.66, 0.05, 0.004], [bx, y + 0.165, front + 0.002], 0xf6f0de).castShadow = false;   // spine label
    const ring = new THREE.Mesh(new THREE.CircleGeometry(t * 0.2, 16), new THREE.MeshStandardMaterial({ color: hole, roughness: 0.7 }));
    ring.position.set(bx, g.userData.y + y + 0.06, front + 0.002);                        // the finger hole
    g.add(ring);
    at += t;
  }
}

// Fock's whiteboard: a question, known against assumed, a curve (drawn once on a canvas).
function whiteboard(g, x, z) {
  const c = document.createElement("canvas");
  c.width = 320; c.height = 200;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#fbfbf7"; ctx.fillRect(0, 0, 320, 200);
  const pen = (color, w) => { ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = w; ctx.lineCap = "round"; };
  const line = (pts) => { ctx.beginPath(); pts.forEach(([a, b], i) => (i ? ctx.lineTo(a, b) : ctx.moveTo(a, b))); ctx.stroke(); };
  pen("#7b3f6e", 4); ctx.font = "bold 34px 'Marker Felt', 'Chalkboard SE', sans-serif"; ctx.fillText("Q?", 18, 44);
  pen("#2b4c7e", 2.5); ctx.font = "20px 'Marker Felt', 'Chalkboard SE', sans-serif";
  ctx.fillText("known", 26, 84); ctx.fillText("assumed", 176, 84);
  line([[160, 64], [160, 186]]); line([[18, 94], [302, 94]]);
  for (let r = 0; r < 4; r++) { line([[28, 114 + r * 20], [70 + (r * 37) % 60, 114 + r * 20]]); line([[176, 114 + r * 20], [214 + (r * 23) % 70, 114 + r * 20]]); }
  pen("#c0392b", 3); line(Array.from({ length: 24 }, (_, i) => [96 + i * 8, 22 + ((i - 12) / 12) ** 2 * 34]));
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  box(g, [0.04, 0.95, 0.04], [x - 0.02, 0.48, z - 0.5], 0x8a93a3);                    // stand
  box(g, [0.04, 0.95, 0.04], [x - 0.02, 0.48, z + 0.5], 0x8a93a3);
  box(g, [0.035, 0.62, 1.04], [x - 0.02, 0.98, z], 0xd5dae2);                        // frame
  const board = new THREE.Mesh(new THREE.PlaneGeometry(0.98, 0.58), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.5 }));
  board.rotation.y = Math.PI / 2;
  board.position.set(x + 0.001, g.userData.y + 0.98, z);
  g.add(board);
}

// ---------- the lab master and the glass elevator ----------
const LIFT = { x: W + 0.6, z: 0.8 };            // car centre, outside the right edge
const DOOR = { x: W - 0.45, z: 0.8 };           // where he waits on each floor
const lab = { floor: "hq", x: 7.25, z: 1.35, steps: [], cur: null, stepClock: 0 };   // starts at his desk (LM_SEAT)
if (PARAMS.get("wander") === "fast") window.rccLab = lab;          // test handle
let car = null;

async function buildLift() {
  car = group(byId.hq.y);
  const glass = { transparent: true, opacity: 0.35, depthWrite: false };
  box(car, [0.82, 0.05, 0.82], [LIFT.x, 0.02, LIFT.z], 0x6b7383);
  box(car, [0.82, 0.05, 0.82], [LIFT.x, 1.25, LIFT.z], 0x6b7383);
  box(car, [0.82, 1.2, 0.03], [LIFT.x, 0.63, LIFT.z - 0.4], 0xcfeaf6, glass);
  box(car, [0.03, 1.2, 0.82], [LIFT.x + 0.4, 0.63, LIFT.z], 0xcfeaf6, glass);
  lab.p = await person(scene.userData.labRoot, "character-male-e", "sit", { x: 7.25, z: 1.35, y: 0.2, rot: Math.PI });
  await addCarry(lab.p, "character-male-e");                        // for a note he brings back to Fock
  lab.offset = lab.p.position.clone().sub(new THREE.Vector3(7.25, 0.2, 1.35));
  lab.tag = tag(scene.userData.labRoot, "lab-master", "★ Lab master", "", [0, 0, 0], "master");
}
function placeLab(x, z, y, lift = 0) { lab.p.position.set(x, y + lift, z).add(lab.offset); }

// One shared lift. A rider calls the car to their floor ("call"), steps in, rides ("ride") and steps
// out; anyone else waits at the door until the car is free.
const liftState = { owner: null };
function liftStep(w, s, dt) {                                        // true when this call or ride is done
  if (liftState.owner && liftState.owner !== w) return false;
  liftState.owner = w;
  const target = byId[s.type === "call" ? w.floor : s.to].y, cy = car.userData.y, v = 1.4 * dt;
  const ny = Math.abs(target - cy) <= v ? target : cy + Math.sign(target - cy) * v;
  car.userData.y = ny;
  car.position.y = ny - byId.hq.y;
  if (s.type === "ride") w.y = ny;
  if (ny !== target) return false;
  if (s.type === "ride") { w.floor = s.to; liftState.owner = null; sound("bong_001", 0.5); }
  return true;
}
// "Go to (floor, spot)" as steps; fast: he runs; then: a step when he gets there (a word with a researcher); lift: how
// high he sits (his chair 0.2, the sofa less). On HQ he walks door to door (hqPath).
function planTrip(floor, x, z, pose, facing, fast = false, then = null, lift = null) {
  if (liftState.owner === lab) { lab.pendingTrip = [floor, x, z, pose, facing, fast, then, lift]; return; }   // never leave mid-lift
  const steps = [], route = (fl, from, to) => (fl === "hq" ? walks(hqPath(from, to)) : [{ type: "walk", x: to.x, z: to.z }]);
  let from = { x: lab.x, z: lab.z };
  if (floor !== lab.floor || lab.x > W - 0.5) { steps.push(...route(lab.floor, from, DOOR)); from = DOOR; }
  if (floor !== lab.floor)
    steps.push({ type: "call" }, { type: "walk", x: LIFT.x, z: LIFT.z }, { type: "ride", to: floor }, { type: "walk", x: DOOR.x, z: DOOR.z });
  steps.push(...route(floor, from, { x, z }), { type: "arrive", pose, facing, lift });
  if (then) steps.push({ type: "do", fn: then });
  lab.steps = steps;
  lab.cur = null;
  lab.fast = fast;
}
// One walking step toward (s.x, s.z) for anyone who walks; true on arrival.
function walkStep(w, s, dt, speed) {
  const dx = s.x - w.x, dz = s.z - w.z, dist = Math.hypot(dx, dz), v = speed * dt;
  if (dist > 1e-3) w.p.rotation.y = Math.atan2(dx, dz);
  if (dist <= v) { w.x = s.x; w.z = s.z; return true; }
  w.x += dx / dist * v; w.z += dz / dist * v;
  return false;
}
function stepLab(dt) {
  if (!lab.p) return;
  if (!lab.cur) {
    lab.cur = lab.steps.shift() || null;
    if (lab.cur && ["walk", "call", "ride"].includes(lab.cur.type))
      setPose(lab.p, lab.cur.type === "walk" ? (lab.carrying ? "carry" : lab.fast ? "sprint" : "walk") : "idle");
    if (lab.cur?.type === "wait") lab.wait = lab.cur.t;
  }
  const s = lab.cur;
  if (s?.type === "walk") {
    if (walkStep(lab, s, dt, lab.fast ? 2.6 : 1.1)) lab.cur = null;     // he runs to a question Fock brought him
    placeLab(lab.x, lab.z, byId[lab.floor].y);
    if ((lab.stepClock += dt) > (lab.fast ? 0.22 : 0.38)) { lab.stepClock = 0; sound(`footstep_${byId[lab.floor].step}_00${Math.floor(Math.random() * 5)}`, 0.18); }
  } else if (s?.type === "call" || s?.type === "ride") {
    const done = liftStep(lab, s, dt);
    placeLab(lab.x, lab.z, s.type === "ride" ? lab.y : byId[lab.floor].y);
    if (done) {
      lab.cur = null;
      if (s.type === "ride") {
        if (lab.pendingTrip) { const t = lab.pendingTrip; lab.pendingTrip = null; planTrip(...t); }
      }
    }
  } else if (s?.type === "arrive") {
    placeLab(lab.x, lab.z, byId[lab.floor].y, s.lift ?? (s.pose === "sit" ? 0.2 : 0));
    lab.p.rotation.y = s.facing;
    setPose(lab.p, s.pose);
    lab.cur = null;
  } else if (s?.type === "wait") {                                  // an errand's pause (a note handed over)
    if ((lab.wait -= dt) <= 0) lab.cur = null;
  } else if (s?.type === "do") { s.fn(); lab.cur = null; }
  lab.tag.position.copy(lab.p.position).add(new THREE.Vector3(0.3, 1.2, 0.3));
}

// Where the lab master should be: reviewing on a floor, at his desk, or on a break. New items for your desk he carries
// over and leaves there (labToDesk), then he comes back here.
function labGoal(state, deskOf) {
  const act = state.lab_master || {};
  // Make it work: he runs to his desk (the hub marks the hand-over "planning" before his run reports in).
  if ((state.fock?.handovers || []).some((h) => h.status === "planning") || (act.activity === "planning" && (act.tasks || []).some((t) => t.startsWith("question-"))))
    return { floor: "hq", ...LM_SEAT, pose: "sit", facing: Math.PI, fast: true, text: "planning a question Fock brought him" };
  if (act.activity === "reviewing" && act.tasks?.length) {
    // hub/ui_state.py review_progress: which task he's on (current) and which he has finished (done), from his log,
    // so he walks desk to desk through a review of several (2026-12-06: it named the first of six throughout).
    const done = act.done || [], n = act.tasks.length;
    if (n > 1 && done.length >= n)
      return { floor: "hq", ...LM_SEAT, pose: "sit", facing: Math.PI, text: `wrapping up: all ${n} reviews written, now open items and lessons` };
    const task = [act.current, ...act.tasks.filter((t) => !done.includes(t)), ...act.tasks].find((t) => t && deskOf[t]) || act.tasks[0];
    const d = deskOf[task];
    if (d) return { floor: d.floor, x: d.x + 1.0, z: d.z - 0.3, pose: "idle", facing: -Math.PI / 2,
                    text: `reviewing ${task.split("-")[0]} on ${byId[d.floor].name}` + (n > 1 ? ` (${done.length} of ${n} done)` : ""),
                    then: () => converse([() => agent("lab", {}), "lab", `Let's go over ${task.split("-")[0]}.`],
                                         [() => ({ floor: d.floor, x: d.x, y: byId[d.floor].y + 1.25, z: d.z }), "", "Here's my report."]) };
  }
  if (["planning", "meeting with " + SITE.owner, "writing", "reading"].includes(act.activity))
    return { floor: "hq", ...LM_SEAT, pose: "sit", facing: Math.PI,
             text: { planning: "planning at his desk", writing: "writing your slides", reading: "reading a paper for the library" }[act.activity] || "in a meeting with you" };
  if ((act.needs_review || []).length)
    return { floor: "hq", ...LM_SEAT, pose: "sit", facing: Math.PI, text: `${act.needs_review.length} reports to review` };
  // Nothing to do: a break in the HQ lounge (2026-12-05: not down in the lobby), at one spot until work calls.
  const b = (lab.breakAt = lab.breakAt && HQ_BREAKS.includes(lab.breakAt) ? lab.breakAt : breakSpot("lab") || HQ_BREAKS[0]);
  return { floor: "hq", x: b.x, z: b.z, pose: b.pose, facing: b.facing, lift: b.lift, text: b.what, onBreak: true };
}

// ---------- idle researchers wander their floor ----------
// Free researchers, and ones waiting on you, get up now and then: coffee, a window, the shelves, a
// colleague's desk, the armchair. They walk the aisles only (straight lines between desk rows and
// columns), so they never cross a desk. Their state lives here, outside the scene, because the office
// rebuilds everyone when the lab state changes; a new body picks up where the old one was.
const FAST = PARAMS.get("wander") === "fast";                     // ?wander=fast: short timers, for testing
const AISLE_Z = [0.55, 2.93, 5.25];                               // behind row 1, between the rows, in front of row 2
const AISLE_X = [0.95, 2.8, 4.6, 6.4, 8.07];                      // left wall, the gaps between desk columns, by the racks
const MAX_AWAY = 2;                                               // per floor at once
const walkers = new Map();                                        // "alpha3" → state of that researcher
if (FAST) window.rccWalkers = walkers;                            // test handle
const awayCount = Object.fromEntries(SITE.clusters.map((c) => [c.id, 0]));
let wanderClock = 0;
const rand = (a, b) => a + Math.random() * (b - a);
const nextDue = () => wanderClock + (FAST ? rand(4, 12) : rand(40, 120));
// Places to go: feet position, facing, pose, how long (s), and where it leaves the aisle network.
const spot = (key, x, z, facing, pose, linger, via, lift = 0) => ({ key, x, z, facing, pose, linger, via, lift });
const COMMON_SPOTS = [
  spot("coffee", 0.4, 0.62, Math.PI, "interact-right", [6, 12], { x: 0.95, z: AISLE_Z[0] }),
  spot("window-back-1", 1.5, 0.42, Math.PI, "idle", [6, 12], { x: 1.5, z: AISLE_Z[0] }),
  spot("window-back-2", 4.5, 0.42, Math.PI, "idle", [6, 12], { x: 4.5, z: AISLE_Z[0] }),
  spot("window-left-1", 0.45, 1.5, -Math.PI / 2, "idle", [6, 12], { x: AISLE_X[0], z: 1.5 }),
  spot("window-left-2", 0.45, 4.5, -Math.PI / 2, "idle", [6, 12], { x: AISLE_X[0], z: 4.5 }),
];
const FLOOR_SPOTS = {                                             // cluster floors, by style
  brick: [
    spot("shelves", 0.68, 2.9, -Math.PI / 2, "interact-right", [8, 14], { x: AISLE_X[0], z: AISLE_Z[1] }),
    spot("portrait", 2.8, 0.45, Math.PI, "idle", [6, 10], { x: 2.8, z: AISLE_Z[0] }),
    spot("armchair", 0.63, 5.64, Math.PI / 2, "sit", [12, 20], { x: 1.3, z: AISLE_Z[2] }, 0.12),
    spot("elm", 5.85, 5.8, 0, "idle", [6, 10], { x: 5.85, z: AISLE_Z[2] }),
    spot("oak", 8.2, 5.75, Math.PI / 2, "idle", [6, 10], { x: AISLE_X[4], z: AISLE_Z[2] }),
  ],
  stucco: [
    spot("plants", 0.75, 3.1, -Math.PI / 2, "idle", [6, 10], { x: AISLE_X[0], z: AISLE_Z[1] }),
    spot("sofa", 0.45, 5.85, Math.PI / 2, "sit", [12, 20], { x: 1.2, z: AISLE_Z[2] }, 0.12),
    spot("palm", 8.0, 5.8, Math.PI / 2, "idle", [6, 10], { x: AISLE_X[4], z: AISLE_Z[2] }),
  ],
};
// Aisle-network path from a point on an aisle (z line) to a point on an aisle or on a connector (x line).
function route(a, b) {
  if (AISLE_Z.includes(b.z) && b.z === a.z) return [b];
  if (!AISLE_Z.includes(b.z)) return [{ x: b.x, z: a.z }, b];     // b sits on a connector: along the aisle, then down it
  let best = AISLE_X[0];
  for (const x of AISLE_X) if (Math.abs(a.x - x) + Math.abs(b.x - x) < Math.abs(a.x - best) + Math.abs(b.x - best)) best = x;
  return [{ x: best, z: a.z }, { x: best, z: b.z }, b];
}
// Called by applyState for every researcher at a cluster desk.
function adoptWalker(f, n, p, tg, idle, homePose) {
  const key = f.id + n;
  let w = walkers.get(key);
  if (!w) {
    w = { key, floor: f.id, n, hx: p.position.x, hz: p.position.z, y0: p.position.y - 0.2, x: p.position.x, z: p.position.z,
          away: false, returning: false, steps: [], cur: null, trail: [], lift: 0.2, rot: 0, pose: homePose, spot: null,
          wait: 0, stepClock: 0, due: wanderClock + (FAST ? rand(1, 5) : rand(8, 90)) };
    walkers.set(key, w);
  }
  Object.assign(w, { p, tg, idle, homePose, tagDx: tg.position.x - w.hx, tagDz: tg.position.z - w.hz });
  if (!w.away) return;
  p.position.set(w.x, w.y0 + w.lift, w.z);                        // the new body takes over mid-trip
  p.rotation.y = w.rot;
  setPose(p, w.cur?.type === "walk" ? "walk" : w.pose);
  tg.position.set(w.x + w.tagDx, tg.position.y, w.z + w.tagDz);
  if (!idle && !w.returning) { w.steps = [{ type: "return" }]; w.cur = null; }   // work came in: straight back
}
function dropWalker(key) {                                          // the researcher left the floor (lobby break)
  const w = walkers.get(key);
  if (w?.away) awayCount[w.floor]--;
  walkers.delete(key);
}
function startTrip(w) {
  const taken = new Set();
  for (const o of walkers.values()) if (o.floor === w.floor && o.away && o.spot) taken.add(o.spot);
  const options = [...COMMON_SPOTS, ...FLOOR_SPOTS[byId[w.floor].style]].filter((s) => !taken.has(s.key));
  for (const o of walkers.values()) {                               // chat with a free colleague, standing at their right
    if (o === w || o.floor !== w.floor || o.away || !o.p || !o.idle || taken.has("chat-" + o.key)) continue;
    const [dx, dz] = DESKS[o.n];
    if (lab.floor === w.floor && Math.hypot(lab.x - dx - 1.0, lab.z - dz + 0.3) < 0.6) continue;   // the lab master's review spot
    const via = dz < 3 ? (w.hz < 2.9 ? AISLE_Z[0] : AISLE_Z[1]) : AISLE_Z[1];   // the column gap is open between both neighbouring aisles
    options.push(spot("chat-" + o.key, dx + 1.2, dz - 0.05, -Math.PI / 2, "interact-left", [6, 12], { x: dx + 1.2, z: via }));
  }
  const forced = FAST && PARAMS.get("spot") ? options.filter((o) => o.key.startsWith(PARAMS.get("spot"))) : options;   // test: ?wander=fast&spot=armchair
  if (!forced.length) { w.due = nextDue(); return; }
  const s = forced[Math.floor(Math.random() * forced.length)];
  const exit = { x: w.hx, z: AISLE_Z[w.hz < 2.9 ? 0 : 1] };           // straight back from the chair into the aisle
  w.steps = [{ type: "arrive", pose: "idle", facing: 0, lift: 0 }, { type: "wait", t: 0.6 },
             { type: "walk", ...exit }, ...route(exit, s.via).map((q) => ({ type: "walk", ...q })), { type: "walk", x: s.x, z: s.z },
             { type: "arrive", pose: s.pose, facing: s.facing, lift: s.lift }, { type: "wait", t: rand(...s.linger) * (FAST ? 0.5 : 1) },
             { type: "return" }];
  Object.assign(w, { away: true, returning: false, cur: null, spot: s.key, trail: [{ x: w.hx, z: w.hz }] });
  awayCount[w.floor]++;
}
function stepWalkers(dt) {
  wanderClock += dt;
  for (const w of walkers.values()) {
    if (!w.p) continue;
    if (!w.away) {
      if (w.idle && wanderClock >= w.due) {
        if (awayCount[w.floor] < MAX_AWAY && byId[w.floor].group.visible) startTrip(w); else w.due = wanderClock + rand(5, 15);
      }
      continue;
    }
    if (!w.cur) {
      w.cur = w.steps.shift() || null;
      if (w.cur?.type === "walk") { w.lift = 0; setPose(w.p, (w.pose = "walk")); }
      if (w.cur?.type === "wait") w.wait = w.cur.t;
      if (w.cur?.type === "return") {                              // retrace the way out, then sit down again
        w.returning = true;
        w.steps = w.trail.slice().reverse().map((q) => ({ type: "walk", x: q.x, z: q.z }));
        w.steps.push({ type: "arrive", pose: w.homePose, facing: 0, lift: 0.2 }, { type: "home" });
        w.cur = null;
        continue;
      }
    }
    const s = w.cur;
    if (s?.type === "walk") {
      if (walkStep(w, s, dt, FAST ? 1.5 : 0.75)) { w.cur = null; if (!w.returning) w.trail.push({ x: s.x, z: s.z }); }
      w.rot = w.p.rotation.y;
      if (focus === w.floor && (w.stepClock += dt) > 0.45) { w.stepClock = 0; sound(`footstep_${byId[w.floor].step}_00${Math.floor(Math.random() * 5)}`, 0.08); }
    } else if (s?.type === "arrive") {
      Object.assign(w, { lift: s.lift, rot: s.facing, pose: s.pose });
      w.p.rotation.y = s.facing;
      setPose(w.p, s.pose);
      w.cur = null;
    } else if (s?.type === "wait") {
      if ((w.wait -= dt) <= 0) w.cur = null;
    } else if (s?.type === "home") {
      Object.assign(w, { away: false, returning: false, spot: null, cur: null, x: w.hx, z: w.hz, due: nextDue() });
      w.trail.length = 0;
      awayCount[w.floor]--;
    }
    w.p.position.set(w.x, w.y0 + w.lift, w.z);
    w.tg.position.set(w.x + w.tagDx, w.tg.position.y, w.z + w.tagDz);
  }
}

// Researchers travel by lift between their desk and the lobby break spots. While a commuter body is
// on its way it stands in for the seated (or lobby) figure; on arrival the normal figure takes over.
const commuters = new Map();                                        // "alpha3" → trip state
const seenAt = new Map();                                           // "alpha3" → "desk" | "lobby"
const breakSlot = new Map();                                        // "alpha3" → index into BREAK_SPOTS
const nearestAisle = (z) => AISLE_Z.reduce((a, b) => (Math.abs(b - z) < Math.abs(a - z) ? b : a));
function commutePlan(c, fromChair, via = []) {
  const steps = [], walk = (q) => steps.push({ type: "walk", x: q.x, z: q.z });
  const [dx, dz] = DESKS[c.n], chair = { x: dx + 0.02, z: dz - 0.42 };
  const exit = { x: chair.x, z: AISLE_Z[chair.z < 2.9 ? 0 : 1] }, corner = { x: AISLE_X[4], z: AISLE_Z[0] };
  let at = { x: c.x, z: c.z }, floor = c.floor;
  const toAisle = () => { const a = { x: at.x, z: nearestAisle(at.z) }; if (a.z !== at.z) walk(a); at = a; };
  const liftTo = (dest) => { steps.push({ type: "call" }); walk(LIFT); steps.push({ type: "ride", to: dest }); walk(DOOR); floor = dest; at = { ...DOOR }; };
  if (fromChair) { steps.push({ type: "arrive", pose: "idle", facing: 0, lift: 0 }, { type: "wait", t: 0.6 }); walk(exit); at = exit; }
  if (via.length) { via.forEach(walk); at = via[via.length - 1]; }      // a wanderer first retraces the way back to the aisle
  if (c.to === "lobby") {
    if (floor !== "lobby") {
      if (at.x < W - 0.5) { toAisle(); route(at, corner).forEach(walk); }
      walk(DOOR);
      liftTo("lobby");
    }
    const [bx, bz, facing, pose] = BREAK_SPOTS[c.slot];
    walk({ x: bx, z: bz });
    steps.push({ type: "arrive", pose, facing, lift: pose === "sit" ? 0.12 : 0 });
  } else {
    if (floor !== c.home) { walk(DOOR); liftTo(c.home); walk(corner); at = corner; }
    else if (at.x >= W - 0.5) { walk(corner); at = corner; }
    else toAisle();
    route(at, exit).forEach(walk);
    walk(chair);
    steps.push({ type: "arrive", pose: c.finalPose, facing: 0, lift: 0.2 });
  }
  return steps;
}
async function startCommute(key, f, n, who, model, to, finalPose) {
  const w = walkers.get(key), [dx, dz] = DESKS[n];
  let from, fromChair = false;
  if (to === "lobby") { from = w?.away ? { x: w.x, z: w.z } : { x: dx + 0.02, z: dz - 0.42 }; fromChair = !w?.away; }
  else { const [bx, bz] = BREAK_SPOTS[breakSlot.get(key)]; from = { x: bx, z: bz }; }
  const via = to === "lobby" && w?.away ? w.trail.slice(1).reverse() : [];
  dropWalker(key);
  const floor = to === "lobby" ? f.id : "lobby";
  const c = { key, n, who, home: f.id, floor, x: from.x, z: from.z, y: byId[floor].y, lift: 0, to, finalPose, slot: breakSlot.get(key),
              done: false, steps: [], cur: null, stepClock: 0, p: null };
  commuters.set(key, c);                                            // reserve before the model loads
  c.p = await person(scene.userData.labRoot, model, "idle", { x: c.x, z: c.z, y: c.y });
  c.offset = c.p.position.clone().sub(new THREE.Vector3(c.x, c.y, c.z));
  c.tag = tag(scene.userData.labRoot, "commute-" + key, `${who} · ${to === "lobby" ? "off on a break" : "back to work"}`, "", [0, 0, 0], "person");
  c.steps = commutePlan(c, fromChair, via);
}
function removeCommuter(c) {
  if (c.p) { mixers.delete(c.p.userData.mixer); scene.userData.labRoot.remove(c.p, c.tag); }
  commuters.delete(c.key);
}
// Called for every desk on each state refresh. True while a commuter stands in for this researcher.
function commuteFor(f, n, place, who, model, finalPose) {
  const key = f.id + n, was = seenAt.get(key), c = commuters.get(key);
  seenAt.set(key, place);
  if (place === "lobby" && !breakSlot.has(key)) {
    const used = new Set(breakSlot.values());
    const free = BREAK_SPOTS.findIndex((_, i) => !used.has(i));
    if (free >= 0) breakSlot.set(key, free);
  }
  if (c) {
    if (c.to === place) {
      if (!c.done) return true;
      removeCommuter(c);                                            // arrived: the normal figure takes over
      if (place === "desk") breakSlot.delete(key);
      return false;
    }
    c.finalPose = finalPose;                                        // plans changed on the way: turn around
    if (liftState.owner === c) c.pendingTo = place;
    else if (c.p) { c.to = place; c.done = false; c.cur = null; c.steps = commutePlan(c, false); }
    return true;
  }
  if (place === "desk" && (was !== "lobby" || !breakSlot.has(key) || !applyState.done)) { breakSlot.delete(key); return false; }
  if (!applyState.done || !was || was === place || (place === "lobby" && !breakSlot.has(key))) return false;
  startCommute(key, f, n, who, model, place, finalPose);
  return true;
}
function stepCommuters(dt) {
  for (const c of commuters.values()) {
    if (!c.p || c.done) continue;
    if (!c.cur) {
      c.cur = c.steps.shift() || null;
      if (!c.cur) { c.done = true; continue; }
      if (c.cur.type === "walk") { c.lift = 0; setPose(c.p, "walk"); }
      else if (c.cur.type === "call" || c.cur.type === "ride") setPose(c.p, "idle");
      if (c.cur.type === "wait") c.wait = c.cur.t;
    }
    const s = c.cur;
    if (s.type === "walk") {
      if (walkStep(c, s, dt, FAST ? 1.5 : 0.9)) c.cur = null;
      c.y = byId[c.floor].y;
      if (focus === c.floor && (c.stepClock += dt) > 0.45) { c.stepClock = 0; sound(`footstep_${byId[c.floor].step}_00${Math.floor(Math.random() * 5)}`, 0.08); }
    } else if (s.type === "call" || s.type === "ride") {
      if (liftStep(c, s, dt)) {
        c.cur = null;
        if (s.type === "ride" && c.pendingTo) { c.to = c.pendingTo; c.pendingTo = null; c.steps = commutePlan(c, false); }
      }
    } else if (s.type === "wait") {
      if ((c.wait -= dt) <= 0) c.cur = null;
    } else if (s.type === "arrive") {
      c.lift = s.lift || 0;
      c.p.rotation.y = s.facing;
      setPose(c.p, s.pose);
      if (s.pose === "type") c.p.userData.actions.type.timeScale = 1.6;
      c.cur = null;
    }
    c.p.position.set(c.x, c.y + c.lift, c.z).add(c.offset);
    c.tag.position.copy(c.p.position).add(new THREE.Vector3(0.3, 1.2, 0.3));
  }
}
if (FAST) window.rccCommuters = commuters;

// ---------- Fock, the thinking partner, and errands across HQ ----------
// Fock sits at his round table. When the user clicks Make it work he carries the question note to the lab
// master's desk and comes back; a note the lab master sends back as not ready, he carries to Fock's table.
// When Hartree finishes a list for Fock's work order, Hartree carries it over.
// Bodies on an errand live in the HQ group, not the live layer the state rebuilds, so a refresh can't cut
// a walk short. Each new hand-over or delivery in the state plays once (none on the first load).
const fockMan = { steps: [], cur: null, stepClock: 0, p: null, tag: null, carrying: false, queue: [] };
const errands = new Map();                                          // "hartree" → his body while he brings a list
const fockSeen = new Set();
const notifSeen = new Set();                                        // notifications that have had their scene
if (FAST) window.rccFock = { fockMan, errands, hq, walk: (name, arg) => ({ fockToHartree, fockToLabMaster, hartreeDelivery, labToFock })[name](arg) };              // test handle (breaks: set fockMan.breakDue or hq.hartreeBreakDue to 0)
async function buildFock() {
  const f = byId.hq;
  fockMan.tag = tag(f.group, "fock", "Fock · thinking partner", "", [FOCK.x + 0.3, 1.1, FOCK.z + 0.05], "person fock");
  fockMan.tag.element.onclick = (e) => { e.stopPropagation(); openFockWindow(); };
  const p = await person(f.group, "character-male-d", "sit", { x: FOCK.x, z: FOCK.z, y: 0.2, center: true });
  await addCarry(p, "character-male-d");
  fockMan.p = p;
  Object.assign(fockMan, { x: fockMan.p.position.x, z: fockMan.p.position.z, y0: f.y, lift: 0.2 });
  fockMan.seat = { x: fockMan.x, z: fockMan.z };
  const head = fockMan.p.getObjectByName("head");                  // his glasses
  if (head) load("people", "aid-glasses").then((gl) => { const specs = gl.scene.clone(true); specs.position.set(0, 0.17, 0.09); head.add(specs); }).catch(() => {});
  fockSettle(prev);
}
function stepErrand(w, dt) {                                        // walk / arrive / wait / do; false when there's nothing to do
  if (!w.cur) {
    w.cur = w.steps.shift() || null;
    if (!w.cur) return false;
    if (w.cur.type === "walk") { w.lift = 0; setPose(w.p, w.carrying ? "carry" : "walk"); }
    if (w.cur.type === "wait") w.wait = w.cur.t;
  }
  const s = w.cur;
  if (s.type === "walk") {
    if (walkStep(w, s, dt, FAST ? 1.6 : 0.9)) { w.cur = null; w.trail?.push({ x: s.x, z: s.z }); }
    if (focus === "hq" && (w.stepClock += dt) > 0.45) { w.stepClock = 0; sound(`footstep_carpet_00${Math.floor(Math.random() * 5)}`, 0.08); }
  } else if (s.type === "arrive") {
    w.lift = s.lift || 0;
    w.p.rotation.y = s.facing;
    setPose(w.p, s.pose);
    w.cur = null;
  } else if (s.type === "wait") {
    if ((w.wait -= dt) <= 0) w.cur = null;
  } else if (s.type === "do") { s.fn(); w.cur = null; }
  w.p.position.set(w.x, w.y0 + w.lift, w.z);
  return true;
}
// When agents hand each other something they meet and talk (2026-12-05: "when these agents communicate with each
// other they should physically interact with speech bubbles on their heads"). Each walk goes door to door (hqPath).
// Make it work: Fock takes the note to the lab master's desk; the lab master runs over once it's there.
function fockToLabMaster(h) {
  const seat = fockMan.seat;
  fockMan.carrying = true;
  fockMan.steps = [{ type: "arrive", pose: "idle", facing: Math.PI / 2, lift: 0 }, { type: "wait", t: 0.4 },
    ...walks(hqPath(seat, LM_DROP)), { type: "arrive", pose: "interact-right", facing: Math.PI / 2 },
    { type: "do", fn: () => {
      const here = lab.floor === "hq" && Math.hypot(lab.x - LM_SEAT.x, lab.z - LM_SEAT.z) < 0.5;
      converse([() => agent("fock", {}), "fock", `Can you make this work? ${clipLine(h?.title, 60)}`],
               here ? [() => agent("lab", {}), "", "Leave it with me. I'll plan it."] : null);
    } }, { type: "wait", t: 1.1 }, { type: "do", fn: () => {
      fockMan.carrying = false;
      box(hq.live, [0.2, 0.008, 0.27], [7.35, 0.385, 1.08], 0xe6d6ee);              // the note, on his desk
      sound("drop_002", 0.4);
      if (lab.held) { planTrip(...lab.held); lab.held = null; }
    } }, { type: "wait", t: 3.4 }, ...walks(hqPath(LM_DROP, seat)),
    { type: "arrive", pose: "sit", facing: 0, lift: 0.2 }, { type: "do", fn: () => fockSettle(prev) }];
  fockMan.cur = null;
}
// A work order for Hartree: Fock walks the request over to Hartree's office, asks, and goes back.
function fockToHartree(order) {
  const seat = fockMan.seat;
  fockMan.carrying = true;
  fockMan.steps = [{ type: "arrive", pose: "idle", facing: 0, lift: 0 }, { type: "wait", t: 0.4 },
    ...walks(hqPath(seat, HART_VISIT)), { type: "arrive", pose: "interact-right", facing: Math.PI / 2 },
    { type: "do", fn: () => converse([() => agent("fock", {}), "fock", `Hartree, could you find papers for me? ${clipLine(order.title, 60)}`],
                                      [() => agent("hartree", {}), "", "On it. I'll bring you a reading list."]) },
    { type: "wait", t: 1.2 }, { type: "do", fn: () => { fockMan.carrying = false; sound("drop_002", 0.3); } },
    { type: "wait", t: 3.6 }, ...walks(hqPath(HART_VISIT, seat)),
    { type: "arrive", pose: "sit", facing: 0, lift: 0.2 }, { type: "do", fn: () => fockSettle(prev) }];
  fockMan.cur = null;
}
// Sent back as not ready: the lab master brings the note to Fock's table, then goes wherever the work is
// (lab.spot; new goals wait while lab.errand). Skipped when he's off HQ or in the lift.
function labToFock(h) {
  if (lab.floor !== "hq" || liftState.owner === lab || !lab.p?.userData.actions.carry) return;
  Object.assign(lab, { errand: true, carrying: true, fast: false, cur: null, errandText: null });
  lab.steps = [...walks(hqPath({ x: lab.x, z: lab.z }, FOCK_VISIT)), { type: "arrive", pose: "interact-left", facing: -Math.PI / 2 },
    { type: "do", fn: () => converse([() => agent("lab", {}), "", `Not ready yet: ${clipLine(h?.title, 60)}. My note says why.`],
                                     [() => agent("fock", {}), "fock", "Thanks. I'll take another look."]) },
    { type: "wait", t: 1.1 }, { type: "do", fn: () => {
      lab.carrying = false;
      box(hq.live, [0.2, 0.008, 0.27], onFockTable(FOCK_PAPERS.back), 0xe6d6ee);   // the note, back on Fock's table
      sound("drop_002", 0.4);
    } }, { type: "wait", t: 3.6 },
    { type: "do", fn: () => { lab.errand = false; if (lab.spot) planTrip(...lab.spot); } }];
}
// New items on your desk (2026-12-05: he used to stand beside it for as long as anything waited): the lab master
// carries them over, puts them down and goes back to wherever the work is (lab.spot). False when he can't go now
// (in the lift, or on another errand); the next refresh tries again.
const DESK_SIDE = { x: 5.9, z: 4.6 };
const deskKey = (i) => [i.cluster, i.task, i.kind, i.role || ""].join("|");
function labToDesk(n) {
  if (!lab.p || lab.errand || liftState.owner === lab) return false;
  planTrip("hq", DESK_SIDE.x, DESK_SIDE.z, "interact-left", -Math.PI / 2);
  Object.assign(lab, { errand: true, carrying: !!lab.p.userData.actions.carry, errandText: `bringing ${n} item${n > 1 ? "s" : ""} to your desk` });
  setTag(lab.tag, "★ Lab master", esc(lab.errandText));
  lab.steps.push({ type: "wait", t: 1.2 }, { type: "do", fn: () => { lab.carrying = false; sound("drop_002", 0.4); } }, { type: "wait", t: 0.8 },
    { type: "do", fn: () => { Object.assign(lab, { errand: false, errandText: null }); if (lab.spot) planTrip(...lab.spot); } });
  return true;
}
// A reading list for Fock's work order: Hartree carries it from his desk to Fock's office, says what it is, and goes back.
async function hartreeDelivery(d) {
  const away = errands.get("hartree");
  if (away?.onBreak) { away.then = () => hartreeDelivery(d); if (!away.returning) goBack(away); }   // back to his desk first
  if (away) return;
  const f = byId.hq;
  const w = { steps: [], cur: null, stepClock: 0, carrying: true, done: false, y0: f.y, lift: 0.2 };
  errands.set("hartree", w);
  w.p = await person(f.group, "character-male-a", "sit", { x: HARTREE.x + 0.02, z: HARTREE.z - 0.42, y: 0.2 });
  await addCarry(w.p, "character-male-a");
  if (hq.hartreeP) { mixers.delete(hq.hartreeP.userData.mixer); hq.live.remove(hq.hartreeP); hq.hartreeP = null; }
  Object.assign(w, { x: w.p.position.x, z: w.p.position.z });
  const seat = { x: w.x, z: w.z }, list = (prev?.literature?.lists || []).find((l) => l.id === d?.list);
  w.steps = [{ type: "arrive", pose: "idle", facing: Math.PI, lift: 0 }, { type: "wait", t: 0.4 }, ...walks(hqPath(seat, FOCK_VISIT)),
    { type: "arrive", pose: "interact-left", facing: -Math.PI / 2 },
    { type: "do", fn: () => converse([() => agent("hartree", {}), "", `Your reading list${list?.count ? ` (${list.count} papers)` : ""}: ${clipLine(list?.title, 60)}`],
                                     [() => agent("fock", {}), "fock", "Thanks, Hartree."]) },
    { type: "wait", t: 1.2 },
    { type: "do", fn: () => {
      w.carrying = false;
      for (let n = 0; n < 3; n++) box(hq.live, [0.2, 0.008, 0.27], onFockTable(FOCK_PAPERS.results, n * 0.012), 0xf6f0de);
      sound("drop_002", 0.35);
    } }, { type: "wait", t: 3.4 }, ...walks(hqPath(FOCK_VISIT, seat)),
    { type: "arrive", pose: "sit", facing: 0, lift: 0.2 }, { type: "do", fn: () => { w.done = true; hq.hartreeTag.position.copy(hq.hartreeTagAt); } }];
}
// Speech bubbles in a conversation: the first speaker at once, the reply a moment later, each over his head and
// following him for a few seconds. where() gives { floor, x, y, z } (agent()), or null when he isn't there.
const talks = [];
const clipLine = (t, n) => { t = String(t || "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n - 1).replace(/[\s,;:.]+\S*$/, "") + "…" : t; };
function say(where, cls, line, delay = 0, secs = 3.6) {
  const el = document.createElement("div");
  el.innerHTML = `<div class="bubble ${cls}">${esc(line)}</div>`;
  const b = new CSS2DObject(el);
  b.center.set(0.12, 1);
  b.visible = false;
  scene.add(b);
  talks.push({ b, el, where, t: -delay, secs });
}
function converse(a, b) {                                           // [where, class, line] each; b may be null
  if (a) say(a[0], a[1], a[2], 0, 3.0);                             // the reply comes as the first line fades,
  if (b) say(b[0], b[1], b[2], 2.7, 3.0);                           // so two speakers side by side don't overlap
  sound("select_001", 0.2);
}
function stepTalks(dt) {
  for (let n = talks.length - 1; n >= 0; n--) {
    const k = talks[n];
    k.t += dt;
    const at = k.t >= 0 ? k.where() : null;
    k.b.visible = !!at && (focus === "all" || focus === at.floor);
    if (at) k.b.position.set(at.x, at.y + 0.05, at.z);
    if (k.t > k.secs - 0.4) k.el.firstChild.classList.add("out");
    if (k.t > k.secs) { scene.remove(k.b); talks.splice(n, 1); }
  }
}
// Breaks in HQ (2026-12-05: "why does fock and hartree never take any breaks?"): when he has nothing to do,
// Fock or Hartree now and then gets up for a coffee at the kitchenette, a look out of the window or a sit on the
// lounge sofa, then goes back to his seat. Work calls him back at once: a message for Fock or a note to hand over,
// a search or a reply for Hartree (a list for Fock waits until he's back at his desk).
const HQ_BREAKS = [                                                 // via: how the spot is approached (hqPath)
  { key: "coffee", x: 0.4, z: 0.7, facing: Math.PI, pose: "interact-right", lift: 0, via: [{ x: 0.95, z: 0.7 }], what: "getting a coffee" },
  { key: "window", x: 0.45, z: 1.5, facing: -Math.PI / 2, pose: "idle", lift: 0, via: [{ x: 0.95, z: 1.5 }], what: "at the window" },
  { key: "sofa", x: 1.72, z: 3.31, facing: -Math.PI / 2, pose: "sit", lift: 0.12, via: [{ x: 1.3, z: 3.31 }], what: "on the sofa" },
];
const breakDue = () => wanderClock + (FAST ? rand(8, 20) : rand(240, 600));    // every 4 to 10 minutes while he's free
const breakSpot = () => {
  const taken = new Set([fockMan.onBreak, errands.get("hartree")?.onBreak, lab.breakAt?.key]);
  const free = HQ_BREAKS.filter((b) => !taken.has(b.key));
  const forced = FAST && PARAMS.get("spot") ? free.filter((b) => b.key === PARAMS.get("spot")) : free;   // test: ?wander=fast&spot=sofa
  return forced[Math.floor(Math.random() * forced.length)];
};
function breakSteps(w, who, b) {                                    // up, door to door to the spot, a while there, back
  Object.assign(w, { onBreak: b.key, breakWhat: b.what, returning: false, trail: [] });
  return [{ type: "arrive", pose: "idle", facing: w.p.rotation.y, lift: 0 }, { type: "wait", t: 0.5 }, ...walks(hqPath(w.seat, b)),
          { type: "arrive", pose: b.pose, facing: b.facing, lift: b.lift }, { type: "wait", t: FAST ? rand(6, 10) : rand(45, 100) },
          { type: "do", fn: () => goBack(w) }];
}
function goBack(w) {                                                // back the way he came, from wherever he is
  const trail = (w.trail || []).slice().reverse();
  Object.assign(w, { trail: null, returning: true, cur: null });
  w.steps = [{ type: "arrive", pose: "idle", facing: w.p.rotation.y, lift: 0 }, ...trail.map((q) => ({ type: "walk", ...q })),
             { type: "walk", ...w.seat }, { type: "arrive", pose: "sit", facing: 0, lift: 0.2 }, { type: "do", fn: w.finish }];
}
function fockBreak() {
  const b = breakSpot();
  if (!b) { fockMan.breakDue = breakDue(); return; }
  fockMan.finish = () => { Object.assign(fockMan, { onBreak: null, returning: false, breakDue: breakDue() }); fockSettle(prev); };
  fockMan.steps = breakSteps(fockMan, "fock", b);
  fockMan.cur = null;
  fockSettle(prev);
}
async function hartreeBreak() {
  const b = breakSpot();
  if (!b) { hq.hartreeBreakDue = breakDue(); return; }
  const f = byId.hq;
  const w = { steps: [], cur: null, stepClock: 0, carrying: false, done: false, y0: f.y, lift: 0.2 };
  errands.set("hartree", w);
  w.p = await person(f.group, "character-male-a", "sit", { x: HARTREE.x + 0.02, z: HARTREE.z - 0.42, y: 0.2 });
  if (hq.hartreeP) { mixers.delete(hq.hartreeP.userData.mixer); hq.live.remove(hq.hartreeP); hq.hartreeP = null; }
  Object.assign(w, { x: w.p.position.x, z: w.p.position.z });
  w.seat = { x: w.x, z: w.z };
  w.finish = () => {
    Object.assign(w, { done: true, onBreak: null });
    hq.hartreeTag.position.copy(hq.hartreeTagAt);
    if (hq.hartreeTagAtDesk) setTag(hq.hartreeTag, ...hq.hartreeTagAtDesk);       // not "on the sofa" until the next refresh
    hq.hartreeBreakDue = breakDue();
  };
  w.steps = breakSteps(w, "hartree", b);
  setTag(hq.hartreeTag, `${dot(0x9aa3b2)}Hartree · ${b.what}`, `On a short break.<br><a href="#" data-hartree-open="new">Talk to Hartree</a>`);   // until the next refresh writes it
}
function stepFock(dt) {
  if (fockMan.p) {
    if (!stepErrand(fockMan, dt) && fockMan.queue.length) fockMan.queue.shift()();       // the next walk he owes someone
    else if (!fockMan.onBreak && !fockMan.steps.length && !fockMan.cur && !fockMan.carrying && prev?.fock?.activity !== "thinking"
             && wanderClock >= (fockMan.breakDue ??= breakDue())) fockBreak();
    fockMan.tag.position.set(fockMan.x + 0.3, byId.hq.y + 1.1, fockMan.z + 0.05);
  }
  const h = errands.get("hartree");
  if (h?.p && !h.done) {
    stepErrand(h, dt);
    hq.hartreeTag.position.set(h.x + 0.3, byId.hq.y + 1.1, h.z + 0.05);
  } else if (h?.done && h.then) {                                   // back from a break with a list to bring Fock
    mixers.delete(h.p.userData.mixer);
    byId.hq.group.remove(h.p);
    errands.delete("hartree");
    h.then();
  } else if (!h && hq.hartreeP && (prev?.literature?.activity || "idle") === "idle"
             && wanderClock >= (hq.hartreeBreakDue ??= breakDue())) {
    hq.hartreeBreakDue = Infinity;                                  // set again when he's back
    hartreeBreak();
  }
}
// Fock at his table: typing while he writes a reply, sitting back otherwise; his tag; the question notes on the table.
function fockSettle(state) {
  const fk = state?.fock || {}, thinking = fk.activity === "thinking";
  if (!fockMan.p || !hq.fockGlow) return;
  if ((thinking || fockMan.queue.length) && fockMan.onBreak && !fockMan.returning) goBack(fockMan);   // work: back to his table
  if (!fockMan.steps.length && !fockMan.cur) {
    setPose(fockMan.p, thinking ? "type" : "sit");
    if (thinking) fockMan.p.userData.actions.type.timeScale = 1.3;
  }
  hq.fockGlow.visible = thinking;
  const title = (fk.threads || []).find((t) => t.slug === fk.thread)?.title;
  setTag(fockMan.tag, `${dot(thinking ? 0x7b3f6e : 0x9aa3b2)}Fock · ${fockMan.onBreak && !thinking ? fockMan.breakWhat : "thinking partner"}`, "");
  fockMan.tag.element.title = thinking ? `Thinking about: ${title || "a question"}` : "Talk a question through with Fock";
}

// ---------- live state ----------
function clearLive() {
  for (const g of [...FLOORS.filter((f) => f.live).map((f) => f.live), hq.live]) {
    g.traverse((o) => { if (o.userData.mixer) mixers.delete(o.userData.mixer); });
    for (const child of [...g.children]) g.remove(child);
  }
}
const taskNum = (id) => parseInt(id.slice(1, 4), 10) || 0;
const assigned = {};                                             // task id → researcher name
function shortName(t) { return (t.title || "").split(/[(,:]/)[0].replace(/ (SCF|band structure|chained).*$/i, "").trim(); }

let prev = null;
async function applyState(state) {
  clearLive();
  const deskOf = {}, breakers = [];
  for (const f of FLOORS.filter((x) => x.cluster)) {
    const g = f.live;
    const data = state.floors?.[f.id] || { online: false, reason: "no data", tasks: [], jobs: [] };
    if (!data.online) tag(g, "offline-" + f.id, "Offline", esc(data.reason), [4.5, 1.0, 3.2]);
    else if (data.claude?.signed_in === false)                       // researchers can't start (station.claude_auth)
      tag(g, "signin-" + f.id, "Claude signed out", `Researchers can't start. In Terminal: ssh ${esc(f.id)}, then claude auth login`, [4.5, 1.0, 3.2]);
    // A permanent team of eight per floor, one per desk. An open task goes to the researcher its
    // number maps to (or the next free one); everyone else is free and reads at their desk.
    const tasks = data.tasks || [], seat = new Array(DESKS.length).fill(null);
    for (const t of tasks.filter((t) => !closed(t))) {
      let n = taskNum(t.id) % DESKS.length;
      for (let k = 0; k < DESKS.length && seat[n]; k++) n = (n + 1) % DESKS.length;
      if (!seat[n]) seat[n] = t;
    }
    f.glows.forEach((l) => { l.visible = false; });
    await Promise.all(DESKS.map(async ([x, z], n) => {
      const who = NAMES[f.id][n], model = MODELS[(n + (f.team % 2 ? 4 : 0)) % MODELS.length], t = seat[n];
      const chair = { x: x + 0.02, z: z - 0.42, y: 0.2 };
      if (!t) {
        if (commuteFor(f, n, "desk", who, model, "sit")) return;
        const p = await person(g, model, "sit", chair);
        const past = tasks.filter((d) => d.status === "done" && taskNum(d.id) % DESKS.length === n).slice(-3).reverse();
        const tg = tag(g, "desk-" + f.id + n, `${dot(0x9aa3b2)}${who}`,
            `<b>${who}</b> · free for a new task<br>${data.online ? "reading at the desk" : "waiting for the " + esc(f.name) + " station"}` +
            (past.length ? "<br>Finished: " + past.map((d) => `<a href="/notebooks/html/tasks/${esc(d.id)}.html" target="_blank">${d.id.split("-")[0]}</a>`).join(", ") : ""),
            [x + 0.35, 1.0, z - 0.2], "person");
        adoptWalker(f, n, p, tg, true, "sit");
        return;
      }
      assigned[t.id] = who;
      deskOf[t.id] = { floor: f.id, x, z };
      let where, p = null;
      const place = t.status === "job_running" && !t.researcher_active ? "lobby" : "desk";   // only a running job means a break
      if (commuteFor(f, n, place, who, model, "type")) return;      // on the way, by lift
      if (t.researcher_active) {
        p = await person(g, model, "type", chair);
        p.userData.actions.type.timeScale = 2.2;
        f.glows[n].visible = true;                                     // screen glow while working
        where = "working at the desk";
      } else if (place === "desk") {
        p = await person(g, model, "type", chair);
        p.userData.actions.type.timeScale = 0.9;                       // slower: tidying up while waiting on you, or about to start
        where = t.status === "waiting_owner" ? "at the desk, waiting for your decision" : "at the desk, about to start";
      } else { breakers.push({ t, who, model, floor: f, key: f.id + n }); where = "on a break in the lobby"; dropWalker(f.id + n); }
      const role = t.researcher_active ? t.last_role : t.last_role || "researcher";
      const tg = tag(g, "desk-" + f.id + n, `${dot(STATUS_COLOR[t.status] ?? 0x9aa3b2)}${t.id.split("-")[0]} · ${who}`,
          `<b>${esc(shortName(t))}</b><br>${esc(role)} researcher · ${esc(stuckJob(data, t) ? "jobs ended, never checked (see the side panel)" : STATUS_TEXT[t.status] || t.status)}<br>${where}` +
          `<br><a href="/notebooks/html/tasks/${esc(t.id)}.html" target="_blank">Task notebook</a>`,
          [x + 0.35, 1.0, z - 0.2], "person");
      if (p) adoptWalker(f, n, p, tg, !t.researcher_active, "type");
    }));
    for (const d of tasks) if (!assigned[d.id]) assigned[d.id] = NAMES[f.id][taskNum(d.id) % DESKS.length];
    if (!data.online) continue;
    // SUBMITTED: approved, but the station's next check (every 3 min) hasn't had Slurm's first report yet.
    const active = data.jobs.filter((j) => ["PENDING", "RUNNING", "SUBMITTED"].includes(j.state));
    // A light per job (green running, amber queued), up to four on top of each of the three racks, inside its top
    // (racks at x 8.35 to 8.6, z 1.9 + 0.62 r and 0.4 wide). 2026-12-05: a fourth row floated beyond the racks.
    active.slice(0, 12).forEach((j, n) => {
      const c = j.state === "RUNNING" ? 0x4ade80 : 0xf5b942, rack = n % 3, slot = Math.floor(n / 3);
      box(g, [0.08, 0.04, 0.08], [8.42 + (slot % 2) * 0.11, (f.rackTop ?? 1) + 0.02, 2.0 + rack * 0.62 + Math.floor(slot / 2) * 0.2], c,
          { emissive: c, emissiveIntensity: 1.5 });
    });
    const jobLine = (j) => `${j.id} ${j.state === "SUBMITTED" ? "submitted, waiting for Slurm's first report" : j.state.toLowerCase()}` +
      (j.task ? ` · ${esc(j.task.split("-")[0])}` : "");
    tag(g, "servers-" + f.id, `Server room · ${active.length} job${active.length === 1 ? "" : "s"}`,
        active.length ? active.map(jobLine).join("<br>") : "idle", [8.8, 1.2, 2.6]);
  }
  // Researchers whose jobs are running take a break in the lobby game corner.
  await Promise.all(breakers.filter((b) => breakSlot.has(b.key)).map(async (b) => {
    const [x, z, facing, pose] = BREAK_SPOTS[breakSlot.get(b.key)];
    await person(byId.lobby.live, b.model, pose, { x, z, y: pose === "sit" ? 0.12 : 0, rot: facing, center: true });
    tag(byId.lobby.live, "break-" + b.t.id, `${b.who} · on break`,
        `<b>${b.t.id.split("-")[0]}</b> ${esc(shortName(b.t))}<br>${esc(STATUS_TEXT[b.t.status])} on ${b.floor.name}` +
        `<br><a href="/notebooks/html/tasks/${esc(b.t.id)}.html" target="_blank">Task notebook</a>`, [x, 1.15, z], "person");
  }));
  // Hartree, the literature researcher: types while he searches or replies, reads at the desk otherwise.
  const lit = state.literature || { activity: "idle", lists: [] }, latestList = (lit.lists || [])[0];
  const searching = !!lit.activity && lit.activity !== "idle", asking = (lit.lists || []).filter((l) => l.thread === "clarifying");
  const away = errands.get("hartree");
  if (away?.onBreak && !away.returning && searching) goBack(away);     // work: back to his desk
  if (away?.done && !away.then) { mixers.delete(away.p.userData.mixer); byId.hq.group.remove(away.p); errands.delete("hartree"); }   // back from Fock's table
  const hp = errands.has("hartree") ? null : await person(hq.live, "character-male-a", searching ? "type" : "sit", { x: HARTREE.x + 0.02, z: HARTREE.z - 0.42, y: 0.2 });
  hq.hartreeP = hp;
  if (searching && hp) hp.userData.actions.type.timeScale = 2.2;
  hq.hartreeGlow.visible = searching;
  for (let n = 0; n < Math.min(latestList?.count || 0, 15); n++) {              // one sheet per paper in the latest list
    const sheet = box(hq.live, [0.2, 0.008, 0.27], [HARTREE.x + 0.82, 0.39 + n * 0.012, HARTREE.z + 0.22], 0xf6f0de);
    sheet.rotation.y = ((n * 7) % 5 - 2) * 0.06;
  }
  const clip = (t, n) => esc((t || "").length > n ? t.slice(0, n) + "…" : t);
  const talk = (id) => `<br><a href="#" data-hartree-open="${esc(id || "")}">Talk to Hartree</a>`;
  const onBreak = !searching && errands.get("hartree")?.onBreak ? errands.get("hartree") : null;
  hq.hartreeTagAtDesk = [`${dot(searching ? 0x4f8ef7 : asking.length ? 0xd99a1e : 0x9aa3b2)}Hartree · ${lit.activity === "searching" ? "searching" :
         lit.activity === "reading" ? "reading" : searching ? "replying" : asking.length ? "asking you" : "literature"}`,
         lit.activity === "reading" ? `Writing his note on a library paper:<br><i>${clip(lit.title, 110)}</i>`   // hub/hartree note (2026-12-06)
         : searching ? `${lit.activity === "searching" ? "Searching for papers" : "Replying about " + esc((lit.list || "").split("-")[0])}:<br><i>${clip(lit.title || lit.prompt, 110)}</i>${talk(lit.list)}`
         : asking.length ? `Waiting for your answers on ${asking.map((l) => esc(l.id.split("-")[0])).join(", ")}:<br><i>${clip(asking[0].title || asking[0].prompt, 110)}</i>${talk(asking[0].id)}`
         : latestList ? `Latest reading list: ${latestList.html ? `<a href="${esc(latestList.html)}" target="_blank">${esc(latestList.id.split("-")[0])}</a>` : esc(latestList.id.split("-")[0])} · ${latestList.count} papers<br>${clip(latestList.title || latestList.prompt, 110)}${talk(latestList.id)}`
         : `Free.${talk("new")}`];                                       // what it says at his desk (also when a break ends)
  if (onBreak) setTag(hq.hartreeTag, `${dot(0x9aa3b2)}Hartree · ${onBreak.breakWhat}`, `On a short break.${talk("new")}`);
  else setTag(hq.hartreeTag, ...hq.hartreeTagAtDesk);
  // Fock: a walk for each new hand-over (to the lab master), each work order (to Hartree) and each list Hartree brings
  // him; notes on his table. His walks wait in a queue while he's out on another.
  const fk = state.fock || {}, fresh = (t) => t && Date.now() - Date.parse(t) < 10 * 60 * 1000;
  for (const h of fk.handovers || []) {
    const k = "h " + h.thread + h.time, r = "r " + h.thread + h.returned;
    if (!fockSeen.has(k)) { fockSeen.add(k); if (applyState.done && fresh(h.time)) fockMan.queue.push(() => fockToLabMaster(h)); }
    if (h.returned && !fockSeen.has(r)) { fockSeen.add(r); if (applyState.done && fresh(h.returned)) labToFock(h); }   // sent back
  }
  for (const o of fk.orders || []) {
    const k = "o " + o.id;
    if (!fockSeen.has(k)) { fockSeen.add(k); if (applyState.done && fresh(o.created)) fockMan.queue.push(() => fockToHartree(o)); }
  }
  for (const d of fk.deliveries || []) {
    const k = "d " + d.order;
    if (!fockSeen.has(k)) { fockSeen.add(k); if (applyState.done && fresh(d.time)) hartreeDelivery(d); }
  }
  if (fockMan.queue.length && !fockMan.steps.length && !fockMan.cur && !fockMan.onBreak) fockMan.queue.shift()();
  fockSettle(state);
  (fk.threads || []).slice(0, 6).forEach((t, n) => {                // one note per question
    const sheet = box(hq.live, [0.2, 0.008, 0.27], onFockTable(FOCK_PAPERS.notes, n * 0.012), n % 2 ? 0xeadff0 : 0xe2d2ea);
    sheet.rotation.y = ((n * 5) % 3 - 1) * 0.15;
  });
  if ((fk.deliveries || []).some((d) => fresh(d.time)) && !errands.get("hartree")?.carrying)
    for (let n = 0; n < 3; n++) box(hq.live, [0.2, 0.008, 0.27], onFockTable(FOCK_PAPERS.results, n * 0.012), 0xf6f0de);
  if ((fk.handovers || []).some((h) => ["queued", "planning"].includes(h.status)) && !fockMan.carrying)
    box(hq.live, [0.2, 0.008, 0.27], [7.35, 0.385, 1.08], 0xe6d6ee);                 // a question note waiting on his desk
  if ((fk.handovers || []).some((h) => h.status === "returned") && !lab.carrying)
    box(hq.live, [0.2, 0.008, 0.27], onFockTable(FOCK_PAPERS.back), 0xe6d6ee);   // a note he sent back
  // The binder shelf: a binder per memory page, today's suggestions as index cards in its tray, and a loose page on
  // top for each change waiting for the user.
  const mem = state.memory || {}, waitingMem = (mem.cards || 0) + (mem.pages || 0);
  if (mem.systems) binders(mem.systems);
  for (let n = 0; n < Math.min(mem.suggestions || 0, 9); n++) {
    const card = box(hq.live, [0.12, 0.004, 0.08], [SHELF.x1 - 0.16 + (n % 3 - 1) * 0.012, SHELF.h + 0.04 + n * 0.006, SHELF.z + SHELF.d / 2 + (n % 2 ? 0.01 : -0.01)], 0xfdfaf2);
    card.rotation.y = (n % 3 - 1) * 0.15;
    card.castShadow = false;
  }
  for (let n = 0; n < Math.min(waitingMem, 10); n++) {
    const sheet = box(hq.live, [0.21, 0.006, 0.27], [SHELF.x0 + 0.3, SHELF.h + 0.004 + n * 0.008, SHELF.z + SHELF.d / 2], 0xe3f4f1);
    sheet.rotation.y = (n % 3 - 1) * 0.1;
  }
  if (hq.memoryTag) setTag(hq.memoryTag, `${dot(waitingMem ? 0x127a75 : 0x9aa3b2)}Lab memory${waitingMem ? ` · ${waitingMem} card${waitingMem > 1 ? "s" : ""}` : ""}`,
    waitingMem ? "Each loose page on top is a change waiting for you. Click to open the Memory window." : "The lab's shared memory: the standards and a binder per system. Click to open it.");
  // HQ: papers, lamp, task board.
  const inbox = state.inbox || [];
  inbox.slice(0, 12).forEach((item, n) => {
    const sheet = box(hq.live, [0.2, 0.008, 0.27], [5.25, 0.39 + n * 0.012, 4.4],
                      item.kind === "approval" ? 0xffffff : item.kind === "plan" ? 0xe8f0ff : 0xfff3c4);
    sheet.rotation.y = (n % 3 - 1) * 0.12;
  });
  setTag(hq.deskTag, `Your desk${inbox.length ? ` · ${inbox.length} item${inbox.length > 1 ? "s" : ""}` : ""}`,
         inbox.length ? inbox.map((i) => esc(i.text)).join("<br>") + "<br><i>Act on them in the side panel →</i>" : "Nothing waiting on you.");
  setTag(hq.notebookTag, "Lab notebook", `A dated log of every task. <a href="/notebooks/html/lab-notebook.html" target="_blank">Open the lab notebook</a> · ` +
         `<a href="#" data-open="notebooks/lab-notebook.ipynb">open in Jupyter</a>`);
  const all = Object.values(state.floors || {}).flatMap((d) => d.tasks || []);
  all.slice(-24).forEach((t, n) => {
    box(hq.live, [0.16, 0.16, 0.01], [2.3 + (n % 12) * 0.2, 1.0 - Math.floor(n / 12) * 0.22, 0.09], STATUS_COLOR[t.status] ?? 0x9aa3b2).castShadow = false;
  });
  // Lobby: directory, screen, floor tags.
  const activeCount = (id) => (state.floors?.[id]?.tasks || []).filter((t) => isActive(state.floors[id], t)).length;
  setTag(lobbyUI.directory, "Directory", FLOORS.slice().reverse().map((f) => `${f.name}${f.cluster ? (state.floors?.[f.id]?.online ? ` · ${activeCount(f.id) || "no"} active task${activeCount(f.id) === 1 ? "" : "s"}` : " · offline") : ""}`).join("<br>"));
  const running = Object.values(state.floors || {}).flatMap((d) => d.jobs || []).filter((j) => j.state === "RUNNING").length;
  setTag(lobbyUI.screen, "Today in the lab", `${all.filter((t) => t.status === "done").length} tasks done · ${running} jobs running<br>${inbox.length} waiting on you`);
  for (const f of FLOORS.filter((x) => x.cluster)) setTag(f.tag, `${f.name} · ${activeCount(f.id) ? activeCount(f.id) + " active" : "idle"}`, esc(f.sub));
  // The lab master goes where the work is.
  const spot = labGoal(state, deskOf);
  setTag(lab.tag, "★ Lab master", esc(lab.errandText || spot.text));
  const key = `${spot.floor}:${spot.x}:${spot.z}`;
  if (!spot.onBreak) lab.breakAt = null;
  lab.spot = [spot.floor, spot.x, spot.z, spot.pose, spot.facing, !!spot.fast, spot.then || null, spot.lift ?? null];   // where he goes after an errand
  if (!applyState.done) {
    Object.assign(lab, { floor: spot.floor, x: spot.x, z: spot.z });
    car.userData.y = byId[spot.floor].y;
    car.position.y = car.userData.y - byId.hq.y;
    lab.steps = [{ type: "arrive", pose: spot.pose, facing: spot.facing, lift: spot.lift ?? null }];
  } else if (key !== lab.goalKey && !lab.errand) {
    if (spot.fast && fockMan.carrying) lab.held = [spot.floor, spot.x, spot.z, spot.pose, spot.facing, true];   // he runs once Fock leaves the note
    else { lab.held = null; planTrip(...lab.spot); }
  }
  lab.goalKey = key;
  const deskKeys = inbox.map(deskKey), seen = lab.deskSeen || new Set(deskKeys);   // what was already there stays put
  const newOnDesk = applyState.done ? deskKeys.filter((k) => !seen.has(k)) : [];
  lab.deskSeen = new Set(newOnDesk.length && labToDesk(newOnDesk.length) ? deskKeys : deskKeys.filter((k) => seen.has(k)));
  // A new notification plays its scene once (ui/cartoon.js); none for the ones already there when the office opened.
  for (const n of state.notifications || []) {
    if (notifSeen.has(n.id)) continue;
    notifSeen.add(n.id);
    if (applyState.done && Date.now() - Date.parse(n.time) < 15 * 60 * 1000) news.add(n);
  }
  if (applyState.done) playChanges(prev, state);
  prev = state;
  applyState.done = true;
  renderPanel(state, spot.text);
  showFloors();
}

function playChanges(before, now) {                                 // sounds for what just happened
  const jobs = (s) => Object.fromEntries(Object.values(s.floors || {}).flatMap((d) => d.jobs || []).map((j) => [j.id, j.state]));
  const tasks = (s) => Object.values(s.floors || {}).flatMap((d) => d.tasks || []);
  const a = jobs(before), b = jobs(now);
  if ((now.inbox || []).length > (before.inbox || []).length) { sound("drop_002", 0.6); setTimeout(() => sound("confirmation_002", 0.5), 350); }
  if (Object.keys(b).some((id) => b[id] === "RUNNING" && a[id] !== "RUNNING")) sound("click_003", 0.4);
  if (Object.keys(b).some((id) => b[id] === "COMPLETED" && a[id] !== "COMPLETED")) sound("tick_002", 0.5);
  const readyLists = (s) => new Set((s.literature?.lists || []).filter((l) => l.status === "ready").map((l) => l.id));
  const r0 = readyLists(before);
  const fresh = (now.literature?.lists || []).find((l) => l.status === "ready" && !r0.has(l.id));
  if (fresh) {
    sound("confirmation_002", 0.5);
    setTimeout(() => toast(`Hartree's reading list ${fresh.id.split("-")[0]} is ready: ${fresh.count} papers. It's under Reading lists.`, true), 300);
  }
  const litSaid = (s) => Object.fromEntries((s.literature?.lists || []).map((l) => [l.id, l.replies || 0]));
  const lit0 = litSaid(before), litNew = (now.literature?.lists || []).find((l) => lit0[l.id] !== undefined && (l.replies || 0) > lit0[l.id]);
  if (litNew && !fresh && !document.querySelector(".hk-modal")) {
    sound("confirmation_002", 0.4);
    setTimeout(() => toast(`Hartree ${litNew.thread === "clarifying" ? "has questions about" : "answered on"} ${litNew.id.split("-")[0]}: ${litNew.title || litNew.prompt.slice(0, 60)}`, true), 300);
    news.chatter("hartree", litNew.thread === "clarifying" ? `A question or two about ${litNew.id.split("-")[0]} before I search.`
      : `I answered on ${litNew.id.split("-")[0]}: ${litNew.title || litNew.prompt.slice(0, 60)}`, { list: litNew.id }, true);
  }
  const replies = (s) => Object.fromEntries((s.fock?.threads || []).map((t) => [t.slug, t.replies || 0]));
  const said = replies(before), answered = (now.fock?.threads || []).find((t) => said[t.slug] !== undefined && (t.replies || 0) > said[t.slug]);
  if (answered && !document.querySelector(".fk-modal")) {
    sound("confirmation_002", 0.4);
    setTimeout(() => toast(`Fock answered: ${answered.title}`, true), 300);
    news.chatter("fock", answered.last?.who === "Fock" ? answered.last.text : `I answered on ${answered.title}.`, { thread: answered.slug }, true);
  }
  const waitBefore = new Set(tasks(before).filter((t) => t.status === "waiting_owner" && t.report_status !== "READY").map((t) => t.id));
  if (tasks(now).some((t) => t.status === "waiting_owner" && t.report_status !== "READY" && !waitBefore.has(t.id))) sound("question_001", 0.5);
}

// ---------- side panel: your desk, with buttons ----------
const api = { token: null };
// A link dropped anywhere else shouldn't navigate the office away; Hartree's card takes drops.
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => e.preventDefault());
fetch("/api/session").then((r) => (r.ok ? r.json() : null)).then((j) => { api.token = j?.token || null; if (prev) renderPanel(prev); }).catch(() => {});
function md(text) {                                                  // just enough markdown for reports
  const lines = esc(text || "").split("\n"), out = [];
  let table = null, list = null;
  for (const line of lines) {
    if (/^\s*[-*] /.test(line)) { (list ??= []).push(`<li>${line.replace(/^\s*[-*] /, "")}</li>`); continue; }
    if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
    if (/^\s*\|/.test(line)) {
      if (/^\s*\|[\s:|-]+\|\s*$/.test(line)) continue;
      (table ??= []).push("<tr>" + line.trim().replace(/^\||\|$/g, "").split("|").map((c) => `<td>${c.trim()}</td>`).join("") + "</tr>");
      continue;
    }
    if (table) { out.push(`<table>${table.join("")}</table>`); table = null; }
    if (/^#{1,3} /.test(line)) out.push(`<h3>${line.replace(/^#+ /, "")}</h3>`);
    else if (!/^```/.test(line) && line.trim()) out.push(`<div>${line}</div>`);
  }
  if (table) out.push(`<table>${table.join("")}</table>`);
  if (list) out.push(`<ul>${list.join("")}</ul>`);
  return out.join("").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function when(iso, dateOnly = false) {                               // "2 Oct 22:49", "today 10:17"; dateOnly: "2 Oct"
  if (!iso) return "";
  const today = iso.slice(0, 10) === new Date().toLocaleDateString("en-CA");
  return (today ? "today" : `${+iso.slice(8, 10)} ${MONTHS[+iso.slice(5, 7) - 1]}`) + (dateOnly ? "" : " " + iso.slice(11, 16));
}
// Report files opened in a card's timeline, loaded on demand: URL -> text (null while loading).
const tlFiles = new Map();
const tlURL = (task, file) => `/results/${encodeURIComponent(task)}/` + file.split("/").map(encodeURIComponent).join("/");
function tlFile(task, file, load = false) {
  const url = tlURL(task, file);
  if (load && !tlFiles.has(url)) {
    tlFiles.set(url, null);
    fetch(url, { cache: "no-store" }).then((r) => (r.ok ? r.text() : "(This file isn't on the Mac yet.)"))
      .catch(() => "(The hub isn't reachable.)").then((text) => { tlFiles.set(url, text); renderPanel(prev); });
  }
  return tlFiles.get(url);
}
const openCards = new Set(), replyOpen = new Set(), drafts = {}, actioned = new Map(), dismissedNow = new Set();
// A Discuss thread's last message from the user that the lab master hasn't answered (Edit takes it back), or -1.
const STOP_MARK = "(You stopped him before he answered.)";
function unansweredAt(msgs) {
  let k = msgs.length - 1;
  while (k >= 0 && msgs[k].who === "lab master" && msgs[k].text === STOP_MARK) k--;
  return k >= 0 && isOwner(msgs[k].who) ? k : -1;
}
function toast(message, ok) {
  if (dan.on) return dan.show(message, ok);                          // Dan holds it up in the scene
  const el = document.querySelector("#panel .toast");                // with Dan off, at the top of the side panel
  if (!el) return;
  el.textContent = message;
  el.className = "toast" + (ok ? "" : " bad");
  el.style.display = "block";
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { el.style.display = "none"; }, 6000);
}
// The tasks on the desk right now, so a slide offers "Open card" only for cards that are still there.
const deskTasks = () => (prev?.inbox || []).map((i) => i.task);

// A slide's "Open card": unfold the panel and the desk section, then scroll to the card and flash it.
addEventListener("rcc-goto-card", (e) => {
  setPanel(false);
  const secs = JSON.parse(localStorage.getItem("rcc-sections") || "{}");
  if (secs.desk === false) { secs.desk = true; localStorage.setItem("rcc-sections", JSON.stringify(secs)); }
  renderPanel(prev);
  const card = document.getElementById("panel").querySelector(`.card[data-task="${CSS.escape(e.detail.task)}"]`);
  if (!card) return toast("That card isn't on your desk any more.", false);
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.style.transition = "box-shadow .3s";
  card.style.boxShadow = "0 0 0 3px #d9603b";
  setTimeout(() => { card.style.boxShadow = ""; }, 2200);
});

// An action with no button to update (the daily deck marking itself seen). Returns the hub's reply.
async function postAction(body) {
  if (!api.token) api.token = (await (await fetch("/api/session")).json()).token;
  const r = await fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json", "X-RCC-Token": api.token },
                                         body: JSON.stringify(body) });
  return r.json();
}

async function doAction(body, button) {
  let ok = false;
  button.disabled = true;
  const label = button.textContent;
  button.textContent = "Working…";
  try {
    const post = () => fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json", "X-RCC-Token": api.token }, body: JSON.stringify(body) });
    let r = await post();
    if (r.status === 403) {                                          // the hub restarted: fetch its new token and retry once
      api.token = (await (await fetch("/api/session")).json()).token;
      r = await post();
    }
    const j = await r.json();
    ok = !!j.ok;
    doAction.last = j;                                               // e.g. a new search's list, for Hartree's window
    if (j.board && prev) Object.assign(prev, { board: j.board, open_items: j.open_items });   // board edits show at once
    if (j.ok && j.open?.builder) openBuilderWindow(j.open.builder);    // Send to builder on an open item
    toast(j.message || (j.ok ? "Done." : "That didn't work."), j.ok);
    if (j.ok) {
      sound("confirmation_001", 0.5);
      if (body.action === "reply") { replyOpen.delete(body.task); delete drafts[body.task]; }
      if (["approve", "accept", "create", "set-aside", "reply", "review-send", "cancel", "keep", "retry"].includes(body.action)) actioned.set(body.task, body.action);
    }
  } catch (err) { toast("The hub isn't reachable. Quit and reopen the app.", false); }
  if (!actioned.has(body.task)) { button.disabled = false; button.textContent = label; }
  renderPanel(prev);
  setTimeout(poll, 2500);
  return ok;
}
function renderPanel(state, labText = lab.tag ? lab.tag.element.querySelector(".more")?.textContent : "") {
  const panelEl = document.getElementById("panel");
  if (panelEl.contains(document.activeElement) && typing()) { renderPanel.pending = state; return; }
  const inbox = state.inbox || [];
  for (const task of [...actioned.keys()]) if (!inbox.some((i) => i.task === task)) actioned.delete(task);
  const taskById = Object.fromEntries(Object.values(state.floors || {}).flatMap((d) => d.tasks || []).map((t) => [t.id, t]));
  const cmd = (i) => i.kind === "guard" ? `hub/rcc ${i.cluster} cancel ${i.task}` : i.kind === "plan" ? `hub/rcc ${SITE.default_cluster} new-task ${i.task}` : (["setup", "triage"].includes(i.role) && i.report_status !== "BLOCKED") ? `hub/rcc ${i.cluster} approve ${i.task}${i.submit_dir && i.submit_dir !== "." ? " " + i.submit_dir : ""}` : i.kind === "decision" ? `hub/rcc ${i.cluster} accept ${i.task}` : `hub/rcc ${i.cluster} report ${i.task}`;
  const details = (i) => {
    if (i.kind === "plan") return i.draft_text ? `<div class="details" ${openCards.has(i.task) ? "" : "hidden"}><span class="chip">DRAFT BRIEF</span>${md(i.draft_text)}` +
      `<div class="sub">Files: ${esc((i.draft_files || []).join(", "))}</div></div>` : "";
    const id = i.task, t = taskById[id];
    if (!t || !(t.report_text || t.review_text)) return "";
    return `<div class="details" ${openCards.has(id) ? "" : "hidden"}>` +
      (t.review_text ? `<span class="chip">LAB MASTER REVIEW</span>${md(t.review_text)}` : "") +
      (t.report_text ? `<span class="chip">${esc(t.report_file || "REPORT")}</span>${md(t.report_text)}` : "") + `</div>`;
  };
  const buttons = (i) => {
    if (!api.token) return `<code>${esc(cmd(i))}</code>`;
    const done = actioned.get(i.task);
    if (done) return `<div class="sub" style="margin-top:6px">✓ ${done === "approve" ? "Approved: the station is submitting it" : done === "accept" ? "Accepted: marked done" : done === "create" ? "Created: the station is starting it" : done === "set-aside" ? "Not created: the draft is set aside" : done === "review-send" ? "Corrections sent: a researcher is applying them" : done === "cancel" ? "Cancel sent: the station stops its jobs" : done === "keep" ? "Kept: your override is recorded" : done === "retry" ? "Sent again: the station starts a researcher" : "Reply sent to the researcher"}</div>`;
    const b = [];
    if (i.kind === "plan" && i.gate && i.gate_card) {                 // its system page waits in the Memory window
      const sys = (i.gate.match(/systems\/([\w.-]+)\.md/) || [])[1];
      b.push(`<div class="err">Blocked: ${sys ? `the system page ${esc(sys)} is waiting for your approval in the Memory window (card ${esc(i.gate_card)}). ` +
        `Approve it there, and Create appears here.` : `${esc(i.gate)}. A change to its system page is waiting in the Memory window (card ${esc(i.gate_card)}).`}</div>`);
      b.push(`<button class="primary" data-act="memory-card" data-card="${esc(i.gate_card)}">Review the page</button>`);
      if (i.gate_override) b.push(`<button data-act="create-override" title="Creates this one task on an unconverged system; task.json records your override">Create anyway</button>`);
    } else if (i.kind === "plan" && i.gate) {                         // an unconverged system: the user may override for this task
      const gt = i.gate_task, said = { job_running: "has jobs running", waiting_owner: "waits for you", working: "has a researcher working",
                                       queued: "is queued", new: "is starting" };
      b.push(`<div class="err">Blocked: ${esc(i.gate)}.</div>` +
        (gt ? `<div class="sub">Its convergence task, ${esc(gt.id.split("-")[0])} on ${esc(gt.cluster[0].toUpperCase() + gt.cluster.slice(1))}, ${esc(said[gt.status] || gt.status)}. ` +
              `When it's reviewed and the system page says converged, Create appears here.</div>` : ""));
      if (i.gate_override) b.push(`<button data-act="create-override" title="Creates this one task on an unconverged system; task.json records your override">Create anyway</button>`);
    } else if (i.kind === "plan") b.push(`<button class="primary" data-act="create">Create task</button>`);
    else if (i.kind === "frozen") {                                    // station.py mark_frozen (2026-12-06)
      const fz = i.frozen || {};
      b.push(`<div class="err">Looks frozen (flagged ${esc((fz.since || "").slice(5, 16).replace("T", " "))}, cluster time): ${esc(fz.why || "")}. ` +
        `Job ${esc((fz.jobs || []).join(", "))}. It holds its cores until its time limit unless stopped.</div>`);
      b.push(`<button class="primary" data-act="stop-frozen" title="scancel this job only; the station then checks what it left and starts triage, as after any failure">Stop the frozen job</button>`);
      b.push(`<button data-act="keep-frozen" title="Let it run; the station stops flagging this job">Keep running</button>`);
    }
    else if (i.kind === "guard") {                                     // a job running on a system that isn't converged
      b.push(`<div class="err">${esc(i.gate)}.</div>`);
      b.push(`<button class="primary" data-act="cancel-jobs" title="scancel its jobs; no triage follows and the task is marked cancelled">Cancel jobs</button>`);
      b.push(`<button data-act="keep-running" title="Records your override in task.json; the desk stops flagging it">Keep running</button>`);
    }
    else if (i.run_error) {                                           // the run itself failed (sign-in, turn limit)
      b.push(`<button class="primary" data-act="retry" title="Starts the same step again with what it was asked">Try again</button>`);
      b.push(`<button data-act="open-reply">Reply with new instructions</button>`);
    }
    else if (i.report_status === "BLOCKED") b.push(`<button class="primary" data-act="open-reply">Reply to researcher</button>`);
    else if (i.done) {}                                               // already closed: only its choices (and Discuss) remain
    else if (!["setup", "triage"].includes(i.role)) {                 // after an analysis nothing new is submitted
      b.push(`<button class="primary" data-act="accept">Accept results</button>`);
      b.push(`<button data-act="open-reply">Reply</button>`);
    } else if (!i.submit_dir) {                                      // the station can't tell which job script
      b.push(`<div class="err">Can't approve here: ${esc(i.submit_why || "the station named no job script")}</div>`);
      b.push(`<button class="primary" data-act="open-reply">Reply to researcher</button>`);
    } else if (i.gate) {                                               // outside the lab standards: only the user overrides
      const job = i.submit_dir === "." ? "job.sh" : `${i.submit_dir}/job.sh`;
      b.push(`<div class="err">Blocked: ${esc(i.gate)}.</div>`);
      b.push(`<button data-act="approve-override" title="Submits ${esc(job)} anyway; task.json records your override">Approve anyway: ${esc(job)}</button>`);
      b.push(`<button class="primary" data-act="open-reply">Reply</button>`);
    } else {
      const job = i.submit_dir === "." ? "job.sh" : `${i.submit_dir}/job.sh`, n = i.resources?.requested?.lines;
      b.push(`<button class="primary" data-act="approve"${n ? ` title="One sbatch per line of submit.txt; Slurm checks every line before any is submitted"` : ""}>` +
             `${i.kind === "approval" ? "Approve & submit" : "Approve as recommended:"} ${esc(job)}${n ? ` as ${n} jobs` : ""}</button>`);
      b.push(`<button data-act="open-reply">Reply</button>`);
    }
    if (i.kind !== "plan" && taskById[i.task]?.review_text && !taskById[i.task].needs_review)
      b.push(`<button data-act="review-send" title="Starts a researcher that applies only the corrections in the lab master's review">Send the lab master's corrections</button>`);
    if (i.card) b.push(`<button data-act="discuss-open">${openCards.has("disc-" + i.task) ? "Hide discussion" : "Discuss"}</button>`);
    if (i.kind === "plan" && i.draft_text) b.push(`<button data-act="read">${openCards.has(i.task) ? "Hide draft" : "Read draft"}</button>`);
    if (i.kind === "plan") b.push(`<button data-act="set-aside" title="Takes it off your desk without creating it; the draft is kept in hub/drafts/dismissed/">Don't create</button>`);
    else if (taskById[i.task]?.report_text) b.push(`<button data-act="read">${openCards.has(i.task) ? "Hide full report" : i.card ? "Full report" : "Read report"}</button>`);
    else if (i.card) b.push(`<a class="btn" href="/notebooks/html/tasks/${esc(i.task)}.html" target="_blank">Full report</a>`);
    return `<div class="actions">${b.join("")}</div>` + (replyOpen.has(i.task) ? `<div class="reply"><textarea placeholder="Instructions for the researcher: sending starts a new researcher on the cluster with them. To stop a task, use Cancel.">${esc(drafts[i.task] || "")}</textarea><div class="actions"><button class="primary" data-act="reply">Send</button><button data-act="close-reply">Cancel</button></div></div>` : "");
  };
  const act = state.lab_master || {};
  // Every section folds; the header line says enough to decide whether to open it.
  const secs = JSON.parse(localStorage.getItem("rcc-sections") || "{}");
  const section = (key, title, meta, body, open0 = false) => {
    const open = secs[key] ?? open0;
    return `<div class="sec${open ? " open" : ""}"><button class="sec-h" data-sec="${key}" data-open0="${open0 ? 1 : 0}"><span class="caret">▸</span>${title}<span class="sec-meta">${meta}</span></button>` +
           (open ? `<div class="sec-b">${body}</div>` : "") + `</div>`;
  };
  const hot = (x) => `<span class="hot">${x}</span>`;
  const clip = (x, n) => (x.length > n ? x.slice(0, n - 1).trimEnd() + "…" : x);
  // The header: the name and the time, then one row of icon buttons (their names show on hover) and Claude's usage.
  const memCount = (state.memory?.cards || 0) + (state.memory?.pages || 0), fockNew = fockUnseen(state.fock?.threads).length;
  const ico = (glyph, title, attrs, badge = "", href = "#") => `<a class="hd-ico" href="${href}"${href === "#" ? "" : ' target="_blank"'} title="${esc(title)}" ${attrs}>` +
    `${glyph}${badge ? `<span class="hd-badge">${badge}</span>` : ""}</a>`;
  let html = `<div class="toast"></div><div class="hdr"><h1>Research Control Center</h1><span class="live"></span>${usageChip(state.usage)}</div>` +
    `<div class="hd-bar">` +
    ico("💬", "Fock: talk a question through with your thinking partner" + (fockNew ? ` (${fockNew} new)` : ""), "data-fock", fockNew || "") +
    ico("🛠️", "Builder: Claude Code in the office" + (state.builder?.waiting ? ` (${state.builder.waiting} waiting for your OK)` : state.builder?.working ? ` (${state.builder.working} at work)` : ""),
        "data-builder", state.builder?.waiting || "") +
    ico("🧠", "Lab memory: the lab's shared memory, and the changes waiting for you" + (memCount ? ` (${memCount} waiting)` : ""), "data-memory", memCount || "") +
    ico("📚", "Library: the papers you keep, their PDFs and the lab master's notes", "data-library") +
    ico("🖼️", "Images: the images and PDFs you attached to messages", "data-images") +
    ico("🖥️", "Slides: the daily and weekly decks", "data-decks") +
    ico("📓", "Lab notebook: a dated log of every task, with its key results", "", "", "/notebooks/html/lab-notebook.html") +
    ico("📏", "Lab standards: the lab's settings and rules", "", "", "/notebooks/html/lab-standards.html") +
    (api.token ? ico("🪐", "Jupyter: open the lab notebook in Jupyter", 'data-open="notebooks/lab-notebook.ipynb"') : "") +
    `</div>` +
    (PARAMS.has("demo") || !api.token ? `<div class="sub">${[PARAMS.has("demo") && "demo inbox", !api.token && "buttons need ui/serve.sh"].filter(Boolean).join(" · ")}</div>` : "");
  const labBusy = ["reviewing", "planning", "discussing", "writing", "reading"].includes(act.activity);
  // Every project, finished ones last: a finished project can take a new direction (it reopens with its next task).
  const rank = { active: 0, paused: 1, done: 2 };
  const picker = (key, first, allowNew) => `<select class="proj-pick" data-pick="${key}">` +
    `<option value="">${first}</option>` + [...(state.projects || [])].sort((a, b) => (rank[a.status] ?? 1) - (rank[b.status] ?? 1)).map((p) =>
      `<option value="${esc(p.slug)}" ${drafts[key] === p.slug ? "selected" : ""}>${esc(p.title)}${p.status === "active" ? "" : ` (${esc(p.status)})`}</option>`).join("") +
    (allowNew ? `<option value="new" ${drafts[key] === "new" ? "selected" : ""}>New project</option>` : "") + `</select>`;
  // Before Approve: what the job asks for, what it should take, the planner's suggestion and any waste.
  const resHTML = (i) => {
    const r = i.resources;
    if (!r) return "";
    const warn = (r.flags || []).map((f) => `<div class="warn-text">⚠ ${esc(f)}</div>`).join("");
    if (!r.requested || !r.expected)       // no records to size it from: still show the note and any warning (stop timer)
      return r.note || warn ? `<div class="sub">${r.note ? `Resources: ${esc(r.note)}` : ""}${warn}</div>` : "";
    const h = (x) => (x == null ? "?" : x < 1 ? `${Math.round(x * 60)} min` : `${(+x).toFixed(1)} h`), q = r.requested, x = r.expected, rec = r.recommended;
    const asks = q.lines ? `${q.lines} jobs from submit.txt, ${q.ranks_min} to ${q.ranks} cores (${q.partition})${q.hours ? `, caps up to ${h(q.hours)}` : ""}` :
                 [q.partition, q.nodes > 1 ? `${q.nodes} nodes` : "", `${q.ranks} cores`, q.mem_gb ? `${Math.round(q.mem_gb)} GB` : "",
                  q.hours ? `${h(q.hours)} cap` : "", q.array ? `array of ${q.array}` : "", q.kpar > 1 || q.ncore > 1 ? `KPAR ${q.kpar}, NCORE ${q.ncore}` : ""].filter(Boolean).join(" · ");
    const same = rec && rec.ranks === q.ranks && rec.partition === q.partition;
    const n = (c) => (c >= 10 ? Math.round(c) : (+c).toFixed(1)), parts = x.parts > 1 ? ` for the longest of ${x.parts} parts` : "";
    return `<div class="sub" style="margin:6px 0;line-height:1.45"><b>Resources</b> asks ${esc(asks)}. Expected about ${h(x.hours)}${parts}, ${n(x.cost)} ${esc(r.unit)}${parts ? " in all" : ""}.` +
      (rec && !same ? ` Suggested: ${rec.ranks} cores${rec.nodes > 1 ? ` on ${rec.nodes} nodes` : ""} (KPAR ${rec.kpar}, NCORE ${rec.ncore}), about ${h(rec.hours)}${parts ? " for the longest" : ""}, ${n(rec.cost)} ${esc(r.unit)}.` : rec ? " That's the suggested size." : "") +
      warn + `</div>`;
  };
  // Why the researcher's run failed (station.run_error), and what to do about it.
  const runErr = (i) => {
    const e = i.run_error, steps = i.retry?.steps || [];
    if (!e) return "";
    const never = steps.length > 1 ? `Steps ${steps.join(" and ")} never ran.` : steps.length ? `Step ${steps[0]} never ran.` : "";
    if (e.sign_in) return `<div class="err">${never} ` + (i.signed_in === true ? `Claude is signed in on ${esc(i.cluster)} again: Try again sends what ${steps.length > 1 ? "they" : "it"} asked.` :
      `Sign in again: in Terminal, <code>ssh ${esc(i.cluster)}</code>, then <code>claude auth login</code>. Then Try again.`) + `</div>`;
    return `<div class="err">${e.text.length > 120 ? esc(e.text) + ". " : ""}${e.turns ? `It ran ${e.turns} turns. ` : ""}Try again repeats the step; check its notebook for what it left.</div>`;
  };
  const stationErr = (i) => taskById[i.task]?.station_error ? `<div class="err">Station (${esc(taskById[i.task].station_error.time.slice(11, 16))}): ${esc(taskById[i.task].station_error.detail)}</div>` : "";
  const discussHTML = (i) => {
    if (!openCards.has("disc-" + i.task)) return "";
    const msgs = (state.discussions || {})[i.task] || [];
    const typing = act.activity === "discussing" && (act.tasks || []).includes(i.task);
    const editAt = unansweredAt(msgs);                                    // Edit: your last message he hasn't answered
    return `<div class="dc-thread">` + (msgs.length ? "" : `<div class="sub">Ask why, push back, or think out loud. He answers in a few sentences.</div>`) +
      msgs.map((m, k) => `<div class="msg ${isOwner(m.who) ? "me" : "lm"}"><b>${isOwner(m.who) ? "You" : "Lab master"}</b>${md(m.text)}` +
        (k === editAt && api.token ? `<button class="dc-edit" data-act="discuss-edit" data-typing="${typing ? 1 : ""}" title="Take it back into the box to change it">Edit</button>` : "") + `</div>`).join("") +
      (typing ? `<div class="sub">He's replying… ${api.token ? `<button class="dc-edit" data-act="lab-stop" title="Stop him now">Stop</button>` : ""}</div>` : "") +
      `<div class="reply"><textarea class="disc" data-attach="task:${esc(i.task.split("-")[0])}" placeholder="Talk it through with the lab master">${esc(drafts["__disc-" + i.task] || "")}</textarea>` +
      `<div class="actions"><button class="primary" data-act="discuss-send" ${labBusy ? "disabled" : ""}>${labBusy ? "He's busy" : "Send"}</button></div></div></div>`;
  };
  // Who said what on the task, newest first, by day: one line each, a click opens the full text (reports load on demand).
  const timelineHTML = (i) => {
    const tl = i.card.timeline || [], key = "tl-" + i.task;
    if (!tl.length) return "";
    const shown = openCards.has(key + "-all") ? tl : tl.slice(0, 12);
    let h = `<div class="dc-tl"><button class="tl-h" data-act="tl"><span class="caret">${openCards.has(key) ? "▾" : "▸"}</span>Timeline · ${tl.length}` +
      `<span class="tl-last">latest ${esc(when(tl[0].time, tl[0].rough))}, ${esc(tl[0].label)}: ${esc(tl[0].head)}</span></button>`;
    let day = "";
    if (openCards.has(key)) h += `<div class="tl-list">` + shown.map((e) => {
      const open = openCards.has(`${key}-${e.id}`), file = e.file && tlFile(i.task, e.file), d = when(e.time, true);
      const head = d !== day ? `<div class="tl-d">${esc(d === "today" ? "Today" : d)}</div>` : "";
      day = d;
      return head + `<button class="tl-e ${esc(e.who.replace(" ", "-"))}${open ? " open" : ""}" data-act="tl-entry" data-tl="${esc(e.id)}"${e.file ? ` data-file="${esc(e.file)}"` : ""}` +
        ` title="${esc(e.tip || e.label)}${e.rough ? ", time not recorded" : ""}"><span class="tl-w">${e.rough ? "" : esc(e.time.slice(11, 16))}</span><b>${esc(e.label)}</b> ${esc(e.head)}</button>` +
        (open ? `<div class="details tl-x">${e.text ? md(e.text) : ""}` + (e.file ? (file == null ? `<div class="sub">Loading ${esc(e.file_label || e.file)}…</div>`
                                                                                  : `<span class="chip">${esc(e.file_label || e.file)}</span>${md(file)}`) : "") + `</div>` : "");
    }).join("") + (tl.length > shown.length ? `<div class="actions"><button data-act="tl-all">${tl.length - shown.length} older</button></div>` : "") + `</div>`;
    return h + `</div>`;
  };
  // The card: why it matters, the result, the pictures, the lab master's verdict, one-click decisions.
  const deskCard = (i) => {
    const c = i.card, t = taskById[i.task] || {}, v = c.verdict || {}, decided = c.decided || {}, reviewed = c.source === "lab master";
    const url = (f) => `/results/${encodeURIComponent(c.task)}/` + f.split("/").map(encodeURIComponent).join("/");
    let h = `<div class="card deskcard${i.demo ? " demo" : ""}" data-task="${esc(i.task)}" data-cluster="${esc(i.cluster)}">` +
      `<div class="dc-head"><b>${esc(i.task.split("-")[0])}</b> ${esc(c.title || shortName(t) || i.text)}${i.demo ? ` <span class="badge">demo</span> <a href="${location.pathname}" class="sub" style="display:inline">close the demo</a>` : ""}</div>`;
    for (const m of (c.milestones || []).slice(0, 1)) h += `<div class="dc-ms">▸ ${esc(m.title)} · ${m.done} of ${m.total} done</div>`;
    const od = reviewed && !i.demo && c.outdated;                      // things happened since he wrote it (hub/timeline.py)
    if (od) {
      const his = act.activity === "reviewing" && (act.tasks || []).includes(i.task);
      h += `<div class="dc-stale"><span><b>Out of date</b> · Written ${esc(when(od.written, !od.written.startsWith(new Date().toLocaleDateString("en-CA"))))} · ${esc(od.text)}</span>` +
        (api.token ? `<button data-act="review-again" ${his || c.again ? "disabled" : ""} title="The lab master rereads this task and rewrites the card; queued if he's busy">` +
                     `${his || c.again === "running" ? "He's reviewing it…" : c.again === "queued" ? "Queued for him" : "Review it again"}</button>` : "") + `</div>`;
    }
    if (c.why) h += `<div class="dc-why">${esc(c.why)}</div>`;
    if (c.result) h += `<div class="dc-result">${esc(c.result)}</div>`;
    const vis = [];
    if (c.figure?.file) vis.push(`<figure><img src="${esc(url(c.figure.file))}" data-zoom="${esc(url(c.figure.file))}" data-caption="${esc(c.figure.caption || "")}" alt=""><figcaption>Plot · click to enlarge</figcaption></figure>`);
    if (c.structure?.file) vis.push(`<figure><img class="struct" data-structure="${esc(url(c.structure.file))}" data-title="${esc(c.structure.caption || "Structure")}"` +
      `${c.structure.view ? ` data-view="${esc(url(c.structure.view))}"` : ""} alt=""><figcaption>Structure · rotate in 3D</figcaption></figure>`);   // view: the viewer's extras when not named like the structure
    if (vis.length) h += `<div class="dc-visuals">${vis.join("")}</div>`;
    if (!i.demo) h += runErr(i) + stationErr(i);
    h += reviewed ? `<div class="dc-verdict ${esc(v.level || "ok")}">${(v.level || "ok") === "ok" ? "✓" : "!"} ${esc(v.text || "Reviewed by the lab master.")}</div>`
                  : `<div class="dc-verdict none">${c.stale ? "New report since the lab master's review." : "Not reviewed by the lab master yet."}</div>`;
    if ((c.points || []).length) h += `<ul class="dc-points">${c.points.slice(0, 3).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
    for (const d of c.decisions || []) {
      const chosen = decided[d.id], rec = (d.options || []).find((o) => o.recommended);
      h += `<div class="dc-q">${esc(d.question)}</div>`;
      if (chosen) { h += `<div class="dc-chosen">✓ ${esc(chosen.choice)} <span class="sub" style="display:inline">· ${esc(chosen.time.slice(11, 16))}</span></div>`; continue; }
      h += reviewed && api.token
        ? `<div class="dc-opts">` + (d.options || []).map((o, n) =>
            `<button class="${o.recommended ? "primary" : ""}" data-act="decide" data-decision="${esc(d.id)}" data-option="${n}" title="${esc(o.detail || "")}">${esc(o.label)}</button>`).join("") + `</div>`
        : `<div class="dc-ro">Options: ${(d.options || []).map((o) => esc(o.label)).join(" · ")}</div>`;
      h +=
        (rec ? `<div class="dc-rec">★ ${reviewed ? "Recommended" : "Researcher suggests"}: ${esc(rec.label)}${rec.detail ? ` (${esc(rec.detail)})` : ""}</div>` : "");
    }
    if (!reviewed && api.token && !i.demo)                            // one click from here to a reviewed card with real buttons
      h += `<div class="dc-review"><span>${(c.decisions || []).length ? "These become one-click choices after his review." : "He hasn't checked this yet."}</span>` +
           `<button data-act="card-review" ${labBusy ? "disabled" : ""}>${act.activity === "reviewing" ? "He's reviewing…" : labBusy ? "He's busy" : "Ask the lab master to review"}</button></div>`;
    if ((c.handled || []).length) h += `<div class="dc-handled">Handled without you: ${c.handled.map(esc).join(" ")}</div>`;
    if (reviewed && (c.teach || []).length) {                        // check your understanding, answered in Discuss
      h += `<div class="dc-teach"><div class="dc-q">Check your understanding</div>` + c.teach.slice(0, 2).map((q, n) => {
        const k = `teach-${i.task}-${n}`, answering = openCards.has(k + "-a"), shown = openCards.has(k + "-s");
        return `<div class="tq" data-teach="${n}"><div>${esc(q.q)}</div><div class="actions">` +
          (api.token && !i.demo ? `<button data-act="teach-open" data-n="${n}">${answering ? "Cancel" : "Answer"}</button>` : "") +
          `<button data-act="teach-show" data-n="${n}">${shown ? "Hide his answer" : "Show his answer"}</button></div>` +
          (shown ? `<div class="sub">${esc(q.a)}</div>` : "") +
          (answering ? `<div class="reply"><textarea class="teach" data-n="${n}" placeholder="In your own words…">${esc(drafts["__" + k] || "")}</textarea>` +
                       `<div class="actions"><button class="primary" data-act="teach-send" data-n="${n}" ${labBusy ? "disabled" : ""}>${labBusy ? "He's busy" : "Send to the lab master"}</button></div></div>` : "") + `</div>`;
      }).join("") + `</div>`;
    }
    return h + resHTML(i) + buttons(i) + discussHTML(i) + details(i) + timelineHTML(i) + `</div>`;
  };
  const searchCard = (i) => {                                       // a search the lab master proposes; the user sends it on
    const editing = openCards.has("edit-" + i.task);
    const proj = (state.projects || []).find((p) => p.slug === i.project);
    return `<div class="card deskcard" data-task="${esc(i.task)}" data-cluster="hub"><div class="dc-head"><b>Papers?</b> ${esc(i.text.replace(/^Suggested search for /, ""))}</div>` +
      `<div class="dc-ms">▸ Suggested by the lab master${i.for_task ? " for " + esc(i.for_task.split("-")[0]) : ""}</div>` +
      `<div class="dc-result">${esc(i.request)}</div><div class="dc-why">Why: ${esc(i.why)}</div>` +
      (proj ? `<div class="sub">Project reading lists so far: ${proj.lists.length}</div>` : "") +
      (editing ? `<div class="reply"><textarea class="lit-edit">${esc(drafts["__edit-" + i.task] ?? i.request)}</textarea></div>` : "") +
      (api.token ? `<div class="actions"><button class="primary" data-act="lit-send">${editing ? "Send edited search" : "Send to Hartree"}</button>` +
                   `<button data-act="lit-edit">${editing ? "Cancel edit" : "Edit"}</button><button data-act="lit-skip">Skip</button></div>` : "") + `</div>`;
  };
  const outlineCard = (i) => {                                      // a plan's decisions, for the user to make before anything is drafted
    const o = i.outline || {};
    return `<div class="card deskcard" data-task="${esc(i.task)}" data-cluster="hub"><div class="dc-head"><b>Plan</b> ${esc(o.title || i.task)}</div>` +
      `<div class="dc-ms">▸ The lab master's outline · ${i.decisions} choice${i.decisions === 1 ? "" : "s"} for you · ${o.source === "question" ? "from a Fock note" : "from your request"}</div>` +
      (o.goal ? `<div class="dc-result">${esc(o.goal)}</div>` : "") +
      ((o.steps || []).length ? `<div class="dc-why">${esc(o.steps.slice(0, 4).join(" "))}${o.steps.length > 4 ? " …" : ""}</div>` : "") +
      (o.cost ? `<div class="sub">Cost: ${esc(o.cost)}</div>` : "") +
      (api.token ? `<div class="actions"><button class="primary" data-act="outline-open">Decide…</button><button data-act="outline-drop">Drop</button></div>` : "") + `</div>`;
  };
  const easy = inbox.filter((i) => !i.demo && i.card?.source === "lab master" && (i.card.verdict?.level || "ok") === "ok" && i.card.primary === "accept" &&
                                   i.kind === "decision" && !(i.card.decisions || []).some((d) => !(i.card.decided || {})[d.id]));
  const notifs = (state.notifications || []).filter((n) => !dismissedNow.has(n.id));
  if (notifs.length) html += section("notifs", "Notifications", hot(`${notifs.length} new`),
    `<div class="card notifs">` + notifs.slice(0, 12).map((n) =>
      `<div class="nf" data-notif="${esc(n.id)}"><div class="nf-t"><b>${esc(n.title)}</b> <span class="sub" style="display:inline">${esc(n.time.slice(5, 16).replace("T", " "))}</span><div>${esc(n.text)}</div></div>` +
      (api.token ? `<button class="x" data-dismiss-notif="${esc(n.id)}" title="Dismiss">×</button>` : "") + `</div>`).join("") +
    (notifs.length > 12 ? `<div class="sub">${notifs.length - 12} more</div>` : "") +
    (api.token ? `<div class="actions"><button data-dismiss-notif="all">Dismiss all</button></div>` : "") + `</div>`, true);
  html += section("desk", "On your desk", inbox.length ? hot(`${inbox.length} waiting`) : "clear",
    (easy.length > 1 && api.token ? `<div class="actions" style="margin:0 0 8px"><button class="primary" data-accept-all="${esc(easy.map((i) => i.task + "|" + i.cluster).join(","))}">Accept all ${easy.length} checked results</button></div>` : "") +
    (inbox.length ? inbox.map((i) => i.kind === "search" ? searchCard(i) : i.kind === "outline" ? outlineCard(i) : i.card ? deskCard(i) :
    `<div class="card" data-task="${esc(i.task)}" data-cluster="${esc(i.cluster)}"><b>${esc(i.kind === "plan" ? `${i.project_code || "LAB"} draft` : i.task.split("-")[0])}</b> ${esc(i.text.replace(i.task, "").replace(/^\s*[-:]?\s*/, "") || i.text)}` +
    runErr(i) + stationErr(i) + resHTML(i) + `${buttons(i)}${details(i)}</div>`).join("")
    : `<div class="empty">Nothing waiting on you.</div>`), true);
  const bctx = { esc, md, api, openCards, drafts, doAction, post: fockPost, toast, STATUS_COLOR, STATUS_TEXT, hex, rerender: () => renderPanel(prev),
                 flush: () => { if (renderPanel.pending) { const s = renderPanel.pending; renderPanel.pending = null; setTimeout(() => renderPanel(s), 200); } } };
  html += section("board", "My board", boardMeta(state), boardHTML(state, bctx), true);
  html += section("projects", "Projects", projectsMeta(state), projectsHTML(state, bctx), true);

  // Lab master: status, a folded "ask" box, and his latest plan and review (read, reply or dismiss).
  const busy = labBusy;
  const waiting = act.activity !== "reviewing" ? (act.needs_review || []).length : 0;
  const dismissed = JSON.parse(localStorage.getItem("rcc-notes-dismissed") || "{}");
  const hidden = ["last_plan", "last_review"].filter((k) => act[k] && dismissed[k] === (act[k + "_time"] || ""));
  const readNotes = JSON.parse(localStorage.getItem("rcc-notes-read") || "{}");
  const note = (key, label) => {
    if (!act[key] || (hidden.includes(key) && !openCards.has("notes-all"))) return "";
    const stamp = act[key + "_time"] || "", fresh = readNotes[key] !== stamp;
    if (fresh && !openCards.has(key + "-seen")) {                   // a new answer opens by itself, unless it's an outline
      if (!(key === "last_plan" && act.last_plan_outline)) openCards.add(key);   // (its decisions are a Plan card on the desk)
      openCards.add(key + "-seen");
    }
    const open = openCards.has(key), replying = openCards.has(key + "-reply");
    const asked = key === "last_plan" && act.last_request;
    return `<div class="note" data-note="${key}" data-stamp="${esc(stamp)}"><b>${asked ? "His answer to" : label}</b>` +
      (fresh ? ` <span class="badge">new</span>` : "") + ` <span class="sub" style="display:inline">${esc(stamp.slice(5))}</span>` +
      (asked ? `<div class="sub">“${esc(clip(act.last_request, 120))}”</div>` : "") +
      `<div class="actions"><button data-toggle="${key}">${open ? "Hide" : "Read"}</button>` +
      (api.token ? `<button data-toggle="${key}-reply">Reply</button><button data-dismiss>Dismiss</button>` : "") + `</div>` +
      (open ? `<div class="details">${md(act[key])}</div>` : "") +
      (replying ? `<div class="reply"><textarea data-attach="lab" placeholder="Answer, correct or decide. He reads it together with this ${label.toLowerCase()}.">${esc(drafts["__" + key] || "")}</textarea>` +
                  `<div class="actions"><button class="primary" data-note-send>${busy ? "Queue for when he's free" : "Send"}</button></div></div>` : "") + `</div>`;
  };
  const notes = note("last_plan", "Latest plan") + note("last_review", "Latest review");
  // Auto-review (hub/actions.py): he reviews new reports on his own while the app is open; the user turns it on or off.
  const ar = act.auto_review, auto = !!(ar && act.activity === "reviewing" && ar.last?.auto &&
    Math.abs(Date.parse(ar.last.time) - Date.parse(act.since || "")) < 120000);
  const arText = !ar ? "" : !ar.on ? "Auto-review: off. He reviews only when you ask." :
    "Auto-review: on" + (ar.count ? ` (${ar.count} of ${ar.cap} today)` : "") + ". " +
    (ar.capped ? "Paused until tomorrow." : `He reviews new reports himself, ${ar.delay_min} min after the last one arrives, while this app is open.` +
     (ar.waiting?.length && ar.due && !auto ? ` Next: ${busy ? "when he's free" : "about " + esc(ar.due.slice(11, 16))}.` : ""));
  const arButton = ar && api.token ? `<button data-auto-review="${ar.on ? "off" : "on"}">${ar.on ? "Turn auto-review off" : "Turn auto-review on"}</button>` : "";
  // Waiting for him (2026-12-06: "how do i see what is waiting on labmaster and from who?"): hub/ui_state.py
  // lab_queue, in the order he takes it. Reports he's reviewing right now aren't waiting any more.
  const queue = (act.queue || []).filter((q) => !(q.kind === "review" && act.activity === "reviewing" && (act.tasks || []).includes(q.task)));
  const now = new Date(), today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const sinceAt = (t) => (t.slice(0, 10) === today ? t.slice(11, 16) : `${t.slice(5, 10)} ${t.slice(11, 16)}`);
  const queueHTML = !queue.length ? `<div class="lab-queue sub">Nothing is waiting for him.</div>` :
    `<div class="lab-queue"><div class="sub">Waiting for him, in the order he takes it:</div><ol>` + queue.map((q) =>
      `<li><b>${esc(q.from)}</b>: ${esc(clip(q.what, 110))}` + (q.since ? ` <span class="when">since ${esc(sinceAt(q.since))}</span>` : "") +
      (q.later ? ` <span class="when">(once the researcher finishes)</span>` : "") + `</li>`).join("") + `</ol></div>`;
  let labBody = `<div class="card lab">${esc(labText)}` + queueHTML +
      (arText ? `<div class="sub auto-review">${arText}</div>` : "") +
      ((waiting && api.token) || arButton ? `<div class="actions">${waiting && api.token ? `<button class="primary" data-review>Ask him to review</button>` : ""}${arButton}</div>` : "") +
      (busy && api.token ? `<div class="actions"><button data-lab-stop title="End his current run now; what he finished stays">Stop him</button></div>` : "") + `</div>`;
  if (api.token && openCards.has("ask")) labBody += `<div class="card ask">${picker("__askproj", "Project: let him decide", true)}<div class="reply" style="margin-top:6px"><textarea data-attach="lab" placeholder="A calculation or question. He drafts tasks for your desk; nothing runs until you approve.">${esc(drafts.__ask || "")}</textarea>` +
      `<div class="actions"><button class="primary" data-ask>${busy ? "Queue for when he's free" : "Send"}</button><button data-toggle="ask">Cancel</button></div></div></div>`;
  else if (api.token) labBody += `<div class="actions" style="margin:0 0 7px"><button data-toggle="ask">Ask the lab master…</button>` +
      (hidden.length ? `<button data-toggle="notes-all">${openCards.has("notes-all") ? "Hide old notes" : "Old notes"}</button>` : "") +
      ((act.history || []).length ? `<button data-toggle="lab-history">${openCards.has("lab-history") ? "Hide history" : "History"}</button>` : "") + `</div>`;
  if (openCards.has("lab-history")) labBody += `<div class="card">` + (act.history || []).map((h, n) =>
      `<div class="note"><b>${h.kind === "review" ? (h.auto ? "Review (auto)" : "Review") : "Plan"}</b> <span class="sub" style="display:inline">${esc(h.time.slice(5))}</span>` +
      `<div class="actions"><button data-toggle="hist-${n}">${openCards.has("hist-" + n) ? "Hide" : "Read"}</button></div>` +
      (openCards.has("hist-" + n) ? `<div class="details">${md(h.text)}</div>` : "") + `</div>`).join("") + `</div>`;
  if (notes) labBody += `<div class="card">${notes}</div>`;
  html += section("lab", "Lab master", (busy ? esc(act.activity) + (auto ? " on his own" : "") : "idle") + (queue.length ? " · " + hot(`${queue.length} waiting`) : ""), labBody, true);
  html += section("items", "Lab master's open items", itemsMeta(state), itemsHTML(state, bctx));

  // Hartree: folded ask box, the newest reading lists (each opens its thread in his window), his note on the latest one.
  const lit = state.literature || {}, lists = lit.lists || [], litBusy = !!lit.activity && lit.activity !== "idle";
  const litAsking = lists.filter((l) => l.thread === "clarifying").length;
  const LIT_STATUS = { replying: "Hartree is writing", searching: "searching…", queued: "waiting for Hartree", clarifying: "Hartree asked you" };
  const seen = new Set(JSON.parse(localStorage.getItem("rcc-lit-seen") || "[]"));
  const fresh = lists.filter((l) => l.status === "ready" && !seen.has(l.id)).length;
  let litBody = "";
  if (api.token && openCards.has("lit-ask")) litBody += `<div class="card lit-ask">${picker("__litproj", "No project", false)}<small style="margin:6px 0 6px">Paste or drop links to papers you like. Hartree checks each paper exists and says why it fits; he doesn't summarize.</small>` +
      `<div class="reply" style="margin-top:0"><textarea data-attach="hartree:new" placeholder="e.g. Experimental band gaps of zinc oxide; benchmarks of hybrid functionals against GW">${esc(drafts.__lit || "")}</textarea>` +
      `<div class="actions"><button class="primary" data-lit title="Hartree asks a question or two first">Send</button>` +
      `<button data-lit-now title="No questions: he searches at once and lists what he assumed">Search now</button><button data-toggle="lit-ask">Cancel</button></div></div></div>`;
  else if (api.token) litBody += `<div class="actions" style="margin:0 0 7px"><button data-toggle="lit-ask">Ask Hartree for papers…</button>` +
      `<button data-hartree-open="">Talk to Hartree</button></div>`;
  const allLists = openCards.has("lit-all"), shownLists = allLists ? lists : lists.slice(0, 4);
  const newest = lists.find((l) => l.status === "ready" && l.reply);
  litBody += `<div class="card">` + (shownLists.length ? shownLists.map((l) => `<div class="lit">${l.html ? `<a href="${esc(l.html)}" target="_blank" data-list="${esc(l.id)}"><b>${esc(l.id.split("-")[0])}</b></a>` : `<b>${esc(l.id.split("-")[0])}</b>`} ` +
        `<a href="#" data-hartree-open="${esc(l.id)}" title="Talk to Hartree about this list: ${esc(l.prompt)}" style="color:inherit;text-decoration:none">${esc(clip(l.title || l.prompt, 70))}</a>` +
        `${l.status === "ready" && !seen.has(l.id) ? ` <span class="badge">new</span>` : ""}` +
        `<span class="sub">${LIT_STATUS[l.thread] || (l.status === "ready" ? `${l.count} papers${l.rev > 1 ? ` · rev ${l.rev}` : ""} · ${esc((l.created || "").slice(5, 10))}` : "searching…")}</span></div>`).join("")
        : `<div class="empty">No reading lists yet.</div>`) +
      `<div class="actions">${lists.length > 4 ? `<button data-toggle="lit-all">${allLists ? "Fewer" : `All ${lists.length} lists`}</button>` : ""}` +
      (newest ? `<button data-toggle="lit-note">${openCards.has("lit-note") ? "Hide note" : `Note on ${esc(newest.id.split("-")[0])}`}</button>` : "") + `</div>` +
      (newest && openCards.has("lit-note") ? `<div class="details">${md(newest.reply)}</div>` : "") + `</div>`;
  html += section("lit", "Hartree · literature", (litBusy ? (lit.activity === "searching" ? "searching…" : lit.activity === "reading" ? "reading a paper…" : "replying…") : `${lists.length} list${lists.length === 1 ? "" : "s"}`) +
    (litAsking ? " · " + hot("asking you") : "") + (fresh ? " · " + hot(`${fresh} new`) : ""), litBody);

  // Clusters: unfinished tasks first, finished ones behind a toggle.
  for (const f of FLOORS.slice().reverse().filter((x) => x.cluster)) {
    const d = state.floors?.[f.id];
    const tasks = (d?.tasks || []).slice().reverse();
    const live = tasks.filter((t) => !closed(t)), done = tasks.filter(closed);
    const active = tasks.filter((t) => isActive(d, t)).length;
    // A task whose jobs ended but which still says "job on the cluster": the station's check broke or never ran
    // (2026-10-20). Say so, with its error, and offer Recheck (hub/rcc recheck).
    const stuck = (t) => (stuckJob(d, t) ? `<span class="err">Its jobs have ended but the station never checked them${(t.check_error || t.station_error)?.detail ? `: ${esc(clip((t.check_error || t.station_error).detail, 90))}` : ""}.</span>` +
      (api.token ? ` <button class="mini" data-recheck="${esc(t.id)}" data-cluster="${f.id}" title="The station checks its last jobs again and routes the task (hub/rcc ${f.id} recheck)">Recheck</button>` : "") : "");
    const row = (t) => `<div class="row" data-floor="${f.id}"><span class="dot" style="background:${hex(stuckJob(d, t) ? 0xd99a1e : STATUS_COLOR[t.status] ?? 0x9aa3b2)}"></span>
        <span><b>${t.id.split("-")[0]}</b> ${esc(shortName(t))}<span class="sub">${esc(assigned[t.id] || "")} · ${esc(t.researcher_active ? t.last_role + " researcher working" : stuckJob(d, t) ? "job check failed" : STATUS_TEXT[t.status] || t.status)} · <a href="/notebooks/html/tasks/${esc(t.id)}.html" target="_blank" onclick="event.stopPropagation()">notebook</a></span>${stuck(t)}</span></div>`;
    const showDone = openCards.has("done-" + f.id);
    const body = (live.map(row).join("") || `<div class="empty">Nothing in progress.</div>`) +
      (done.length ? `<div class="actions"><button data-toggle="done-${f.id}">${showDone ? "Hide finished" : `${done.length} finished`}</button></div>` + (showDone ? done.map(row).join("") : "") : "");
    // Say what the work is doing; mention the station (the job watcher) only when it's a problem.
    const trouble = !d?.online ? hot(esc(clip(d?.reason || "offline", 30))) + " · " : d.slow ? hot(esc(d.slow)) + " · " :
      !d.station?.running ? hot("station stopped") + " · " : d.claude?.signed_in === false ? hot("Claude signed out") + " · " : "";
    const meta = trouble + (active ? `${active} active` : "idle") + ` · ${tasks.length} task${tasks.length === 1 ? "" : "s"}`;
    html += section(f.id, f.name, meta, body);
  }
  html += `<div class="settings">${settingsRow()}</div>`;
  const msg = panelEl.querySelector(".toast");     // keep a message that's showing; the redraw would wipe it
  panelEl.innerHTML = html;
  if (msg) panelEl.querySelector(".toast").replaceWith(msg);
  liveStatus(state.generated);
  wireBoard(panelEl, bctx);
  wireProjects(panelEl, bctx);
  refreshOpenProject(state);
  panelEl.querySelectorAll("select.proj-pick").forEach((sel) => { sel.onchange = () => { drafts[sel.dataset.pick] = sel.value; }; });
  updatePanelToggle(inbox.length);
  panelEl.querySelectorAll(".row").forEach((r) => { r.onclick = () => frame(r.dataset.floor); });
  panelEl.querySelectorAll("button[data-recheck]").forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); doAction({ action: "recheck", task: b.dataset.recheck, cluster: b.dataset.cluster }, b); };
  });
  panelEl.querySelectorAll(".card[data-task] button").forEach((btn) => {
    const card = btn.closest(".card"), task = card.dataset.task, cluster = card.dataset.cluster;
    btn.onclick = (e) => {
      e.stopPropagation();
      const what = btn.dataset.act;
      if (what === "read") { openCards.has(task) ? openCards.delete(task) : openCards.add(task); renderPanel(prev); }
      else if (what === "memory-card") openMemoryWindow(btn.dataset.card);
      else if (what === "open-reply") { replyOpen.add(task); renderPanel(prev); card.querySelector("textarea")?.focus(); }
      else if (what === "close-reply") { replyOpen.delete(task); renderPanel(prev); }
      else if (what === "reply") doAction({ action: "reply", task, cluster, text: card.querySelector("textarea").value }, btn);
      else if (what === "retry") doAction({ action: "retry", task, cluster }, btn);
      else if (what === "approve" || what === "accept") doAction({ action: what, task, cluster }, btn);
      else if (what === "create") doAction({ action: "create", task, cluster }, btn);
      else if (what === "create-override") doAction({ action: "create", task, cluster, override: true }, btn);
      else if (what === "set-aside") doAction({ action: "set-aside", task, cluster }, btn);
      else if (what === "approve-override") doAction({ action: "approve", task, cluster, override: true }, btn);
      else if (what === "cancel-jobs") doAction({ action: "cancel", task, cluster }, btn);
      else if (what === "keep-running") doAction({ action: "keep", task, cluster }, btn);
      else if (what === "stop-frozen" || what === "keep-frozen") doAction({ action: what, task, cluster }, btn);
      else if (what === "review-send") doAction({ action: "review-send", task, cluster }, btn);
      else if (card.classList.contains("demo") && ["decide", "discuss-send", "approve", "accept", "reply"].includes(what)) toast("Demo card: its buttons are switched off.", false);
      else if (what === "lit-edit") { const k = "edit-" + task; openCards.has(k) ? openCards.delete(k) : openCards.add(k); renderPanel(prev); }
      else if (what === "lit-skip") doAction({ action: "lit-skip", task, cluster }, btn);
      else if (what === "outline-open") openOutline(task, { post: fockPost, onChange: () => { if (prev) renderPanel(prev); setTimeout(poll, 1500); } });
      else if (what === "outline-drop") { if (armedDrop.has(task)) doAction({ action: "outline-drop", task }, btn); else { armedDrop.add(task); btn.textContent = "Click again to drop"; setTimeout(() => armedDrop.delete(task), 4000); } }
      else if (what === "lit-send") {
        const ed = card.querySelector("textarea.lit-edit");
        doAction({ action: "lit-send", task, cluster, ...(ed ? { text: ed.value } : {}) }, btn);
      }
      else if (what === "teach-open" || what === "teach-show") {
        const k = `teach-${task}-${btn.dataset.n}-${what === "teach-open" ? "a" : "s"}`;
        openCards.has(k) ? openCards.delete(k) : openCards.add(k); renderPanel(prev);
      }
      else if (what === "teach-send") {
        const n = +btn.dataset.n, q = (inbox.find((x) => x.task === task)?.card?.teach || [])[n];
        const text = card.querySelector(`textarea.teach[data-n="${n}"]`)?.value || "";
        doAction({ action: "discuss", task, cluster, text, teach: q }, btn).then((ok) => {
          if (ok) { delete drafts[`__teach-${task}-${n}`]; openCards.delete(`teach-${task}-${n}-a`); openCards.add("disc-" + task); renderPanel(prev); }
        });
      }
      else if (what === "card-review") doAction({ action: "review" }, btn);
      else if (what === "review-again") doAction({ action: "review-card", task, cluster }, btn);
      else if (what === "tl" || what === "tl-all" || what === "tl-entry") {   // the timeline, an entry, older entries
        const k = "tl-" + task + (what === "tl-all" ? "-all" : what === "tl-entry" ? "-" + btn.dataset.tl : "");
        if (openCards.has(k)) { openCards.delete(k); if (btn.dataset.file) tlFiles.delete(tlURL(task, btn.dataset.file)); }
        else { openCards.add(k); if (btn.dataset.file) tlFile(task, btn.dataset.file, true); }
        renderPanel(prev);
      }
      else if (what === "decide") doAction({ action: "decide", task, cluster, decision: btn.dataset.decision, option: +btn.dataset.option }, btn);
      else if (what === "discuss-open") { const k = "disc-" + task; openCards.has(k) ? openCards.delete(k) : openCards.add(k); renderPanel(prev); }
      else if (what === "discuss-send") {
        const text = card.querySelector("textarea.disc")?.value || "";
        doAction({ action: "discuss", task, cluster, text }, btn).then((ok) => { if (ok) { delete drafts["__disc-" + task]; renderPanel(prev); } });
      }
      else if (what === "lab-stop") fockPost({ action: "lab-stop" }).then((j) => { toast(j?.message || "The hub isn't reachable.", !!j?.ok); setTimeout(poll, 1500); });
      else if (what === "discuss-edit") {                                 // the message comes back into the box
        if (btn.dataset.typing && !armed(btn, "Click again: stops him")) return;
        btn.disabled = true;
        fockPost({ action: "discuss-edit", task }).then((j) => {
          toast(j?.message || "The hub isn't reachable.", !!j?.ok);
          if (j?.ok && typeof j.taken === "string") {
            const rest = (drafts["__disc-" + task] || "").trim();
            drafts["__disc-" + task] = j.taken + (rest ? "\n\n" + rest : "");
          }
          setTimeout(poll, 1500);
          if (prev) renderPanel(prev);
        });
      }
    };
  });
  panelEl.querySelectorAll(".card[data-task] textarea").forEach((ta) => {
    const task = ta.closest(".card").dataset.task;
    ta.oninput = ta.classList.contains("disc") ? () => { drafts["__disc-" + task] = ta.value; }
      : ta.classList.contains("teach") ? () => { drafts[`__teach-${task}-${ta.dataset.n}`] = ta.value; }
      : ta.classList.contains("lit-edit") ? () => { drafts["__edit-" + task] = ta.value; } : () => { drafts[task] = ta.value; };
    ta.onblur = () => { if (renderPanel.pending) { const s = renderPanel.pending; renderPanel.pending = null; setTimeout(() => renderPanel(s), 200); } };
  });
  panelEl.querySelectorAll("[data-sec]").forEach((b) => {
    b.onclick = () => {
      const s = JSON.parse(localStorage.getItem("rcc-sections") || "{}"), k = b.dataset.sec;
      s[k] = !(s[k] ?? b.dataset.open0 === "1");
      localStorage.setItem("rcc-sections", JSON.stringify(s));
      renderPanel(prev);
    };
  });
  panelEl.querySelectorAll(".note").forEach((n) => {
    const key = n.dataset.note, ta = n.querySelector("textarea");
    n.querySelector(`button[data-toggle="${key}"]`)?.addEventListener("click", () => {
      const r = JSON.parse(localStorage.getItem("rcc-notes-read") || "{}");
      r[key] = n.dataset.stamp;
      localStorage.setItem("rcc-notes-read", JSON.stringify(r));
    });
    n.querySelector("[data-dismiss]")?.addEventListener("click", () => {
      const d = JSON.parse(localStorage.getItem("rcc-notes-dismissed") || "{}");
      d[key] = n.dataset.stamp;
      localStorage.setItem("rcc-notes-dismissed", JSON.stringify(d));
      openCards.delete(key); openCards.delete(key + "-reply");
      renderPanel(prev);
    });
    if (ta) { ta.oninput = () => { drafts["__" + key] = ta.value; }; ta.onblur = bctx.flush; }
    n.querySelector("[data-note-send]")?.addEventListener("click", async (e) => {
      if (await doAction({ action: "request", about: key, text: ta.value }, e.target)) {
        delete drafts["__" + key]; openCards.delete(key + "-reply"); renderPanel(prev);
      }
    });
  });
  panelEl.querySelector("button[data-review]")?.addEventListener("click", (e) => doAction({ action: "review" }, e.target));
  panelEl.querySelector("button[data-lab-stop]")?.addEventListener("click", (e) => {           // Stop, any run of his
    if (!armed(e.target, "Click again to stop him")) return;
    e.target.disabled = true;
    fockPost({ action: "lab-stop" }).then((j) => { toast(j?.message || "The hub isn't reachable.", !!j?.ok); setTimeout(poll, 1500); });
  });
  panelEl.querySelector("button[data-auto-review]")?.addEventListener("click", (e) =>
    doAction({ action: "auto-review-switch", on: e.target.dataset.autoReview === "on" }, e.target));
  panelEl.querySelectorAll("button[data-dismiss-notif]").forEach((b) => {
    b.onclick = async () => {
      const id = b.dataset.dismissNotif;
      if (await doAction({ action: "notif-dismiss", id }, b)) {
        (id === "all" ? (state.notifications || []).map((n) => n.id) : [id]).forEach((x) => dismissedNow.add(x));
        renderPanel(prev);
      }
    };
  });
  panelEl.querySelector("button[data-accept-all]")?.addEventListener("click", async (e) => {
    for (const pair of e.target.dataset.acceptAll.split(",")) {
      const [task, cluster] = pair.split("|");
      await doAction({ action: "accept", task, cluster }, e.target);
    }
  });
  panelEl.querySelectorAll("img[data-zoom]").forEach((img) => { img.onclick = () => lightbox(img.dataset.zoom, img.dataset.caption); });
  const structs = panelEl.querySelectorAll("img[data-structure]");
  if (structs.length) import("./structure.js?v=20261019a").then((m) => structs.forEach((img) => {
    m.structureThumb(img.dataset.structure).then((src) => { img.src = src; }).catch(() => { img.classList.add("failed"); });
    img.onclick = () => m.openStructure({ title: img.dataset.title, url: img.dataset.structure, view: img.dataset.view || null });
  })).catch(() => structs.forEach((img) => img.classList.add("failed")));
  panelEl.querySelector("[data-decks]")?.addEventListener("click", (e) => { e.preventDefault(); openDeckPicker(prev, { post: postAction, desk: deskTasks }); });
  panelEl.querySelector("[data-library]")?.addEventListener("click", (e) => { e.preventDefault(); openLibrary(() => prev, { post: postAction, token: () => api.token }); });
  panelEl.querySelector("[data-usage]")?.addEventListener("click", (e) => { e.preventDefault(); openUsage(() => prev, { post: fockPost }); });
  panelEl.querySelector("[data-images]")?.addEventListener("click", (e) => { e.preventDefault(); openGallery({ post: fockPost,
    openAgent: (o) => (o.fock ? openFockWindow(o.fock) : o.hartree ? openHartreeWindow(o.hartree) : null) }); });
  panelEl.querySelector("[data-fock]")?.addEventListener("click", (e) => { e.preventDefault(); openFockWindow(); });
  panelEl.querySelector("[data-builder]")?.addEventListener("click", (e) => { e.preventDefault(); openBuilderWindow(); });
  panelEl.querySelectorAll("[data-builder-open]").forEach((b) => { b.onclick = (e) => { e.stopPropagation(); openBuilderWindow(b.dataset.builderOpen); }; });
  panelEl.querySelector("[data-memory]")?.addEventListener("click", (e) => { e.preventDefault(); openMemoryWindow(); });
  panelEl.querySelectorAll("[data-open]").forEach((b) => { b.onclick = (e) => { e.preventDefault(); doAction({ action: "open", file: b.dataset.open }, b); }; });
  panelEl.querySelectorAll("button[data-toggle]").forEach((b) => {
    b.onclick = () => { const k = b.dataset.toggle; openCards.has(k) ? openCards.delete(k) : openCards.add(k); renderPanel(prev); };
  });
  panelEl.querySelectorAll("a[data-list]").forEach((a) => {
    a.addEventListener("click", () => {
      const s = new Set(JSON.parse(localStorage.getItem("rcc-lit-seen") || "[]"));
      s.add(a.dataset.list);
      localStorage.setItem("rcc-lit-seen", JSON.stringify([...s]));
      setTimeout(() => renderPanel(prev), 50);
    });
  });
  const litAsk = panelEl.querySelector(".card.lit-ask");
  if (litAsk) {
    const ta = litAsk.querySelector("textarea");
    ta.oninput = () => { drafts.__lit = ta.value; };
    ta.onblur = () => { if (renderPanel.pending) { const s = renderPanel.pending; renderPanel.pending = null; setTimeout(() => renderPanel(s), 200); } };
    // Links dragged in from Safari (or anywhere) land in the box, one per line.
    litAsk.ondragover = (e) => { e.preventDefault(); litAsk.classList.add("drop"); };
    litAsk.ondragleave = () => litAsk.classList.remove("drop");
    litAsk.ondrop = (e) => {
      e.preventDefault();
      litAsk.classList.remove("drop");
      const got = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "";
      const links = got.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
      if (!links.length) return;
      ta.value = (ta.value.trim() ? ta.value.replace(/\s*$/, "\n") : "") + links.join("\n") + "\n";
      drafts.__lit = ta.value;
      ta.focus();
    };
    const litSend = async (e, ask) => {                             // a new list and its thread; his window opens on it
      if (await doAction({ action: "literature", ask, text: ta.value, project: drafts.__litproj || "" }, e.target)) {
        delete drafts.__lit; delete drafts.__litproj; openCards.delete("lit-ask"); renderPanel(prev);
        openHartreeWindow(doAction.last?.thread?.id);
      }
    };
    litAsk.querySelector("button[data-lit]").onclick = (e) => litSend(e, true);
    litAsk.querySelector("button[data-lit-now]").onclick = (e) => litSend(e, false);
  }
  const ask = panelEl.querySelector(".card.ask");
  if (ask) {
    const ta = ask.querySelector("textarea");
    ta.oninput = () => { drafts.__ask = ta.value; };
    ask.querySelector("button[data-ask]").onclick = async (e) => {
      if (await doAction({ action: "request", text: ta.value, project: drafts.__askproj || "" }, e.target)) { delete drafts.__ask; delete drafts.__askproj; openCards.delete("ask"); renderPanel(prev); }
    };
  }
}

// What a scene's tag or bubble opens (ui/cartoon.js): a task's card on the desk (else its notebook), a reading list,
// Fock's thread, the lab master's latest plan or review, or a section of the panel.
function openLink(link) {
  if (!link) return;
  if (link.memory) return openMemoryWindow();
  if (link.thread) return openFockWindow(link.thread);
  if (link.list) return openHartreeWindow(link.list);
  if (link.task) {
    const item = (prev?.inbox || []).find((i) => i.task.startsWith(link.task));
    if (item) return dispatchEvent(new CustomEvent("rcc-goto-card", { detail: { task: item.task } }));
    const t = Object.values(prev?.floors || {}).flatMap((d) => d.tasks || []).find((x) => x.id.startsWith(link.task));
    if (t) Object.assign(document.createElement("a"), { href: `/notebooks/html/tasks/${encodeURIComponent(t.id)}.html`, target: "_blank" }).click();
    return;
  }
  const sec = link.lab ? "lab" : link.section;
  if (!sec) return;
  setPanel(false);
  const secs = JSON.parse(localStorage.getItem("rcc-sections") || "{}");
  secs[sec] = true;
  localStorage.setItem("rcc-sections", JSON.stringify(secs));
  if (link.lab) ["notes-all", link.lab, link.lab + "-seen"].forEach((k) => openCards.add(k));
  renderPanel(prev);
  document.querySelector(link.lab ? `#panel .note[data-note="${link.lab}"]` : `#panel .sec-h[data-sec="${sec}"]`)
    ?.scrollIntoView({ behavior: "smooth", block: "center" });
}
// Where an agent's speech bubble goes: over his head, wherever he is (the lab master walks the building).
function agent(who, out) {
  if (who === "lab") {                                              // called every frame: no new objects
    if (!lab.p) return null;
    const p = lab.p.position;
    out.floor = lab.floor; out.x = p.x; out.y = p.y + 1.25; out.z = p.z;
    return out;
  }
  const h = who === "hartree" ? errands.get("hartree") : null;
  if (who === "fock" && !fockMan.p) return null;
  out.floor = "hq";
  out.x = who === "fock" ? fockMan.x : h?.p ? h.x : HARTREE.x + 0.02;
  out.z = who === "fock" ? fockMan.z : h?.p ? h.z : HARTREE.z - 0.42;
  out.y = byId.hq.y + 1.3;
  return out;
}
// The office dog's way in and his spot on each view, as [x, y, z] points from his door: out of the lift and down the
// clear strip by the right edge to the front corner on each floor (the lobby's bean bags start at z 5.1); in the
// whole-building view out of the front door, down the step and round to the plaza (beside his statue in the Yale theme). The spots are
// clear of furniture, of everyone's walks and of the courier's path.
function danRoute(view) {
  if (view === "all") {
    const lobby = byId.lobby.y + 0.05, plaza = GROUND_Y + 0.005;
    return [[3.8, lobby, D - 0.4], [3.82, lobby, D + 0.18], [3.9, plaza, D + 0.5], [4.6, plaza, D + 1.3], [6.45, plaza, D + 1.3],
            [6.45, plaza, D + 0.75]];
  }
  const y = byId[view].y + 0.05;
  if (view === "hq") return [[DOOR.x + 0.05, y, DOOR.z + 0.3], [W - 0.22, y, 2.2]];      // the lift corridor, beside the offices
  return [[DOOR.x + 0.05, y, DOOR.z + 0.3], [W - 0.4, y, view === "lobby" ? 4.55 : 5.0]];
}

// Fock's window (ui/fock.js); after a hub restart the token changes, so a refused post fetches it and tries once more.
async function fockPost(body) {
  let j = await postAction(body).catch(() => null);
  if (j?.message === "forbidden") { api.token = null; j = await postAction(body).catch(() => null); }
  return j;
}
// The Memory window (ui/memory.js): from the side panel, the binder shelf in HQ and the morning notification.
const armedDrop = new Set();                                       // outline cards: a second click drops the plan
function openMemoryWindow(card) {
  const open = document.querySelector(".dk-modal .mm-grid")?.closest(".dk-modal");
  if (open) return card && open.memorySelect?.(card);
  openMemory(() => prev, { post: fockPost, card, onChange: () => { if (prev) renderPanel(prev); setTimeout(poll, 1500); },
                           openAgent: (o) => (o.fock ? openFockWindow(o.fock) : o.hartree ? openHartreeWindow(o.hartree) : null) });
}
// The builder chat (ui/builder.js): from the side panel and Send to builder on an open item.
function openBuilderWindow(chat) {
  openBuilder(() => prev, { post: fockPost, chat, onChange: () => { if (prev) renderPanel(prev); setTimeout(poll, 1500); } });
}
function openFockWindow(thread) {
  openFock(() => prev, { post: fockPost, thread, onChange: () => { if (prev) renderPanel(prev); setTimeout(poll, 1500); } });
}
// Hartree's window (ui/hartree.js): from the side panel, his tag, and the list cards in Fock's window.
function openHartreeWindow(list) {
  if (list && list !== "new") {                                      // opened: its "new" badge goes
    const seen = new Set(JSON.parse(localStorage.getItem("rcc-lit-seen") || "[]"));
    for (const l of prev?.literature?.lists || []) if (l.id.startsWith(list)) seen.add(l.id);
    localStorage.setItem("rcc-lit-seen", JSON.stringify([...seen]));
  }
  openHartree(() => prev, { post: fockPost, list, onChange: () => { if (prev) renderPanel(prev); setTimeout(poll, 1500); } });
}
document.addEventListener("click", (e) => {                         // capture: a link in his tag mustn't also toggle the tag
  const a = e.target.closest("[data-hartree-open]");
  if (a) { e.preventDefault(); e.stopPropagation(); openHartreeWindow(a.dataset.hartreeOpen || undefined); }
}, true);
addEventListener("rcc-hartree", (e) => openHartreeWindow(e.detail?.list));

function lightbox(src, caption) {                                     // a plot, full size; click or Esc closes it
  const box = Object.assign(document.createElement("div"), { id: "lightbox" });
  box.innerHTML = `<img src="${esc(src)}" alt=""><div class="cap">${esc(caption || "")}</div>`;
  const close = () => { box.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  box.onclick = close;
  document.addEventListener("keydown", onKey);
  document.body.appendChild(box);
}

let lastText = "";
async function poll() {
  try {
    const res = await fetch("/ui/state.json", { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    let text = await res.text();
    if (PARAMS.get("demo") === "card") {
      const s = JSON.parse(text), task = "LAB014-demo-lattice-scan";
      poll.demoCard ||= await (await fetch(`/results/${task}/CARD.json`, { cache: "no-store" })).json();
      s.inbox.unshift({ kind: "decision", cluster: SITE.clusters.at(-1).id, task, role: "analysis", report_status: "READY", demo: true,
                        text: "Results for LAB014 are in", card: { ...poll.demoCard, source: "lab master", decided: {},
                        milestones: [{ title: "Si defects: first vacancy model", done: 2, total: 3 }] } });
      text = JSON.stringify(s);
    } else if (PARAMS.has("demo")) {
      const s = JSON.parse(text);
      s.inbox = [{ kind: "approval", cluster: SITE.default_cluster, task: "LAB099-demo", text: "Approve submitting LAB099 (demo)", report_status: "READY" },
                 { kind: "decision", cluster: SITE.default_cluster, task: "LAB098-demo", text: "LAB098 needs a decision (demo)", report_status: "NEEDS_DECISION" },
                 { kind: "plan", cluster: "hub", task: "demo-plan", text: "Lab master drafted a plan (demo)" }];
      text = JSON.stringify(s);
    }
    if (text !== lastText) { lastText = text; await applyState(JSON.parse(text)); }
    // The first visit of the day opens the daily deck, if anything happened since the last one.
    const daily = JSON.parse(text).decks?.daily;
    if (daily?.id && !daily.empty && !daily.seen && !poll.dailyShown && !PARAMS.has("demo")) {
      poll.dailyShown = true;
      postAction({ action: "deck-seen" }).catch(() => {});
      openDeck(daily.id, { desk: deskTasks, post: postAction }).catch(() => {});
    }
  } catch (err) {
    console.error(err);
    poll.failures = (poll.failures || 0) + 1;
    if (!lastText && poll.failures < 4) { setTimeout(poll, 1500); return; }
    if (!lastText) { lastText = "offline"; await applyState({ floors: {}, inbox: [] }); }
  }
  liveStatus(prev?.generated);
}

// The panel header's "Live 09:42" turns red once the lab state is over 3 minutes old (the hub rebuilds it every minute).
function liveStatus(generated) {
  const el = document.querySelector("#panel .live");
  if (!el) return;
  const stale = generated && Date.now() - new Date(generated) > 3 * 60 * 1000;
  el.textContent = !generated ? "No live data yet" : stale ? `Not updated since ${generated.slice(11, 16)}` : `Live ${generated.slice(11, 16)}`;
  el.classList.toggle("hot", !!stale);
}

// ---------- floors, buttons and camera ----------
function showFloors() {
  const level = focus === "all" ? Infinity : byId[focus].level;
  for (const f of FLOORS) {
    f.group.visible = f.level <= level;                  // floors above the one you look at peel away
    f.group.traverse((o) => {
      if (!o.isCSS2DObject) return;
      o.visible = f.group.visible && (o.userData.detail ? focus === f.id : focus === "all");
    });
  }
  if (car) car.visible = focus === "all" || car.userData.y <= byId[focus].y + 0.2;
  for (const c of commuters.values()) {
    if (!c.p) continue;
    c.p.visible = focus === "all" || byId[c.floor].level <= byId[focus].level;
    c.tag.visible = c.p.visible && (focus === "all" || focus === c.floor);
  }
  if (lab.p) {
    lab.p.visible = focus === "all" || byId[lab.floor].level <= byId[focus].level;
    lab.tag.visible = lab.p.visible && (focus === "all" || focus === lab.floor);
  }
}
function frame(id) {
  focus = id;
  if (id === "all") Object.assign(goal, { target: new THREE.Vector3(W / 2 + 0.8, TOP / 2 - 0.4, D / 2 + 1.4), fit: [19.5, 16.5], elev: 22 });
  else Object.assign(goal, { target: new THREE.Vector3(W / 2 + 0.4, byId[id].y + 0.55, D / 2), fit: [13.8, 8.6], elev: 35.26 });
  showFloors();
  document.querySelectorAll("#elevator button[data-id]").forEach((b) => b.classList.toggle("active", b.dataset.id === id));
}
const panel = document.getElementById("elevator");
const addButton = (text, onclick, id) => {
  const b = document.createElement("button");
  b.textContent = text;
  if (id) b.dataset.id = id;
  b.onclick = onclick;
  panel.appendChild(b);
  return b;
};
[["all", "Whole building"], ...FLOORS.slice().reverse().map((f) => [f.id, f.name])].forEach(([id, text]) =>
  addButton(text, () => { frame(id); sound("select_001", 0.3); }, id));
// Settings (2026-12-05: "move these controls to the side bar ... with emoji"): sound effects, music, the office dog
// and night mode, as emoji at the foot of the panel, dim when off. A click says what changed beside them for a moment.
const NIGHT_ICON = { auto: "🌗", on: "🌙", off: "☀️" };
const NIGHT_SAYS = { auto: "follows your Mac", on: "always night", off: "always day" };   // also the note after a click
const nextMusic = () => MUSIC_MODES[(MUSIC_MODES.indexOf(music.mode) + 1) % MUSIC_MODES.length];
let settingsNote = "";
function settingsRow() {
  const b = (key, glyph, on, title) => `<button class="set-ico${on ? "" : " off"}" data-set="${key}" title="${esc(title)}">${glyph}</button>`;
  return b("sound", audio.on ? "🔊" : "🔇", audio.on, `Sound effects: ${audio.on ? "on" : "off"}`) +
    b("music", "🎵", music.mode !== "off", `Music: ${music.mode} (click for ${nextMusic()})`) +
    b("dan", "🐶", dan.on, `${dan.name}: ${dan.on ? "on" : "off"} (he brings you the status lines)`) +
    b("night", NIGHT_ICON[nightMode()], true, `Night mode: ${nightMode()}, ${NIGHT_SAYS[nightMode()]} (click to change)`) +
    `<span class="set-note">${esc(settingsNote)}</span>`;
}
function paintSettings(note) {
  if (note !== undefined) {
    settingsNote = note;
    clearTimeout(paintSettings.t);
    paintSettings.t = setTimeout(() => paintSettings(""), 3000);
  }
  const row = document.querySelector("#panel .settings");
  if (row) row.innerHTML = settingsRow();
}
document.getElementById("panel").addEventListener("click", (e) => {
  const what = e.target.closest("[data-set]")?.dataset.set;
  if (!what) return;
  e.preventDefault();
  if (what === "sound") {
    audio.on = !audio.on;
    localStorage.setItem("rcc-sound", audio.on ? "on" : "off");
    audio.ctx?.resume();
    paintSettings(`Sound ${audio.on ? "on" : "off"}`);
  } else if (what === "music") {
    setMusic(nextMusic());
    paintSettings(`Music: ${music.mode}`);
  } else if (what === "dan") {
    dan.on = !dan.on;
    if (dan.on) dan.show("On duty: I'll bring you the status lines.", true);
    paintSettings(`${dan.name} ${dan.on ? "on duty" : "off"}`);
  } else if (what === "night") {                                  // auto (the Mac's setting) -> on -> off
    const next = NIGHT_MODES[(NIGHT_MODES.indexOf(nightMode()) + 1) % NIGHT_MODES.length];
    localStorage.setItem("rcc-night", next);
    setNight(wantNight());
    paintSettings(NIGHT_SAYS[next][0].toUpperCase() + NIGHT_SAYS[next].slice(1));
  }
  if (what !== "music") sound("toggle_001", 0.4);
});
document.addEventListener("click", (e) => {                       // "open in Jupyter" links inside tags
  const a = e.target.closest("a[data-open]");
  if (a) { e.preventDefault(); e.stopPropagation(); if (api.token) doAction({ action: "open", file: a.dataset.open }, a); }
}, { capture: true });
document.addEventListener("click", (e) => {                       // clicking the scene closes open tags
  if (!e.target.closest(".tag") && e.target.closest("#scene")) {
    openTags.clear();
    document.querySelectorAll(".tag.open").forEach((t) => t.classList.remove("open"));
  }
});

function updateCamera(dt) {
  const k = 1 - Math.exp(-dt * 4), kk = 1 - Math.exp(-dt * 10);  // the orbit follows the drag more tightly
  view.target.lerp(goal.target, k);
  view.elev += (goal.elev - view.elev) * k;
  for (const key of ["az", "tilt", "zoom"]) orbit[key] += (orbitGoal[key] - orbit[key]) * kk;
  const aspect = host.clientWidth / host.clientHeight, side = sideWidth();
  const want = Math.max(goal.fit[1], goal.fit[0] / Math.max(0.3, (host.clientWidth - side) / host.clientHeight)) * orbit.zoom;   // fit beside the panel
  view.height += (want - view.height) * k;
  view.side = (view.side ?? side) + (side - (view.side ?? side)) * k;   // eased, so folding the panel glides
  const shift = (view.side / 2) * (view.height / host.clientHeight);   // the panel floats over the right: centre on what's left
  Object.assign(camera, { left: -view.height * aspect / 2 + shift, right: view.height * aspect / 2 + shift, top: view.height / 2, bottom: -view.height / 2 });
  const el = THREE.MathUtils.degToRad(THREE.MathUtils.clamp(view.elev + orbit.tilt, 10, 80));
  camera.position.copy(view.target).add(new THREE.Vector3(Math.sin(orbit.az) * Math.cos(el), Math.sin(el), Math.cos(orbit.az) * Math.cos(el)).multiplyScalar(60));
  camera.lookAt(view.target);
  camera.updateProjectionMatrix();
  hideWalls();
}
// A turned view would look at the room through its two back walls and past the houses: hide what stands between.
function hideWalls() {
  const cx = Math.sin(orbit.az), cz = Math.cos(orbit.az);
  const key = `${cx > -0.15}${cz > -0.15}${Math.round(orbit.az * 8)}`;
  if (key === hideWalls.key) return;
  hideWalls.key = key;
  for (const f of FLOORS) {
    for (const o of f.backZ || []) o.visible = cz > -0.15;          // the wall along x, at the back (z = 0)
    for (const o of f.backX || []) o.visible = cx > -0.15;          // the wall along z, on the left (x = 0)
  }
  for (const o of backdrop) {                                       // scenery on the camera's side of the building
    const b = new THREE.Box3().setFromObject(o), c = b.getCenter(new THREE.Vector3());
    o.visible = (c.x - W / 2) * cx + (c.z - D / 2) * cz < 6;
  }
}
// Drag (left button, on the office) to turn the view; a click that didn't move still reaches the tags and the scene.
const orbitDrag = { on: false, moved: false, x: 0, y: 0, az: 0, tilt: 0 };
host.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || e.target.closest(".tag, .bubble, a, button")) return;
  Object.assign(orbitDrag, { on: true, moved: false, x: e.clientX, y: e.clientY, az: orbitGoal.az, tilt: orbitGoal.tilt });
});
addEventListener("pointermove", (e) => {
  if (!orbitDrag.on) return;
  const dx = e.clientX - orbitDrag.x, dy = e.clientY - orbitDrag.y;
  if (!orbitDrag.moved && Math.hypot(dx, dy) < 5) return;
  orbitDrag.moved = true;
  host.classList.add("turning");
  orbitGoal.az = orbitDrag.az - dx * 0.006;
  orbitGoal.tilt = THREE.MathUtils.clamp(orbitDrag.tilt + dy * 0.12, -20, 40);
  showReset();
});
addEventListener("pointerup", () => {
  if (orbitDrag.moved) orbitDrag.until = performance.now() + 250;  // the click that ends a drag isn't a click
  orbitDrag.on = false;
  host.classList.remove("turning");
});
addEventListener("click", (e) => { if (performance.now() < (orbitDrag.until || 0)) e.stopPropagation(); }, { capture: true });
host.addEventListener("wheel", (e) => {                            // scroll or pinch: closer or further
  e.preventDefault();
  orbitGoal.zoom = THREE.MathUtils.clamp(orbitGoal.zoom * Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.002)), 0.35, 1.8);
  showReset();
}, { passive: false });
host.addEventListener("dblclick", (e) => { if (!e.target.closest(".tag")) resetView(); });
function resetView() { Object.assign(orbitGoal, ORBIT0); showReset(); }
const resetButton = addButton("↺ Reset view", resetView);
resetButton.classList.add("reset-view");
resetButton.title = "Back to the usual angle (or double-click the office). Drag to turn the view; scroll or pinch to zoom.";
function showReset() {
  const turned = Math.abs(orbitGoal.az - ORBIT0.az) > 0.02 || Math.abs(orbitGoal.tilt) > 0.5 || Math.abs(orbitGoal.zoom - 1) > 0.02;
  resetButton.style.display = turned ? "" : "none";
}
showReset();
if (FAST) window.rccView = { orbit, orbitGoal, resetView };     // test handle: set orbitGoal.az / tilt / zoom

// ---------- build and run ----------
scene.userData.labRoot = group(0);
const news = notices({ scene, lot: group(GROUND_Y), D, fresh, person, addCarry, setPose, walkStep, mixers, sound, audio,
                       focus: () => focus, agent, open: openLink, dan });
for (const f of FLOORS) f.group = group(f.y);
await Promise.all([street(), ...FLOORS.map(shell)]);
await Promise.all([lobby(byId.lobby), ...FLOORS.filter((f) => f.cluster).map(clusterFloor), hqFloor(byId.hq), buildLift(), buildFock()]);
for (const f of FLOORS) {                                          // what hangs on the back walls goes with them
  const b = new THREE.Box3(), y0 = f.group.userData.y + 0.15;
  f.group.traverse((o) => {
    if (!o.isMesh || o.parent === f.live || o.parent === hq.live) return;
    b.setFromObject(o);
    if (b.min.y < y0) return;
    if (b.max.z < 0.16 && !f.backZ.includes(o)) f.backZ.push(o);
    else if (b.max.x < 0.16 && !f.backX.includes(o)) f.backX.push(o);
  });
}
frame(PARAMS.get("floor") || "all");
view.target.copy(goal.target);
view.elev = goal.elev;
view.height = Math.max(goal.fit[1], goal.fit[0] / Math.max(0.3, (host.clientWidth - sideWidth()) / host.clientHeight));
if (music.mode !== "off") nextTrack();
await poll();
setInterval(poll, 20000);
document.body.dataset.ready = "1";
if (["dan", "scenes"].some((k) => PARAMS.get(k) === "test")) window.rccTest = { toast, frame, news };   // test handle: local toasts and scenes, nothing posted

const clock = new THREE.Clock();
let sinceFrame = 0;
renderer.setAnimationLoop(() => {
  sinceFrame += clock.getDelta();
  if (sinceFrame < 1 / 30) return;               // 30 frames a second is plenty for an office
  const dt = Math.min(sinceFrame, 0.1);
  sinceFrame = 0;
  mixers.forEach((m) => m.update(dt));
  stepLab(dt);
  stepWalkers(dt);
  stepCommuters(dt);
  stepFock(dt);
  stepDoors(dt);
  stepTalks(dt);
  driveCars(dt);
  stepNight(dt);
  dan.step(dt);
  news.step(dt);
  if (focus !== "all") showFloors();
  updateCamera(dt);
  renderer.render(scene, camera);
  labels.render(scene, camera);
});
