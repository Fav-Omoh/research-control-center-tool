// The project map as a metro map: phases run left to right, each material is a line in its atom colour
// (the same Jmol colours as the 3D viewer), and stations are the project's questions. A question shows
// on the map; its answer appears on hover, and a click opens the station: answer, tasks, plots, 3D
// structures and decisions with their reasons. Data: hub/lab/projects/<slug>.map.json (via state).
import { elementColor } from "./structure.js?v=20261019a";

const STEP = 215, PAD = 70, TOP = 52, TRACK = 54, R = 13;
const STATUS = { answered: "Answered", current: "You are here", open: "Open", next: "Next" };
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
let styled = false;

function addStyles() {
  if (styled) return;
  styled = true;
  document.head.appendChild(Object.assign(document.createElement("style"), { textContent: `
  .mt-wrap { display: flex; flex-direction: column; gap: 10px; height: 100%; min-height: 0; }
  .mt-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12.5px; color: #3d4555; }
  .mt-head .g { flex: 1 1 320px; font-weight: 600; color: #1f2530; }
  .mt-head a, .mt-head button { font: 600 11.5px/1 -apple-system, sans-serif; border: 0; border-radius: 12px; padding: 6px 10px; cursor: pointer;
                                background: #eef1f6; color: #1f2530; text-decoration: none; }
  .mt-head button:hover, .mt-head a:hover { background: #e2e7ef; }
  .mt-tiles { display: flex; gap: 8px; flex-wrap: wrap; }
  .mt-tile { background: #fff; border-radius: 10px; padding: 8px 12px; box-shadow: 0 1px 3px rgba(0,0,0,.08); cursor: pointer;
             min-width: 108px; transition: transform .15s, box-shadow .15s; }
  .mt-tile:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,.12); }
  .mt-tile .v { font: 700 20px/1.1 -apple-system, "Helvetica Neue", sans-serif; font-variant-numeric: tabular-nums; color: #1f2530; }
  .mt-tile .v small { font-size: 12px; font-weight: 600; color: #5b6475; margin-left: 3px; }
  .mt-tile .l { font-size: 11px; color: #5b6475; margin-top: 2px; }
  .mt-view { position: relative; flex: 1; min-height: 380px; overflow: hidden; border-radius: 12px; background: #fbfcfd;
             box-shadow: inset 0 0 0 1px #e6e9ef; cursor: grab; user-select: none; }
  .mt-view.drag { cursor: grabbing; }
  .mt-world { position: absolute; left: 0; top: 0; transform-origin: 0 0; transition: transform .28s cubic-bezier(.2,.7,.2,1); }
  .mt-view.drag .mt-world { transition: none; }
  .mt-band { position: absolute; top: 0; bottom: 0; }
  .mt-band:nth-child(odd) { background: rgba(31,37,48,.035); }
  .mt-band b { position: absolute; top: 14px; left: 14px; font: 700 11px/1 -apple-system, sans-serif; letter-spacing: .12em;
               text-transform: uppercase; color: #8a93a3; }
  .mt-world svg { position: absolute; left: 0; top: 0; overflow: visible; }
  .mt-badge { position: absolute; transform: translate(-100%, -50%); font: 700 11px/1 -apple-system, sans-serif; padding: 5px 8px;
              border-radius: 5px; color: #1f2530; white-space: nowrap; margin-left: -10px; }
  .mt-st { position: absolute; width: ${2 * R}px; border-radius: ${R}px; background: #fff; box-sizing: border-box; cursor: pointer;
           border: 3px solid #1f2530; transition: transform .15s; }
  .mt-st:hover, .mt-st.on { transform: scale(1.18); }
  .mt-st.fresh { animation: mt-fresh 1.1s ease-in-out 3; }
  @keyframes mt-fresh { 0%, 100% { box-shadow: 0 0 0 0 rgba(70,195,123,0); } 50% { box-shadow: 0 0 0 9px rgba(70,195,123,.45); } }
  .mt-st.current { border-color: #e29a1b; }
  .mt-st.open { border-style: dashed; border-color: #e29a1b; }
  .mt-st.next { border-style: dashed; border-color: #9aa3b2; }
  .mt-st .ok { position: absolute; right: -7px; top: -7px; width: 13px; height: 13px; border-radius: 50%; background: #46c37b;
               color: #fff; font: 700 9px/13px sans-serif; text-align: center; }
  .mt-label { position: absolute; width: 180px; transform: translateX(-50%); text-align: center; font: 600 13px/1.3 -apple-system, sans-serif;
              color: #1f2530; cursor: pointer; }
  .mt-label.next { color: #8a93a3; font-weight: 500; }
  .mt-label small { display: block; font: 600 10px/1.4 -apple-system, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: #8a93a3; margin-top: 3px; }
  .mt-label.current small { color: #c27f0e; }
  .mt-pin { position: absolute; transform: translate(-50%, -100%); font: 700 10.5px/1 -apple-system, sans-serif; color: #fff;
            background: #e29a1b; padding: 5px 8px; border-radius: 6px; white-space: nowrap; animation: mt-bob 1.8s ease-in-out infinite; }
  .mt-pin::after { content: ""; position: absolute; left: 50%; bottom: -5px; margin-left: -5px; border: 5px solid transparent;
                   border-bottom: 0; border-top-color: #e29a1b; }
  @keyframes mt-bob { 0%, 100% { transform: translate(-50%, -100%); } 50% { transform: translate(-50%, calc(-100% - 4px)); } }
  .mt-ring { position: absolute; border-radius: 50%; border: 2px solid #e29a1b; animation: mt-ring 1.8s ease-out infinite; pointer-events: none; }
  @keyframes mt-ring { from { opacity: .7; transform: scale(1); } to { opacity: 0; transform: scale(2.1); } }
  .mt-dec { position: absolute; width: 13px; height: 13px; margin: -7px 0 0 -7px; background: #7a4fb5; transform: rotate(45deg);
            border-radius: 2px; box-shadow: 0 0 0 3px #fbfcfd; cursor: pointer; }
  .mt-tip { position: absolute; max-width: 280px; background: #1f2530; color: #eef2f7; font: 12px/1.4 -apple-system, sans-serif;
            padding: 8px 10px; border-radius: 8px; pointer-events: none; opacity: 0; transition: opacity .12s; z-index: 3; }
  .mt-tip.on { opacity: 1; }
  .mt-pop { position: absolute; width: 330px; max-height: calc(100% - 24px); overflow: auto; background: #fff; border-radius: 12px;
            box-shadow: 0 10px 34px rgba(0,0,0,.22); padding: 12px 14px; z-index: 4; opacity: 0; transform: translateY(6px);
            transition: opacity .16s, transform .16s; font: 12.5px/1.45 -apple-system, sans-serif; color: #1f2530; cursor: default; }
  .mt-pop.on { opacity: 1; transform: none; }
  .mt-pop .q { font-weight: 700; font-size: 13.5px; padding-right: 18px; }
  .mt-pop .a { font-size: 15px; font-weight: 600; margin: 8px 0; color: #11161f; }
  .mt-pop .x { position: absolute; right: 10px; top: 8px; border: 0; background: none; font-size: 17px; color: #8a93a3; cursor: pointer; }
  .mt-pop .t { display: flex; gap: 8px; align-items: flex-start; padding: 6px 0; border-top: 1px solid #eef0f4; }
  .mt-pop .t i { width: 9px; height: 9px; border-radius: 50%; flex: none; margin-top: 4px; }
  .mt-pop .t a { color: #1f2530; font-weight: 600; text-decoration: none; }
  .mt-pop .t .hl { color: #5b6475; font-size: 12px; }
  .mt-pop .th { display: flex; gap: 6px; margin-top: 6px; }
  .mt-pop .actions button { font: 600 12px/1 -apple-system, sans-serif; border: 0; border-radius: 6px; padding: 7px 10px; background: #2563eb; color: #fff; cursor: pointer; }
  .mt-pop .th img { width: 140px; height: 96px; object-fit: contain; background: #f1f3f7; border-radius: 6px; cursor: zoom-in; }
  .mt-pop .th img.sx { cursor: grab; }
  .mt-pop .d { display: flex; gap: 8px; align-items: baseline; padding: 6px 0; border-top: 1px solid #eef0f4; }
  .mt-pop .d span { width: 10px; height: 10px; background: #7a4fb5; transform: rotate(45deg); border-radius: 2px; flex: none; }
  .mt-pop .d em { font-style: normal; color: #5b6475; }
  .mt-ctl { position: absolute; right: 10px; bottom: 10px; display: flex; gap: 6px; z-index: 2; }
  .mt-ctl button { font: 600 12px/1 -apple-system, sans-serif; border: 0; border-radius: 6px; padding: 7px 10px; cursor: pointer;
                   background: #fff; color: #1f2530; box-shadow: 0 1px 3px rgba(0,0,0,.15); }
  .mt-legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 11.5px; color: #5b6475; }
  .mt-legend i { display: inline-block; width: 22px; height: 8px; border-radius: 4px; vertical-align: 1px; margin-right: 5px; }
  .mt-zoom { position: fixed; inset: 0; z-index: 80; background: rgba(15,18,24,.82); display: flex; align-items: center; justify-content: center; cursor: zoom-out; }
  .mt-zoom img { max-width: 90vw; max-height: 85vh; background: #fff; border-radius: 8px; }
  @media (prefers-reduced-motion: reduce) { .mt-world, .mt-tile, .mt-st, .mt-pop, .mt-tip { transition: none; } .mt-pin, .mt-ring { animation: none; }
    .mt-st.fresh { animation: none; box-shadow: 0 0 0 6px rgba(70,195,123,.45); } }
  ` }));
}

