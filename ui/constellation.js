// The lab's connected work in 3D: projects are large spheres, their tasks orbit them, shared materials
// (in their atom colour, as in the 3D viewer and the metro maps) sit between the projects that use them,
// reading lists are small books, and related projects are joined by bright arcs. Opened from the office
// with openConstellation(state, ctx); everything is built from state.projects.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { elementColor } from "./structure.js?v=20261019a";

const STATUS_PROJECT = { active: 0x4f8ef7, done: 0x46c37b, paused: 0x9aa3b2 };
const SIZE = { project: 1.55, material: 0.95, task: 0.5 };
const BOOK = 0xc9a26b;
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const clip = (s, n) => ((s = String(s || "")).length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
const short = (t) => clip(String(t || "").split(/[(:]/)[0].trim(), 54);
let styled = false;

function addStyles() {
  if (styled) return;
  styled = true;
  document.head.appendChild(Object.assign(document.createElement("style"), { textContent: `
  .cs-modal { position: fixed; inset: 0; z-index: 60; background: rgba(20,24,32,.55); display: flex; align-items: center; justify-content: center; }
  .cs-panel { position: relative; width: min(1180px, 92vw); height: 88vh; border-radius: 12px; overflow: hidden; display: flex; flex-direction: column;
              box-shadow: 0 12px 40px rgba(0,0,0,.35); font: 13px/1.4 -apple-system, "Inter", "Helvetica Neue", sans-serif; color: #1f2530;
              background: #f4f6fa; }
  .cs-head { display: flex; align-items: center; gap: 8px; padding: 12px 16px; background: #fff; border-bottom: 1px solid #e6e9ef; }
  .cs-head b { font-size: 15px; }
  .cs-head .sub { color: #5b6475; font-size: 12px; margin-right: auto; }
  .cs-head button { font: 600 12px/1 -apple-system, sans-serif; border: 0; border-radius: 6px; padding: 7px 10px; cursor: pointer; background: #e8ecf2; color: #1f2530; }
  .cs-head button.on { background: #1f2530; color: #fff; }
  .cs-head .x { font-size: 15px; padding: 5px 10px; }
  .cs-stage { position: relative; flex: 1; min-height: 0; }
  .cs-stage.dark { background: radial-gradient(ellipse at 50% 40%, #233049 0%, #141a26 70%); }
  .cs-stage.light { background: #fbfcfd; }
  .cs-stage canvas { display: block; }
  .cs-lab { font: 600 12px/1.2 -apple-system, sans-serif; white-space: nowrap; pointer-events: none; }
  .cs-stage.dark .cs-lab { color: #eef2f7; text-shadow: 0 1px 3px rgba(0,0,0,.8); }
  .cs-stage.light .cs-lab { color: #1f2530; text-shadow: 0 1px 2px #fff, 0 0 4px #fff; }
  .cs-lab.project { font-size: 13.5px; font-weight: 700; }
  .cs-lab.material { font-size: 11px; padding: 2px 6px; border-radius: 4px; color: #1f2530 !important; text-shadow: none !important; }
  .cs-lab.dim { opacity: .25; }
  .cs-tip { position: absolute; max-width: 300px; background: rgba(31,37,48,.95); color: #eef2f7; padding: 8px 10px; border-radius: 8px;
            font-size: 12px; line-height: 1.4; pointer-events: none; opacity: 0; transition: opacity .12s; z-index: 3; }
  .cs-tip.on { opacity: 1; }
  .cs-tip b { display: block; font-size: 12.5px; margin-bottom: 2px; }
  .cs-tip .h { color: #b8c0cf; font-size: 11.5px; margin-top: 3px; }
  .cs-legend { position: absolute; left: 12px; bottom: 12px; display: flex; flex-wrap: wrap; gap: 6px 12px; max-width: 70%; padding: 7px 10px;
               border-radius: 8px; font-size: 11.5px; }
  .cs-stage.dark .cs-legend { background: rgba(20,26,38,.75); color: #d6dce6; }
  .cs-stage.light .cs-legend { background: rgba(255,255,255,.9); color: #3d4555; box-shadow: 0 1px 3px rgba(0,0,0,.1); }
  .cs-legend i { display: inline-block; vertical-align: -1px; margin-right: 5px; border-radius: 50%; }
  .cs-legend .bk { border-radius: 2px; }
  .cs-legend .ln { border-radius: 3px; height: 4px !important; vertical-align: 2px; }
  .cs-hint { position: absolute; right: 12px; bottom: 12px; font-size: 11.5px; }
  .cs-stage.dark .cs-hint { color: #9aa6b8; }
  .cs-stage.light .cs-hint { color: #5b6475; }
  @media (prefers-reduced-motion: reduce) { .cs-tip { transition: none; } }
  ` }));
}

// ---------- the graph ----------

function buildGraph(state) {
  const nodes = [], edges = [], at = {};
  const add = (n) => { at[n.id] = nodes.length; nodes.push(n); return n; };
  const link = (a, b, kind, text = "") => {
    if (at[a] === undefined || at[b] === undefined || a === b) return;
    edges.push({ a: at[a], b: at[b], kind, text });
  };
  const projects = state?.projects || [];
  for (const p of projects)
    add({ id: "p:" + p.slug, kind: "project", label: p.title, color: STATUS_PROJECT[p.status] ?? 0x9aa3b2, mass: 8, data: p });
  for (const p of projects) {
    for (const t of p.tasks || []) {
      add({ id: "t:" + t.id, kind: "task", label: t.id, status: t.status, mass: 1, data: t, project: p.slug });
      link("p:" + p.slug, "t:" + t.id, "task");
    }
    for (const l of p.lists || []) {
      add({ id: "l:" + l.id, kind: "list", label: l.id, color: BOOK, mass: 1, data: l, project: p.slug });
      link("p:" + p.slug, "l:" + l.id, "list");
    }
  }
  for (const p of projects) {                                          // materials, from each project's metro-map lines
    const lines = p.map?.lines || [];
    for (const ln of lines) {
      const key = "m:" + ln.material;
      if (at[key] === undefined) add({ id: key, kind: "material", label: ln.material, color: parseInt(elementColor(ln.element).slice(1), 16),
                                       element: ln.element, mass: 3, data: { material: ln.material, projects: [], tasks: [] } });
      const m = nodes[at[key]];
      if (!m.data.projects.includes(p.slug)) { m.data.projects.push(p.slug); link(key, "p:" + p.slug, "material"); }
      for (const st of p.map?.stations || [])
        if ((st.lines || []).includes(ln.id))
          for (const tid of st.tasks || [])
            if (!m.data.tasks.includes(tid) && at["t:" + tid] !== undefined) { m.data.tasks.push(tid); link(key, "t:" + tid, "material-task"); }
    }
  }
  const seen = {};
  for (const p of projects)                                            // related projects: one arc per pair, both reasons
    for (const r of p.related || []) {
      const k = [p.slug, r.slug].sort().join("|");
      if (seen[k]) { seen[k].text += "\n" + p.title + ": " + r.text; continue; }
      if (at["p:" + r.slug] === undefined) continue;
      seen[k] = { a: at["p:" + p.slug], b: at["p:" + r.slug], kind: "related", text: p.title + ": " + r.text };
      edges.push(seen[k]);
    }
  for (const p of projects)                                            // task to task, from each task's own record
    for (const t of p.tasks || [])
      for (const u of t.uses || []) link("t:" + t.id, "t:" + u.id, u.kind === "inputs" ? "uses" : "builds", `${t.id.split("-")[0]} ${u.kind === "inputs" ? "reused inputs from" : "built on"} ${u.id.split("-")[0]}`);
  const seenData = {};
  for (const p of projects)                                            // projects linked by that work: teal arcs, beside the written gold ones
    for (const d of p.data_links || []) {
      if (at["p:" + d.slug] === undefined) continue;
      const k = [p.slug, d.slug].sort().join("|");
      if (seenData[k]) { seenData[k].text += "\n" + d.via.join(", "); continue; }
      seenData[k] = { a: at["p:" + p.slug], b: at["p:" + d.slug], kind: "data", text: d.via.join(", ") };
      edges.push(seenData[k]);
    }
  return { nodes, edges };
}

function rng(seed) {                                                   // mulberry32: the same layout every time
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const REST = { task: 4.2, list: 3.4, material: 8.5, "material-task": 7.5, related: 26, data: 26, uses: 5, builds: 6 };
const STIFF = { task: 0.09, list: 0.09, material: 0.04, "material-task": 0.008, related: 0.01, data: 0.004, uses: 0.012, builds: 0.004 };

function layout(g, flat) {
  const rand = rng(1001), n = g.nodes.length, P = g.nodes.map(() => new THREE.Vector3());
  const projects = g.nodes.map((v, i) => (v.kind === "project" ? i : -1)).filter((i) => i >= 0);
  projects.forEach((i, k) => {                                         // projects start on a circle
    const a = (k / Math.max(1, projects.length)) * Math.PI * 2;
    P[i].set(Math.cos(a) * 14, flat ? Math.sin(a) * 9 : (rand() - 0.5) * 6, flat ? 0 : Math.sin(a) * 14);
  });
  g.nodes.forEach((v, i) => {
    if (v.kind === "project") return;
    const home = v.project ? g.nodes.findIndex((x) => x.id === "p:" + v.project) : -1;
    const base = home >= 0 ? P[home] : new THREE.Vector3();
    P[i].set(base.x + (rand() - 0.5) * 6, base.y + (rand() - 0.5) * 6, flat ? 0 : base.z + (rand() - 0.5) * 6);
  });
  for (const i of g.nodes.map((v, i) => (v.kind === "material" ? i : -1)).filter((i) => i >= 0)) {  // materials between their projects
    const ps = g.edges.filter((e) => e.kind === "material" && (e.a === i || e.b === i)).map((e) => P[e.a === i ? e.b : e.a]);
    if (ps.length) P[i].copy(ps.reduce((s, p) => s.add(p), new THREE.Vector3()).multiplyScalar(1 / ps.length))
      .add(new THREE.Vector3((rand() - 0.5) * 3, (rand() - 0.5) * 3, flat ? 0 : (rand() - 0.5) * 3));
  }
  const F = P.map(() => new THREE.Vector3()), d = new THREE.Vector3();
  for (let it = 0; it < 520; it++) {
    const cool = 1 - it / 560;
    F.forEach((f) => f.set(0, 0, 0));
    for (let i = 0; i < n; i++)
      for (let j = i + 1; j < n; j++) {                                // everyone pushes everyone (projects push harder)
        d.subVectors(P[i], P[j]);
        const r2 = Math.max(d.lengthSq(), 0.04);
        const both = g.nodes[i].kind === "project" && g.nodes[j].kind === "project";
        const k = (both ? 700 : g.nodes[i].kind === "material" && g.nodes[j].kind === "material" ? 40 : 10) / r2;
        d.normalize().multiplyScalar(k);
        F[i].add(d); F[j].sub(d);
      }
    for (const e of g.edges) {                                         // springs along every link
      d.subVectors(P[e.b], P[e.a]);
      const len = d.length() || 0.001, k = STIFF[e.kind] * (len - REST[e.kind]);
      d.multiplyScalar(k / len);
      F[e.a].add(d); F[e.b].sub(d);
    }
    for (let i = 0; i < n; i++) {
      F[i].addScaledVector(P[i], -0.004);                              // a weak pull to the centre
      if (flat) F[i].z = -P[i].z;
      const step = F[i].multiplyScalar(cool / g.nodes[i].mass);
      if (step.length() > 1.2) step.setLength(1.2);
      P[i].add(step);
    }
  }
  const c = P.reduce((s, p) => s.add(p), new THREE.Vector3()).multiplyScalar(1 / Math.max(1, n));
  P.forEach((p) => p.sub(c));
  return P;
}

// ---------- the view ----------

export function openConstellation(state, ctx) {
  addStyles();
  const { esc, hex, STATUS_COLOR = {}, STATUS_TEXT = {} } = ctx;
  const theme = ctx.theme || "dark";
  const g = buildGraph(state);
  const P3 = layout(g, false), P2 = layout(g, true);
  const pos = P3.map((p) => p.clone());
  const nProjects = g.nodes.filter((v) => v.kind === "project").length, nMat = g.nodes.filter((v) => v.kind === "material").length;

  const modal = Object.assign(document.createElement("div"), { className: "cs-modal" });
  modal.innerHTML = `<div class="cs-panel"><div class="cs-head"><b>Connected work</b>` +
    `<span class="sub">${nProjects} projects · ${g.nodes.length - nProjects - nMat} tasks and lists · ${nMat} materials</span>` +
    `<button data-act="flat">Flat view</button><button data-act="spin">Spin</button><button data-act="reset">Reset view</button>` +
    `<button class="x" data-act="close" title="Close (Esc)">×</button></div>` +
    `<div class="cs-stage ${theme}"><div class="cs-tip"></div>` +
    `<div class="cs-legend">` +
    `<span><i style="width:12px;height:12px;background:#4f8ef7"></i>Active project</span>` +
    `<span><i style="width:12px;height:12px;background:#46c37b"></i>Done project</span>` +
    `<span><i style="width:8px;height:8px;background:${hex(STATUS_COLOR.done ?? 0x46c37b)}"></i>Task (status colour)</span>` +
    `<span><i style="width:10px;height:10px;background:#94e0e0"></i>Material (atom colour)</span>` +
    `<span><i class="bk" style="width:11px;height:8px;background:${hex(BOOK)}"></i>Reading list</span>` +
    `<span><i class="ln" style="width:18px;background:#ffcf5a"></i>Related (written by the lab master)</span>` +
    `<span><i class="ln" style="width:18px;background:#4fd1e0"></i>Linked by the work (from task records)</span>` +
    `<span><i class="ln" style="width:18px;background:#9fe3ec;height:2px !important"></i>Task built on task</span></div>` +
    `<div class="cs-hint">Drag to rotate · scroll to zoom · hover for details · click to open</div></div></div>`;
  const stage = modal.querySelector(".cs-stage"), tip = modal.querySelector(".cs-tip");
  document.body.appendChild(modal);

  const W = () => stage.clientWidth, H = () => stage.clientHeight;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(W(), H());
  stage.prepend(renderer.domElement);
  const labels = new CSS2DRenderer();
  labels.setSize(W(), H());
  Object.assign(labels.domElement.style, { position: "absolute", left: "0", top: "0", pointerEvents: "none", zIndex: "1" });
  stage.appendChild(labels.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, W() / H(), 0.1, 2000);
  scene.add(new THREE.HemisphereLight(0xffffff, theme === "dark" ? 0x334055 : 0xc8ccd6, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(20, 30, 25);
  scene.add(sun);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = !still();
  controls.dampingFactor = 0.08;
  controls.autoRotateSpeed = 0.6;

  // Meshes, labels and edges.
  const geos = { project: new THREE.SphereGeometry(SIZE.project, 40, 28), material: new THREE.SphereGeometry(SIZE.material, 32, 22),
                 task: new THREE.SphereGeometry(SIZE.task, 20, 14), list: new THREE.BoxGeometry(0.95, 0.72, 0.24) };   // a book standing up, readable from the front and from above
  const owned = [];                                                   // everything to dispose on close
  const meshes = g.nodes.map((v, i) => {
    const color = v.kind === "task" ? (STATUS_COLOR[v.status] ?? 0x9aa3b2) : v.color;
    const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.6, metalness: 0, transparent: true, opacity: 1,
                                                 emissive: v.kind === "project" ? color : 0x000000, emissiveIntensity: v.kind === "project" ? 0.18 : 0 });
    owned.push(mat);
    const m = new THREE.Mesh(geos[v.kind], mat);
    m.position.copy(pos[i]);
    m.userData.node = i;
    scene.add(m);
    if (v.kind === "project" || v.kind === "material") {
      const div = document.createElement("div");
      div.className = "cs-lab " + v.kind;
      div.textContent = v.label;
      if (v.kind === "material") div.style.background = "#" + color.toString(16).padStart(6, "0");
      const lab = new CSS2DObject(div);
      lab.position.set(0, SIZE[v.kind] + 0.55, 0);
      lab.center.set(0.5, 1);
      m.add(lab);
      m.userData.label = div;
    }
    return m;
  });
  const ARC = { related: true, data: true };
  const edgeMat = (kind) => {
    const m = kind === "related"
      ? new THREE.MeshStandardMaterial({ color: 0xffcf5a, emissive: 0xffb020, emissiveIntensity: 0.35, roughness: 0.5, metalness: 0, transparent: true, opacity: 0.85 })
      : kind === "data"
      ? new THREE.MeshStandardMaterial({ color: 0x4fd1e0, emissive: 0x1aa9c0, emissiveIntensity: 0.35, roughness: 0.5, metalness: 0, transparent: true, opacity: 0.8 })
      : new THREE.LineBasicMaterial({ color: kind === "uses" ? 0x9fe3ec : kind === "builds" ? 0x6fb8c6 : theme === "dark" ? 0x7d8aa1 : 0x9aa3b2, transparent: true,
                                      opacity: kind === "material-task" ? 0.28 : kind === "builds" ? 0.3 : kind === "uses" ? 0.7 : 0.55 });
    owned.push(m);
    return m;
  };
  const arc = (a, b, kind = "related") => {                           // a curve off the straight line: written links lift up, data links dip
    const mid = a.clone().add(b).multiplyScalar(0.5);
    mid.add(new THREE.Vector3(0, a.distanceTo(b) * (kind === "data" ? -0.16 : 0.22), 0));
    return new THREE.QuadraticBezierCurve3(a.clone(), mid, b.clone());
  };
  const lines = g.edges.map((e) => {
    let obj;
    if (ARC[e.kind]) obj = new THREE.Mesh(new THREE.TubeGeometry(arc(pos[e.a], pos[e.b], e.kind), 40, e.kind === "data" ? 0.1 : 0.13, 8, false), edgeMat(e.kind));
    else obj = new THREE.Line(new THREE.BufferGeometry().setFromPoints([pos[e.a], pos[e.b]]), edgeMat(e.kind));
    obj.userData.edge = e;
    scene.add(obj);
    return obj;
  });
  const syncEdges = () => lines.forEach((obj) => {
    const e = obj.userData.edge;
    obj.geometry.dispose();
    obj.geometry = ARC[e.kind] ? new THREE.TubeGeometry(arc(pos[e.a], pos[e.b], e.kind), 40, e.kind === "data" ? 0.1 : 0.13, 8, false)
                                        : new THREE.BufferGeometry().setFromPoints([pos[e.a], pos[e.b]]);
  });

  const fitView = (flat) => {                                         // frame every node
    const box = new THREE.Box3();
    pos.forEach((p) => box.expandByPoint(p));
    const center = box.getCenter(new THREE.Vector3());
    const dir = flat ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0.3, 0.8, 1).normalize();   // from above, so depth uses the height
    const right = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), dir).normalize(), up = new THREE.Vector3().crossVectors(dir, right);
    let w = 0, h = 0, depth = 0;
    pos.forEach((p) => {                                              // half-extents as the camera will see them
      const v = p.clone().sub(center);
      w = Math.max(w, Math.abs(v.dot(right))); h = Math.max(h, Math.abs(v.dot(up))); depth = Math.max(depth, Math.abs(v.dot(dir)));
    });
    const vfov = THREE.MathUtils.degToRad(camera.fov), hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
    const dist = Math.max((h + 7) / Math.tan(vfov / 2), (w + 9) / Math.tan(hfov / 2)) + depth * 0.35;   // room for the legend
    controls.target.copy(center);
    camera.position.copy(center).addScaledVector(dir, dist);
    camera.near = 0.1; camera.far = dist * 6; camera.updateProjectionMatrix();
    const sphere = { radius: Math.hypot(w, h, depth) };
    controls.update();
  };
  fitView(false);

  // Hover and focus: the node and its links stay bright, the rest fade.
  const neighbours = g.nodes.map(() => new Set());
  g.edges.forEach((e) => { neighbours[e.a].add(e.b); neighbours[e.b].add(e.a); });
  let focus = null;                                                   // a clicked material keeps its highlight
  const highlight = (i, edgeOnly) => {
    let keep = i === null ? (edgeOnly ? new Set([edgeOnly.a, edgeOnly.b]) : null) : new Set([i, ...neighbours[i]]);
    if (i !== null && g.nodes[i].kind === "material")                 // a material lights its projects' tasks too
      for (const j of neighbours[i]) if (g.nodes[j].kind === "project") neighbours[j].forEach((k) => g.nodes[k].kind !== "task" || keep.add(k));
    meshes.forEach((m, k) => {
      const on = !keep || keep.has(k);
      m.material.opacity = on ? 1 : 0.16;
      m.userData.label?.classList.toggle("dim", !on);
    });
    lines.forEach((obj) => {
      const e = obj.userData.edge;
      const on = !keep || (edgeOnly ? e === edgeOnly : keep.has(e.a) && keep.has(e.b) && (e.a === i || e.b === i || g.nodes[i].kind === "material"));
      obj.material.opacity = on ? (ARC[e.kind] ? 0.95 : e.kind === "material-task" ? 0.6 : 0.85) : (ARC[e.kind] ? 0.15 : 0.06);
    });
  };
  const tipFor = (hit) => {
    if (hit.edge) return hit.edge.kind === "data" ? `<b>Linked by the work</b>${esc(hit.edge.text).replace(/\n/g, "<br>")}<div class="h">From the tasks' own records</div>`
                                                  : `<b>Related projects</b>${esc(hit.edge.text).replace(/\n/g, "<br>")}<div class="h">Written by the lab master</div>`;
    const v = g.nodes[hit.node], d = v.data;
    if (v.kind === "project") return `<b>${esc(d.title)}</b>${esc(d.status)} · ${(d.tasks || []).length} tasks<div class="h">${esc(clip(d.goal, 180))}</div><div class="h">Click to open its map</div>`;
    if (v.kind === "task") return `<b>${esc(d.id.split("-")[0])} · ${esc(short(d.title))}</b>${esc(STATUS_TEXT[d.status] || d.status)}${d.headline ? `<div class="h">${esc(clip(d.headline, 200))}</div>` : ""}`;
    if (v.kind === "material") return `<b>${esc(d.material)}</b>Used by ${d.projects.length} project${d.projects.length === 1 ? "" : "s"} and ${d.tasks.length} task${d.tasks.length === 1 ? "" : "s"}<div class="h">Click to highlight everything that uses it</div>`;
    return `<b>${esc(d.id.split("-")[0])} · ${d.count} papers</b><div class="h">${esc(clip(d.prompt, 200))}</div><div class="h">Click to open the reading list</div>`;
  };
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
  const pick = (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, camera);
    const hits = ray.intersectObjects([...meshes, ...lines.filter((l) => l.isMesh)], false).filter((h) => h.object.material.opacity > 0.2 || focus === null);
    const h = hits[0];
    if (!h) return null;
    return h.object.userData.edge ? { edge: h.object.userData.edge } : { node: h.object.userData.node };
  };
  let hovered = null, downAt = null;
  const onMove = (e) => {
    const hit = pick(e);
    const key = hit ? (hit.edge ? "e" + g.edges.indexOf(hit.edge) : "n" + hit.node) : null;
    if (key !== hovered) {
      hovered = key;
      if (hit) highlight(hit.edge ? null : hit.node, hit.edge || null);
      else highlight(focus, null);
      renderer.domElement.style.cursor = hit ? "pointer" : "grab";
    }
    if (hit) {
      tip.innerHTML = tipFor(hit);
      const r = stage.getBoundingClientRect();
      tip.style.left = Math.min(r.width - 310, e.clientX - r.left + 14) + "px";
      tip.style.top = Math.min(r.height - 90, e.clientY - r.top + 16) + "px";
      tip.classList.add("on");
    } else tip.classList.remove("on");
  };
  const onDown = (e) => { downAt = [e.clientX, e.clientY]; };
  const onUp = (e) => {
    if (!downAt || Math.abs(e.clientX - downAt[0]) + Math.abs(e.clientY - downAt[1]) > 5) { downAt = null; return; }   // a drag, not a click
    downAt = null;
    const hit = pick(e);
    if (!hit || hit.edge) { focus = null; highlight(null, null); return; }
    const v = g.nodes[hit.node], d = v.data;
    if (v.kind === "project") { close(); ctx.openProject?.(d.slug); }
    else if (v.kind === "task") { if (ctx.openTask) { close(); ctx.openTask(d.id); } else if (d.notebook) window.open(d.notebook, "_blank"); }
    else if (v.kind === "list") { if (d.html) window.open(d.html, "_blank"); }
    else { focus = focus === hit.node ? null : hit.node; highlight(focus, null); }
  };
  renderer.domElement.addEventListener("pointermove", onMove);
  renderer.domElement.addEventListener("pointerdown", onDown);
  renderer.domElement.addEventListener("pointerup", onUp);
  renderer.domElement.addEventListener("pointerleave", () => { tip.classList.remove("on"); hovered = null; highlight(focus, null); });

  // Flat view and spin.
  let flat = false, morph = null;
  const setFlat = (on) => {
    flat = on;
    modal.querySelector('[data-act="flat"]').classList.toggle("on", on);
    const from = pos.map((p) => p.clone()), to = on ? P2 : P3;
    if (still()) { pos.forEach((p, i) => p.copy(to[i])); meshes.forEach((m, i) => m.position.copy(pos[i])); syncEdges(); fitView(on); return; }
    morph = { from, to, t0: performance.now(), dur: 650 };
  };
  modal.querySelectorAll(".cs-head button").forEach((b) => {
    b.onclick = () => {
      if (b.dataset.act === "close") return close();
      if (b.dataset.act === "flat") return setFlat(!flat);
      if (b.dataset.act === "reset") { focus = null; highlight(null, null); return fitView(flat); }
      if (b.dataset.act === "spin") { controls.autoRotate = !controls.autoRotate && !still(); b.classList.toggle("on", controls.autoRotate); }
    };
  });

  const onResize = () => {
    renderer.setSize(W(), H()); labels.setSize(W(), H());
    camera.aspect = W() / H(); camera.updateProjectionMatrix();
  };
  window.addEventListener("resize", onResize);
  renderer.setAnimationLoop(() => {
    if (morph) {
      const t = Math.min(1, (performance.now() - morph.t0) / morph.dur), k = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      pos.forEach((p, i) => p.lerpVectors(morph.from[i], morph.to[i], k));
      meshes.forEach((m, i) => m.position.copy(pos[i]));
      syncEdges();
      if (t === 1) { morph = null; fitView(flat); }
    }
    controls.update();
    renderer.render(scene, camera);
    labels.render(scene, camera);
  });

  if (ctx.test) window.__cs = {                                       // test page only: where a node is on screen
    screenOf: (id) => {
      const i = g.nodes.findIndex((v) => v.id === id), r = renderer.domElement.getBoundingClientRect();
      if (i < 0) return null;
      const v = pos[i].clone().project(camera);
      return { x: r.left + (v.x + 1) / 2 * r.width, y: r.top + (1 - v.y) / 2 * r.height };
    },
    ids: () => g.nodes.map((v) => v.id),
  };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey, true);
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  let closed = false;
  function close() {                                                   // free the WebGL context: the app has only a few
    if (closed) return;
    closed = true;
    renderer.setAnimationLoop(null);
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("resize", onResize);
    controls.dispose();
    lines.forEach((l) => l.geometry.dispose());
    Object.values(geos).forEach((x) => x.dispose());
    owned.forEach((m) => m.dispose());
    renderer.dispose();
    renderer.forceContextLoss();
    modal.remove();
  }
  return close;
}
