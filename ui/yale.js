// Yale touches for the office: a Harkness Tower model, Handsome Dan, banners and pennants, the
// Edward A. Bouchet portrait and a New Haven elm. Built from boxes and canvas text in Yale Blue (Dan
// alive is Kenney's Cube Pets dog, dressed here): no logos or downloaded images (Yale's shield and
// wordmark are trademarks).
import * as THREE from "three";

export const YALE_BLUE = 0x00356b;
const BLUE = "#00356b", STONE = 0xd6cbb0, STONE_DARK = 0xb9ab8a, BRONZE = 0x86653a, WALNUT = 0x5a3a22, BRASS = 0xc9a34e;

// A box inside a local group (positions relative to the group, not the floor).
function part(g, [sx, sy, sz], [x, y, z], color, extra = {}) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz), new THREE.MeshStandardMaterial({ color, roughness: 0.8, ...extra }));
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  g.add(m);
  return m;
}
function cone(g, r, h, [x, y, z], color, sides = 4) {
  const m = new THREE.Mesh(new THREE.ConeGeometry(r, h, sides), new THREE.MeshStandardMaterial({ color, roughness: 0.8 }));
  m.position.set(x, y + h / 2, z);
  if (sides === 4) m.rotation.y = Math.PI / 4;
  m.castShadow = true;
  g.add(m);
  return m;
}
// Recolour a loaded model by material name, e.g. { leafsGreen: 0x5c8a3a }.
function recolor(obj, colors) {
  obj.traverse((o) => {
    if (!o.isMesh) return;
    o.material = [].concat(o.material).map((m) => {
      if (!(m.name in colors)) return m;
      const c = m.clone();
      c.color.set(colors[m.name]);
      return c;
    });
    if (o.material.length === 1) o.material = o.material[0];
  });
}
function local(parent, x, y, z, rot = 0) {
  const g = new THREE.Group();
  g.userData.y = 0;                                                           // children are placed relative to it
  g.position.set(x, parent.userData.y + y, z);
  g.rotation.y = rot;
  parent.add(g);
  return g;
}

// A flat picture drawn on a canvas. rot 0 faces +z (the back wall), rot π/2 faces +x (the left wall).
function picture(parent, w, h, draw, [x, y, z], rot = 0, px = 256) {
  const c = document.createElement("canvas");
  c.width = px; c.height = Math.round(px * h / w);
  draw(c.getContext("2d"), c.width, c.height);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
                           new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85, transparent: true, alphaTest: 0.5 }));
  m.position.set(x, parent.userData.y + y, z);
  m.rotation.y = rot;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}
