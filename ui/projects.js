// Projects in the side panel, and the "project room": a map of how a project got where it is.
// office.js calls projectsHTML() inside renderPanel and wireProjects() once the panel is drawn;
// a row click opens the room with openProject(). Data comes from state.projects (hub/ui_state.py).

import { metroHTML, wireMetro } from "./metro.js?v=20261207a";
import { isOwner } from "./site.js?v=20261207a";              // the owner's messages carry their name (site.env)

let styled = false, lastState = null, room = null;         // room: the open project room, so refreshes reach its thread
function addStyles() {
  if (styled) return;
  styled = true;
  document.head.appendChild(Object.assign(document.createElement("style"), { textContent: `
  #panel .pj-row { display: flex; gap: 8px; align-items: flex-start; padding: 7px 0; border-bottom: 1px solid #eef0f4; cursor: pointer; }
  #panel .pj-row:last-child { border-bottom: 0; }
  #panel .pj-row:hover .pj-title { color: #2563eb; }
  #panel .pj-row .pj-dot { width: 9px; height: 9px; border-radius: 50%; flex: none; margin-top: 4px; }
  #panel .pj-row .pj-main { flex: 1; min-width: 0; }
  #panel .pj-title { font-weight: 600; }
  #panel .pj-bar { display: flex; height: 4px; border-radius: 2px; overflow: hidden; background: #eef0f4; margin: 4px 0 3px; }
  #panel .pj-bar i { display: block; height: 100%; }
  #panel .pj-next { font-size: 11.5px; color: #5b6475; }
  #panel .pj-open { color: #b7862a; font-weight: 600; }

  .pr-modal { position: fixed; inset: 0; z-index: 60; background: rgba(20,24,32,.55); display: flex; align-items: center; justify-content: center; }
  .pr-panel { position: relative; width: min(1180px, 92vw); height: 88vh; background: #f4f6fa; border-radius: 12px; overflow: hidden;
              box-shadow: 0 12px 40px rgba(0,0,0,.35); font: 13px/1.4 -apple-system, "Inter", "Helvetica Neue", sans-serif; color: #1f2530;
              display: flex; flex-direction: column; }
  .pr-head { display: flex; align-items: center; gap: 10px; padding: 14px 18px 10px; border-bottom: 1px solid #e3e7ee; background: #fff; }
  .pr-head b { font-size: 16px; }
  .pr-chip { font-size: 11px; font-weight: 700; border-radius: 10px; padding: 2px 8px; color: #fff; }
  .pr-head .pr-count { color: #5b6475; font-size: 12px; margin-left: auto; }
  .pr-head button { font: 600 12px/1 inherit; border: 0; border-radius: 6px; padding: 7px 10px; cursor: pointer; background: #e3e7ee; color: #1f2530; }
  .pr-head button.on { background: #1f2530; color: #fff; }
  .pr-head .pr-close { font-size: 16px; padding: 5px 10px; }
  .pr-body { flex: 1; display: flex; min-height: 0; }
  .pr-mapcol { flex: 1.35; overflow: auto; padding: 16px 20px 28px; }
  .pr-pagecol { flex: 1; overflow: auto; padding: 16px 20px 28px; background: #fff; border-left: 1px solid #e3e7ee; font-size: 12.5px; }
  .pr-panel.one .pr-pagecol { display: none; }
  .pr-panel.page .pr-mapcol { display: none; }
  .pr-pagecol h3 { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: #5b6475; margin: 14px 0 6px; }
  .pr-pagecol h3:first-child { margin-top: 0; }
  .pr-pagecol table { border-collapse: collapse; margin: 4px 0; font-size: 12px; }
  .pr-pagecol td { border: 1px solid #e3e7ee; padding: 3px 6px; }
  .pr-pagecol tr:first-child td { font-weight: 600; background: #f4f6fa; }

  .pr-goal { background: #1f2530; color: #eef2f7; border-radius: 10px; padding: 12px 14px; }
  .pr-goal .lbl { font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: #9aa3b2; }
  .pr-goal .g { font-size: 14px; font-weight: 600; margin-top: 2px; }
  .pr-goal .q { margin-top: 8px; font-size: 12.5px; color: #f5d98b; }
  .pr-goal .q::before { content: "? "; font-weight: 700; }
  .pr-lists { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
  .pr-lists a { font-size: 11.5px; color: #eef2f7; background: rgba(255,255,255,.12); border-radius: 12px; padding: 3px 9px; text-decoration: none; }
  .pr-lists a::before { content: "📚 "; }
  .pr-sys { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .pr-sys a { font-size: 11.5px; color: #eef2f7; background: rgba(255,255,255,.12); border-radius: 12px; padding: 3px 9px; text-decoration: none; }
  .pr-sys i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 5px; }
  .pr-strip { display: flex; height: 8px; border-radius: 4px; overflow: hidden; margin: 12px 0 2px; background: #e3e7ee; }
  .pr-strip i { display: block; height: 100%; }
  .pr-legend { font-size: 11px; color: #5b6475; margin-bottom: 8px; }

  .pr-map { position: relative; padding-left: 30px; margin-top: 14px; }
  .pr-map::before { content: ""; position: absolute; left: 12px; top: 6px; bottom: 6px; width: 2px; background: #cfd5df; border-radius: 1px; }
  .pr-day { font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: #8a93a3; margin: 14px 0 6px -30px; padding-left: 30px; }
  .pr-node { position: relative; margin: 0 0 9px; }
  .pr-node .mk { position: absolute; left: -24px; top: 12px; width: 12px; height: 12px; border-radius: 50%; border: 2px solid #f4f6fa;
                 box-shadow: 0 0 0 1px rgba(0,0,0,.12); }
  .pr-task { display: flex; gap: 10px; background: #fff; border-radius: 9px; padding: 9px 11px; box-shadow: 0 1px 3px rgba(0,0,0,.08);
             cursor: pointer; transition: transform .08s; }
  .pr-task:hover { transform: translateX(2px); box-shadow: 0 2px 8px rgba(0,0,0,.12); }
  .pr-task .tx { flex: 1; min-width: 0; }
  .pr-task .tt { font-weight: 600; }
  .pr-task .tt small { color: #8a93a3; font-weight: 500; margin-left: 4px; }
  .pr-task .hl { color: #3d4555; font-size: 12px; margin-top: 3px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .pr-task.open .hl { -webkit-line-clamp: unset; }
  .pr-task .st { font-size: 11px; color: #5b6475; margin-top: 3px; }
  .pr-thumbs { display: flex; gap: 6px; flex: none; }
  .pr-thumbs img { width: 84px; height: 60px; object-fit: contain; background: #f1f3f7; border-radius: 6px; cursor: zoom-in; }
  .pr-thumbs img.sx { cursor: grab; }
  .pr-thumbs img.failed { opacity: .3; }
  .pr-dec { display: inline-flex; align-items: center; gap: 8px; background: #efe9fb; color: #4d2f8a; border-radius: 8px;
            padding: 6px 10px 6px 8px; font-size: 12px; cursor: pointer; margin-left: 14px; max-width: calc(100% - 14px); }
  .pr-dec .dm { width: 10px; height: 10px; background: #7a4fb5; transform: rotate(45deg); flex: none; border-radius: 2px; }
  .pr-dec .q { display: none; color: #6b5a8e; }
  .pr-dec.open .q { display: inline; }
  .pr-dec.open .q::before { content: "· "; }
  .pr-node.dec .mk { display: none; }
  .pr-open { background: #fff5e3; border: 1px solid #f0d49a; color: #7a5a14; border-radius: 9px; padding: 8px 11px; font-size: 12.5px; }
  .pr-open b { color: #a36f0e; margin-right: 4px; }
  .pr-next { border: 2px dashed #b9c2d0; border-radius: 9px; padding: 8px 11px; color: #3d4555; font-size: 12.5px; background: transparent; }
  .pr-next b { color: #5b6475; margin-right: 4px; }
  .pr-node.next .mk { background: #f4f6fa !important; border: 2px dashed #9aa3b2; box-shadow: none; }
  .pr-empty { color: #5b6475; font-style: italic; }
  .pr-mapcol.metro { display: flex; flex-direction: column; overflow: hidden; }
  .pr-rel { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .pr-rel button { font: 600 11.5px/1 inherit; border: 0; border-radius: 12px; padding: 5px 10px; cursor: pointer;
                   background: rgba(255,255,255,.14); color: #e8ecf2; }
  .pr-rel button:hover { background: rgba(255,255,255,.26); }
  .pr-ask { margin-top: 16px; border-top: 1px solid #e6e9ef; padding-top: 10px; }
  .pr-ask .lbl { font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #5b6475; }
  .pr-thread .msg { font-size: 12.5px; margin: 7px 0; padding: 7px 9px; border-radius: 8px; }
  .pr-thread .msg.me { background: #eef4ff; margin-left: 28px; }
  .pr-thread .msg.lm { background: #f6f3ea; margin-right: 28px; }
  .pr-thread .msg b { display: block; font-size: 10.5px; color: #5b6475; margin-bottom: 2px; }
  .pr-thread .typing { font-size: 12px; color: #5b6475; font-style: italic; margin: 6px 0; }
  .pr-link { background: none; border: none; padding: 0; margin-left: 4px; font: inherit; font-size: 11px; font-style: normal; color: #5b6475; text-decoration: underline; cursor: pointer; }
  .pr-ask textarea { width: 100%; box-sizing: border-box; min-height: 56px; margin-top: 8px; font: 13px/1.4 -apple-system, "Inter", "Helvetica Neue", sans-serif;
                     border: 1px solid #d6dbe4; border-radius: 6px; padding: 7px; resize: vertical; }
  .pr-ask button.send { margin-top: 6px; font: 600 12px/1 inherit; border: 0; border-radius: 6px; padding: 8px 12px;
                        background: #2563eb; color: #fff; cursor: pointer; }
  .pr-ask button.send:disabled { opacity: .5; cursor: default; }
  .pr-zoom { position: fixed; inset: 0; z-index: 70; background: rgba(15,18,24,.82); display: flex; flex-direction: column;
             align-items: center; justify-content: center; cursor: zoom-out; }
  .pr-zoom img { max-width: 90vw; max-height: 82vh; background: #fff; border-radius: 8px; }
  .pr-zoom div { color: #e8ecf2; margin-top: 10px; font-size: 13px; }
  ` }));
}

