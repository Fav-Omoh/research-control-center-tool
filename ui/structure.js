// Crystal structures for the desk cards: a rotatable 3D view in a modal (openStructure) and small
// PNG thumbnails (structureThumb). Reads VASP POSCAR/CONTCAR files served by the hub. When rcc-structure
// exported extras next to the structure (analysis/<name>.view.json), the modal adds opt-in tools: a relaxation
// trajectory with energy and force per step, density isosurfaces with a variable level, moment arrows; Measure
// (distances, angles, dihedrals between the atoms shown) is always there.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { ConvexGeometry } from "three/addons/geometries/ConvexGeometry.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";

// The viewer's background: light by day, dark at night (body.night, ui/office.js; ui/night.css darkens its panels).
const stageColor = () => (document.body.classList.contains("night") ? 0x161b24 : 0xf4f6fa);

// ---------- elements: Jmol colours and Cordero covalent radii (Å) ----------
const ELEMENTS = {
  H: ["FFFFFF", 0.31], He: ["D9FFFF", 0.28], Li: ["CC80FF", 1.28], Be: ["C2FF00", 0.96], B: ["FFB5B5", 0.84],
  C: ["909090", 0.76], N: ["3050F8", 0.71], O: ["FF0D0D", 0.66], F: ["90E050", 0.57], Ne: ["B3E3F5", 0.58],
  Na: ["AB5CF2", 1.66], Mg: ["8AFF00", 1.41], Al: ["BFA6A6", 1.21], Si: ["F0C8A0", 1.11], P: ["FF8000", 1.07],
  S: ["FFFF30", 1.05], Cl: ["1FF01F", 1.02], Ar: ["80D1E3", 1.06], K: ["8F40D4", 2.03], Ca: ["3DFF00", 1.76],
  Sc: ["E6E6E6", 1.70], Ti: ["BFC2C7", 1.60], V: ["A6A6AB", 1.53], Cr: ["8A99C7", 1.39], Mn: ["9C7AC7", 1.39],
  Fe: ["E06633", 1.32], Co: ["F090A0", 1.26], Ni: ["50D050", 1.24], Cu: ["C88033", 1.32], Zn: ["7D80B0", 1.22],
  Ga: ["C28F8F", 1.22], Ge: ["668F8F", 1.20], As: ["BD80E3", 1.19], Se: ["FFA100", 1.20], Br: ["A62929", 1.20],
  Kr: ["5CB8D1", 1.16], Rb: ["702EB0", 2.20], Sr: ["00FF00", 1.95], Y: ["94FFFF", 1.90], Zr: ["94E0E0", 1.75],
  Nb: ["73C2C9", 1.64], Mo: ["54B5B5", 1.54], Tc: ["3B9E9E", 1.47], Ru: ["248F8F", 1.46], Rh: ["0A7D8C", 1.42],
  Pd: ["006985", 1.39], Ag: ["C0C0C0", 1.45], Cd: ["FFD98F", 1.44], In: ["A67573", 1.42], Sn: ["668080", 1.39],
  Sb: ["9E63B5", 1.39], Te: ["D47A00", 1.38], I: ["940094", 1.39], Xe: ["429EB0", 1.40], Cs: ["57178F", 2.44],
  Ba: ["00C900", 2.15], La: ["70D4FF", 2.07], Ce: ["FFFFC7", 2.04], Pr: ["D9FFC7", 2.03], Nd: ["C7FFC7", 2.01],
  Sm: ["8FFFC7", 1.98], Eu: ["61FFC7", 1.98], Gd: ["45FFC7", 1.96], Hf: ["4DC2FF", 1.75], Ta: ["4DA6FF", 1.70],
  W: ["2194D6", 1.62], Re: ["267DAB", 1.51], Os: ["266696", 1.44], Ir: ["175487", 1.41], Pt: ["D0D0E0", 1.36],
  Au: ["FFD123", 1.36], Hg: ["B8B8D0", 1.32], Tl: ["A6544D", 1.45], Pb: ["575961", 1.46], Bi: ["9E4FB5", 1.48],
};
const NONMETALS = new Set("H He B C N O F Ne Si P S Cl Ar Ge As Se Br Kr Sb Te I Xe".split(" "));
// Large A-site / spacer cations are drawn without bonds, so frameworks (TiO6, SiO4...) read clearly.
const SPACERS = new Set("Na K Rb Cs Ca Sr Ba La Ce Pr Nd Sm Eu Gd".split(" "));
const colorOf = (el) => "#" + (ELEMENTS[el]?.[0] ?? "FF1493");
const covOf = (el) => ELEMENTS[el]?.[1] ?? 1.5;
const radiusOf = (el) => 0.30 + 0.24 * covOf(el);                  // display radius, Å
const bondable = (a, b) => (NONMETALS.has(a) || NONMETALS.has(b)) && !SPACERS.has(a) && !SPACERS.has(b);
const bonded = (A, B, d) => bondable(A, B) && d > 0.4 && d <= 1.15 * (covOf(A) + covOf(B));
// Polarity (spin up / down, positive / negative lobes): the two poles of one diverging pair, the same in every tool.
const PLUS = "#eb6834", MINUS = "#2a78d6", INK = "#1f2530", MUTED = "#5b6475";

// ---------- parsing ----------
const cleanSpecies = (s) => (s.match(/^[A-Z][a-z]?/) || [s])[0];   // "Zr_sv" or "Zr_sv/abc" -> "Zr"
const numbers = (line) => line.trim().split(/\s+/).map(Number);
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a) => Math.hypot(a[0], a[1], a[2]);
const scale3 = (a, s) => [a[0] * s, a[1] * s, a[2] * s];

// The same Jmol colour per element everywhere (the project map's material lines use it too).
export const elementColor = (el) => "#" + ((ELEMENTS[el] || [])[0] || "B0B0B0");

export function parseStructure(text) {
  const lines = text.split(/\r?\n/);
  if (lines.length < 8) throw new Error("Not a POSCAR: too few lines.");
  const title = lines[0].trim();
  const factor = Number(lines[1].trim().split(/\s+/)[0]);
  let lattice = [2, 3, 4].map((i) => numbers(lines[i]).slice(0, 3));
  if (!Number.isFinite(factor) || lattice.flat().some((x) => !Number.isFinite(x))) throw new Error("Not a POSCAR: bad lattice.");
  const volume = Math.abs(dot(lattice[0], cross(lattice[1], lattice[2])));
  const s = factor < 0 ? Math.cbrt(-factor / volume) : factor;      // negative scale = target volume
  lattice = lattice.map((v) => scale3(v, s));
  let i = 5, tok = lines[i].trim().split(/\s+/), species = null;
  if (tok.every((t) => Number.isNaN(Number(t)))) { species = tok.map(cleanSpecies); tok = lines[++i].trim().split(/\s+/); }
  const counts = tok.map(Number);
  if (counts.some((n) => !Number.isInteger(n) || n < 0)) throw new Error("Not a POSCAR: bad atom counts.");
  if (!species) {                                                   // VASP4: species from the comment line, if it names them
    const guess = title.split(/[\s,;_-]+/).map(cleanSpecies).filter((x) => ELEMENTS[x]);
    if (guess.length !== counts.length) throw new Error("This POSCAR has no element names (VASP 4 format).");
    species = guess;
  }
  let mode = lines[++i].trim();
  if (/^s/i.test(mode)) mode = lines[++i].trim();                   // Selective dynamics
  const cartesian = /^[ck]/i.test(mode);
  const inv = invert3(lattice);
  const atoms = [];
  counts.forEach((n, k) => {
    for (let j = 0; j < n; j++) {
      const v = numbers(lines[++i]).slice(0, 3);
      if (v.length < 3 || v.some((x) => !Number.isFinite(x))) throw new Error("Not a POSCAR: bad coordinates.");
      const frac = cartesian ? mul3(scale3(v, s), inv) : v;
      atoms.push({ el: species[k], frac });
    }
  });
  return { title, lattice, species, counts, atoms };
}
function invert3(m) {                                               // rows are lattice vectors; frac = cart · inv
  const [a, b, c] = m, det = dot(a, cross(b, c));
  const r = [cross(b, c), cross(c, a), cross(a, b)].map((v) => scale3(v, 1 / det));
  return [[r[0][0], r[1][0], r[2][0]], [r[0][1], r[1][1], r[2][1]], [r[0][2], r[1][2], r[2][2]]];
}
const mul3 = (v, m) => [0, 1, 2].map((j) => v[0] * m[0][j] + v[1] * m[1][j] + v[2] * m[2][j]);
const toCart = (f, L) => [0, 1, 2].map((j) => f[0] * L[0][j] + f[1] * L[1][j] + f[2] * L[2][j]);

