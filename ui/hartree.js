// Hartree, the literature researcher: one thread per reading list. Opened from his tag in HQ, the Hartree section of
// the side panel (a list, "Talk to Hartree", "Ask Hartree for papers…") and the reading-list cards in Fock's window.
// Lists on the left with their status, the conversation in the middle (his reply streams in as he writes), the list
// itself on the right: papers with his reasons, tags and links, and the change log. A new search starts with his
// clarifying questions; Search now skips them. The hub runs him (hub/hartree) and keeps the records
// (hub/readinglists.py); the window polls /api/hartree every 1.5 s while he works. Same look as Fock's window.
import { THEMES, say, armed } from "./deck.js?v=20261207a";
import { fockStyles, esc, when, md } from "./fock.js?v=20261207a";
import { isOwner } from "./site.js?v=20261207a";              // the owner's messages carry their name (site.env)

const SEEN = "rcc-hartree-seen";                               // his replies the user has seen, per list (for the "new" marks)
const seenMap = () => JSON.parse(localStorage.getItem(SEEN) || "null");
export const unseen = (lists) => { const seen = seenMap() || {};
  return (lists || []).filter((l) => seen[l.id] !== undefined && (l.replies || 0) > seen[l.id]); };
const markSeen = (lists, t) => {                               // the first opening counts everything so far as seen
  const seen = seenMap() || Object.fromEntries((lists || []).map((l) => [l.id, l.replies || 0]));
  if (t) seen[t.id] = (t.messages || []).filter((m) => m.who === "Hartree").length;
  localStorage.setItem(SEEN, JSON.stringify(seen));
};
const STATUS = { replying: "Hartree is writing", searching: "Hartree is searching", queued: "waiting for Hartree",
                 clarifying: "Hartree asked you" };
const TAGS = [["must-read", "Start here"], ["method", "Methods and benchmarks"], ["data", "Data and measurements"], ["background", "Background"]];
const short = (id) => String(id || "").split("-")[0];

