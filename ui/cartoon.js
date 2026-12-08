// Cartoon moments in the office. The office dog (Handsome Dan in the Yale theme) brings each status line (green for done, red for
// trouble; at the top of the side panel only while he's off) into the scene: Kenney's Cube Pets dog (officeDog() in ui/yale.js), on the
// floor in view at the researchers' scale, under the office's camera and lights. He trots in (out of the lift to the
// floor's front corner; out of the front door to the plaza in the whole-building view), sits and reacts: a hop, nods
// and a wag for green, a shake, a head tilt and a droop for red. The line shows over him at once as an office tag, even
// while he's on his way. New notifications get scenes (notices, below).
import * as THREE from "three";
import { CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { officeDog } from "./yale.js?v=20261208a";
import { SITE } from "./site.js?v=20261207a";

const YALE = SITE.theme === "yale", DOG_NAME = YALE ? "Handsome Dan" : "The office dog";

const STAY = 6;                                  // seconds; a long line stays longer, up to 15
const HIGH = 0.5;                                // his height to the ears; a researcher is about 1
const TROT = 2.6;                                // units a second
const FACE = 0.3;                                // seated: turned to the camera, his patched flank showing
const DOT = { ok: "#46c37b", bad: "#ef5b5b" };   // the office tags' green and red

// His line: one row, two balanced rows, or a paragraph for a long one (he's the only place it shows).
function rows(message) {
  const s = clip(message, 320);
  if (s.length <= 34 || s.length > 72) return esc(s);
  let at = -1;
  for (let k = 0; k < s.length; k++) if (s[k] === " " && Math.abs(k - s.length / 2) < Math.abs(at - s.length / 2)) at = k;
  return at < 0 ? esc(s) : `${esc(s.slice(0, at))}<br>${esc(s.slice(at + 1))}`;
}

// office: { scene, camera, renderer, model (a promise of animal-dog.glb), route(view) ([x, y, z] points from his door
// to his spot), view() (the floor in view, or "all"), sound }. Returns show(message, ok, open), hide(), step(dt), on, up.
export function handsomeDan({ scene, camera, renderer, model, route, view, sound }) {
  const d = { on: localStorage.getItem("rcc-dan") !== "off", phase: "", where: "", pts: null, i: 0, dir: 1,
              x: 0, y: 0, z: 0, from: 0, len: 1, yaw: FACE, sit: 0, pop: 0, roll: 0, droop: 0,
              life: 0, t: 0, react: 0, stride: 0, ok: true, open: null, dog: null };
  const g = new THREE.Group();                   // on the floor; the tag rides with him, steady over hops and nods
  g.visible = false;
  scene.add(g);
  const el = Object.assign(document.createElement("div"), { title: `${DOG_NAME} · click to send him off` });
  el.onclick = (e) => { e.stopPropagation(); dismiss(); };
  const tag = new CSS2DObject(el);
  tag.center.set(0.5, 1);
  tag.position.y = HIGH + 0.1;
  g.add(tag);
  model.then((gltf) => {                          // built once, in the background, shaders and all
    d.dog = officeDog(gltf, YALE);
    g.add(d.dog.root);
    const was = g.visible;
    g.visible = true;
    renderer.compile(g, camera, scene);
    g.visible = was;
  }).catch(() => {});                             // no model: the tag still comes

  // A click on him or his tag sends him off, and opens what he brought, if anything.
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), hits = [], canvas = renderer.domElement;
  function over(e) {
    if (!d.dog || !up()) return false;
    const r = canvas.getBoundingClientRect();
    ndc.set((e.clientX - r.left) / r.width * 2 - 1, (r.top - e.clientY) / r.height * 2 + 1);
    ray.setFromCamera(ndc, camera);
    hits.length = 0;
    return ray.intersectObject(d.dog.root, true, hits).length > 0;
  }
  canvas.addEventListener("click", (e) => { if (over(e)) dismiss(); });
  canvas.addEventListener("pointermove", (e) => { if (d.phase) canvas.style.cursor = over(e) ? "pointer" : ""; });
  function dismiss() { const open = d.open; hide(); open?.(); }

  const up = () => d.phase === "in" || d.phase === "sit";
  function show(message, ok, open = null) {
    if (!d.on) return;
    const long = String(message || "").length > 72;
    el.innerHTML = `<div class="tag dan${long ? " long" : ""}"><span class="dot" style="background:${ok ? DOT.ok : DOT.bad}"></span>` +
                   `${rows(message)}</div>`;                             // a new element, so it pops in again
    const fresh = !up(), life = STAY + Math.min(9, Math.max(0, String(message || "").length - 72) / 25);
    Object.assign(d, { ok: !!ok, open, life, react: 0 });               // a new line replays the reaction
    if (!fresh) return;
    come();
    sound(ok ? "select_001" : "bong_001", ok ? 0.25 : 0.2);
  }
  function hide() {
    if (!up()) return;
    if (!d.dog) return gone();
    d.i = d.phase === "sit" ? d.pts.length - 2 : d.i - 1;               // back the way he came
    Object.assign(d, { dir: -1, phase: "out" });
    leg();
    el.firstChild?.classList.add("out");
  }
  function gone() { d.phase = ""; g.visible = false; canvas.style.cursor = ""; }

  // In from his door to his spot on the floor in view; if he was leaving it, he turns back. Without the model yet
  // he's already there (only the tag shows).
  function come() {
    const where = view();
    if (d.phase === "out" && where === d.where) { Object.assign(d, { phase: "in", dir: 1, i: d.i + 1 }); return leg(); }
    d.where = where;
    d.pts = route(where);
    if (!d.dog) return sit();
    [d.x, d.y, d.z] = d.pts[0];
    Object.assign(d, { phase: "in", i: 1, dir: 1, pop: 0, sit: 0, yaw: Math.atan2(d.pts[1][0] - d.x, d.pts[1][2] - d.z) });
    leg();
    g.visible = true;
  }
  function leg() { const p = d.pts[d.i]; d.from = d.y; d.len = Math.max(1e-3, Math.hypot(p[0] - d.x, p[2] - d.z)); }
  function sit() {                                 // at his spot already
    [d.x, d.y, d.z] = d.pts.at(-1);
    Object.assign(d, { phase: "sit", i: d.pts.length - 1, sit: 1, pop: 1, yaw: FACE });
    g.visible = true;
  }

  const ease = (k, to, dt, rate = 10) => k + (to - k) * (1 - Math.exp(-dt * rate));
  const turn = (a, to, k) => a + Math.atan2(Math.sin(to - a), Math.cos(to - a)) * Math.min(1, k);
  function step(dt) {
    if (!d.phase) return;
    const where = view();
    if (where !== d.where) {                       // another view: he's there already, unless he was leaving
      if (d.phase === "out") return gone();
      if (d.phase === "in") d.react = 0;
      d.where = where;
      d.pts = route(where);
      sit();
    }
    d.t += dt;
    d.react += dt;
    if (d.phase !== "out" && (d.life -= dt) <= 0) hide();
    if (!d.phase) return;
    if (d.phase === "sit") { d.yaw = turn(d.yaw, FACE, dt * 8); d.pop = Math.min(1, d.pop + dt / 0.2); }
    else if (trot(dt)) return;
    d.sit = ease(d.sit, d.phase === "sit" ? 1 : 0, dt, 12);
    g.position.set(d.x, d.y, d.z);
    g.rotation.y = d.yaw;
    pose(dt);
  }
  function trot(dt) {                              // toward point i of his route; true once he's out of his door
    const p = d.pts[d.i], dx = p[0] - d.x, dz = p[2] - d.z, left = Math.hypot(dx, dz), v = TROT * dt;
    if (left > 1e-3) d.yaw = turn(d.yaw, Math.atan2(dx, dz), dt * 14);
    d.stride += dt * 24;
    d.pop = d.dir > 0 ? Math.min(1, d.pop + dt / 0.2) : d.i === 0 ? Math.min(d.pop, left / 0.35) : 1;   // pops in and out at the door
    if (left > v) {
      d.x += dx / left * v;
      d.z += dz / left * v;
      d.y = p[1] + (d.from - p[1]) * (left - v) / d.len;                  // down the step to the plaza, say
      return false;
    }
    d.x = p[0]; d.y = p[1]; d.z = p[2];
    d.i += d.dir;
    if (d.i < 0) { gone(); return true; }
    if (d.i < d.pts.length) leg();
    else Object.assign(d, { phase: "sit", i: d.pts.length - 1, react: 0 });
    return false;
  }

  // His pose, in model units: the pack's trot (legs in diagonal pairs, a bob), sitting back on his haunches, and the
  // reactions: the pack's nod with a hop, a wiggle and a wag; or the pack's shake, then a head tilt and a droop.
  function pose(dt) {
    const dog = d.dog;
    if (!dog) return;
    const walk = d.phase !== "sit", s = d.sit, r = d.react, happy = !walk && d.ok, sad = !walk && !d.ok;
    const swing = walk ? Math.sin(d.stride) * 0.9 : 0, tuck = -1.3 * s;
    dog.legs[0].rotation.x = -swing;                                       // front left with back right
    dog.legs[3].rotation.x = -swing + tuck;
    dog.legs[1].rotation.x = swing;
    dog.legs[2].rotation.x = swing + tuck;
    let hop = walk ? Math.abs(Math.sin(d.stride)) * 0.12 : 0, nod = 0, shake = 0, wag = 0;
    if (happy) {
      if (r < 0.4) hop += Math.sin(Math.PI * r / 0.4) * 0.45;
      else if (r < 1.15) nod = Math.sin(2 * Math.PI * (r - 0.4) / 0.25) * 0.17;
      shake = Math.sin(d.t * 9) * 0.07;
      wag = Math.sin(d.t * 24) * 0.7;
    } else if (sad && r < 0.5) shake = Math.sin(2 * Math.PI * r / 0.25) * 0.17 * (1 - r / 0.5);
    d.roll = ease(d.roll, sad ? 0.24 : 0, dt, 6);
    d.droop = ease(d.droop, sad ? 1 : 0, dt, 6);
    dog.hop.position.y = hop;
    dog.body.position.y = dog.bodyY - 0.03 * s - 0.05 * d.droop;
    dog.body.rotation.set(-0.28 * s + 0.14 * d.droop + nod, shake, d.roll + (walk ? Math.sin(d.stride) * 0.06 : 0));
    dog.tail.rotation.set(0.7 - 1.0 * d.droop, wag, 0);
    const k = d.pop - 1;                                                   // a little overshoot as he pops in
    dog.root.scale.setScalar(HIGH / dog.height * (d.pop < 1 ? 1 + 2.7 * k * k * k + 1.7 * k * k : 1));
  }

  return {
    show, hide, step, name: DOG_NAME,
    get on() { return d.on; },
    set on(v) { d.on = !!v; localStorage.setItem("rcc-dan", d.on ? "on" : "off"); if (!d.on) hide(); },
    get up() { return up(); },
  };
}