// XDATCAR (VASP's, or rcc-structure's for QE): every frame with its cell; the header repeats when the cell changes.
export function parseXdatcar(text) {
  const lines = text.split(/\r?\n/), frames = [];
  let i = 0, head = null;
  const header = (at) => {
    const s = Number(lines[at + 1].trim().split(/\s+/)[0]);
    const lattice = [2, 3, 4].map((k) => scale3(numbers(lines[at + k]).slice(0, 3), s));
    let tok = lines[at + 5].trim().split(/\s+/), species, next = at + 6;
    if (tok.every((t) => Number.isNaN(Number(t)))) { species = tok.map(cleanSpecies); tok = lines[at + 6].trim().split(/\s+/); next = at + 7; }
    const counts = tok.map(Number);
    if (!species) species = counts.map((_, k) => `X${k + 1}`);
    return { lattice, species, counts, next, n: counts.reduce((a, b) => a + b, 0) };
  };
  while (i < lines.length) {
    const s = lines[i].trim();
    if (!s) { i++; continue; }
    if (head && /^(direct|cartesian)/i.test(s)) {
      const inv = /^c/i.test(s) ? invert3(head.lattice) : null;
      const frac = [];
      for (let k = 1; k <= head.n; k++) { const v = numbers(lines[i + k]).slice(0, 3); frac.push(inv ? mul3(v, inv) : v); }
      if (frac.some((v) => v.length < 3 || v.some((x) => !Number.isFinite(x)))) throw new Error("Not an XDATCAR: bad coordinates.");
      frames.push({ lattice: head.lattice, frac });
      i += head.n + 1;
      continue;
    }
    head = header(i);
    i = head.next;
  }
  if (!frames.length) throw new Error("No frames in the trajectory.");
  const elements = head.species.flatMap((el, k) => Array(head.counts[k]).fill(el));
  return { frames, species: head.species, counts: head.counts, elements };
}

// rcc-structure's density file: "RCCDENS1", uint32 header length, JSON header, float32 values per channel (x fastest).
export function parseDensity(buf) {
  const magic = new TextDecoder().decode(new Uint8Array(buf, 0, 8));
  if (magic !== "RCCDENS1") throw new Error("Not an rcc-structure density file.");
  const len = new DataView(buf).getUint32(8, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 12, len)));
  const n = head.grid[0] * head.grid[1] * head.grid[2];
  const channels = head.channels.map((c, k) => ({ ...c, values: new Float32Array(buf, 12 + len + 4 * n * k, n) }));
  return { ...head, channels };
}

// ---------- geometry: vacuum axes, repeats, bonds ----------
function analyse(st) {
  const lengths = st.lattice.map(norm);
  const vacuum = [], cuts = [null, null, null];
  const frac = st.atoms.map((a) => a.frac.map((x) => { const w = ((x % 1) + 1) % 1; return w > 1 - 1e-5 ? 0 : w; }));
  for (let k = 0; k < 3; k++) {                                     // the largest empty gap along each axis
    const zs = frac.map((f) => f[k]).sort((p, q) => p - q);
    let gap = 1 - zs[zs.length - 1] + zs[0], cut = null;            // cut stays null while the gap spans the cell edge
    for (let j = 1; j < zs.length; j++) if (zs[j] - zs[j - 1] > gap) { gap = zs[j] - zs[j - 1]; cut = zs[j - 1] + gap / 2; }
    if (gap * lengths[k] > 6 && gap > 0.4) {
      vacuum.push(k);
      cuts[k] = cut;
      if (cut !== null) for (const f of frac) if (f[k] >= cut) f[k] -= 1;   // a layer straddling the cell edge stays in one piece
    }
  }
  return { lengths, vacuum, frac, cuts };
}
function formula(st) {
  const counts = {};
  st.atoms.forEach((a) => { counts[a.el] = (counts[a.el] || 0) + 1; });
  const gcd = (x, y) => (y ? gcd(y, x % y) : x);
  const g = Object.values(counts).reduce(gcd);
  return Object.entries(counts).map(([el, n]) => el + (n / g > 1 ? n / g : "")).join("");
}
function latticeLabel(lengths, vacuum) {
  const inPlane = [0, 1, 2].filter((k) => !vacuum.includes(k)).map((k) => lengths[k]);
  const f = (x) => x.toFixed(x < 10 ? 3 : 2).replace(/0+$/, "").replace(/\.$/, "");
  if (inPlane.every((x) => Math.abs(x - inPlane[0]) < 1e-3)) return `a = ${f(inPlane[0])} Å`;
  return "abc".split("").filter((_, k) => !vacuum.includes(k)).map((n, j) => `${n} = ${f(inPlane[j])}`).join(", ") + " Å";
}

// Atoms to draw: the repeated cells, then (VESTA style) the anion images each drawn cation needs to
// complete its coordination shell. Bulk cells also show atoms on both boundary faces, so a cubic
// perovskite has all 8 corners and 6 face centres; layers don't, which keeps their edges clean.
// Vacuum axes never repeat. Each drawn atom remembers its atom in the file (src).
function imageAtoms(st, info, repeat) {
  const tol = 1e-3, N = [0, 1, 2].map((k) => (info.vacuum.includes(k) ? 0 : repeat)), boundary = info.vacuum.length === 0;
  const base = [], extra = [];
  const shifts = (k, lo, hi) => (N[k] === 0 ? [0] : Array.from({ length: hi - lo + 1 }, (_, j) => lo + j));
  st.atoms.forEach((a, n) => {
    const f = info.frac[n];
    for (const i of shifts(0, -1, N[0])) for (const j of shifts(1, -1, N[1])) for (const k of shifts(2, -1, N[2])) {
      const g = [f[0] + i, f[1] + j, f[2] + k];
      const inside = [0, 1, 2].every((ax) => N[ax] === 0 || (g[ax] > -tol && (boundary ? g[ax] < N[ax] + tol : g[ax] < N[ax] - tol)));
      (inside ? base : extra).push({ el: a.el, frac: g, src: n });
    }
  });
  return { base, extra };
}

// Which atoms are drawn, the orientation and the centre. A trajectory keeps this fixed and only moves the atoms.
function model(st, repeat) {
  const info = analyse(st);
  const { base, extra } = imageAtoms(st, info, repeat);
  // Orientation: the layer normal (or c) points up; a points right.
  const L = st.lattice, ks = [0, 1, 2].filter((k) => !info.vacuum.includes(k));
  let up = info.vacuum.length === 1 ? cross(L[ks[0]], L[ks[1]]) : cross(L[0], L[1]);
  if (info.vacuum.length === 1 && dot(up, L[info.vacuum[0]]) < 0) up = scale3(up, -1);
  const Y = scale3(up, 1 / norm(up));
  const a0 = L[ks[0] ?? 0], ax = a0.map((x, j) => x - dot(a0, Y) * Y[j]);
  const X = scale3(ax, 1 / norm(ax)), Z = cross(X, Y);
  const world = (c) => new THREE.Vector3(dot(c, X), dot(c, Y), dot(c, Z));
  const atoms = base.slice(), pos = base.map((a) => world(toCart(a.frac, L)));
  const centres = atoms.map((a, n) => n).filter((n) => !NONMETALS.has(atoms[n].el) && !SPACERS.has(atoms[n].el));
  for (const a of extra) {                                          // complete the shells of the drawn cations
    if (!NONMETALS.has(a.el)) continue;
    const p = world(toCart(a.frac, L));
    if (centres.some((n) => bonded(atoms[n].el, a.el, pos[n].distanceTo(p)))) { atoms.push(a); pos.push(p); }
  }
  const box = new THREE.Box3();
  pos.forEach((p, n) => box.expandByPoint(p.clone().addScalar(radiusOf(atoms[n].el))).expandByPoint(p.clone().addScalar(-radiusOf(atoms[n].el))));
  return { st, info, atoms, world, center: box.getCenter(new THREE.Vector3()), repeat, slab: info.vacuum.length === 1 };
}