export function openHartree(getState, { post, list: start, onChange } = {}) {
  const open = document.querySelector(".hk-modal");
  if (open) { if (start) open.hartreeSelect?.(start === "new" ? "" : start); return open; }
  fockStyles();
  if (!document.getElementById("hk-css")) {
    const css = document.createElement("style");
    css.id = "hk-css";
    css.textContent = `
    .hk-modal .fk-win { grid-template-columns: 220px minmax(0, 1fr) minmax(0, 1fr); }
    .hk-modal .fk-win.nonote { grid-template-columns: 220px minmax(0, 1fr) 0; }
    .hk-list .body { font-size: .9em; }
    .hk-p { margin: 0 0 .85em; padding-left: .55em; border-left: 3px solid transparent; }
    .hk-p.new { border-left-color: var(--pc); }
    .hk-p .t { font-weight: 600; line-height: 1.3; } .hk-p .t a { color: var(--ink); text-decoration: none; } .hk-p .t a:hover { text-decoration: underline; }
    .hk-p .t .n { color: var(--muted); font-weight: 500; margin-right: .2em; }
    .hk-p .c { font-size: .8em; color: var(--muted); margin: .1em 0 .2em; }
    .hk-p .w { font-size: .92em; }
    .hk-p .c button.hk-drop { font: inherit; font-size: .95em; color: var(--muted); background: none; border: 0; padding: 0 .3em;
      margin-left: .3em; border-radius: 4px; cursor: pointer; } .hk-p .c button.hk-drop:hover { color: #b42318; text-decoration: underline; }
    .hk-p .warn { color: #b42318; font-size: .82em; font-weight: 600; }
    .hk-new { font-size: .68em; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--pc); margin-left: .35em; }
    .hk-log { margin: .2em 0 .5em 1.1em; padding: 0; } .hk-log li { margin-bottom: .35em; } .hk-log .d { font-size: .85em; color: var(--muted); }
    .hk-req { color: var(--muted); font-size: .9em; white-space: pre-wrap; max-height: 9em; overflow: auto; }
    .hk-req.open { max-height: none; }
    .fk-compose.drop textarea { outline: 2px dashed var(--pc); }
    .fk-card.rev { border-style: solid; border-color: color-mix(in srgb, var(--pc) 35%, var(--rule)); }
    .fk-card .det { color: var(--muted); font-size: .92em; margin-top: .2em; }
    `;
    document.head.appendChild(css);
  }
  const pal = THEMES.editorial.palette;
  const modal = document.createElement("div");
  modal.className = "dk-modal fk-modal hk-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="fk-win" style="--pc:${pal[4]}">` +
    `<div class="fk-col fk-list"><h2>Hartree</h2><button class="dk-btn" data-hk-new>New search</button><div class="fk-threads"></div>` +
    `<div class="fk-hint" style="text-align:left;margin-bottom:.5em">Your literature researcher: one conversation per reading list.</div>` +
    `<button class="dk-btn ghost fk-btn-s" data-hk-close>Close (Esc)</button></div>` +
    `<div class="fk-col fk-chat"><div class="fk-head"></div><div class="fk-msgs"></div><div class="fk-compose"></div></div>` +
    `<div class="fk-col fk-note hk-list"></div></div>`;
  document.body.appendChild(modal);
  const win = modal.querySelector(".fk-win"), listEl = modal.querySelector(".fk-threads"), head = modal.querySelector(".fk-head"),
        msgs = modal.querySelector(".fk-msgs"), compose = modal.querySelector(".fk-compose"), paneEl = modal.querySelector(".hk-list");
  const fromState = (getState()?.literature?.lists || []).map((l) => ({ id: l.id, title: l.title || l.prompt, status: l.thread || "ready",
    count: l.count, rev: l.rev, updated: l.created, replies: l.replies }));
  let data = { lists: fromState }, lid = start === "new" ? "" : start || localStorage.getItem("rcc-hartree-list") || "";
  if (lid && !data.lists.some((l) => l.id === lid || l.id.startsWith(lid + "-"))) lid = data.lists[0]?.id || "";
  const drafts = openHartree.drafts ??= {};                         // unsent text per list, kept across openings
  const shownReq = new Set();
  let showList = localStorage.getItem("rcc-hartree-pane") !== "hide";

  const thread = () => (data.thread && (data.thread.id === lid || data.thread.id.startsWith(lid + "-")) ? data.thread : null);
  const busyHere = () => ["replying", "searching", "queued"].includes(thread()?.status);
  const set = (el, html) => { if (el.dataset.html !== html) { el.dataset.html = html; el.innerHTML = html; return true; } return false; };

  function renderList() {
    const fresh = new Set(unseen(data.lists).map((l) => l.id));
    set(listEl, (data.lists || []).map((l) => `<div class="fk-t${l.id === thread()?.id || l.id === lid ? " on" : ""}" data-hk-list="${esc(l.id)}">` +
      `<div class="tt">${fresh.has(l.id) && l.id !== lid ? `<span class="fk-dot"></span>` : ""}<b>${esc(short(l.id))}</b> ${esc(l.title)}</div>` +
      `<div class="tm">${STATUS[l.status] || `${l.count} paper${l.count === 1 ? "" : "s"}${l.rev > 1 ? ` · rev ${l.rev}` : ""} · ${esc(when(l.updated))}`}` +
      `${l.order ? " · Fock's order" : ""}</div></div>`).join("") || `<p class="dk-muted" style="margin:.4em">No reading lists yet.</p>`);
  }

  function renderHead() {
    const t = thread();
    if (!t) return set(head, `<div><h2>New search</h2><div class="sub">Hartree asks a question or two first; Search now skips them.</div></div>`);
    const l = t.list || {}, asking = t.list_status === "clarifying";
    set(head, `<div style="min-width:0;flex:1"><h2>${esc(short(t.id))} · ${esc(t.title || "Untitled list")}</h2>` +
      `<div class="sub">${t.order ? `Fock's work order ${esc(t.order.id)}${t.order.title ? `, for “${esc(t.order.title)}”` : ""} · ` : ""}` +
      `${t.project ? `project ${esc(t.project)} · ` : ""}started ${esc(when(t.created || l.created))}` +
      `${l.papers?.length ? ` · ${l.papers.length} papers` : ""}${l.log?.length > 1 ? ` · rev ${l.log[0].n}` : ""}</div></div>` +
      `<div><div class="acts">` +
      (asking ? `<button class="dk-btn fk-btn-s" data-hk-now ` +
                `title="Hartree skips his questions, searches with his best reading of the request and lists what he assumed.">Search now</button>` : "") +
      (l.html ? `<a class="dk-btn ghost fk-btn-s" href="${esc(l.html)}" target="_blank" style="text-decoration:none">Open page</a>` : "") +
      `<button class="dk-btn ghost fk-btn-s" data-hk-pane>${showList ? "Hide list" : "List"}</button>` +
      `<button class="dk-btn ghost fk-btn-s" data-hk-delete title="Delete this reading list and its conversation for good">Delete</button></div>` +
      (asking && t.status !== "replying" && t.status !== "queued" ? `<div class="fk-hint">Answer his questions below, or Search now</div>` : "") + `</div>`);
  }

  function cardHTML(m, t) {
    if (m.kind === "request" && m.who === "Fock") return `<div class="fk-card"><span class="k">Work order ${esc(m.order || "")}</span>from Fock` +
      `${m.question ? `, for “${esc(m.question)}”` : ""}<div>${esc(m.text)}</div>${m.why ? `<div class="why">Why: ${esc(m.why)}</div>` : ""}</div>`;
    if (m.kind === "ready") return `<div class="fk-card"><span class="k">Reading list</span>${esc(m.text)}</div>`;
    if (m.kind === "revision") return `<div class="fk-card rev"><span class="k">Revised</span>${esc(m.text)}` +
      (m.details ? `<div class="det">${esc(m.details)}</div>` : "") + `</div>`;
    if (m.kind === "error") return `<div class="fk-card err">${esc(m.text)}${m.retry ? `<div><button class="dk-btn fk-btn-s" data-hk-retry>Try again</button></div>` : ""}</div>`;
    return `<div class="fk-card"><span class="k">${m.kind === "now" ? "Search now" : m.kind === "stopped" ? "Stopped" : "Note"}</span>${esc(m.text)}</div>`;
  }

  let confirmEdit = null;                                             // Edit on a message he's answering: the second click
  const confirming = (mid) => confirmEdit?.mid === mid && Date.now() < confirmEdit.until;
  function renderMsgs() {
    const t = thread();
    if (!t) return set(msgs, `<div class="fk-intro"><h2>What papers are you after?</h2>Hartree finds credible papers and says why each one is ` +
      `worth your time; he checks every paper exists and never summarizes them. He asks a question or two first (scope, years, ` +
      `theory or experiment, what it's for), then searches. Afterwards, ask why he picked a paper, narrow or widen the list, ` +
      `or point him at papers you like: he revises the same list and logs what changed. Paste or drop links to papers you like.</div>`);
    const part = t.partial, act = data.activity || {};
    const rows = (t.messages || []).map((m) => m.who === "hub" || (m.who === "Fock" && m.kind === "request") ? cardHTML(m, t) :
      `<div class="fk-m ${isOwner(m.who) ? "me" : "fk"}"><div class="who">${isOwner(m.who) ? "You" : "Hartree"} · ${esc(when(m.time))}</div>` +
      `<div class="b"${m.usage?.seconds ? ` title="${m.usage.seconds} s · ${Math.round(((m.usage.input || 0) + (m.usage.cache_read || 0) + (m.usage.cache_write || 0)) / 1000)}k tokens in, ${m.usage.output || 0} out"` : ""}>${md(m.text)}</div>` +
      ((t.editable || []).includes(m.mid) ? `<div class="fk-edit"><button class="fk-link" data-hk-edit="${esc(m.mid)}" title="Take it back into the box to change it"` +
        (confirming(m.mid) ? ` style="color:#b42318;font-weight:600">Click again: stops Hartree` : `>Edit`) + `</button></div>` : "") + `</div>`);
    if (["replying", "searching"].includes(t.status)) rows.push(`<div class="fk-m fk"><div class="who">Hartree</div>` + (part?.text ? `<div class="b">${md(part.text)}</div>` : "") +
      `<div class="fk-doing">${esc(part?.doing && !["writing", "thinking"].includes(part.doing) ? "Hartree is " + part.doing : part?.text ? "Hartree is writing" : "Hartree is thinking")}</div>` +
      (act.list === t.id ? `<button class="dk-btn ghost fk-btn-s fk-stop" data-hk-stop title="Stop him now; what he changed so far stays">Stop</button>` : "") + `</div>`);
    else if (t.status === "queued") rows.push(`<div class="fk-doing" style="margin-left:0">${act.list && act.list !== t.id ? "Hartree is on another list; this one is next" : "Hartree is about to answer"}</div>`);
    const near = msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 90;
    if (set(msgs, rows.join("")) && near) msgs.scrollTop = msgs.scrollHeight;
  }

  function renderCompose() {
    const t = thread(), key = t ? t.id : "__new";
    const projects = getState()?.projects || [];
    const hint = !t ? "The papers you're looking for, in a sentence or a paragraph; links to papers you like help" :
      t.list_status === "clarifying" ? "Answer his questions" : "Ask why he picked a paper, narrow or widen the list, or point at papers you like";
    set(compose, `<textarea data-hk-text data-attach="hartree:${t ? esc(String(t.id).split("-")[0]) : "new"}" placeholder="${esc(hint)}"></textarea>` +
      `<div class="row"><span>${t ? "⌘↩ sends" : `<select data-hk-project><option value="">No project</option>${projects.map((p) => `<option value="${esc(p.slug)}">${esc(p.title)}</option>`).join("")}</select>`}</span>` +
      `<span>${t ? "" : `<button class="dk-btn ghost" data-hk-start-now title="No questions: he searches at once and lists what he assumed">Search now</button> `}` +
      `<button class="dk-btn" data-hk-send>${t ? "Send" : "Ask Hartree"}</button></span></div>`);
    const ta = compose.querySelector("textarea");
    if (ta.dataset.key !== key) { ta.dataset.key = key; ta.value = drafts[key] || ""; }
  }

  function paperHTML(p, canDrop) {
    const who = (p.authors || []).slice(0, 3).join(", ") + ((p.n_authors || 0) > 3 ? " et al." : "");
    const badge = p.peer_reviewed ? "peer reviewed" : p.peer_reviewed === false ? "preprint, not peer reviewed" : p.kind;
    return `<div class="hk-p${p.new ? " new" : ""}"><div class="t"><span class="n">${p.n}.</span><a href="${esc(p.link)}" target="_blank">${esc(p.title)}</a>` +
      `${p.new ? `<span class="hk-new">new</span>` : ""}</div>` +
      `<div class="c">${esc(who)}${p.venue ? ` · <i>${esc(p.venue)}</i>` : ""} · ${esc(p.year ?? "")} · ${esc(badge)}` +
      `${p.cited_by != null ? ` · cited ${esc(p.cited_by)}` : ""}${(p.also_in || []).length ? ` · also in ${esc(p.also_in.join(", "))}` : ""}` +
      `${canDrop ? `<button class="hk-drop" data-hk-drop="${esc(p.id)}" title="Delete this paper from the list">Delete</button>` : ""}</div>` +
      (p.retracted ? `<div class="warn">Retracted</div>` : "") + `<div class="w">${esc(p.why)}</div></div>`;
  }

  function renderPane() {
    const t = thread();
    if (!t) return set(paneEl, `<h3>The reading list</h3><div class="body dk-muted">Each list shows here as it grows: the papers with Hartree's reasons, ` +
      `grouped as Start here, Methods and benchmarks, Data and measurements, Background, and a log of every revision.</div>`);
    const l = t.list || {}, papers = l.papers || [], peer = papers.filter((p) => p.peer_reviewed).length;
    const reqOpen = shownReq.has(t.id), canDrop = t.list_status === "ready" && !["replying", "searching"].includes(t.status);
    let h = `<h3>${esc(short(t.id))} · ${papers.length} paper${papers.length === 1 ? "" : "s"}</h3>` +
      `<div class="path">${papers.length ? `${peer} peer reviewed · ${papers.length - peer} other · ` : ""}${l.searches || 0} searches${l.html ? ` · <a href="${esc(l.html)}" target="_blank">open as a page</a>` : ""}</div><div class="body">`;
    h += `<h4>Request</h4><div class="hk-req${reqOpen ? " open" : ""}" data-hk-req>${esc(t.prompt)}</div>`;
    if (l.scope) h += `<h4>Scope now</h4><p>${esc(l.scope)}</p>`;
    if ((l.assumptions || []).length) h += `<h4>Hartree assumed</h4><ul>${l.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>`;
    if ((l.log || []).length) h += `<h4>Changes</h4><ul class="hk-log">${l.log.map((r) => `<li>${esc(r.line)}${r.details ? `<div class="d">${esc(r.details)}</div>` : ""}</li>`).join("")}</ul>`;
    if ((l.seeds || []).length) h += `<h4>You gave</h4><ul>${l.seeds.map((s) => `<li>${s.title ? esc(s.title) + (s.year ? ` (${esc(s.year)})` : "") :
      s.query ? `search: ${esc(s.query)}` : esc(s.url)}${s.unresolved ? " · couldn't identify it" : ""}</li>`).join("")}</ul>`;
    for (const [tag, name] of TAGS) {
      const group = papers.filter((p) => p.tag === tag);
      if (group.length) h += `<h4>${name} (${group.length})</h4>` + group.map((p) => paperHTML(p, canDrop)).join("");
    }
    if (!papers.length) h += `<p class="dk-muted">${t.list_status === "clarifying" ? "No papers yet: Hartree searches once you've answered (or Search now)." : "No papers yet."}</p>`;
    if ((l.suggestions || []).length) h += `<h4>Suggestions for the lab</h4><ul>${l.suggestions.map((x) => `<li>${esc(x.text)}</li>`).join("")}</ul>`;
    if (l.strategy) h += `<h4>How he searched</h4><p>${esc(l.strategy)}</p>`;
    set(paneEl, h + `</div>`);
  }

  let shownId = null;
  function render() {
    win.classList.toggle("nonote", !showList);
    renderList(); renderHead(); renderMsgs(); renderCompose(); renderPane();
    if (shownId !== (thread()?.id ?? "")) { shownId = thread()?.id ?? ""; msgs.scrollTop = msgs.scrollHeight; }
    if (data.lists?.length) markSeen(data.lists, thread());
  }

  // Polling: every 1.5 s while he works on this list (or anywhere), else every 8 s.
  let timer = null, closed = false;
  async function load() {
    try {
      const r = await fetch(`/api/hartree?list=${encodeURIComponent(lid)}`, { cache: "no-store" });
      if (r.ok) take(await r.json());
    } catch (e) { /* the hub is restarting: keep what's shown */ }
  }
  function take(j) {
    if (!j || !j.lists) return;
    data = j;
    if (j.thread) lid = j.thread.id;                                 // a search just started, or a short id resolved
    else if (lid && !data.lists.some((l) => l.id === lid)) lid = "";
    if (lid) localStorage.setItem("rcc-hartree-list", lid);
    render();
  }
  async function poll() {
    if (closed) return;
    await load();
    clearTimeout(timer);
    timer = setTimeout(poll, busyHere() || (data.activity?.activity || "idle") !== "idle" ? 1500 : 8000);
  }
  const select = (id) => { lid = id; data.thread = null; localStorage.setItem("rcc-hartree-list", id); render(); poll(); };
  modal.hartreeSelect = select;
  const act = async (body, btn) => {
    if (btn) btn.disabled = true;
    const j = await post(body);
    if (btn) btn.disabled = false;
    if (j?.lists) take(j);
    say(modal, j?.message || "The hub isn't reachable.", !!j?.ok);
    onChange?.();
    clearTimeout(timer); timer = setTimeout(poll, 1200);
    return j;
  };

  modal.addEventListener("click", async (e) => {
    const b = e.target.closest("button, [data-hk-list], [data-hk-req]");
    if (!b) { if (e.target === modal) close(); return; }
    const t = thread();
    if (b.dataset.hkList) return select(b.dataset.hkList);
    if (b.dataset.hkReq !== undefined) { shownReq.has(t?.id) ? shownReq.delete(t?.id) : shownReq.add(t?.id); paneEl.dataset.html = ""; return renderPane(); }
    if (b.dataset.hkClose !== undefined) return close();
    if (b.dataset.hkNew !== undefined) { lid = ""; data.thread = null; render(); compose.querySelector("textarea").focus(); return; }
    if (b.dataset.hkSend !== undefined) return send(b, false);
    if (b.dataset.hkStartNow !== undefined) return send(b, true);
    if (b.dataset.hkPane !== undefined) { showList = !showList; localStorage.setItem("rcc-hartree-pane", showList ? "show" : "hide"); return render(); }
    if (!t) return;
    if (b.dataset.hkNow !== undefined) return act({ action: "hartree-now", list: t.id }, b);
    if (b.dataset.hkRetry !== undefined) return act({ action: "hartree-retry", list: t.id }, b);
    if (b.dataset.hkStop !== undefined) return act({ action: "hartree-stop", list: t.id }, b);
    if (b.dataset.hkEdit) {                                             // Edit: the message comes back into the box
      const mid = b.dataset.hkEdit, queued = (t.pending || []).some((p) => p.mid === mid);
      if (!queued && ["replying", "searching"].includes(t.status) && !confirming(mid)) {
        confirmEdit = { mid, until: Date.now() + 4000 };
        setTimeout(() => { msgs.dataset.html = ""; renderMsgs(); }, 4100);
        msgs.dataset.html = ""; return renderMsgs();
      }
      confirmEdit = null;
      const j = await act({ action: "hartree-edit", list: t.id, mid }, b);
      if (j?.ok && typeof j.taken === "string") {
        const ta = compose.querySelector("textarea"), rest = ta.value.trim();
        ta.value = j.taken + (rest ? "\n\n" + rest : "");
        drafts[t.id] = ta.value;
        ta.focus();
      }
      return;
    }
    if (b.dataset.hkDelete !== undefined && armed(b, "Click again to delete the list")) {
      const j = await act({ action: "hartree-delete", list: t.id }, b);
      if (j?.ok) select(data.lists[0]?.id || "");
    }
    if (b.dataset.hkDrop && armed(b, "Click again to delete")) return act({ action: "hartree-drop", list: t.id, paper: b.dataset.hkDrop }, b);
  });
  async function send(btn, now) {
    const ta = compose.querySelector("textarea"), text = ta.value.trim(), t = thread();
    if (!text) return;
    const j = t ? await act({ action: "hartree-send", list: t.id, text }, btn)
                : await act({ action: "hartree-new", text, ask: !now, project: compose.querySelector("[data-hk-project]")?.value || "" }, btn);
    if (j?.ok) {
      delete drafts[t ? t.id : "__new"];
      compose.querySelector("textarea").value = "";
      msgs.scrollTop = msgs.scrollHeight;
    }
  }
  compose.addEventListener("input", (e) => { if (e.target.dataset.hkText !== undefined) drafts[e.target.dataset.key] = e.target.value; });
  // Links dragged in from Safari (or anywhere) land in the box, one per line.
  compose.addEventListener("dragover", (e) => { e.preventDefault(); compose.classList.add("drop"); });
  compose.addEventListener("dragleave", () => compose.classList.remove("drop"));
  compose.addEventListener("drop", (e) => {
    e.preventDefault();
    compose.classList.remove("drop");
    const got = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "";
    const links = got.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
    const ta = compose.querySelector("textarea");
    if (!links.length) return;
    ta.value = (ta.value.trim() ? ta.value.replace(/\s*$/, "\n") : "") + links.join("\n") + "\n";
    drafts[ta.dataset.key] = ta.value;
    ta.focus();
  });
  modal.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && e.target.dataset.hkText !== undefined) {
      e.preventDefault(); send(compose.querySelector("[data-hk-send]"), false);
    }
  });
  const close = () => { closed = true; clearTimeout(timer); document.removeEventListener("keydown", onKey, true); modal.remove(); onChange?.(); };
  const onKey = (e) => { if (e.key === "Escape" && !e.target.closest?.("textarea, input")) { e.stopImmediatePropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  render();
  poll();
  if (!lid) compose.querySelector("textarea").focus();
  return modal;
}