function shade(hex, f) {                                             // the darker edge that keeps pale colours readable
  const n = parseInt(hex.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * (1 - f)));
  return "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
}

const rgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; };
const close = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i])) < 90;
function lineStyles(lines) {                                         // each line's colour, and stripes when two are alike (Ba vs Sr)
  const out = {}, seen = [];
  for (const l of lines) {
    const c = elementColor(l.element);
    out[l.id] = { c, edge: shade(c, 0.42), striped: seen.some((x) => close(x, c)) };
    seen.push(c);
  }
  return out;
}
const chipBg = (st) => st.striped ? `repeating-linear-gradient(90deg, ${st.c} 0 6px, #fff 6px 9px)` : st.c;
// Tasks that finished since the user last opened this project's map: their stations glow once.
const seenKey = (slug) => "rcc-metro-seen-" + slug;
function freshStations(map, project) {
  const before = JSON.parse(localStorage.getItem(seenKey(project.slug)) || "null");
  if (!before) return new Set();
  const now = Object.fromEntries((project.tasks || []).map((t) => [t.id, t.status]));
  return new Set((map.stations || []).filter((st) => (st.tasks || []).some((t) => now[t] === "done" && before[t] && before[t] !== "done")).map((st) => st.id));
}

// Where everything goes, in map coordinates.
function layout(map) {
  const phases = map.phases || [], lines = map.lines || [], stations = map.stations || [];
  const trackY = Object.fromEntries(lines.map((l, i) => [l.id, TOP + 40 + i * TRACK]));
  const bottom = TOP + 40 + Math.max(0, lines.length - 1) * TRACK;
  let x = PAD;
  const bands = [], pos = {};
  for (const ph of phases) {
    const mine = stations.filter((s) => s.phase === ph.id);
    const w = Math.max(1, mine.length) * STEP;
    bands.push({ ...ph, x: x - PAD / 2, w });
    mine.forEach((s, k) => {
      const ys = (s.lines || []).map((l) => trackY[l]).filter((y) => y !== undefined);
      const y0 = Math.min(...(ys.length ? ys : [TOP + 40])), y1 = Math.max(...(ys.length ? ys : [TOP + 40]));
      pos[s.id] = { x: x + (k + 0.5) * STEP - PAD / 2, y0, y1 };
    });
    x += w;
  }
  return { trackY, bottom, bands, pos, width: x + PAD, height: bottom + 150 };
}