// The scene for a model; frame = { lattice, disp } moves every atom by its file atom's displacement (a trajectory).
function draw(m, { bonds, polyhedra, small = false }, frame = null, moments = null) {
  const { info, atoms, center } = m, L = frame ? frame.lattice : m.st.lattice;
  const pos = atoms.map((a) => m.world(toCart(frame ? a.frac.map((x, k) => x + frame.disp[a.src][k]) : a.frac, L)).sub(center));
  const group = new THREE.Group(), mats = {}, sphere = new THREE.SphereGeometry(1, 28, 18);
  const mat = (el) => (mats[el] ||= new THREE.MeshStandardMaterial({ color: colorOf(el), roughness: 0.55, metalness: 0 }));
  const ball = (el) => radiusOf(el) * (polyhedra ? (info.vacuum.length ? 0.55 : 0.7) : 1) * (SPACERS.has(el) ? 0.85 : 1) * (small ? 0.5 : 1);
  const meshes = atoms.map((a, n) => {
    const s = new THREE.Mesh(sphere, mat(a.el));
    s.position.copy(pos[n]);
    s.scale.setScalar(ball(a.el));
    s.userData.atom = n;
    group.add(s);
    return s;
  });
  const pairs = [], nbrs = atoms.map(() => []);
  for (let i = 0; i < atoms.length; i++) for (let j = i + 1; j < atoms.length; j++) {
    if (!bonded(atoms[i].el, atoms[j].el, pos[i].distanceTo(pos[j]))) continue;
    pairs.push([i, j]);
    nbrs[i].push(j); nbrs[j].push(i);
  }
  // Coordination polyhedra (VESTA style): around each metal whose anion shell is complete in the view.
  const polyGroup = new THREE.Group();
  const full = {};                                                  // element -> largest coordination seen
  atoms.forEach((a, n) => { if (!NONMETALS.has(a.el)) full[a.el] = Math.max(full[a.el] || 0, nbrs[n].length); });
  atoms.forEach((a, n) => {
    if (NONMETALS.has(a.el) || SPACERS.has(a.el) || nbrs[n].length < 4 || nbrs[n].length < full[a.el]) return;
    const geo = new ConvexGeometry(nbrs[n].map((j) => pos[j].clone()));
    const face = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: colorOf(a.el), roughness: 0.7, metalness: 0,
      transparent: true, opacity: 0.42, depthWrite: false, side: THREE.DoubleSide }));
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 1),
      new THREE.LineBasicMaterial({ color: new THREE.Color(colorOf(a.el)).multiplyScalar(0.55), transparent: true, opacity: 0.9 }));
    polyGroup.add(face, edges);
  });
  polyGroup.visible = polyhedra;
  group.add(polyGroup);
  const bondGroup = new THREE.Group();
  const stick = new THREE.CylinderGeometry(0.09, 0.09, 1, 12, 1);
  for (const [i, j] of pairs) {
    const mid = pos[i].clone().add(pos[j]).multiplyScalar(0.5);
    for (const [p, el] of [[pos[i], atoms[i].el], [pos[j], atoms[j].el]]) {   // two halves, each in its atom's colour
      const half = new THREE.Mesh(stick, mat(el));
      const dir = mid.clone().sub(p), len = dir.length();
      half.scale.set(1, len, 1);
      half.position.copy(p).add(mid).multiplyScalar(0.5);
      half.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
      bondGroup.add(half);
    }
  }
  bondGroup.visible = bonds;
  group.add(bondGroup);
  // Cell edges: the full box for bulk; for a layer, the in-plane cell drawn at the layer's middle.
  const f0 = info.vacuum.length ? info.frac.reduce((acc, f) => acc.map((x, k) => x + f[k] / info.frac.length), [0, 0, 0]) : [0, 0, 0];
  const corners = [], edges = [];
  const corner = (u) => m.world(toCart(u.map((x, k) => (info.vacuum.includes(k) ? f0[k] : x)), L)).sub(center);
  for (const u of [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, 0, 1], [0, 1, 1], [1, 1, 1]]) corners.push(u);
  for (let p = 0; p < 8; p++) for (let q = p + 1; q < 8; q++) {
    const diff = corners[p].map((x, k) => Math.abs(x - corners[q][k]));
    if (diff.reduce((s, x) => s + x) === 1 && diff.every((x, k) => !x || !info.vacuum.includes(k))) edges.push(corner(corners[p]), corner(corners[q]));
  }
  const lines = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(edges),
                                       new THREE.LineBasicMaterial({ color: 0x5b6475, transparent: true, opacity: 0.75 }));
  group.add(lines);
  if (moments) group.add(momentArrows(m, pos, moments));
  const points = atoms.map((a, n) => ({ p: pos[n], r: ball(a.el) }));
  return { group, points, pos, meshes, slab: info.vacuum.length === 1, info, bondGroup, polyGroup, hasPolyhedra: polyGroup.children.length > 0 };
}
const build = (st, opts) => draw(model(st, opts.repeat), opts);

// Magnetic moments as arrows through their atoms, length ∝ |m| (the longest 2 Å). Collinear moments point along
// the layer normal (or c): up for +, down for −. Noncollinear ones are drawn as the vectors they are (Cartesian).
const ARROW_MAX = 2.0, ARROW_MIN_MU = 0.01;
function momentArrows(m, pos, mo) {
  const group = new THREE.Group(), shaft = new THREE.CylinderGeometry(0.06, 0.06, 1, 10, 1), head = new THREE.ConeGeometry(0.16, 1, 16, 1);
  const mats = { up: new THREE.MeshStandardMaterial({ color: PLUS, roughness: 0.45 }), down: new THREE.MeshStandardMaterial({ color: MINUS, roughness: 0.45 }) };
  const yAxis = new THREE.Vector3(0, 1, 0);
  m.atoms.forEach((a, n) => {
    const v = mo.byAtom[a.src];
    if (v == null) return;
    const vec = Array.isArray(v) ? m.world(v) : new THREE.Vector3(0, v, 0), size = vec.length();
    if (size < ARROW_MIN_MU) return;
    const len = (size / mo.max) * ARROW_MAX, dir = vec.clone().normalize(), hl = Math.min(0.34, len * 0.45);
    const material = (Array.isArray(v) ? vec.y >= 0 : v > 0) ? mats.up : mats.down;
    const tail = pos[n].clone().addScaledVector(dir, -len / 2), tip = pos[n].clone().addScaledVector(dir, len / 2);
    const body = new THREE.Mesh(shaft, material);
    body.scale.set(1, len - hl, 1);
    body.position.copy(tail).addScaledVector(dir, (len - hl) / 2);
    body.quaternion.setFromUnitVectors(yAxis, dir);
    const cone = new THREE.Mesh(head, material);
    cone.scale.set(1, hl, 1);
    cone.position.copy(tip).addScaledVector(dir, -hl / 2);
    cone.quaternion.setFromUnitVectors(yAxis, dir);
    group.add(body, cone);
  });
  return group;
}

function lights(scene) {
  scene.add(new THREE.HemisphereLight(0xffffff, 0xb8c0cc, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.7);
  sun.position.set(4, 8, 6);
  scene.add(sun);
}
function aim(camera, view, margin = 1.08, angles = null) {
  const [az, el] = angles || (view.slab ? [0.26, 0.62] : [0.52, 0.36]);   // radians: a layer's thickness stays visible
  const dir = new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el));
  const right = new THREE.Vector3(0, 1, 0).cross(dir).normalize(), up = dir.clone().cross(right).normalize();
  const ty = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2), tx = ty * camera.aspect;
  let dist = 0;                                                     // nearest camera distance that keeps every ball in view
  for (const { p, r } of view.points) {
    const depth = p.dot(dir);
    dist = Math.max(dist, (Math.abs(p.dot(right)) + r) * margin / tx + depth + r, (Math.abs(p.dot(up)) + r) * margin / ty + depth + r);
  }
  camera.position.copy(dir.multiplyScalar(dist));
  camera.near = Math.max(dist / 100, 0.01); camera.far = dist * 10;
  camera.lookAt(0, 0, 0);
  camera.updateProjectionMatrix();
}
function dispose(object) {
  object.traverse((o) => {
    o.geometry?.dispose();
    (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m?.dispose());
  });
}
const defaultRepeat = (st, thumb) => (analyse(st).vacuum.length !== 1 ? 1 : st.atoms.length < 4 ? (thumb ? 2 : 3) : st.atoms.length < 12 ? 2 : 1);