const clip = (s, n) => ((s = String(s || "")).length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
const num = (id) => (id || "").split("-")[0];
const shortTitle = (t) => clip(String(t.title || t.id).split(/[(:]/)[0].trim(), 60);
const PROJECT_COLOR = { active: 0x4f8ef7, paused: 0x9aa3b2, done: 0x46c37b };
const RUNNING = ["job_running", "working", "queued"];

function progress(tasks) {                                            // "2 done, 1 running" and a matching bar
  const n = (f) => tasks.filter(f).length;
  const done = n((t) => t.status === "done"), run = n((t) => RUNNING.includes(t.status)),
        you = n((t) => t.status === "waiting_owner"), rest = tasks.length - done - run - you;
  const words = [done && `${done} done`, run && `${run} running`, you && `${you} waiting on you`, rest && `${rest} new`].filter(Boolean);
  return { done, run, you, rest, text: words.join(", ") };
}
function bar(tasks, { hex, STATUS_COLOR }, cls) {
  if (!tasks.length) return "";
  return `<div class="${cls}">` + tasks.map((t) => `<i style="width:${100 / tasks.length}%;background:${hex(STATUS_COLOR[t.status] ?? 0x9aa3b2)}"></i>`).join("") + `</div>`;
}

export function projectsMeta(state) {
  const ps = state.projects || [];
  const active = ps.filter((p) => p.status === "active").length;
  return ps.length ? (active ? `${active} active` : `${ps.length} project${ps.length === 1 ? "" : "s"}`) : "none yet";
}

export function projectsHTML(state, ctx) {
  addStyles();
  lastState = state;
  const { esc, hex } = ctx, ps = (state.projects || []).slice().sort((a, b) =>
    (a.status === "active" ? 0 : 1) - (b.status === "active" ? 0 : 1) || String(b.updated || "").localeCompare(String(a.updated || "")));
  if (!ps.length) return `<div class="card"><div class="empty">No projects yet. The lab master groups tasks into projects as he plans.</div></div>`;
  return `<div class="card">` + ps.map((p) => {
    const tasks = p.tasks || [], pr = progress(tasks), open = (p.open || []).length;
    return `<div class="pj-row" data-project="${esc(p.slug)}" title="Open the project room">` +
      `<span class="pj-dot" style="background:${hex(PROJECT_COLOR[p.status] ?? 0x9aa3b2)}"></span><div class="pj-main">` +
      `<div class="pj-title">${esc(p.title)}</div>${bar(tasks, ctx, "pj-bar")}` +
      `<div class="pj-next">${tasks.length} task${tasks.length === 1 ? "" : "s"}${pr.text ? " · " + esc(pr.text) : ""}` +
      `${open ? ` · <span class="pj-open">${open} open</span>` : ""}</div>` +
      ((p.next || [])[0] ? `<div class="pj-next">Next: ${esc(clip(p.next[0], 80))}</div>` : "") + `</div></div>`;
  }).join("") + (ps.length > 1 ? `<div class="actions" style="margin-top:8px"><button data-constellation>All projects in 3D</button></div>` : "") + `</div>`;
}

export function wireProjects(panelEl, ctx) {
  panelEl.querySelectorAll(".pj-row[data-project]").forEach((row) => {
    row.onclick = () => openProject(lastState, row.dataset.project, ctx);
  });
  const b = panelEl.querySelector("button[data-constellation]");     // every project, its tasks and shared materials, in 3D
  if (b) b.onclick = () => import("./constellation.js?v=20261019a").then((m) =>
    m.openConstellation(lastState, { ...ctx, openProject: (slug) => openProject(lastState, slug, ctx) }));
}

function zoom(src, caption) {
  const box = Object.assign(document.createElement("div"), { className: "pr-zoom" });
  const e = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  box.innerHTML = `<img src="${e(src)}" alt=""><div>${e(caption || "")}</div>`;
  const close = (ev) => { if (!ev || ev.key === "Escape" || ev.type === "click") { box.remove(); document.removeEventListener("keydown", close, true); ev?.stopPropagation(); } };
  box.onclick = close;
  document.addEventListener("keydown", close, true);
  document.body.appendChild(box);
}

// The map: goal and question on top, then the story in date order (task, the decisions taken on it),
// then what's open, then what's next.
function mapHTML(p, ctx) {
  const { esc, hex, STATUS_COLOR, STATUS_TEXT } = ctx, tasks = (p.tasks || []).slice(), pr = progress(tasks);
  let h = `<div class="pr-goal"><div class="lbl">Goal</div><div class="g">${esc(p.goal || p.title)}</div>` +
    (p.question ? `<div class="q">${esc(p.question)}</div>` : "") +
    ((p.lists || []).length ? `<div class="pr-lists">` + p.lists.map((l) =>
      `<a href="${esc(l.html || "#")}" target="_blank" title="${esc(l.prompt)}">${esc(num(l.id))} · ${l.count} papers</a>`).join("") + `</div>` : "") +
    ((p.related || []).length ? `<div class="pr-rel">` + p.related.map((r) =>
      `<button data-rel="${esc(r.slug)}" title="${esc(r.text)}">↔ ${esc(r.title)}</button>`).join("") + `</div>` : "") +
    ((p.systems || []).length ? `<div class="pr-sys">` + p.systems.map((s) =>      // converged parameters live on each system's page
      `<a href="/notebooks/html/lab-standards.html" target="_blank" title="System ${esc(s.slug)}: parameters ${esc(s.status)}">` +
      `<i style="background:${{ converged: "#5fd38d", partial: "#f2c14e" }[s.status] || "#ef6f6c"}"></i>${esc(s.title)} · ${esc(s.status)}</a>`).join("") + `</div>` : "") + `</div>`;
  h += bar(tasks, ctx, "pr-strip") + (tasks.length ? `<div class="pr-legend">${esc(pr.text)}</div>` : "");
  const decs = (p.decisions || []).slice().sort((a, b) => String(a.time).localeCompare(String(b.time)));
  const byTask = {};
  for (const d of decs) (byTask[d.task] ||= []).push(d);
  const loose = decs.filter((d) => !tasks.some((t) => t.id === d.task));
  h += `<div class="pr-map">`;
  let day = "";
  for (const t of tasks.sort((a, b) => String(a.date).localeCompare(String(b.date)) || a.id.localeCompare(b.id))) {
    if (t.date && t.date.slice(0, 10) !== day) {
      day = t.date.slice(0, 10);
      h += `<div class="pr-day">${esc(new Date(day + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }))}</div>`;
    }
    const thumbs = [t.figure && `<img src="${esc(t.figure)}" data-zoom="${esc(t.figure)}" data-caption="${esc(shortTitle(t))}" alt="" title="Click to enlarge">`,
                    t.structure && `<img class="sx" data-structure="${esc(t.structure)}" data-title="${esc(num(t.id) + " · " + shortTitle(t))}" alt="" title="Rotate in 3D">`]
      .filter(Boolean).join("");
    h += `<div class="pr-node"><i class="mk" style="background:${hex(STATUS_COLOR[t.status] ?? 0x9aa3b2)}"></i>` +
      `<div class="pr-task" data-task="${esc(t.id)}" data-notebook="${esc(t.notebook || "")}">` +
      `<div class="tx"><div class="tt">${esc(num(t.id))} · ${esc(shortTitle(t))}<small>${esc(t.cluster || "")}</small></div>` +
      (t.headline ? `<div class="hl">${esc(t.headline)}</div>` : "") +
      `<div class="st">${esc(STATUS_TEXT[t.status] || t.status)}${t.why ? " · " + esc(clip(t.why, 90)) : ""}</div></div>` +
      (thumbs ? `<div class="pr-thumbs">${thumbs}</div>` : "") + `</div></div>`;
    for (const d of byTask[t.id] || [])
      h += `<div class="pr-node dec"><span class="pr-dec" title="${esc(d.question)}"><span class="dm"></span><b>Chose:</b> ${esc(d.choice)}<span class="q">${esc(d.question)}</span></span></div>`;
  }
  for (const d of loose)
    h += `<div class="pr-node dec"><span class="pr-dec" title="${esc(d.question)}"><span class="dm"></span><b>Chose:</b> ${esc(d.choice)}<span class="q">${esc(d.question)}</span></span></div>`;
  if (!tasks.length && !decs.length) h += `<div class="pr-empty">No tasks yet.</div>`;
  for (const o of p.open || [])
    h += `<div class="pr-node"><i class="mk" style="background:#f5b942"></i><div class="pr-open"><b>${o.kind === "decision" ? "For you" : o.kind === "search" ? "Search" : "Open"}</b>` +
      `${esc(o.text)}${o.task ? ` <span style="color:#a36f0e">(${esc(num(o.task))})</span>` : ""}</div></div>`;
  for (const n of p.next || [])
    h += `<div class="pr-node next"><i class="mk"></i><div class="pr-next"><b>Next</b>${esc(n)}</div></div>`;
  return h + `</div>`;
}

// Your last message the lab master hasn't answered (Edit takes it back into the box), or -1.
function unansweredAt(msgs) {
  let k = msgs.length - 1;
  while (k >= 0 && msgs[k].who === "lab master" && msgs[k].text === "(You stopped him before he answered.)") k--;
  return k >= 0 && isOwner(msgs[k].who) ? k : -1;
}

function threadHTML(state, slug, { esc, md }) {
  const key = "project-" + slug, msgs = (state?.discussions || {})[key] || [], lab = state?.lab_master || {};
  const typing = lab.activity === "discussing" && (lab.tasks || []).includes(key), editAt = unansweredAt(msgs);
  return (msgs.length ? "" : `<div class="typing" style="font-style:normal">Ask why, what's next, or how this connects to other work.</div>`) +
    msgs.map((m, k) => `<div class="msg ${isOwner(m.who) ? "me" : "lm"}"><b>${isOwner(m.who) ? "You" : "Lab master"}</b>${md(m.text)}` +
      (k === editAt ? `<button class="pr-link" data-pr-edit data-typing="${typing ? 1 : ""}" title="Take it back into the box to change it">Edit</button>` : "") + `</div>`).join("") +
    (typing ? `<div class="typing">He's replying… <button class="pr-link" data-pr-stop title="Stop him now">Stop</button></div>` : "");
}

// Called by the office on every refresh: new messages reach an open room without closing it.
export function refreshOpenProject(state) {
  lastState = state;
  if (!room || !document.body.contains(room.modal)) { room = null; return; }
  const t = room.modal.querySelector(".pr-thread");
  if (t) t.innerHTML = threadHTML(state, room.slug, room.ctx);
  const busy = ["reviewing", "planning", "discussing"].includes(state?.lab_master?.activity);
  const b = room.modal.querySelector(".pr-ask button.send");
  if (b && !b.dataset.sending) { b.disabled = busy; b.textContent = busy ? "He's busy" : "Send"; }
}

export function openProject(state, slug, ctx) {
  addStyles();
  const p = (state?.projects || []).find((x) => x.slug === slug);
  if (!p) return;
  const { esc, md, hex } = ctx;
  const modal = Object.assign(document.createElement("div"), { className: "pr-modal" });
  const n = (p.tasks || []).length;
  modal.innerHTML = `<div class="pr-panel">` +
    `<div class="pr-head"><b>${esc(p.title)}</b><span class="pr-chip" style="background:${hex(PROJECT_COLOR[p.status] ?? 0x9aa3b2)}">${esc(p.status || "active")}</span>` +
    `<span class="pr-count" title="Task names: ${esc(p.code || "?")}001, ${esc(p.code || "?")}002, ...">code <b data-code>${esc(p.code || "none")}</b>` +
    `${n ? "" : ` <button data-code-edit title="Change the code (possible until the first task)">Change</button>`}</span>` +
    `<span class="pr-count">${n} task${n === 1 ? "" : "s"}${p.updated ? " · updated " + esc(String(p.updated).slice(5, 16).replace("T", " ")) : ""}</span>` +
    `<button data-view="both" ${p.map ? "" : 'class="on"'}>Map + page</button><button data-view="one" ${p.map ? 'class="on"' : ""}>Map</button><button data-view="page">Page</button>` +
    `<button class="pr-close" title="Close (Esc)">×</button></div>` +
    `<div class="pr-body"><div class="pr-mapcol${p.map ? " metro" : ""}">${p.map ? metroHTML(p.map, p, ctx) :
      ((p.map_errors || []).length ? `<div class="pr-open" style="margin-bottom:12px"><b>Map</b>The metro map has a problem, so this is the timeline: ${esc(p.map_errors[0])}</div>` : "") + mapHTML(p, ctx)}</div>` +
    `<div class="pr-pagecol">${p.page ? md(p.page) : `<div class="pr-empty">The lab master hasn't written this project's page yet.</div>`}` +
    `<div class="pr-ask"><div class="lbl">Ask about this project</div><div class="pr-thread">${threadHTML(state, slug, ctx)}</div>` +
    `<textarea data-attach="project:${slug}" placeholder="Talk it through with the lab master"></textarea><button class="send">Send</button></div></div></div></div>`;
  const panel = modal.querySelector(".pr-panel");
  if (p.map) panel.classList.add("one");                             // the metro map reads left to right: give it the full width
  const close = () => { modal.remove(); document.removeEventListener("keydown", onKey, true); if (room?.modal === modal) room = null; };
  const onKey = (e) => { if (e.key === "Escape" && !document.querySelector(".pr-zoom, .st-modal")) close(); };
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  modal.querySelector(".pr-close").onclick = close;
  const codeBtn = modal.querySelector("[data-code-edit]");          // the user's choice of the task prefix, until the first task
  if (codeBtn) codeBtn.onclick = async () => {
    const box = Object.assign(document.createElement("input"), { value: p.code || "", maxLength: 5, size: 5 });
    box.style.cssText = "font:inherit;width:5em;text-transform:uppercase";
    codeBtn.replaceWith(box);
    box.focus();
    box.onkeydown = async (e) => {
      if (e.key === "Escape") { e.stopPropagation(); box.replaceWith(codeBtn); return; }
      if (e.key !== "Enter") return;
      const code = box.value.trim().toUpperCase();
      if (await ctx.doAction({ action: "project-code", project: slug, code }, box)) {
        p.code = code;
        modal.querySelector("[data-code]").textContent = code;
        box.replaceWith(codeBtn);
      }
    };
  };
  document.addEventListener("keydown", onKey, true);
  modal.querySelectorAll("button[data-view]").forEach((b) => {
    b.onclick = () => {
      modal.querySelectorAll("button[data-view]").forEach((x) => x.classList.toggle("on", x === b));
      panel.classList.toggle("one", b.dataset.view === "one");
      panel.classList.toggle("page", b.dataset.view === "page");
    };
  });
  modal.querySelectorAll(".pr-task").forEach((el) => {
    el.onclick = (e) => {
      if (e.target.closest("img")) return;
      if (ctx.openTask) { close(); ctx.openTask(el.dataset.task); return; }
      if (el.classList.contains("open") && el.dataset.notebook) window.open(el.dataset.notebook, "_blank");
      el.classList.add("open");                                       // first click: the full headline; second: the notebook
    };
  });
  modal.querySelectorAll(".pr-dec").forEach((el) => { el.onclick = () => el.classList.toggle("open"); });
  modal.querySelectorAll("img[data-zoom]").forEach((img) => { img.onclick = (e) => { e.stopPropagation(); zoom(img.dataset.zoom, img.dataset.caption); }; });
  const structs = modal.querySelectorAll("img[data-structure]");
  if (structs.length) import("./structure.js?v=20261019a").then((m) => structs.forEach((img) => {
    m.structureThumb(img.dataset.structure, { width: 168, height: 120 }).then((src) => { img.src = src; }).catch(() => img.classList.add("failed"));
    img.onclick = (e) => { e.stopPropagation(); m.openStructure({ title: img.dataset.title, url: img.dataset.structure }); };
  })).catch(() => structs.forEach((img) => img.classList.add("failed")));
  modal.querySelectorAll("button[data-rel]").forEach((b) => { b.onclick = () => { close(); openProject(lastState || state, b.dataset.rel, ctx); }; });
  const ask = modal.querySelector(".pr-ask"), ta = ask.querySelector("textarea"), send = ask.querySelector("button.send");
  ta.onkeydown = (e) => { e.stopPropagation(); };                    // typing mustn't trigger the office's shortcuts
  send.onclick = async () => {
    if (!ta.value.trim()) return;
    send.dataset.sending = "1";
    const ok = await ctx.doAction({ action: "discuss", project: slug, text: ta.value }, send);
    delete send.dataset.sending;
    if (ok) ta.value = "";
  };
  let confirmUntil = 0;                                               // Edit while he's answering: a second click stops him
  modal.querySelector(".pr-thread").addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-pr-edit], button[data-pr-stop]");
    if (!b || !ctx.post) return;
    if (b.dataset.prStop !== undefined) {
      const j = await ctx.post({ action: "lab-stop" });
      return ctx.toast?.(j?.message || "The hub isn't reachable.", !!j?.ok);
    }
    if (b.dataset.typing && Date.now() > confirmUntil) {
      confirmUntil = Date.now() + 4000;
      b.textContent = "Click again: stops him";
      b.style.color = "#b42318";
      return;
    }
    confirmUntil = 0;
    b.disabled = true;
    const j = await ctx.post({ action: "discuss-edit", project: slug });
    ctx.toast?.(j?.message || "The hub isn't reachable.", !!j?.ok);
    if (j?.ok && typeof j.taken === "string") {
      const rest = ta.value.trim();
      ta.value = j.taken + (rest ? "\n\n" + rest : "");
      ta.focus();
    }
  });
  room = { slug, ctx, modal };
  document.body.appendChild(modal);
  if (p.map) wireMetro(modal.querySelector(".pr-mapcol"), p.map, p, ctx);
  refreshOpenProject(lastState || state);
  return close;
}