// ---------- scenes for notifications ----------
// A new notification plays once, by its kind (hub/board.py). Good news: Kenney's delivery truck pulls up by the
// entrance and a courier carries a parcel into the lobby under a tag with the message. Trouble: the fire truck races
// in, lights flashing and siren on (with Sound effects), under a red tag. Chatter: a speech bubble over the agent.
// One scene at a time, at most one every 17 s; what arrives meanwhile waits, and a burst of one kind plays as one
// scene ("3 deliveries"). When the street or the agent's floor isn't in view, Dan carries the news instead. A tag
// or bubble opens what it's about. The trucks load on first use; the fire truck, the parcel, the lights and the
// tags are disposed after each scene.
const GAP = 17;                                    // seconds between scene starts, at least
const RANK = { trouble: 0, good: 1, chatter: 2 };  // which kind goes first when several wait
const WHO = { "Lab master": "lab", Hartree: "hartree", Fock: "fock" }, NAME = { lab: "Lab master", hartree: "Hartree", fock: "Fock" };
const COURIER = "character-female-d";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function clip(s, n) {                              // at a word, with "…"
  s = String(s || "").replace(/\s+/g, " ").trim();
  if (s.length <= n) return s;
  const cut = s.slice(0, n - 1), sp = cut.lastIndexOf(" ");
  return (sp > n * 0.6 ? cut.slice(0, sp) : cut).replace(/[\s,;:.]+$/, "") + "…";
}
// The lab master's notice as his own line: "My review is on your desk. One card needs you…".
function said(n) {
  const m = /^(?:Lab master's|His) (plan|review) is on your desk\.\s*([\s\S]*)$/.exec(n.text || "");
  return m ? `My ${m[1]} is on your desk. ${clip(m[2], 90)}`.trim() : clip(n.text, 110);
}

// office: { scene, lot (a street-level group), D, fresh, person, addCarry, setPose, walkStep, mixers, sound,
// audio, focus(), agent(who, out), open(link), dan }. Returns add(notification), chatter(who, line, open, toasted),
// step(dt) and gap (seconds, for tests).
export function notices(office) {
  const o = office, q = [], s = { cur: null, clock: 0, started: -GAP, gap: GAP };
  const at = { x: 0, y: 0, z: 0, floor: "" }, v3 = new THREE.Vector3();    // reused every frame
  const inView = (floor) => o.focus() === "all" || o.focus() === floor;
  const lift = -o.lot.userData.y;                 // from the plaza up to the lobby floor

  function add(n) {                               // a notification from ui/state.json; info has no scene
    if (!(n.kind in RANK)) return;
    q.push({ kind: n.kind, head: n.title, text: n.text, open: n.open || null, who: WHO[n.title] || "lab",
             line: n.kind === "chatter" ? said(n) : "" });
  }
  function chatter(who, line, open, toasted = false) {   // a reply the office saw itself; toasted: Dan already had it
    q.push({ kind: "chatter", who, line, open, toasted, head: NAME[who], text: line });
  }

  function step(dt) {
    s.clock += dt;
    if (s.cur) {
      if (s.cur.step(dt)) return;
      s.cur.end();
      s.cur = null;
    }
    if (!q.length || s.clock - s.started < s.gap) return;
    let first = q[0];
    for (const x of q) if (RANK[x.kind] < RANK[first.kind]) first = x;
    const batch = q.filter((x) => x.kind === first.kind && (x.kind !== "chatter" || x.who === first.who));
    for (const x of batch) q.splice(q.indexOf(x), 1);
    s.cur = first.kind === "chatter" ? bubble(batch) : street(batch, first.kind === "trouble");
    if (s.cur) s.started = s.clock;
  }

  // Dan holds up the news instead, once he's done with any status line; the scene lasts while he's up.
  function viaDan(text, ok, open) {
    if (!o.dan.on) return null;
    let shown = false, t = 0;
    return {
      step(dt) {
        t += dt;
        if (!shown) {
          if (o.dan.up && t < 12) return true;
          o.dan.show(text, ok, open ? () => o.open(open) : null);
          shown = true;
        }
        return o.dan.up;
      },
      end() {},
    };
  }

  function street(batch, fire) {
    const word = fire ? "alarms" : "deliveries";
    if (!inView("lobby")) {
      const text = batch.length === 1 ? `${batch[0].head}: ${batch[0].text}` : `${batch.length} ${word}: ` + batch.map((x) => x.text).join(" · ");
      return viaDan(text, !fire, batch.at(-1).open);
    }
    return fire ? fireTruck(batch) : delivery(batch);
  }

  // The message on the street: one line, or a count with the last four; a click on a line opens what it's about.
  function sceneTag(batch, cls, word) {
    const mark = cls === "good" ? "✓" : "!", line = (x, n) =>
      `<div class="ln"${x.open ? ` data-n="${n}"` : ""}>${batch.length === 1 ? mark + " " : ""}<b>${esc(x.head)}</b> ${esc(clip(x.text, 120))}</div>`;
    const el = document.createElement("div");
    el.innerHTML = `<div class="tag scene ${cls}">` + (batch.length === 1 ? line(batch[0], 0) :
      `<div class="head">${mark} ${batch.length} ${word}</div>` + batch.map(line).slice(-4).join("")) + `</div>`;
    el.onclick = (e) => {
      e.stopPropagation();
      const n = e.target.closest("[data-n]")?.dataset.n;
      if (n != null) o.open(batch[+n].open);
    };
    const tag = new CSS2DObject(el);
    tag.center.set(0.5, 1);
    tag.visible = false;
    o.lot.add(tag);
    return tag;
  }

  // A truck, loaded for this scene alone: a pivot at its centre, so it turns on the spot.
  async function truck(name) {
    const model = (await o.fresh("cars", name)).scene, g = new THREE.Group();
    model.scale.setScalar(0.55);
    model.traverse((m) => { if (m.isMesh) m.castShadow = m.receiveShadow = true; });
    const b = new THREE.Box3().setFromObject(model);
    model.position.set(-(b.min.x + b.max.x) / 2, -b.min.y, -(b.min.z + b.max.z) / 2);
    g.add(model);
    g.userData = { model, len: b.max.z - b.min.z, h: b.max.y - b.min.y };
    g.position.set(-22, o.lot.userData.y, o.D + 4.1);                       // the near lane, out of sight on the left
    g.rotation.y = Math.PI / 2;
    o.lot.add(g);
    return g;
  }
  function scrap(g) {                                                       // a truck and its lights, gone for good
    g.parent?.remove(g);
    g.traverse((m) => {
      if (!m.isMesh && !m.isSprite) return;
      m.geometry?.dispose();
      for (const mat of [].concat(m.material)) { mat.map?.dispose(); mat.dispose(); }
    });
  }
  function drive(st, dt) {                         // along st.pts, braking for the last one (stop) or speeding up
    const g = st.g, p = st.pts[st.i], dx = p[0] - g.position.x, dz = p[1] - g.position.z, dist = Math.hypot(dx, dz);
    let left = dist;
    for (let k = st.i + 1; k < st.pts.length; k++) left += Math.hypot(st.pts[k][0] - st.pts[k - 1][0], st.pts[k][1] - st.pts[k - 1][1]);
    const v = (st.stop ? Math.max(0.8, st.v * Math.min(1, left / 3.5)) : Math.min(st.v, 1 + st.t * st.v * 0.7)) * dt;
    if (dist > 1e-3) {
      const turn = Math.atan2(dx, dz) - g.rotation.y;
      g.rotation.y += Math.atan2(Math.sin(turn), Math.cos(turn)) * Math.min(1, dt * 7);
    }
    if (dist <= v) { g.position.x = p[0]; g.position.z = p[1]; return ++st.i >= st.pts.length; }
    g.position.x += dx / dist * v;
    g.position.z += dz / dist * v;
    return false;
  }
  function run(sc, dt) {                           // a scene's steps in turn (drive, walk, wait, do); false when done
    if (!sc.cur) {
      sc.cur = sc.steps.shift();
      if (!sc.cur) return false;
      sc.cur.t = 0; sc.cur.i = 0;
      if (sc.cur.type === "walk") o.setPose(sc.w.p, sc.w.carrying ? "carry" : "walk");
    }
    const st = sc.cur;
    st.t += dt;
    if (st.type === "drive" ? drive(st, dt) : st.type === "walk" ? o.walkStep(sc.w, st, dt, 1.3) : st.type === "wait" ? st.t >= st.s : (st.fn(), true))
      sc.cur = null;
    return true;
  }

  // Good news: the truck parks on the plaza, the courier carries the parcel into the lobby, leaves it by the door.
  function delivery(batch) {
    const D = o.D, sc = { steps: [], cur: null, w: null, ready: false, failed: false };
    const card = new THREE.MeshStandardMaterial({ color: 0xc8995a, roughness: 0.9 }), tape = new THREE.MeshStandardMaterial({ color: 0xeee2c0, roughness: 0.8 });
    const parcel = new THREE.Group(), box = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.2, 0.26), card),
          strip = new THREE.Mesh(new THREE.BoxGeometry(0.266, 0.206, 0.07), tape);
    box.position.y = strip.position.y = 0.1;
    box.castShadow = true;
    parcel.add(box, strip);
    const tag = sceneTag(batch, "good", "deliveries"), off = new THREE.Vector3();
    let g = null, p = null;
    (async () => {
      g = await truck("delivery");
      p = await o.person(o.lot, COURIER, "idle", { center: true });
      await o.addCarry(p, COURIER);
      off.copy(p.position);
      p.visible = false;
      p.add(parcel);
      parcel.scale.setScalar(1 / p.scale.x);                                  // world size, held up high so it shows from behind
      parcel.position.set(0, 0.74 / p.scale.x, 0.1 / p.scale.x);
      sc.w = { p, x: 6.5, z: D + 1.8, carrying: true };
      const door = [{ type: "walk", x: 4.7, z: D + 1.15 }, { type: "walk", x: 3.85, z: D + 0.4 }];
      sc.steps = [
        { type: "drive", g, pts: [[3.4, D + 4.1], [5.3, D + 3.2], [7.3, D + 2.5]], v: 9, stop: true },
        { type: "wait", s: 0.3 },
        { type: "do", fn: () => { p.visible = tag.visible = true; } },
        ...door, { type: "walk", x: 3.85, z: D - 0.55 },
        { type: "do", fn: () => o.setPose(p, "interact-right") }, { type: "wait", s: 0.7 },
        { type: "do", fn: () => {                                             // the parcel, by the door inside
          p.remove(parcel);
          parcel.scale.setScalar(1);
          parcel.position.set(3.85, 0.05, D - 0.95);
          o.lot.add(parcel);
          sc.w.carrying = false;
          o.sound("drop_002", 0.4);
        } },
        { type: "wait", s: 0.4 }, ...door.slice().reverse(), { type: "walk", x: 6.5, z: D + 1.8 },
        { type: "do", fn: () => { p.visible = false; } }, { type: "wait", s: 0.4 },
        { type: "drive", g, pts: [[9.0, D + 2.7], [10.8, D + 4.1], [30, D + 4.1]], v: 9 },
        { type: "do", fn: () => tag.element.firstChild.classList.add("out") }, { type: "wait", s: 0.4 },
      ];
      sc.ready = true;
    })().catch(() => { sc.failed = true; });
    sc.step = (dt) => {
      if (sc.failed) return false;
      if (!sc.ready) return true;
      const more = run(sc, dt), w = sc.w;
      p.position.set(w.x + off.x, off.y + (w.z < D - 0.05 ? lift : 0), w.z + off.z);
      parcel.getWorldPosition(v3);
      tag.position.set(v3.x, v3.y + 0.45, v3.z);
      return more;
    };
    sc.end = () => {
      for (const x of [parcel, tag]) x.parent?.remove(x);
      if (g) scrap(g);
      if (p) { o.mixers.delete(p.userData.mixer); p.userData.mixer.stopAllAction(); p.userData.mixer.uncacheRoot(p); p.parent?.remove(p); }
      for (const x of [box.geometry, strip.geometry, card, tape]) x.dispose();
    };
    return sc;
  }

  // Trouble: the fire truck races in and stops by the entrance, lights flashing, then races off.
  function fireTruck(batch) {
    const D = o.D, sc = { steps: [], cur: null, ready: false, failed: false, t: 0 };
    const tag = sceneTag(batch, "trouble", "alarms"), lights = [];
    let g = null, siren = null, flare = null;
    (async () => {
      g = await truck("firetruck");
      const { len, h } = g.userData, c = document.createElement("canvas");
      c.width = c.height = 64;
      const ctx = c.getContext("2d"), grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
      grad.addColorStop(0, "rgba(255,255,255,1)"); grad.addColorStop(0.35, "rgba(255,255,255,0.7)"); grad.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = grad; ctx.fillRect(0, 0, 64, 64);
      flare = new THREE.CanvasTexture(c);
      for (const [x, color] of [[-0.13, 0xff2a1f], [0.13, 0x5aa9ff]]) {
        const l = new THREE.Sprite(new THREE.SpriteMaterial({ map: flare, color, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false }));
        l.scale.set(0.5, 0.5, 1);
        l.position.set(x, h + 0.04, len * 0.22);
        g.add(l);
        lights.push(l);
      }
      siren = o.audio.on ? wail(o.audio) : null;
      sc.steps = [
        { type: "drive", g, pts: [[3.4, D + 4.1], [5.3, D + 3.2], [7.3, D + 2.5]], v: 14, stop: true },
        { type: "do", fn: () => { siren?.stop(1.5); tag.visible = true; } },
        { type: "wait", s: 7.5 },
        { type: "do", fn: () => { tag.element.firstChild.classList.add("out"); siren = o.audio.on ? wail(o.audio) : null; } },
        { type: "drive", g, pts: [[9.0, D + 2.7], [10.8, D + 4.1], [32, D + 4.1]], v: 14 },
      ];
      sc.ready = true;
    })().catch(() => { sc.failed = true; });
    sc.step = (dt) => {
      if (sc.failed) return false;
      if (!sc.ready) return true;
      sc.t += dt;
      const blink = Math.floor(sc.t / 0.14) % 2;
      lights[0].visible = blink === 0;
      lights[1].visible = blink === 1;
      tag.position.set(g.position.x, g.position.y + g.userData.h + 0.55, g.position.z);
      return run(sc, dt);
    };
    sc.end = () => {
      siren?.stop(0.4);
      tag.parent?.remove(tag);
      if (g) scrap(g);                                                      // the lights' flare texture too
    };
    return sc;
  }

  // Chatter: a bubble over the agent for 7 s, following him if he walks.
  function bubble(batch) {
    const last = batch.at(-1), who = last.who;
    if (!o.agent(who, at) || !inView(at.floor)) {
      if (batch.every((x) => x.toasted)) return null;                       // Dan brought it with the status line
      return viaDan(`${NAME[who]}: ${last.line}`, true, last.open);
    }
    let t = 0;
    const el = document.createElement("div");
    el.innerHTML = `<div class="bubble ${who}">${esc(clip(last.line, 120))}${batch.length > 1 ? ` <span class="n">+${batch.length - 1}</span>` : ""}</div>`;
    el.onclick = (e) => { e.stopPropagation(); if (last.open) o.open(last.open); t = Math.max(t, 6.4); };
    const b = new CSS2DObject(el);
    b.center.set(0.12, 1);
    b.position.set(at.x, at.y, at.z);
    o.scene.add(b);
    o.sound("select_001", 0.2);
    return {
      step(dt) {
        t += dt;
        if (o.agent(who, at)) b.position.set(at.x, at.y, at.z);
        b.visible = inView(at.floor);
        if (t > 6.6) el.firstChild.classList.add("out");
        return t < 7;
      },
      end() { o.scene.remove(b); },
    };
  }

  return { add, chatter, step, get gap() { return s.gap; }, set gap(v) { s.gap = v; }, get waiting() { return q.length + (s.cur ? 1 : 0); } };
}