function serif(ctx, text, size, x, y, color, weight = "bold") {
  ctx.fillStyle = color;
  ctx.font = `${weight} ${size}px Georgia, "Times New Roman", serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, x, y);
}

// A hanging banner with a swallowtail, on a short rod.
function banner(parent, lines, [x, y, z], rot = 0, w = 0.34, h = 0.66) {
  picture(parent, w, h, (ctx, W, H) => {
    ctx.fillStyle = BLUE;
    ctx.beginPath();
    ctx.moveTo(0, 0); ctx.lineTo(W, 0); ctx.lineTo(W, H); ctx.lineTo(W / 2, H * 0.86); ctx.lineTo(0, H);
    ctx.closePath(); ctx.fill();
    ctx.strokeStyle = "#f4efe2"; ctx.lineWidth = W * 0.025;
    ctx.strokeRect(W * 0.07, W * 0.07, W * 0.86, H * 0.72);
    lines.forEach(([text, size, at]) => serif(ctx, text, W * size, W / 2, H * at, "#ffffff"));
  }, [x, y, z], rot);
  const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, w + 0.08, 6), new THREE.MeshStandardMaterial({ color: BRASS, roughness: 0.5 }));
  rod.rotation.z = Math.PI / 2;
  rod.rotation.y = rot;
  rod.position.set(x, parent.userData.y + y + h / 2 + 0.01, z);
  parent.add(rod);
}

// A felt pennant: blue triangle, white serif "YALE".
function pennant(parent, [x, y, z], rot = 0, w = 0.62, h = 0.22) {
  picture(parent, w, h, (ctx, W, H) => {
    ctx.fillStyle = "#f4efe2"; ctx.fillRect(0, 0, W * 0.05, H);
    ctx.fillStyle = BLUE;
    ctx.beginPath(); ctx.moveTo(W * 0.05, 0); ctx.lineTo(W, H / 2); ctx.lineTo(W * 0.05, H); ctx.closePath(); ctx.fill();
    serif(ctx, "YALE", H * 0.5, W * 0.4, H * 0.53, "#ffffff");
  }, [x, y, z], rot, 320);
}

// A small brass plaque with one or two lines of engraved text.
function plaque(parent, lines, [x, y, z], rot = 0, w = 0.3, h = 0.07) {
  picture(parent, w, h, (ctx, W, H) => {
    ctx.fillStyle = "#c9a34e"; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = "#8a6a2a"; ctx.lineWidth = H * 0.06; ctx.strokeRect(H * 0.05, H * 0.05, W - H * 0.1, H - H * 0.1);
    lines.forEach(([text, size, at]) => serif(ctx, text, H * size, W / 2, H * at, "#3a2a10"));
  }, [x, y, z], rot, 384);
}

// Harkness Tower, about 1:120: square gothic tiers with corner pinnacles and an octagonal crown.
function harkness(parent, x, z) {
  const g = local(parent, x, 0, z);
  part(g, [0.46, 0.34, 0.46], [0, 0.17, 0], WALNUT);                        // display plinth
  part(g, [0.5, 0.03, 0.5], [0, 0.35, 0], 0x3f2918);
  const base = 0.365;
  const tiers = [[0.28, 0.34], [0.23, 0.2], [0.19, 0.16]];                   // [width, height]
  let y = base;
  for (const [n, [w, h]] of tiers.entries()) {
    part(g, [w, h, w], [0, y + h / 2, 0], n % 2 ? STONE_DARK : STONE);
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) {                    // corner buttresses and pinnacles
      part(g, [0.04, h, 0.04], [sx * w / 2, y + h / 2, sz * w / 2], STONE_DARK);
      cone(g, 0.022, 0.07, [sx * w / 2, y + h, sz * w / 2], STONE);
    }
    const lancets = n === 0 ? 2 : 1;                                        // tall pointed windows on the two visible faces
    for (let k = 0; k < lancets; k++) {
      const off = lancets === 1 ? 0 : (k - 0.5) * w * 0.38;
      part(g, [0.028, h * 0.55, 0.006], [off, y + h * 0.52, w / 2 + 0.003], 0x2f3642);
      part(g, [0.006, h * 0.55, 0.028], [w / 2 + 0.003, y + h * 0.52, off], 0x2f3642);
    }
    y += h;
  }
  const crown = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.09, 0.15, 8), new THREE.MeshStandardMaterial({ color: STONE, roughness: 0.8 }));
  crown.position.set(0, y + 0.075, 0);
  crown.castShadow = true;
  g.add(crown);
  for (let k = 0; k < 8; k++) {
    const a = (k / 8) * Math.PI * 2;
    cone(g, 0.014, 0.08, [Math.cos(a) * 0.08, y + 0.15, Math.sin(a) * 0.08], STONE_DARK);
  }
  cone(g, 0.04, 0.12, [0, y + 0.15, 0], STONE_DARK, 8);
  plaque(g, [["HARKNESS TOWER", 0.42, 0.55]], [0, 0.2, 0.232], 0, 0.3, 0.06);
  plaque(g, [["HARKNESS TOWER", 0.42, 0.55]], [0.232, 0.2, 0], Math.PI / 2, 0.3, 0.06);
  return g;
}

// Handsome Dan, Yale's bulldog, as a bronze statue on a granite pedestal. Faces the viewer.
function handsomeDan(parent, x, z, y = 0) {
  const g = local(parent, x, y, z);
  part(g, [0.42, 0.3, 0.3], [0, 0.15, 0], 0x8c8f96);                        // pedestal
  part(g, [0.46, 0.04, 0.34], [0, 0.32, 0], 0x74777e);
  plaque(g, [["HANDSOME DAN", 0.46, 0.55]], [0, 0.17, 0.152], 0, 0.28, 0.06);
  const dog = new THREE.Group();
  dog.position.set(0, 0.34, 0);
  dog.scale.setScalar(1.3);
  dog.rotation.y = -0.2;                                                    // three-quarter view: face and flank
  g.add(dog);
  const bronze = (s, p, c = BRONZE) => part(dog, s, p, c, { roughness: 0.55 });
  const dark = 0x6a4c26, darker = 0x2a1f12;
  for (const [lx, lz] of [[0.1, -0.095], [0.1, 0.095]]) bronze([0.06, 0.09, 0.06], [lx, 0.045, lz]);   // wide, bowed front legs
  for (const [lx, lz] of [[-0.1, -0.06], [-0.1, 0.06]]) bronze([0.05, 0.07, 0.05], [lx, 0.035, lz]);  // short back legs
  bronze([0.22, 0.1, 0.14], [-0.04, 0.12, 0]);                                // body, tapering to the back
  bronze([0.13, 0.14, 0.24], [0.08, 0.14, 0]);                                // barrel chest, broad shoulders
  bronze([0.12, 0.11, 0.22], [0.17, 0.19, 0]);                                // wide, flat head held low
  bronze([0.13, 0.025, 0.2], [0.17, 0.25, 0], dark);                          // wrinkled brow
  bronze([0.05, 0.055, 0.13], [0.245, 0.175, 0]);                             // short, wide muzzle
  for (const sz of [-1, 1]) {
    bronze([0.055, 0.07, 0.05], [0.235, 0.15, sz * 0.075], dark);             // hanging jowls
    const ear = bronze([0.04, 0.02, 0.045], [0.14, 0.245, sz * 0.12], dark);  // small folded ears
    ear.rotation.x = sz * 0.6;
    bronze([0.008, 0.018, 0.022], [0.232, 0.215, sz * 0.055], darker);        // eyes
  }
  bronze([0.022, 0.028, 0.05], [0.272, 0.2, 0], darker);                      // nose
  bronze([0.015, 0.012, 0.09], [0.272, 0.148, 0], darker);                    // undershot mouth line
  bronze([0.03, 0.03, 0.03], [-0.16, 0.15, 0]);                               // stub tail
  return g;
}

// Handsome Dan alive, for the status lines (ui/cartoon.js): Kenney's Cube Pets dog (CC0) as Yale's bulldog, cream
// with fawn ears and patches, a stub tail and a Yale-blue sweater with a white "Y". The pack colours everything from
// one palette texture, a shaded 32 px column per colour (light at the top, darker below), and each part samples its
// column at its own height. Moving a part's u to another column recolours it in the pack's own shading.
// gltf: the loaded animal-dog.glb. Faces +z, feet at y 0, `height` tall. Returns the model and the parts that move.
const COLUMN = (x) => (x + 16) / 512;                                         // u at the middle of the column at pixel x
const FUR = COLUMN(160), CREAM = COLUMN(352), FAWN = COLUMN(288), WHITE = COLUMN(96);
export function yaleDan(gltf) {
  const root = gltf.scene.clone(true), hop = root.getObjectByName("root"), body = root.getObjectByName("body");
  const legs = ["leg-front-left", "leg-front-right", "leg-back-left", "leg-back-right"].map((n) => root.getObjectByName(n));
  for (const m of [body, ...legs]) m.geometry = m.geometry.clone();          // the cached model stays as it was
  for (const l of legs) repaint(l.geometry, null, CREAM);
  // The body mesh holds the head too: the cube, ears, eyes, muzzle, tongue and two patches on his left flank.
  const pieces = parts(body.geometry), fur = pieces.filter((q) => (q.u === FUR && q.box.max.y > 0.9) || q.box.min.x > 0.63);
  for (const q of fur) repaint(body.geometry, q.tris, q.box.min.y > 1 || q.box.min.x > 0.63 ? FAWN : CREAM);   // ears, flank
  const flank = fur.find((q) => q.box.min.x > 0.63 && q.box.min.y < 0.4);
  if (flank) {                                                                // the same patch again, round his left eye
    const eye = new THREE.Mesh(piece(body.geometry, flank.tris), body.material);
    eye.geometry.rotateY(-Math.PI / 2);                                       // from his flank onto his face
    eye.geometry.center();
    eye.scale.setScalar(1.35);
    eye.position.set(0.26, 0.76, 0.629);                                      // between the face (0.625) and the eye (0.635)
    body.add(eye);
  }
  // The sweater follows his rounded cube (a 1 x 1 square at y 0.125, an octagon cut by 0.31 from y 0.31), just outside
  // the fur: low under the muzzle, higher at his back. The "Y" lies on the slope of his chest.
  const blue = new THREE.MeshStandardMaterial({ color: YALE_BLUE, roughness: 0.85, vertexColors: true, side: THREE.DoubleSide });
  const top = [0.38, 0.4, 0.5, 0.56, 0.56, 0.5, 0.4, 0.38];                 // front, his left side, back, his right side
  const sweater = new THREE.Mesh(shade(band([[0.125, 0.512, 0], [0.312, 0.637, 0.32], [top, 0.637, 0.32]])), blue);
  const rib = new THREE.Mesh(paint(band([[top.map((y) => y - 0.045), 0.643, 0.322], [top, 0.643, 0.322]]), WHITE, 0.53, 0.56), body.material);
  const y = new THREE.Group();
  y.position.set(0, 0.215, 0.582);
  y.rotation.x = 0.59;
  for (const [w, h, x, at, a] of [[0.06, 0.08, 0, -0.04, 0], [0.055, 0.1, -0.036, 0.032, 0.6], [0.055, 0.1, 0.036, 0.032, -0.6]]) {
    const bar = new THREE.Mesh(paint(new THREE.BoxGeometry(w, h, 0.012), WHITE, 0.53, 0.56), body.material);
    bar.position.set(x, at, 0);
    bar.rotation.z = a;
    y.add(bar);
  }
  body.add(sweater, rib, y);
  const tail = new THREE.Group();                                             // a stub, up from his back
  tail.position.set(0, 1.0, -0.6);
  tail.rotation.order = "YXZ";
  tail.add(new THREE.Mesh(paint(new THREE.BoxGeometry(0.17, 0.17, 0.3).translate(0, 0, -0.12), CREAM, 0.55, 0.65), body.material));
  body.add(tail);
  root.traverse((o) => { if (o.isMesh) o.castShadow = o.receiveShadow = true; });
  return { root, hop, body, legs, tail, height: 1.6, bodyY: body.position.y };
}
// A mesh's connected pieces: triangles that share a corner position, with their bounding box and palette column.
function parts(geometry) {
  const pos = geometry.attributes.position, uv = geometry.attributes.uv, idx = geometry.index.array, up = [], seen = new Map();
  const find = (a) => { while (up[a] !== a) a = up[a] = up[up[a]]; return a; };
  for (let k = 0; k < pos.count; k++) {
    const key = `${pos.getX(k).toFixed(3)},${pos.getY(k).toFixed(3)},${pos.getZ(k).toFixed(3)}`;
    up[k] = seen.has(key) ? find(seen.get(key)) : k;
    seen.set(key, up[k]);
  }
  for (let t = 0; t < idx.length; t += 3) for (const k of [idx[t + 1], idx[t + 2]]) up[find(k)] = find(idx[t]);
  const out = new Map(), v = new THREE.Vector3();
  for (let t = 0; t < idx.length; t += 3) {
    const r = find(idx[t]);
    if (!out.has(r)) out.set(r, { tris: [], box: new THREE.Box3(), u: +uv.getX(idx[t]).toFixed(5) });
    const q = out.get(r);
    q.tris.push(t);
    for (let c = 0; c < 3; c++) q.box.expandByPoint(v.fromBufferAttribute(pos, idx[t + c]));
  }
  return [...out.values()];
}
// Moves the corners of some triangles (all when tris is null) to the palette column u, keeping their shading.
function repaint(geometry, tris, u) {
  const uv = geometry.attributes.uv, idx = geometry.index;
  if (!tris) for (let k = 0; k < uv.count; k++) uv.setX(k, u);
  else for (const t of tris) for (let c = 0; c < 3; c++) uv.setX(idx.getX(t + c), u);
}
// A new part in a palette column, shaded like the pack's parts: v from top (its top) to bottom (its foot).
function paint(geometry, u, top, bottom) {
  geometry.computeBoundingBox();
  const pos = geometry.attributes.position, uv = geometry.attributes.uv, { min, max } = geometry.boundingBox;
  for (let k = 0; k < uv.count; k++) uv.setXY(k, u, bottom + (top - bottom) * (pos.getY(k) - min.y) / (max.y - min.y));
  return geometry;
}
// Some triangles of an indexed mesh, as a geometry of their own (only the corners they use).
function piece(geometry, tris) {
  const idx = geometry.index, at = new Map(), keep = [], g = new THREE.BufferGeometry();
  for (const t of tris) for (let c = 0; c < 3; c++) {
    const k = idx.getX(t + c);
    if (!at.has(k)) at.set(k, at.size);
    keep.push(at.get(k));
  }
  for (const [name, a] of Object.entries(geometry.attributes)) {
    const out = new a.array.constructor(at.size * a.itemSize);
    for (const [k, n] of at) for (let i = 0; i < a.itemSize; i++) out[n * a.itemSize + i] = a.array[k * a.itemSize + i];
    g.setAttribute(name, new THREE.BufferAttribute(out, a.itemSize));
  }
  g.setIndex(keep);
  return g;
}
// A band lofted through octagonal sections [y, half-width a, corner cut c], each y one height or eight (one a corner,
// from the front round by his left), the corners matching his body's.
function band(sections) {
  const loop = ([y, a, c]) => [[a - c, a], [a, a - c], [a, c - a], [a - c, -a], [c - a, -a], [-a, c - a], [-a, a - c], [c - a, a]]
    .map(([x, z], k) => [x, [].concat(y)[k] ?? y, z]);
  const loops = sections.map(loop), pos = [];
  for (let s = 1; s < loops.length; s++) for (let k = 0; k < 8; k++) {
    const p = loops[s - 1][k], q = loops[s - 1][(k + 1) % 8], r = loops[s][(k + 1) % 8], t = loops[s][k];
    pos.push(...p, ...q, ...r, ...p, ...r, ...t);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(new Float32Array(pos.length / 3 * 2), 2));
  g.computeVertexNormals();
  return g;
}
// Vertex colours from full at the top to 80% at the bottom: the pack's shading, for a colour it doesn't have.
function shade(geometry) {
  geometry.computeBoundingBox();
  const pos = geometry.attributes.position, { min, max } = geometry.boundingBox, c = [];
  for (let k = 0; k < pos.count; k++) { const s = 0.8 + 0.2 * (pos.getY(k) - min.y) / (max.y - min.y); c.push(s, s, s); }
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(c, 3));
  return geometry;
}

// Edward A. Bouchet: a silhouette portrait in a walnut frame, with a brass plaque.
function bouchetPortrait(parent, x) {
  const w = 0.44, h = 0.56, y = 0.86, z = 0.075;
  const g = local(parent, x, y, z);
  part(g, [w + 0.06, h + 0.06, 0.03], [0, 0, -0.016], WALNUT);
  part(g, [w + 0.01, h + 0.01, 0.01], [0, 0, 0.002], BRASS, { roughness: 0.5 });
  picture(parent, w, h, (ctx, W, H) => {
    const bg = ctx.createRadialGradient(W / 2, H * 0.4, W * 0.1, W / 2, H * 0.45, W * 0.75);
    bg.addColorStop(0, "#e9d9b8"); bg.addColorStop(1, "#b99a6a");
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#3b2a1c";                                                // bust silhouette: coat, neck, head
    ctx.beginPath();
    ctx.moveTo(W * 0.12, H); ctx.quadraticCurveTo(W * 0.16, H * 0.7, W * 0.38, H * 0.64);
    ctx.lineTo(W * 0.62, H * 0.64); ctx.quadraticCurveTo(W * 0.84, H * 0.7, W * 0.88, H); ctx.closePath(); ctx.fill();
    ctx.fillRect(W * 0.43, H * 0.5, W * 0.14, H * 0.16);
    ctx.beginPath(); ctx.ellipse(W * 0.5, H * 0.38, W * 0.15, H * 0.15, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#f3ead8";                                                // white collar
    ctx.beginPath(); ctx.moveTo(W * 0.41, H * 0.64); ctx.lineTo(W * 0.5, H * 0.76); ctx.lineTo(W * 0.59, H * 0.64); ctx.closePath(); ctx.fill();
  }, [x, y, z + 0.009], 0, 192);
  plaque(parent, [["EDWARD A. BOUCHET", 0.34, 0.33], ["Yale Ph.D., Physics, 1876", 0.26, 0.72]],
         [x, y - h / 2 - 0.1, z - 0.005], 0, 0.42, 0.11);
  return g;
}

// ---------- per-floor sets (called from office.js with its put() helper) ----------

export function yaleLobby(g) {
  harkness(g, 1.6, 0.55);                                                    // back wall, behind reception
  handsomeDan(g, 5.25, 7.75, -0.195);                                        // on the plaza, beside the entrance
  banner(g, [["Yale", 0.3, 0.3], ["1701", 0.14, 0.55]], [3.0, 0.8, 0.075], 0, 0.4, 0.74);
  banner(g, [["LUX", 0.2, 0.2], ["ET", 0.15, 0.38], ["VERITAS", 0.13, 0.56]], [0.075, 0.82, 5.45], Math.PI / 2);
}

export async function yaleHQ(g, { put }) {
  pennant(g, [9.55, 1.0, 0.075]);                                           // back wall, by the lift
  const x = 0.075, z = 2.3, y = 0.8, w = 0.5, h = 0.4;                       // framed print on the lounge wall
  const f = local(g, x, y, z, Math.PI / 2);
  part(f, [w + 0.05, h + 0.05, 0.025], [0, 0, -0.014], WALNUT);
  picture(g, w, h, (ctx, W, H) => {
    ctx.fillStyle = "#f4efe2"; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = BLUE; ctx.fillRect(W * 0.06, H * 0.08, W * 0.88, H * 0.84);
    serif(ctx, "Yale", H * 0.36, W / 2, H * 0.42, "#ffffff");
    serif(ctx, "LUX ET VERITAS", H * 0.1, W / 2, H * 0.72, "#dfe6f0", "normal");
  }, [x + 0.004, y, z], Math.PI / 2, 256);
  const { obj } = await put(g, "furniture", "rugRectangle", { x: 3.95, z: 4.3, y: 0.05 });   // under your chair
  recolor(obj, { carpet: YALE_BLUE, carpetDarker: 0x0f2a4d });
}

export async function yaleBouchet(g, f, { put }) {
  f.sub = "Yale · New Haven · named for Edward A. Bouchet, Yale Ph.D. in physics (1876), the first African American to earn a US doctorate";
  bouchetPortrait(g, 2.8);
  pennant(g, [8.55, 1.0, 0.075]);                                             // back wall, by the server room
  const pot = local(g, 5.85, 0, 6.3);                                         // the Elm City: a potted elm
  part(pot, [0.34, 0.26, 0.34], [0, 0.13, 0], 0x8a6b52);
  const { obj } = await put(g, "nature", "tree_plateau", { x: 5.85, z: 6.3, y: 0.26, scale: 0.85, center: true });
  recolor(obj, { leafsGreen: 0x5f8f3f, woodBark: 0x7a6a5a });                 // elm green, grey bark
}