// ---------- isosurfaces: surface nets on the periodic grid ----------
// One vertex per grid cell the surface crosses (the mean of its edge crossings), one quad per crossed grid edge.
// The grid is sampled with periodic wrap over the drawn range and padded with "outside", so lobes cut by the range
// are closed with flat caps. Returns a BufferGeometry in grid-index space (i, j, k) relative to start.
function surfaceNets(values, dims, start, count, level, sign) {
  const [nx, ny, nz] = dims, sx = count[0] + 2, sy = count[1] + 2, sz = count[2] + 2;
  const g = new Float32Array(sx * sy * sz).fill(-1);
  const mod = (a, n) => ((a % n) + n) % n;
  for (let k = 1; k < sz - 1; k++) {
    const gz = mod(start[2] + k - 1, nz) * nx * ny;
    for (let j = 1; j < sy - 1; j++) {
      const gy = gz + mod(start[1] + j - 1, ny) * nx, row = (k * sy + j) * sx;
      for (let i = 1; i < sx - 1; i++) g[row + i] = sign * values[gy + mod(start[0] + i - 1, nx)] - level;
    }
  }
  const cell = new Int32Array((sx - 1) * (sy - 1) * (sz - 1)).fill(-1), verts = [], index = [];
  const off = [0, 1, sx, sx + 1, sx * sy, sx * sy + 1, sx * sy + sx, sx * sy + sx + 1];
  const edges = [];
  for (let c = 0; c < 8; c++) for (const b of [1, 2, 4]) if (!(c & b)) edges.push([c, c | b]);
  const v = new Float32Array(8);
  for (let k = 0; k < sz - 1; k++) for (let j = 0; j < sy - 1; j++) for (let i = 0; i < sx - 1; i++) {
    const base = (k * sy + j) * sx + i;
    let mask = 0;
    for (let c = 0; c < 8; c++) { v[c] = g[base + off[c]]; if (v[c] > 0) mask |= 1 << c; }
    if (mask === 0 || mask === 255) continue;
    let px = 0, py = 0, pz = 0, n = 0;
    for (const [a, b] of edges) {
      if ((v[a] > 0) === (v[b] > 0)) continue;
      const t = v[a] / (v[a] - v[b]);
      px += (a & 1) + t * ((b & 1) - (a & 1)); py += ((a >> 1) & 1) + t * (((b >> 1) & 1) - ((a >> 1) & 1)); pz += ((a >> 2) & 1) + t * (((b >> 2) & 1) - ((a >> 2) & 1));
      n++;
    }
    cell[(k * (sy - 1) + j) * (sx - 1) + i] = verts.length / 3;
    verts.push(i + px / n - 1, j + py / n - 1, k + pz / n - 1);      // -1: back from the padded index to start-relative
  }
  const C = (i, j, k) => cell[(k * (sy - 1) + j) * (sx - 1) + i];
  const quad = (a, b, c, d, flip) => {
    if (a < 0 || b < 0 || c < 0 || d < 0) return;
    if (flip) index.push(a, d, c, a, c, b); else index.push(a, b, c, a, c, d);
  };
  // Each grid edge with a sign change gets the quad of the four cells around it (padded layers included, so cut
  // lobes close on both sides of the range).
  for (let k = 0; k < sz; k++) for (let j = 0; j < sy; j++) for (let i = 0; i < sx; i++) {
    const p = (k * sy + j) * sx + i, inside = g[p] > 0, inJ = j > 0 && j < sy - 1, inK = k > 0 && k < sz - 1, inI = i > 0 && i < sx - 1;
    if (i < sx - 1 && inJ && inK && (g[p + 1] > 0) !== inside) quad(C(i, j - 1, k - 1), C(i, j, k - 1), C(i, j, k), C(i, j - 1, k), !inside);   // x edge
    if (j < sy - 1 && inI && inK && (g[p + sx] > 0) !== inside) quad(C(i - 1, j, k - 1), C(i - 1, j, k), C(i, j, k), C(i, j, k - 1), !inside);  // y edge
    if (k < sz - 1 && inI && inJ && (g[p + sx * sy] > 0) !== inside) quad(C(i - 1, j - 1, k), C(i, j - 1, k), C(i, j, k), C(i - 1, j, k), !inside); // z
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
  geo.setIndex(index);
  return geo;
}

// Isosurfaces of one channel over the range the view draws, in the model's frame. Positive lobes at +level, and
// for signed channels negative lobes at −level.
function isosurfaces(m, dens, values, level, signed) {
  const group = new THREE.Group(), n = dens.grid, o = dens.origin || [0, 0, 0], info = m.info, L = m.st.lattice;
  const range = [0, 1, 2].map((k) => info.vacuum.includes(k) ? (info.cuts[k] === null ? [0, 1] : [info.cuts[k] - 1, info.cuts[k]]) : [0, m.repeat]);
  const start = range.map(([lo], k) => Math.ceil((lo - o[k]) * n[k] - 1e-6));
  const count = range.map(([, hi], k) => Math.floor((hi - o[k]) * n[k] + 1e-6) - start[k] + 1);
  const X = m.world([1, 0, 0]), Y = m.world([0, 1, 0]), Z = m.world([0, 0, 1]);   // Cartesian axes in the view
  const mtx = new THREE.Matrix4();                                  // grid index -> fraction -> Cartesian -> view
  const col = (k) => { const c = toCart([k === 0 ? 1 / n[0] : 0, k === 1 ? 1 / n[1] : 0, k === 2 ? 1 / n[2] : 0], L); return X.clone().multiplyScalar(c[0]).addScaledVector(Y, c[1]).addScaledVector(Z, c[2]); };
  const a = col(0), b = col(1), c = col(2);
  const t0 = m.world(toCart(start.map((s, k) => o[k] + s / n[k]), L)).sub(m.center);
  mtx.set(a.x, b.x, c.x, t0.x, a.y, b.y, c.y, t0.y, a.z, b.z, c.z, t0.z, 0, 0, 0, 1);
  for (const [sign, color] of signed ? [[1, PLUS], [-1, MINUS]] : [[1, PLUS]]) {
    const geo = surfaceNets(values, n, start, count, level, sign);
    if (!geo.index.count) { geo.dispose(); continue; }
    geo.applyMatrix4(mtx);
    geo.computeVertexNormals();
    group.add(new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.5, metalness: 0, transparent: true,
      opacity: 0.55, depthWrite: false, side: THREE.DoubleSide })));
  }
  return group;
}

// ---------- thumbnails: one shared offscreen renderer ----------
const thumbs = new Map();
let thumbRenderer = null;
export function structureThumb(url, { width = 220, height = 150 } = {}) {
  const key = `${url}|${width}x${height}`;
  if (!thumbs.has(key)) thumbs.set(key, (async () => {
    const st = parseStructure(await (await fetch(url, { cache: "no-store" })).text());
    thumbRenderer ||= new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    thumbRenderer.setPixelRatio(2);
    thumbRenderer.setSize(width, height, false);
    thumbRenderer.setClearColor(0x000000, 0);
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(22, width / height);
    lights(scene);
    const view = build(st, { repeat: defaultRepeat(st, true), bonds: true, polyhedra: true });
    scene.add(view.group);
    aim(camera, view, 1.02);
    thumbRenderer.render(scene, camera);
    const png = thumbRenderer.domElement.toDataURL("image/png");
    dispose(view.group);
    return png;
  })().catch((err) => { thumbs.delete(key); throw err; }));
  return thumbs.get(key);
}