// The fire truck's siren: two tones, hi-lo, through a soft filter (WebAudio; played only with Sound effects on).
function wail(audio) {
  try {
    const ac = audio.ctx ??= new AudioContext();
    if (ac.state === "suspended") ac.resume().catch(() => {});
    const osc = ac.createOscillator(), lp = ac.createBiquadFilter(), gain = ac.createGain(), t0 = ac.currentTime;
    osc.type = "triangle";
    lp.type = "lowpass";
    lp.frequency.value = 1800;
    for (let k = 0; k < 50; k++) osc.frequency.setValueAtTime(k % 2 ? 740 : 960, t0 + k * 0.42);
    gain.gain.setValueAtTime(0, t0);
    gain.gain.linearRampToValueAtTime(0.06, t0 + 0.5);
    osc.connect(lp).connect(gain).connect(ac.destination);
    osc.start(t0);
    osc.stop(t0 + 20);
    return {
      stop(fade = 1) {
        try {
          const t = ac.currentTime;
          gain.gain.cancelScheduledValues(t);
          gain.gain.setValueAtTime(gain.gain.value, t);
          gain.gain.linearRampToValueAtTime(0, t + fade);
          osc.stop(t + fade + 0.05);
        } catch { /* already stopped */ }
      },
    };
  } catch { return null; }
}