export function metroHTML(map, project, { esc }) {
  addStyles();
  const L = layout(map), lines = map.lines || [];
  const styles = lineStyles(lines), colour = Object.fromEntries(lines.map((l) => [l.id, styles[l.id].c]));
  const fresh = freshStations(map, project);
  let svg = "";
  for (const l of lines) {                                           // each material's line, station to station
    const on = (map.stations || []).filter((s) => (s.lines || []).includes(l.id) && L.pos[s.id]);
    for (let k = 1; k < on.length; k++) {
      const a = L.pos[on[k - 1].id], b = L.pos[on[k].id], y = L.trackY[l.id];
      const planned = ["open", "next"].includes(on[k].status), dash = planned ? ' stroke-dasharray="16 10" stroke-linecap="butt"' : ' stroke-linecap="round"';
      svg += `<line x1="${a.x}" y1="${y}" x2="${b.x}" y2="${y}" stroke="${shade(colour[l.id], 0.42)}" stroke-width="13"${dash}${planned ? ' opacity=".75"' : ""}/>` +
             `<line x1="${a.x}" y1="${y}" x2="${b.x}" y2="${y}" stroke="${colour[l.id]}" stroke-width="8"${dash}/>` +
             (styles[l.id].striped ? `<line x1="${a.x}" y1="${y}" x2="${b.x}" y2="${y}" stroke="#fff" stroke-width="3" stroke-dasharray="6 6"/>` : "");
    }
  }
  let h = `<div class="mt-wrap"><div class="mt-head"><span class="g">${esc(project.goal || "")}</span>` +
    (project.lists || []).map((l) => `<a href="${esc(l.html || "#")}" target="_blank" title="${esc(l.prompt)}">📚 ${esc(l.id.split("-")[0])} · ${l.count} papers</a>`).join("") +
    (project.related || []).map((r) => `<button data-rel="${esc(r.slug)}" title="${esc(r.text)}">↔ ${esc(r.title)}</button>`).join("") + `</div>`;
  if ((map.tiles || []).length) h += `<div class="mt-tiles">` + map.tiles.map((t) =>
    `<div class="mt-tile" data-go="${esc(t.station || "")}"><div class="v">${esc(t.value)}<small>${esc(t.unit || "")}</small></div><div class="l">${esc(t.label)}</div></div>`).join("") + `</div>`;
  h += `<div class="mt-view"><div class="mt-world" style="width:${L.width}px;height:${L.height}px">`;
  h += L.bands.map((b) => `<div class="mt-band" style="left:${b.x}px;width:${b.w}px"><b>${esc(b.title)}</b></div>`).join("");
  h += `<svg width="${L.width}" height="${L.height}">${svg}</svg>`;
  for (const l of lines) {                                           // line name badges, just before each line starts
    const first = (map.stations || []).find((s) => (s.lines || []).includes(l.id) && L.pos[s.id]);
    if (first) h += `<div class="mt-badge" style="left:${L.pos[first.id].x - R - 6}px;top:${L.trackY[l.id]}px;background:${chipBg(styles[l.id])};box-shadow:inset 0 0 0 2px ${shade(colour[l.id], 0.42)}">${esc(l.material)}</div>`;
  }
  for (const s of map.stations || []) {
    const p = L.pos[s.id];
    if (!p) continue;
    const top = p.y0 - R, height = p.y1 - p.y0 + 2 * R;
    if (s.status === "current") h += `<div class="mt-ring" style="left:${p.x - R}px;top:${top}px;width:${2 * R}px;height:${2 * R}px"></div>` +
                                     `<div class="mt-pin" style="left:${p.x}px;top:${top - 12}px">You are here</div>`;
    h += `<div class="mt-st ${esc(s.status || "")}${fresh.has(s.id) ? " fresh" : ""}" data-st="${esc(s.id)}" title="${fresh.has(s.id) ? "Finished since you last looked" : ""}" style="left:${p.x - R}px;top:${top}px;height:${height}px">` +
         (s.status === "answered" ? `<span class="ok">✓</span>` : "") + `</div>`;
    h += `<div class="mt-label ${esc(s.status || "")}" data-st="${esc(s.id)}" style="left:${p.x}px;top:${L.bottom + 30}px">${esc(s.question)}<small>${esc(STATUS[s.status] || s.status || "")}</small></div>`;
    (s.decisions || []).forEach((d, n) => {                          // a decision is a diamond on the line, just after its station
      h += `<div class="mt-dec" data-st="${esc(s.id)}" data-dec="${n}" style="left:${p.x + STEP * 0.36 + n * 22}px;top:${p.y0}px"></div>`;
    });
  }
  h += `</div><div class="mt-tip"></div><div class="mt-pop"></div>` +
       `<div class="mt-ctl"><button data-z="fit">Fit</button><button data-z="in">+</button><button data-z="out">−</button></div></div>`;
  h += `<div class="mt-legend">` + lines.map((l) => `<span><i style="background:${chipBg(styles[l.id])};box-shadow:inset 0 0 0 2px ${shade(colour[l.id], 0.42)}"></i>${esc(l.material)}</span>`).join("") +
       `<span><i style="background:#7a4fb5;width:10px;height:10px;transform:rotate(45deg);border-radius:2px"></i>Decision</span>` +
       `<span>Dashed: planned</span><span>Hover a station for its answer, click to open it</span></div></div>`;
  return h;
}