// ---------- the modal viewer ----------
let styled = false;
function addStyles() {
  if (styled) return;
  styled = true;
  document.head.appendChild(Object.assign(document.createElement("style"), { textContent: `
    .st-modal { position: fixed; inset: 0; z-index: 60; background: rgba(20,24,32,.55); display: flex; align-items: center; justify-content: center; }
    .st-panel { position: relative; width: 80vw; height: 80vh; background: #f4f6fa; border-radius: 12px; overflow: hidden;
                box-shadow: 0 12px 40px rgba(0,0,0,.35); font: 13px/1.35 -apple-system, "Inter", "Helvetica Neue", sans-serif; color: #1f2530; }
    .st-panel canvas { display: block; width: 100%; height: 100%; cursor: grab; }
    .st-panel.measuring canvas { cursor: crosshair; }
    .st-head { position: absolute; top: 12px; left: 16px; right: 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; pointer-events: none; }
    .st-head b { font-size: 15px; margin-right: auto; }
    .st-head button { pointer-events: auto; font: 600 12px/1 inherit; border: 0; border-radius: 6px; padding: 7px 10px; cursor: pointer;
                      background: #e3e7ee; color: #1f2530; }
    .st-head button.on { background: #1f2530; color: #fff; }
    .st-head .st-close { font-size: 16px; padding: 5px 10px; margin-left: 6px; }
    .st-head .st-gap { width: 6px; }
    .st-legend { position: absolute; left: 16px; bottom: 14px; background: rgba(255,255,255,.85); border-radius: 8px; padding: 8px 10px; }
    .st-legend .row { display: flex; gap: 12px; margin-bottom: 4px; }
    .st-legend i { display: inline-block; width: 11px; height: 11px; border-radius: 50%; margin-right: 5px; vertical-align: -1px;
                   box-shadow: inset 0 0 0 1px rgba(0,0,0,.15); }
    .st-legend small { color: #5b6475; }
    .st-hint { position: absolute; right: 16px; bottom: 14px; color: #5b6475; font-size: 11px; }
    .st-error { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; color: #b3413b; padding: 40px; text-align: center; }
    .st-labels { position: absolute; inset: 0; pointer-events: none; }
    .st-tag { font: 600 11px/1 -apple-system, sans-serif; color: #1f2530; background: rgba(255,255,255,.92); border-radius: 5px; padding: 4px 6px;
              box-shadow: 0 1px 3px rgba(0,0,0,.18); white-space: nowrap; }
    .st-tag.atom { font-weight: 500; color: #5b6475; background: rgba(255,255,255,.8); }
    .st-dock { position: absolute; right: 16px; top: 54px; width: 340px; display: flex; flex-direction: column; gap: 8px; max-height: calc(100% - 96px); overflow: auto; }
    .st-tool { background: rgba(255,255,255,.92); border-radius: 8px; padding: 9px 11px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }
    .st-tool h4 { margin: 0 0 6px; font-size: 12px; display: flex; align-items: center; gap: 8px; }
    .st-tool h4 span { margin-left: auto; font-weight: 400; color: #5b6475; }
    .st-tool small, .st-tool .muted { color: #5b6475; font-size: 11px; }
    .st-tool .line { margin: 3px 0; font-variant-numeric: tabular-nums; min-height: 17px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .st-tool button { font: 600 11px/1 inherit; border: 0; border-radius: 6px; padding: 6px 9px; cursor: pointer; background: #e3e7ee; color: #1f2530; }
    .st-tool button.on { background: #1f2530; color: #fff; }
    .st-tool .row { display: flex; align-items: center; gap: 8px; }
    .st-tool input[type=range] { flex: 1; accent-color: #1f2530; }
    .st-tool .sw { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 4px; vertical-align: -1px; }
    .st-tool ul { margin: 4px 0 0; padding: 0; list-style: none; }
    .st-tool li { display: flex; justify-content: space-between; gap: 8px; padding: 2px 0; border-top: 1px solid #edf0f5; font-variant-numeric: tabular-nums; }
    .st-tool li:first-child { border-top: 0; }
    .st-spark { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 6px; position: relative; }
    .st-spark svg { display: block; width: 100%; height: 46px; overflow: visible; cursor: pointer; }
    .st-spark .cap { font-size: 10.5px; color: #5b6475; margin-bottom: 2px; display: flex; flex-direction: column; }
    .st-spark .cap span:first-child { color: #1f2530; }
    .st-tip { position: absolute; pointer-events: none; background: #1f2530; color: #fff; font-size: 11px; padding: 5px 7px; border-radius: 5px;
              white-space: nowrap; transform: translate(-50%, -100%); margin-top: -6px; z-index: 2; display: none; }
  ` }));
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Two or more structures side by side with their rotation linked, so polytypes can be told apart
// (e.g. 1T vs 1H: top view shows six O around each Zr in 1T, three in 1H because the O sheets eclipse).
export async function openStructures(items, { title = "Compare" } = {}) {
  addStyles();
  if (!document.getElementById("st-cmp-style")) document.head.appendChild(Object.assign(document.createElement("style"), { id: "st-cmp-style", textContent: `
    .st-panes { position: absolute; inset: 52px 0 0 0; display: flex; }
    .st-pane { position: relative; flex: 1; min-width: 0; border-left: 1px solid #e2e6ee; }
    .st-pane:first-child { border-left: 0; }
    .st-pane canvas { display: block; width: 100%; height: 100%; }
    .st-cap { position: absolute; left: 12px; bottom: 12px; background: rgba(255,255,255,.92); border-radius: 8px; padding: 7px 10px;
              font: 12px/1.4 -apple-system, sans-serif; color: #1f2530; box-shadow: 0 1px 3px rgba(0,0,0,.1); max-width: 80%; }
    .st-cap b { display: block; font-size: 13px; }` }));
  const modal = Object.assign(document.createElement("div"), { className: "st-modal" });
  modal.innerHTML = `<div class="st-panel"><div class="st-head"><b>${esc(title)}</b></div><div class="st-panes"></div></div>`;
  document.body.appendChild(modal);
  const panel = modal.querySelector(".st-panel"), head = modal.querySelector(".st-head"), host = modal.querySelector(".st-panes");
  const panes = [];
  let observer = null, syncing = false;
  const close = () => {
    document.removeEventListener("keydown", onKey);
    observer?.disconnect();
    for (const q of panes) { q.renderer.setAnimationLoop(null); q.controls.dispose(); if (q.view) dispose(q.view.group); q.renderer.dispose(); q.renderer.forceContextLoss(); }
    modal.remove();
  };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  const closeBtn = Object.assign(document.createElement("button"), { className: "st-close", textContent: "×", title: "Close (Esc)" });
  closeBtn.onclick = close;
  let parsed;
  try {
    parsed = await Promise.all(items.map(async (it) => {
      const res = await fetch(it.url, { cache: "no-store" });
      if (!res.ok) throw new Error(`Couldn't load ${it.url} (${res.status}).`);
      return parseStructure(await res.text());
    }));
  } catch (err) {
    head.appendChild(closeBtn);
    panel.insertAdjacentHTML("beforeend", `<div class="st-error">${esc(err.message)}</div>`);
    return close;
  }
  const opts = { repeat: Math.max(...parsed.map(defaultRepeat)), bonds: true, polyhedra: true };
  parsed.forEach((st, k) => {
    const el = Object.assign(document.createElement("div"), { className: "st-pane" });
    host.appendChild(el);
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setClearColor(stageColor(), 1);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(22, 1);
    lights(scene);
    const controls = new OrbitControls(camera, renderer.domElement);   // no damping: linked panes stay exactly in step
    const info = analyse(st);
    el.insertAdjacentHTML("beforeend", `<div class="st-cap"><b>${esc(items[k].caption || items[k].title || "")}</b>` +
      `${esc(formula(st))} · ${st.atoms.length} atoms · ${esc(latticeLabel(info.lengths, info.vacuum))}${items[k].note ? `<br>${esc(items[k].note)}` : ""}</div>`);
    const q = { st, el, renderer, scene, camera, controls, view: null };
    controls.addEventListener("change", () => {                         // turn one, the others follow
      if (syncing) return;
      syncing = true;
      for (const o of panes) if (o !== q) {
        o.camera.position.copy(camera.position); o.camera.quaternion.copy(camera.quaternion);
        o.controls.target.copy(controls.target); o.controls.update();
      }
      syncing = false;
    });
    panes.push(q);
  });
  const fit = () => panes.forEach((q) => {
    const w = q.el.clientWidth, h = q.el.clientHeight;
    q.renderer.setSize(w, h, false);
    q.camera.aspect = w / h;
    q.camera.updateProjectionMatrix();
  });
  const show = (angles) => {                                            // rebuild every pane, same framing for all
    for (const q of panes) {
      if (q.view) { q.scene.remove(q.view.group); dispose(q.view.group); }
      q.view = build(q.st, opts);
      q.scene.add(q.view.group);
    }
    const far = panes.reduce((a, q) => (aim(q.camera, q.view, 1.2, angles), q.camera.position.length() > a.camera.position.length() ? q : a), panes[0]);
    for (const q of panes) { q.camera.position.copy(far.camera.position); q.camera.lookAt(0, 0, 0); q.controls.target.set(0, 0, 0); q.controls.update(); }
  };
  fit();
  show(null);
  const btn = (text, onclick, on) => { const b = Object.assign(document.createElement("button"), { textContent: text }); b.onclick = onclick; if (on) b.classList.add("on"); head.appendChild(b); return b; };
  const reps = [1, 2, 3].map((n) => btn(`${n}×${n}`, () => { opts.repeat = n; reps.forEach((b, j) => b.classList.toggle("on", j + 1 === n)); show(null); }, n === opts.repeat));
  const bondBtn = btn("Bonds", () => { opts.bonds = !opts.bonds; panes.forEach((q) => { q.view.bondGroup.visible = opts.bonds; }); bondBtn.classList.toggle("on", opts.bonds); }, true);
  if (panes.some((q) => q.view.hasPolyhedra)) {
    const polyBtn = btn("Polyhedra", () => { opts.polyhedra = !opts.polyhedra; polyBtn.classList.toggle("on", opts.polyhedra); show(null); }, true);
  }
  btn("Top view", () => show([0.26, 1.5]));
  btn("Side view", () => show([0.0, 0.03]));
  btn("Reset view", () => show(null));
  head.appendChild(closeBtn);
  observer = new ResizeObserver(fit);
  observer.observe(panel);
  panes.forEach((q) => q.renderer.setAnimationLoop(() => q.renderer.render(q.scene, q.camera)));
  return close;
}

// The viewer's extras: rcc-structure's manifest next to the structure (<name>.view.json), or the one a card names.
async function loadView(url, viewUrl) {
  const at = new URL(viewUrl || url.replace(/\.[^./]+$/, "") + ".view.json", location.href);
  try {
    const res = await fetch(at, { cache: "no-store" });
    if (!res.ok) return null;
    const view = await res.json();
    const file = (x) => (x?.file ? new URL(x.file, at).href : null);
    return { trajectory: view.trajectory && { ...view.trajectory, url: file(view.trajectory) }, moments: view.moments && { ...view.moments, url: file(view.moments) },
             density: view.density && { ...view.density, url: file(view.density) } };
  } catch { return null; }
}
const fmt = (x, d = 3) => (x == null ? "?" : Number(x).toFixed(d).replace("-", "−"));
const meV = (e) => (Math.abs(e) < 1 ? `${fmt(e * 1000, 1)} meV` : `${fmt(e, 3)} eV`);
const atomName = (m, n) => `${m.atoms[n].el}${m.atoms[n].src + 1}`;

export async function openStructure({ title, url, view: viewUrl = null }) {
  addStyles();
  const modal = document.createElement("div");
  modal.className = "st-modal";
  modal.innerHTML = `<div class="st-panel"><div class="st-head"><b>${esc(title || "Structure")}</b></div></div>`;
  document.body.appendChild(modal);
  const panel = modal.querySelector(".st-panel"), head = modal.querySelector(".st-head");
  let renderer = null, labels = null, controls = null, view = null, observer = null, timer = null, dock = null;
  const close = () => {
    document.removeEventListener("keydown", onKey);
    observer?.disconnect();
    clearInterval(timer);
    if (renderer) {
      renderer.setAnimationLoop(null);
      controls?.dispose();
      if (view) dispose(view.group);
      for (const g of [iso, overlay]) if (g) dispose(g);
      renderer.dispose();
      renderer.forceContextLoss();
    }
    modal.remove();
  };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  const closeBtn = Object.assign(document.createElement("button"), { className: "st-close", textContent: "×", title: "Close (Esc)" });
  closeBtn.onclick = close;

  let st, extras;
  try {
    const [res, ex] = await Promise.all([fetch(url, { cache: "no-store" }), loadView(url, viewUrl)]);
    if (!res.ok) throw new Error(`Couldn't load ${url} (${res.status}).`);
    st = parseStructure(await res.text());
    extras = ex;
  } catch (err) {
    head.appendChild(closeBtn);
    panel.insertAdjacentHTML("beforeend", `<div class="st-error">${esc(err.message)}</div>`);
    return close;
  }
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(stageColor(), 1);
  panel.prepend(renderer.domElement);
  labels = new CSS2DRenderer();
  labels.domElement.className = "st-labels";
  renderer.domElement.after(labels.domElement);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(22, 1);
  lights(scene);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.12;

  // State: the model (which atoms are drawn) changes with the repeat and the trajectory; a frame only moves atoms.
  const opts = { repeat: defaultRepeat(st), bonds: true, polyhedra: true };
  const S = { model: null, traj: null, k: 0, moments: null, showMoments: false, dens: null, chan: 0, level: null, measuring: false, picks: [], marks: [] };
  let iso = null, overlay = new THREE.Group();
  scene.add(overlay);
  const frameOf = () => (S.traj && S.k !== S.traj.frames.length - 1 ? S.traj.frames[S.k] : null);
  const redraw = () => {
    if (view) { scene.remove(view.group); dispose(view.group); }
    view = draw(S.model, { ...opts, small: S.showMoments || !!tools.density }, frameOf(), S.showMoments ? S.moments : null);   // small atoms: lobes and arrows show
    scene.add(view.group);
    refreshMarks();
    if (iso) iso.visible = !frameOf();
    tools.density?.note();
  };
  const show = (refit) => {
    S.model = model(S.traj ? S.traj.ref : st, opts.repeat);
    clearMarks();
    redraw();
    if (refit) { aim(camera, view, 1.25); controls.target.set(0, 0, 0); controls.update(); controls.saveState(); }   // room for header and legend
    tools.density?.surface();
  };
  const fit = () => {
    const w = panel.clientWidth, h = panel.clientHeight;
    renderer.setSize(w, h, false);
    labels.setSize(w, h);
    camera.aspect = w / h;
    const shift = dock?.childElementCount ? (dock.offsetWidth + 16) / 2 : 0;   // keep the structure clear of the tool panels
    if (shift) camera.setViewOffset(w, h, shift, 0, w, h); else camera.clearViewOffset();
    if (dock) dock.style.top = `${head.offsetHeight + 24}px`;
    camera.updateProjectionMatrix();
  };

  // ---------- Measure: 2 atoms a distance, 3 an angle, 4 a dihedral, between the drawn atoms (images included) ----------
  const tag = (text, cls = "") => new CSS2DObject(Object.assign(document.createElement("div"), { className: `st-tag ${cls}`, textContent: text }));
  const lineMat = new THREE.LineDashedMaterial({ color: INK, dashSize: 0.18, gapSize: 0.1, depthTest: false, transparent: true });
  const ringMat = new THREE.MeshBasicMaterial({ color: MINUS, transparent: true, opacity: 0.35, depthWrite: false });
  const ringGeo = new THREE.SphereGeometry(1, 24, 16);
  function measureValue(p) {
    if (p.length === 2) return { text: `${fmt(p[0].distanceTo(p[1]))} Å`, at: p[0].clone().add(p[1]).multiplyScalar(0.5) };
    if (p.length === 3) {
      const a = p[0].clone().sub(p[1]), b = p[2].clone().sub(p[1]);
      return { text: `${fmt(THREE.MathUtils.radToDeg(a.angleTo(b)), 1)}°`, at: p[1].clone().addScaledVector(a.normalize().add(b.normalize()).normalize(), 0.55) };
    }
    const b1 = p[1].clone().sub(p[0]), b2 = p[2].clone().sub(p[1]), b3 = p[3].clone().sub(p[2]);
    const n1 = b1.clone().cross(b2), n2 = b2.clone().cross(b3), m1 = n1.clone().cross(b2.clone().normalize());
    const deg = THREE.MathUtils.radToDeg(Math.atan2(m1.dot(n2), n1.dot(n2)));
    return { text: `${fmt(deg, 1)}° dihedral`, at: p[1].clone().add(p[2]).multiplyScalar(0.5) };
  }
  function refreshMarks() {
    overlay.clear();
    const pos = (n) => view.pos[n];
    for (const mk of S.marks) {
      const pts = mk.atoms.map(pos), r = measureValue(pts);
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat);
      line.computeLineDistances();
      line.renderOrder = 5;
      mk.label.element.textContent = r.text;
      mk.label.position.copy(r.at);
      mk.value = r.text;
      overlay.add(line, mk.label);
    }
    for (const n of S.picks) {
      const ring = new THREE.Mesh(ringGeo, ringMat);
      ring.position.copy(pos(n));
      ring.scale.setScalar(view.points[n].r * 1.45 + 0.08);
      const t = tag(atomName(S.model, n), "atom");
      t.position.copy(pos(n)).add(new THREE.Vector3(0, view.points[n].r + 0.35, 0));
      overlay.add(ring, t);
    }
    tools.measure?.list();
  }
  function clearMarks() { for (const mk of S.marks) mk.label.element.remove(); S.marks = []; S.picks = []; overlay.clear(); tools.measure?.list(); }
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  let down = null;
  renderer.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener("pointerup", (e) => {
    if (!S.measuring || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4 || e.button !== 0) return;
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(view.meshes, false)[0];
    if (hit) pick(hit.object.userData.atom);
  });
  function pick(n) {
    if (S.picks[S.picks.length - 1] === n) return;
    S.picks.push(n);
    const need = tools.measure.want;
    if (S.picks.length >= need) {
      S.marks.push({ atoms: S.picks.slice(0, need), label: tag("") });
      S.picks = [];
    }
    refreshMarks();
  }

  // ---------- the tools: header buttons, a panel each on the right ----------
  dock = Object.assign(document.createElement("div"), { className: "st-dock" });
  panel.appendChild(dock);
  new MutationObserver(fit).observe(dock, { childList: true });
  const tools = {};
  const toolPanel = (name) => { const el = Object.assign(document.createElement("div"), { className: "st-tool" }); el.dataset.tool = name; dock.appendChild(el); return el; };

  async function trajectoryOn() {
    const t = extras.trajectory, res = await fetch(t.url, { cache: "no-store" });
    if (!res.ok) throw new Error(`Couldn't load the trajectory (${res.status}).`);
    const x = parseXdatcar(await res.text());
    if (x.elements.length !== st.atoms.length) throw new Error(`The trajectory has ${x.elements.length} atoms, the structure ${st.atoms.length}.`);
    // Unwrap every atom along the path (each step the nearest image), then measure displacements from the last frame.
    const n = x.frames.length, u = [x.frames[0].frac.map((f) => f.slice())];
    for (let k = 1; k < n; k++) u.push(x.frames[k].frac.map((f, i) => f.map((v, a) => { const d = v - u[k - 1][i][a]; return u[k - 1][i][a] + d - Math.round(d); })));
    const last = x.frames[n - 1];
    const frames = x.frames.map((fr, k) => ({ lattice: fr.lattice, disp: u[k].map((f, i) => f.map((v, a) => v - u[n - 1][i][a])) }));
    const ref = { title: st.title, lattice: last.lattice, species: x.species, counts: x.counts, atoms: x.elements.map((el, i) => ({ el, frac: last.frac[i] })) };
    const steps = t.steps?.length ? t.steps : x.frames.map((_, k) => ({ step: k + 1, frame: k }));
    S.traj = { frames, ref, steps, runs: t.runs || [], byFrame: steps.filter((s) => s.frame != null).sort((a, b) => a.frame - b.frame) };
    S.k = n - 1;
    show(false);
    trajectoryPanel();
  }
  function trajectoryOff() { clearInterval(timer); timer = null; S.traj = null; show(false); tools.trajectory?.el.remove(); delete tools.trajectory; }
  function trajectoryPanel() {
    const T = S.traj, el = toolPanel("trajectory"), n = T.frames.length;
    const noPos = (T.runs || []).filter((r) => !r.positions);
    el.innerHTML = `<h4>Trajectory<span>${n} frame${n === 1 ? "" : "s"}${T.steps.length !== n ? ` · ${T.steps.length} ionic steps` : ""}</span></h4>` +
      `<div class="row"><button data-play title="Play the ionic steps">▶</button><input type="range" min="0" max="${n - 1}" step="1" value="${S.k}" aria-label="Frame"></div>` +
      `<div class="line" data-now></div><div class="line" data-e0></div><div class="line" data-fx></div><div class="line muted" data-run></div>` +
      `<div class="st-spark"><div><div class="cap"><span>Energy above the lowest</span><span data-er></span></div><svg data-e></svg></div>` +
      `<div><div class="cap"><span>Max force on free atoms</span><span data-fr></span></div><svg data-f></svg></div><div class="st-tip"></div></div>` +
      (noPos.length ? `<small>${noPos.map((r) => `Steps ${r.steps[0]} to ${r.steps[1]} (${esc(r.run)}): energies only, no positions (dashed).`).join(" ")}</small>` : "");
    const slider = el.querySelector("input"), play = el.querySelector("[data-play]");
    const E = T.steps.map((s) => s.E0 ?? s.energy ?? null), Emin = Math.min(...E.filter((e) => e != null));
    const setFrame = (k) => { S.k = Math.max(0, Math.min(n - 1, k)); slider.value = S.k; redraw(); describe(); };
    slider.oninput = () => setFrame(Number(slider.value));
    play.onclick = () => {
      if (timer) { clearInterval(timer); timer = null; play.textContent = "▶"; return; }
      if (S.k >= n - 1) setFrame(0);
      play.textContent = "❚❚";
      timer = setInterval(() => { if (S.k >= n - 1) { clearInterval(timer); timer = null; play.textContent = "▶"; return; } setFrame(S.k + 1); }, 140);
    };
    // Two small single-series charts on log scales: energy above the lowest step, and the largest force.
    const W = 150, H = 46, pad = 3, svgE = el.querySelector("[data-e]"), svgF = el.querySelector("[data-f]"), tip = el.querySelector(".st-tip");
    const xs = (i) => pad + (T.steps.length < 2 ? 0 : (i / (T.steps.length - 1)) * (W - 2 * pad));
    function spark(svg, vals, floor) {
      svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
      svg.setAttribute("preserveAspectRatio", "none");
      const ok = vals.map((v) => (v == null ? null : Math.log10(Math.max(v, floor)))), have = ok.filter((v) => v != null);
      if (!have.length) { svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle" font-size="10" fill="${MUTED}">not in this export</text>`; return null; }
      const lo = Math.min(...have), hi = Math.max(...have), ys = (v) => H - pad - ((v - lo) / (hi - lo || 1)) * (H - 2 * pad);
      let solid = "", dashed = "";
      for (let i = 1; i < vals.length; i++) {
        if (ok[i] == null || ok[i - 1] == null) continue;
        const seg = `M${xs(i - 1).toFixed(1)},${ys(ok[i - 1]).toFixed(1)}L${xs(i).toFixed(1)},${ys(ok[i]).toFixed(1)}`;
        if (T.steps[i].frame == null || T.steps[i - 1].frame == null) dashed += seg; else solid += seg;
      }
      svg.innerHTML = `<line x1="${pad}" x2="${W - pad}" y1="${H - 0.5}" y2="${H - 0.5}" stroke="#d9dee7" stroke-width="1"/>` +
        `<path d="${dashed}" fill="none" stroke="#9aa3b2" stroke-width="1.5" stroke-dasharray="2 3" vector-effect="non-scaling-stroke"/>` +
        `<path d="${solid}" fill="none" stroke="${MUTED}" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>` +
        `<line data-x y1="0" y2="${H}" stroke="${INK}" stroke-width="1" opacity=".35" vector-effect="non-scaling-stroke"/>` +
        `<circle data-dot r="4" fill="${MINUS}" stroke="#fff" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
      return { ys, ok };
    }
    const sE = spark(svgE, E.map((e) => (e == null ? null : e - Emin)), 1e-4), sF = spark(svgF, T.steps.map((s) => s.fmax ?? null), 1e-3);
    function mark(svg, s, i) {
      if (!s) return;
      const x = svg.querySelector("[data-x]"), d = svg.querySelector("[data-dot]");
      x.setAttribute("x1", xs(i)); x.setAttribute("x2", xs(i));
      d.style.display = s.ok[i] == null ? "none" : "";
      if (s.ok[i] != null) { d.setAttribute("cx", xs(i)); d.setAttribute("cy", s.ys(s.ok[i])); }
    }
    const energyText = (s) => (s.E0 != null ? `E0 ${fmt(s.E0, 4)} eV (${s.E0 - Emin < 5e-5 ? "lowest" : `+${meV(s.E0 - Emin)} above the lowest`})` : "No energy");
    const forceText = (s) => (s.fmax != null ? `Max force on free atoms ${fmt(s.fmax, 3)} eV/Å` : "");
    const stepText = (s) => [energyText(s), s.fmax != null ? `max force ${fmt(s.fmax, 3)} eV/Å` : ""].filter(Boolean).join(" · ");
    const range = (vals, unit, d) => { const v = vals.filter((x) => x != null); return v.length ? `${fmt(Math.min(...v), d)} to ${fmt(Math.max(...v), d)} ${unit}, log` : ""; };
    el.querySelector("[data-er]").textContent = E.some((e) => e != null) ? `up to ${meV(Math.max(...E.filter((e) => e != null)) - Emin)}, log` : "";
    el.querySelector("[data-fr]").textContent = range(T.steps.map((s) => s.fmax ?? null), "eV/Å", 2);
    function describe() {
      const s = T.byFrame[S.k] || { step: S.k + 1 }, i = T.steps.indexOf(s);
      el.querySelector("[data-now]").textContent = `Step ${s.step} of ${T.steps.length}${S.k === n - 1 ? " · the structure on the card" : ""}`;
      el.querySelector("[data-e0]").textContent = energyText(s);
      el.querySelector("[data-fx]").textContent = forceText(s);
      el.querySelector("[data-run]").textContent = s.run ? `${s.run}, its step ${s.run_step}` : "";
      mark(svgE, sE, i); mark(svgF, sF, i);
    }
    for (const svg of [svgE, svgF]) {                                      // hover: the step under the cursor; click: go to it
      const at = (e) => { const r = svg.getBoundingClientRect(); return Math.round(((e.clientX - r.left) / r.width * W - pad) / (W - 2 * pad) * (T.steps.length - 1)); };
      svg.onmousemove = (e) => {
        const i = Math.max(0, Math.min(T.steps.length - 1, at(e))), s = T.steps[i], box = el.querySelector(".st-spark").getBoundingClientRect();
        tip.style.display = "block";
        tip.style.left = `${e.clientX - box.left}px`; tip.style.top = `${e.clientY - box.top}px`;
        tip.textContent = `Step ${s.step}${s.frame == null ? " (no positions)" : ""} · ${stepText(s)}`;
      };
      svg.onmouseleave = () => { tip.style.display = "none"; };
      svg.onclick = (e) => {
        const i = Math.max(0, Math.min(T.steps.length - 1, at(e)));
        const near = T.byFrame.reduce((b, s) => (Math.abs(T.steps.indexOf(s) - i) < Math.abs(T.steps.indexOf(b) - i) ? s : b), T.byFrame[0]);
        if (near) setFrame(near.frame);
      };
    }
    tools.trajectory = { el, setFrame };
    describe();
  }

  async function momentsOn() {
    if (!S.moments) {
      const res = await fetch(extras.moments.url, { cache: "no-store" });
      if (!res.ok) throw new Error(`Couldn't load the moments (${res.status}).`);
      const data = await res.json(), byAtom = {};
      for (const r of data.atoms || []) if (r.poscar_index > 0) byAtom[r.poscar_index - 1] = r.magn;
      const size = (v) => (Array.isArray(v) ? Math.hypot(...v) : Math.abs(v));
      const rows = (data.atoms || []).filter((r) => r.poscar_index > 0);
      const top = rows.reduce((a, r) => (size(r.magn) > size(a?.magn ?? 0) ? r : a), null);
      S.moments = { byAtom, max: Math.max(top ? size(top.magn) : 0, 1e-9), top, data, nc: data.kind === "noncollinear" || rows.some((r) => Array.isArray(r.magn)),
                    small: rows.filter((r) => size(r.magn) < ARROW_MIN_MU).length };
    }
    S.showMoments = true;
    redraw();
    const M = S.moments, el = toolPanel("moments"), d = M.data;
    const total = Array.isArray(d.total) ? `(${d.total.map((x) => fmt(x, 2)).join(", ")})` : d.total != null ? fmt(d.total, 3) : null;
    el.innerHTML = `<h4>Magnetic moments<span>μB${d.source ? ` · ${esc(d.source)}` : ""}</span></h4>` +
      `<div class="line"><span class="sw" style="background:${PLUS}"></span>${M.nc ? "Up component (+)" : "Up (+)"} &nbsp; <span class="sw" style="background:${MINUS}"></span>${M.nc ? "Down component (−)" : "Down (−)"}</div>` +
      `<div class="line">Longest arrow ${ARROW_MAX} Å = ${fmt(M.max, 3)} μB${M.top ? ` (${esc(M.top.element)}${M.top.poscar_index})` : ""}</div>` +
      `<small>Length proportional to |m|. ${M.nc ? "Noncollinear: arrows are the moment vectors. " : "Collinear: arrows along the layer normal (c). "}` +
      `${M.small ? `${M.small} atom${M.small === 1 ? "" : "s"} under ${ARROW_MIN_MU} μB have no arrow. ` : ""}${total != null ? `Total ${total} μB.` : ""}</small>`;
    tools.moments = { el };
  }
  function momentsOff() { S.showMoments = false; redraw(); tools.moments?.el.remove(); delete tools.moments; }

  async function densityOn() {
    if (!S.dens) {
      const res = await fetch(extras.density.url, { cache: "no-store" });
      if (!res.ok) throw new Error(`Couldn't load the density (${res.status}).`);
      S.dens = parseDensity(await res.arrayBuffer());
      for (const c of S.dens.channels) {                               // level range and a starting level from |values|
        const vals = c.values, step = Math.max(1, Math.floor(vals.length / 40000)), sample = [];
        for (let i = 0; i < vals.length; i += step) sample.push(Math.abs(vals[i]));
        sample.sort((a, b) => a - b);
        c.absMax = Math.max(Math.abs(c.min), Math.abs(c.max));
        c.signed = c.min < -1e-6 * c.absMax && c.name !== "total";
        const q = (p) => sample[Math.min(sample.length - 1, Math.floor(p * sample.length))];
        c.start = c.signed ? Math.max(q(0.96), c.absMax * 0.02) : q(0.8);
        c.lo = c.absMax * 1e-4; c.hi = c.absMax * 0.98;
      }
      const d = S.dens.lattice;
      S.dens.mismatch = d.some((row, i) => row.some((x, j) => Math.abs(x - S.model.st.lattice[i][j]) > 0.01));
    }
    const D = S.dens, el = toolPanel("density");
    const names = { total: "Total", spin: "Spin", difference: "Difference" };
    el.innerHTML = `<h4>Density<span>grid ${D.grid.join("×")}</span></h4>` +
      `<div class="row" data-ch>${D.channels.map((c, k) => `<button data-k="${k}" title="${esc(c.label)}">${esc(names[c.name] || c.name)}</button>`).join("")}</div>` +
      `<div class="row" style="margin-top:6px"><small>Level</small><input type="range" min="0" max="1000" step="1" aria-label="Isosurface level"><span data-val class="line"></span></div>` +
      `<div class="line" data-key></div><small data-about></small><div class="line muted" data-note></div>`;
    const slider = el.querySelector("input[type=range]");
    const toLevel = (t, c) => c.lo * Math.pow(c.hi / c.lo, t / 1000), fromLevel = (v, c) => Math.round(1000 * Math.log(v / c.lo) / Math.log(c.hi / c.lo));
    let pending = 0;
    const setChannel = (k) => {
      S.chan = k;
      const c = D.channels[k];
      S.level = c.start;
      slider.value = fromLevel(S.level, c);
      el.querySelectorAll("[data-ch] button").forEach((b) => b.classList.toggle("on", Number(b.dataset.k) === k));
      el.querySelector("[data-about]").textContent = `${c.label}. In the cell: ${fmt(c.integral, 3)} ${c.integral_unit === "μB" ? "μB" : "e"}.`;
      surface();
    };
    function surface() {
      const c = D.channels[S.chan], unit = c.unit;
      el.querySelector("[data-val]").textContent = `${S.level.toPrecision(3)} ${unit}`;
      el.querySelector("[data-key]").innerHTML = c.signed
        ? `<span class="sw" style="background:${PLUS}"></span>+${S.level.toPrecision(3)} &nbsp; <span class="sw" style="background:${MINUS}"></span>−${S.level.toPrecision(3)} ${esc(unit)}`
        : `<span class="sw" style="background:${PLUS}"></span>${S.level.toPrecision(3)} ${esc(unit)} (${(S.level * 0.148185).toPrecision(3)} e/bohr³)`;
      if (iso) { scene.remove(iso); dispose(iso); }
      iso = isosurfaces(S.model, D, c.values, S.level, c.signed);
      iso.visible = !frameOf();
      scene.add(iso);
      note();
    }
    function note() {
      el.querySelector("[data-note]").textContent = frameOf() ? "The density belongs to the last frame; go to it to see the surface."
        : D.mismatch ? "This density's cell differs from the structure's by more than 0.01 Å." : "";
    }
    slider.oninput = () => {
      S.level = toLevel(Number(slider.value), D.channels[S.chan]);
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(surface);
    };
    el.querySelectorAll("[data-ch] button").forEach((b) => { b.onclick = () => setChannel(Number(b.dataset.k)); });
    tools.density = { el, surface, note, setChannel, setLevel: (v) => { S.level = v; slider.value = fromLevel(v, D.channels[S.chan]); surface(); } };
    redraw();
    setChannel(S.chan);
  }
  function densityOff() { if (iso) { scene.remove(iso); dispose(iso); iso = null; } tools.density?.el.remove(); delete tools.density; redraw(); }

  function measureOn() {
    S.measuring = true;
    panel.classList.add("measuring");
    const el = toolPanel("measure");
    el.innerHTML = `<h4>Measure<span>between the atoms shown</span></h4>` +
      `<div class="row"><button data-n="2" class="on">Distance</button><button data-n="3">Angle</button><button data-n="4">Dihedral</button>` +
      `<button data-clear style="margin-left:auto">Clear</button></div><small data-help></small><ul></ul>`;
    const help = () => { el.querySelector("[data-help]").textContent = `Click ${tools.measure.want} atoms${S.picks.length ? ` (${S.picks.length} picked)` : ""}. Images count as atoms, so periodic distances work.`; };
    el.querySelectorAll("[data-n]").forEach((b) => { b.onclick = () => {
      tools.measure.want = Number(b.dataset.n); S.picks = [];
      el.querySelectorAll("[data-n]").forEach((x) => x.classList.toggle("on", x === b)); refreshMarks();
    }; });
    el.querySelector("[data-clear]").onclick = clearMarks;
    tools.measure = { el, want: 2, list: () => {
      help();
      el.querySelector("ul").innerHTML = S.marks.map((mk) => `<li><span>${mk.atoms.map((n) => esc(atomName(S.model, n))).join("–")}</span><b>${esc(mk.value || "")}</b></li>`).join("");
    } };
    tools.measure.list();
  }
  function measureOff() { S.measuring = false; panel.classList.remove("measuring"); clearMarks(); tools.measure?.el.remove(); delete tools.measure; }

  fit();
  show(true);
  const info = analyse(st);
  const btn = (text, onclick, on, tip) => { const b = Object.assign(document.createElement("button"), { textContent: text, title: tip || "" }); b.onclick = onclick; if (on) b.classList.add("on"); head.appendChild(b); return b; };
  const reps = [1, 2, 3].map((n) => btn(info.vacuum.length === 1 || info.vacuum.length === 0 ? `${n}×${n}` + (info.vacuum.length ? "" : `×${n}`) : `${n}×`,
    () => { opts.repeat = n; reps.forEach((b, j) => b.classList.toggle("on", j + 1 === n)); show(true); }, n === opts.repeat));
  const bondBtn = btn("Bonds", () => { opts.bonds = !opts.bonds; view.bondGroup.visible = opts.bonds; bondBtn.classList.toggle("on", opts.bonds); }, true);
  if (view.hasPolyhedra) {
    const polyBtn = btn("Polyhedra", () => { opts.polyhedra = !opts.polyhedra; polyBtn.classList.toggle("on", opts.polyhedra); redraw(); }, true);
  }
  btn("Reset view", () => controls.reset());
  head.appendChild(Object.assign(document.createElement("span"), { className: "st-gap" }));
  const toggle = (text, tip, on, off) => {                              // an opt-in tool: button on, panel shown
    const b = btn(text, async () => {
      if (b.classList.contains("on")) { off(); b.classList.remove("on"); return; }
      b.disabled = true;
      try { await on(); b.classList.add("on"); } catch (err) { b.title = err.message; b.textContent = `${text} (failed)`; }
      b.disabled = false;
    }, false, tip);
    b.dataset.tool = text.toLowerCase();
    return b;
  };
  if (extras?.trajectory?.url) toggle("Trajectory", "Play the ionic steps of the relaxation", trajectoryOn, trajectoryOff);
  if (extras?.density?.url) toggle("Density", "Charge, spin or difference density as isosurfaces", densityOn, densityOff);
  if (extras?.moments?.url) toggle("Moments", "Magnetic moment arrows on the atoms", momentsOn, momentsOff);
  toggle("Measure", "Click atoms for distances, angles and dihedrals", measureOn, measureOff);
  head.appendChild(closeBtn);
  const els = [...new Set(st.atoms.map((a) => a.el))];
  panel.insertAdjacentHTML("beforeend",
    `<div class="st-legend"><div class="row">${els.map((el) => `<span><i style="background:${colorOf(el)}"></i>${esc(el)}</span>`).join("")}</div>` +
    `<small>${esc(formula(st))} · ${st.atoms.length} atom${st.atoms.length === 1 ? "" : "s"} · ${esc(latticeLabel(info.lengths, info.vacuum))}` +
    `${info.vacuum.length === 1 ? " · layer" : ""}</small></div><div class="st-hint">Drag to rotate · scroll to zoom · right-drag to pan</div>`);
  observer = new ResizeObserver(fit);
  observer.observe(panel);
  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); labels.render(scene, camera); });
  modal.rcc = { S, camera, renderer, pick, tools, get view() { return view; }, project: (n) => {   // for tests: where a drawn atom is on screen
    const v = view.pos[n].clone().project(camera), r = renderer.domElement.getBoundingClientRect();
    return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height];
  } };
  return close;
}