function zoomImage(src) {
  const box = Object.assign(document.createElement("div"), { className: "mt-zoom" });
  box.innerHTML = `<img src="${src}" alt="">`;
  box.onclick = () => box.remove();
  document.body.appendChild(box);
}

export function wireMetro(root, map, project, ctx) {
  const { esc, hex, STATUS_COLOR, STATUS_TEXT } = ctx;
  const view = root.querySelector(".mt-view"), world = root.querySelector(".mt-world");
  if (!view || !world) return;
  const tip = view.querySelector(".mt-tip"), pop = view.querySelector(".mt-pop");
  const L = layout(map), byId = Object.fromEntries((map.stations || []).map((s) => [s.id, s]));
  const tasks = Object.fromEntries((project.tasks || []).map((t) => [t.id, t]));
  let s = 1, tx = 0, ty = 0;
  const apply = (animate = true) => {
    world.style.transition = animate && !still() ? "" : "none";
    world.style.transform = `translate(${tx}px,${ty}px) scale(${s})`;
  };
  // The lines' name badges hang left of their first station and can reach past the map's left edge (a long material
  // name): x0 is how far, so fitting and centring include them (2026-12-05: the map opened cut off).
  const left = () => Math.min(0, ...[...world.querySelectorAll(".mt-badge")].map((b) => b.offsetLeft - b.offsetWidth - 10));
  const place = (animate) => {                                        // centre the map, or "you are here" when it's wider than the view
    const vw = view.clientWidth, vh = view.clientHeight, x0 = left(), w = L.width - x0;
    tx = Math.max(0, (vw - w * s) / 2) - x0 * s;
    ty = Math.max(0, (vh - L.height * s) / 2);
    const here = (map.stations || []).find((x) => x.status === "current");
    // Wider than the view: start from the left, moved only as far as keeps "you are here" in view.
    if (here && w * s > vw) tx = Math.min(-x0 * s, Math.max(vw - L.width * s, vw * 0.8 - L.pos[here.id].x * s));
    apply(animate);
  };
  const readable = (animate = true) => {                              // opening view: the whole map if it still reads,
    const whole = Math.min(1.05, view.clientWidth / (L.width - left()), view.clientHeight / L.height);   // else labels at full size
    s = whole >= 0.72 ? whole : Math.min(1.05, Math.max(0.9, view.clientHeight / L.height * 0.8));
    place(animate);
  };
  const fit = (animate = true) => {                                   // Fit: the whole map in view
    s = Math.min(1.25, view.clientWidth / (L.width - left()), view.clientHeight / L.height);
    place(animate);
  };
  const zoomAt = (f, cx, cy) => {
    const ns = Math.min(2.2, Math.max(0.4, s * f));
    tx = cx - (cx - tx) * (ns / s); ty = cy - (cy - ty) * (ns / s); s = ns;
  };
  const goTo = (id) => {                                              // fly to a station and open it
    const p = L.pos[id];
    if (!p) return;
    s = Math.max(s, 0.9);
    tx = view.clientWidth * 0.35 - p.x * s; ty = view.clientHeight * 0.45 - (p.y0 + p.y1) / 2 * s;
    apply();
    setTimeout(() => open(id), still() ? 0 : 280);
  };
  const open = (id) => {
    const st = byId[id];
    if (!st) return;
    world.querySelectorAll(".mt-st.on").forEach((e) => e.classList.remove("on"));
    world.querySelector(`.mt-st[data-st="${CSS.escape(id)}"]`)?.classList.add("on");
    let h = `<button class="x" title="Close">×</button><div class="q">${esc(st.question)}</div>` +
            (st.answer ? `<div class="a">${esc(st.answer)}</div>` : "");
    for (const tid of st.tasks || []) {
      const t = tasks[tid] || { id: tid, status: "unknown" };
      h += `<div class="t"><i style="background:${hex(STATUS_COLOR[t.status] ?? 0x9aa3b2)}"></i><div>` +
           `<a href="${esc(t.notebook || "#")}" target="_blank">${esc(tid.split("-")[0])} · ${esc((t.title || "").split(/[(:]/)[0])}</a>` +
           ` <span class="hl">${esc(STATUS_TEXT[t.status] || t.status)}</span>` +
           (t.headline ? `<div class="hl">${esc(t.headline)}</div>` : "") +
           ((t.figure || t.structure) ? `<div class="th">${t.figure ? `<img src="${esc(t.figure)}" data-zoom="${esc(t.figure)}" alt="">` : ""}` +
                                        `${t.structure ? `<img class="sx" data-structure="${esc(t.structure)}" data-title="${esc(tid.split("-")[0])}" alt="">` : ""}</div>` : "") +
           `</div></div>`;
    }
    for (const d of st.decisions || []) h += `<div class="d"><span></span><div><b>Chose:</b> ${esc(d.choice)}${d.why ? ` <em>· ${esc(d.why)}</em>` : ""}</div></div>`;
    const cmp = (st.compare || []).filter((c) => c.task && c.file);
    if (cmp.length > 1) h += `<div class="t" style="display:block"><b>Compare the structures</b><div class="th">` +
      cmp.map((c, n) => `<img class="sx" data-cmp="${n}" data-structure="${esc(`/results/${c.task}/${c.file}`)}" title="${esc(c.caption || "")}" alt="">`).join("") +
      `</div><div class="hl">${cmp.map((c) => esc(c.caption || "")).join(" · ")}</div>` +
      `<div class="actions" style="margin-top:6px"><button class="cmp-go">Compare in 3D, side by side</button></div></div>`;
    pop.innerHTML = h;
    pop.querySelector(".cmp-go")?.addEventListener("click", () => import("./structure.js?v=20261019a").then((m) =>
      m.openStructures(cmp.map((c) => ({ url: `/results/${c.task}/${c.file}`, caption: c.caption, note: c.note })), { title: st.question })));
    const p = L.pos[id], vx = tx + p.x * s, vy = ty + p.y1 * s;       // beside the station, kept inside the view
    pop.style.left = (vx + 360 < view.clientWidth ? vx + 24 : Math.max(10, vx - 354)) + "px";
    pop.style.top = "10px";
    pop.classList.add("on");
    const ph = pop.offsetHeight;
    pop.style.top = Math.min(view.clientHeight - ph - 10, Math.max(10, vy - ph / 2)) + "px";
    pop.querySelector(".x").onclick = (e) => { e.stopPropagation(); closePop(); };
    pop.querySelectorAll("img[data-zoom]").forEach((img) => { img.onclick = () => zoomImage(img.dataset.zoom); });
    const sx = pop.querySelectorAll("img[data-structure]");
    if (sx.length) import("./structure.js?v=20261019a").then((m) => sx.forEach((img) => {
      m.structureThumb(img.dataset.structure, { width: 140, height: 96 }).then((src) => { img.src = src; }).catch(() => {});
      img.onclick = () => img.dataset.cmp !== undefined ? pop.querySelector(".cmp-go").click() : m.openStructure({ title: img.dataset.title, url: img.dataset.structure });
    })).catch(() => {});
  };
  const closePop = () => { pop.classList.remove("on"); world.querySelectorAll(".mt-st.on").forEach((e) => e.classList.remove("on")); };

  // Hover: the answer. Click: the whole station.
  world.querySelectorAll("[data-st]").forEach((el) => {
    const st = byId[el.dataset.st];
    el.onmouseenter = () => {
      const d = el.dataset.dec !== undefined ? (st.decisions || [])[+el.dataset.dec] : null;
      tip.textContent = d ? `Chose: ${d.choice}${d.why ? " · " + d.why : ""}` : (st.answer || st.question);
      tip.classList.add("on");
    };
    el.onmousemove = (e) => {
      const r = view.getBoundingClientRect();
      tip.style.left = Math.min(r.width - 290, e.clientX - r.left + 14) + "px";
      tip.style.top = (e.clientY - r.top + 16) + "px";
    };
    el.onmouseleave = () => tip.classList.remove("on");
    el.onclick = (e) => { e.stopPropagation(); tip.classList.remove("on"); open(el.dataset.st); };
  });
  root.querySelectorAll(".mt-tile[data-go]").forEach((t) => { t.onclick = () => goTo(t.dataset.go); });
  view.querySelectorAll(".mt-ctl button").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      if (b.dataset.z === "fit") return fit();
      zoomAt(b.dataset.z === "in" ? 1.25 : 0.8, view.clientWidth / 2, view.clientHeight / 2);
      apply();
    };
  });

  // Drag to pan, scroll or pinch to zoom.
  let drag = null;
  view.onpointerdown = (e) => {
    if (e.target.closest(".mt-pop, .mt-ctl, [data-st]")) return;
    drag = { x: e.clientX, y: e.clientY, tx, ty, moved: false };
    view.classList.add("drag");
    view.setPointerCapture(e.pointerId);
  };
  view.onpointermove = (e) => {
    if (!drag) return;
    tx = drag.tx + e.clientX - drag.x; ty = drag.ty + e.clientY - drag.y;
    drag.moved ||= Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) > 4;
    apply(false);
  };
  view.onpointerup = () => { if (drag && !drag.moved) closePop(); drag = null; view.classList.remove("drag"); };
  view.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = view.getBoundingClientRect();
    zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    apply(false);
  }, { passive: false });
  requestAnimationFrame(() => readable(false));
  setTimeout(() => { if (`${s},${tx},${ty}` === opened) readable(false); }, 350);   // again once the window has its size,
  let opened = "";                                                                   // unless you've moved it since
  requestAnimationFrame(() => requestAnimationFrame(() => { opened = `${s},${tx},${ty}`; }));
  localStorage.setItem(seenKey(project.slug), JSON.stringify(Object.fromEntries((project.tasks || []).map((t) => [t.id, t.status]))));
}
