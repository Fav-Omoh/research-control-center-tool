// Fock, the user's thinking partner: one thread per research question, talked through before anything becomes
// work. Opened from his tag in HQ or "Fock" in the side panel. Threads on the left, the conversation in the
// middle (his reply streams in as he writes), the question note on the right. Make it work hands the note
// to the lab master; a note he sends back as not ready, and the results of tasks drafted from it, come back to
// Fock as cards in the thread. The hub runs him (hub/fock) and keeps the records (hub/questions.py); the window
// polls /api/fock every 1.5 s while he writes. Same Editorial look as the Library.
import { addStyles, THEMES, armed, say } from "./deck.js?v=20261207a";
import { isOwner } from "./site.js?v=20261207a";              // the owner's messages carry their name (site.env)

export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,;:!?]|$)/g, "$1<i>$2</i>")
  .replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank">$1</a>');
export const when = (t) => { if (!t) return ""; const d = new Date(t), today = new Date().toDateString() === d.toDateString();
  return today ? t.slice(11, 16) : `${t.slice(5, 10)} ${t.slice(11, 16)}`; };
const SEEN = "rcc-fock-seen";                                  // replies the user has seen, per thread (for the "new" marks)
export const unseen = (threads) => { const seen = JSON.parse(localStorage.getItem(SEEN) || "{}");
  return (threads || []).filter((t) => (t.replies || 0) > (seen[t.slug] ?? 0)); };
const markSeen = (t) => { if (!t) return; const seen = JSON.parse(localStorage.getItem(SEEN) || "{}");
  seen[t.slug] = (t.messages || []).filter((m) => m.who === "Fock").length; localStorage.setItem(SEEN, JSON.stringify(seen)); };

// Chat and note markdown: paragraphs, lists, quotes, headings (the note's sections), bold, italics, code. soft: a
// single line break inside a paragraph is a space, as in a hard-wrapped file (the question notes; 2026-12-05:
// their sentences broke mid-line); in chat it stays a line break.
export function md(text, { soft = false } = {}) {
  const out = []; let list = null, para = [], quote = [];
  const join = soft ? " " : "<br>";
  const flush = () => {
    if (para.length) out.push(`<p>${para.map(inline).join(join)}</p>`);
    if (quote.length) out.push(`<blockquote>${quote.map(inline).join(join)}</blockquote>`);
    if (list) out.push(`<${list.tag}>${list.items.map((x) => `<li>${inline(x)}</li>`).join("")}</${list.tag}>`);
    para = []; quote = []; list = null;
  };
  for (const line of String(text || "").split("\n")) {
    const li = line.match(/^\s*(?:([-*])|(\d+)[.)])\s+(.*)$/);
    if (li) { const tag = li[1] ? "ul" : "ol"; if (para.length || quote.length || (list && list.tag !== tag)) flush(); (list ??= { tag, items: [] }).items.push(li[3]); continue; }
    if (/^\s*>/.test(line)) { if (para.length || list) flush(); quote.push(line.replace(/^\s*>\s?/, "")); continue; }
    if (/^#{1,4} /.test(line)) { flush(); out.push(`<h4>${inline(line.replace(/^#+ /, ""))}</h4>`); continue; }
    if (!line.trim()) { flush(); continue; }
    if (list && /^\s{2,}\S/.test(line)) { list.items[list.items.length - 1] += " " + line.trim(); continue; }
    if (list || quote.length) flush();
    para.push(line);
  }
  flush();
  return out.join("");
}
// The note: its frontmatter as a few chips, then the sections.
function noteHTML(text, lists) {
  const m = String(text || "").match(/^---\s*\n([\s\S]*?)\n---\s*\n?/);
  const meta = {};
  if (m) for (const l of m[1].split("\n")) { const k = l.match(/^(\w+):\s*(.*)$/); if (k) meta[k[1]] = k[2].replace(/^"(.*)"$/, "$1"); }
  const body = m ? text.slice(m[0].length) : text;
  const ids = (meta.reading_lists || "").replace(/[[\]]/g, "").split(",").map((x) => x.trim()).filter(Boolean);
  const chips = [meta.status && `<span class="dk-chip ${["ready", "answered"].includes(meta.status) ? "converged" : meta.status === "handed-over" ? "" : "partial"}">${esc(meta.status)}</span>`,
    meta.project && `<span class="fk-meta">project ${esc(meta.project)}</span>`,
    ...ids.map((id) => lists?.[id]?.html ? `<a class="fk-meta" href="${esc(lists[id].html)}" target="_blank">${esc(id.split("-")[0])}</a>` : `<span class="fk-meta">${esc(id.split("-")[0])}${lists?.[id]?.deleted ? " (deleted)" : ""}</span>`),
    meta.updated && `<span class="fk-meta">updated ${esc(when(meta.updated))}</span>`].filter(Boolean).join(" ");
  return `<div class="fk-chips">${chips}</div>${md(body, { soft: true })}`;
}

// The window's look, shared with Hartree's window (ui/hartree.js).
export function fockStyles() {
  addStyles();
  if (!document.getElementById("fk-css")) {
    const css = document.createElement("style");
    css.id = "fk-css";
    css.textContent = `
    .fk-win { position: relative; width: min(95vw, 1320px); height: min(88vh, 860px); background: var(--bg); color: var(--ink);
              border-radius: var(--radius); box-shadow: 0 24px 70px rgba(0,0,0,.5); box-sizing: border-box; border-left: 8px solid var(--pc);
              display: grid; grid-template-columns: 210px minmax(0, 1fr) minmax(0, .82fr); font: 14px/1.5 var(--b-font); overflow: hidden; }
    .fk-win.nonote { grid-template-columns: 210px minmax(0, 1fr) 0; } .fk-win.nonote .fk-note { display: none; }
    .fk-col { display: flex; flex-direction: column; min-height: 0; min-width: 0; padding: 1.1em 1.2em; box-sizing: border-box; }
    .fk-list { border-right: 1px solid var(--rule); background: color-mix(in srgb, var(--pc) 4%, var(--bg)); padding: 1.1em .8em; }
    .fk-list h2, .fk-head h2, .fk-note h3 { font-family: var(--h-font); font-weight: 600; margin: 0; }
    .fk-list h2 { font-size: 1.35em; margin: 0 .2em .5em; }
    .fk-threads { overflow: auto; flex: 1; margin-top: .7em; }
    .fk-t { padding: .5em .6em; border-radius: 8px; cursor: pointer; margin-bottom: .15em; border-left: 3px solid transparent; }
    .fk-t:hover { background: var(--card); } .fk-t.on { background: var(--card); border-left-color: var(--pc); box-shadow: 0 1px 3px rgba(0,0,0,.06); }
    .fk-t .tt { font-weight: 600; font-size: .9em; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .fk-t .tm { font-size: .75em; color: var(--muted); margin-top: .15em; }
    .fk-dot { display: inline-block; width: .5em; height: .5em; border-radius: 50%; background: var(--pc); margin-right: .3em; vertical-align: .1em; }
    .fk-head { display: flex; gap: .8em; align-items: flex-start; justify-content: space-between; padding-bottom: .6em; border-bottom: 1px solid var(--rule); }
    .fk-head h2 { font-size: 1.4em; line-height: 1.2; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .fk-head .sub { font-size: .78em; color: var(--muted); margin-top: .2em; }
    .fk-head .acts { display: flex; gap: .4em; flex-shrink: 0; flex-wrap: wrap; justify-content: flex-end; }
    .fk-head input { font: 600 1.1em var(--h-font); width: 100%; border: var(--card-border); border-radius: 8px; padding: .25em .5em; background: var(--card); color: var(--ink); }
    .fk-btn-s { font-size: .78em !important; padding: .45em .95em !important; }
    .fk-msgs { flex: 1; overflow: auto; padding: .9em .2em .6em; min-height: 0; }
    .fk-m { margin: 0 0 .8em; max-width: 88%; }
    .fk-m .b { padding: .55em .85em; border-radius: 14px; }
    .fk-m.me { margin-left: auto; } .fk-m.me .b { background: color-mix(in srgb, var(--pc) 12%, var(--card)); border-bottom-right-radius: 4px; }
    .fk-m.fk .b { background: var(--card); border: var(--card-border); border-bottom-left-radius: 4px; }
    .fk-m .who { font-size: .72em; color: var(--muted); margin: 0 .5em .15em; text-transform: uppercase; letter-spacing: .07em; }
    .fk-m.me .who { text-align: right; }
    .fk-edit { text-align: right; margin-top: .2em; }
    .fk-link { background: none; border: none; padding: 0; font: inherit; font-size: .75em; color: var(--muted); text-decoration: underline; cursor: pointer; }
    .fk-stop { margin: .4em .6em 0; }
    .fk-m.hz .b { border-left: 3px solid #127a75; }   /* a note Hartree left from his reading list */
    .fk-m p, .fk-note p { margin: 0 0 .55em; } .fk-m p:last-child { margin-bottom: 0; }
    .fk-m ul, .fk-m ol, .fk-note ul, .fk-note ol { margin: .2em 0 .55em 1.2em; padding: 0; }
    .fk-m blockquote, .fk-note blockquote { margin: .3em 0 .6em; padding-left: .8em; border-left: 3px solid var(--rule); color: var(--muted); }
    .fk-m code, .fk-note code { font: .85em ui-monospace, Menlo, monospace; background: var(--zebra); padding: .05em .3em; border-radius: 4px; word-break: break-all; }
    .fk-doing { font-size: .8em; color: var(--muted); margin: .35em .6em 0; }
    .fk-doing::after { content: "…"; animation: fk-blink 1.2s infinite; }
    @keyframes fk-blink { 50% { opacity: .2; } }
    .fk-card { margin: .2em auto .9em; max-width: 92%; font-size: .85em; padding: .5em .8em; border-radius: 10px; border: 1px dashed var(--rule);
               background: color-mix(in srgb, var(--card) 60%, transparent); }
    .fk-card .k { font-size: .78em; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--pc); margin-right: .4em; }
    .fk-card .why { color: var(--muted); font-size: .92em; margin-top: .2em; }
    .fk-card .plan { margin-top: .5em; padding-top: .5em; border-top: 1px solid var(--rule); max-height: 22em; overflow: auto; }
    .fk-card.err { border-color: #e7b4ae; background: #fcf1ef; }
    .fk-card.back { border-color: #e2c48a; background: #fdf6e6; }
    .fk-card .res { margin-top: .3em; }
    .fk-card button { margin-top: .4em; }
    .fk-compose { border-top: 1px solid var(--rule); padding-top: .7em; display: flex; flex-direction: column; gap: .45em; }
    .fk-compose textarea { width: 100%; box-sizing: border-box; min-height: 4.6em; max-height: 14em; resize: vertical; font: 1em/1.45 var(--b-font);
                           border: var(--card-border); border-radius: 10px; padding: .55em .7em; background: var(--card); color: var(--ink); }
    .fk-compose .row { display: flex; justify-content: space-between; align-items: center; gap: .6em; font-size: .78em; color: var(--muted); }
    .fk-compose select { font: 1em var(--b-font); border: var(--card-border); border-radius: 8px; padding: .3em .5em; background: var(--card); color: var(--ink); }
    .fk-intro { color: var(--muted); max-width: 34em; margin: 1.6em 0 1em; }
    .fk-intro h2 { font-family: var(--h-font); color: var(--ink); font-size: 1.7em; margin: 0 0 .4em; }
    .fk-note { border-left: 1px solid var(--rule); background: color-mix(in srgb, var(--card) 55%, var(--bg)); }
    .fk-note h3 { font-size: 1.15em; } .fk-note .path { font-size: .72em; color: var(--muted); word-break: break-all; }
    .fk-note .body { overflow: auto; flex: 1; margin-top: .6em; font-size: .92em; }
    .fk-note h4 { font-size: .74em; text-transform: uppercase; letter-spacing: .1em; color: var(--pc); margin: 1.1em 0 .35em; }
    .fk-chips { display: flex; gap: .35em; flex-wrap: wrap; align-items: center; }
    .fk-meta { font-size: .75em; color: var(--muted); border: 1px solid var(--rule); border-radius: 1em; padding: .05em .6em; text-decoration: none; }
    .fk-hint { font-size: .72em; color: var(--muted); text-align: right; margin-top: .25em; }
    `;
    document.head.appendChild(css);
  }
}

export function openFock(getState, { post, thread: start, onChange } = {}) {
  const open = document.querySelector(".fk-modal");
  if (open) { if (start) open.fockSelect?.(start); return open; }
  fockStyles();
  const pal = THEMES.editorial.palette;
  const modal = document.createElement("div");
  modal.className = "dk-modal fk-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="fk-win" style="--pc:${pal[3]}">` +
    `<div class="fk-col fk-list"><h2>Fock</h2><button class="dk-btn" data-fk-new>New question</button><div class="fk-threads"></div>` +
    `<div class="fk-hint" style="text-align:left;margin-bottom:.5em">Your thinking partner: talk a question through before it becomes work.</div>` +
    `<button class="dk-btn ghost fk-btn-s" data-fk-close>Close (Esc)</button></div>` +
    `<div class="fk-col fk-chat"><div class="fk-head"></div><div class="fk-msgs"></div><div class="fk-compose"></div></div>` +
    `<div class="fk-col fk-note"></div></div>`;
  document.body.appendChild(modal);
  const win = modal.querySelector(".fk-win"), listEl = modal.querySelector(".fk-threads"), head = modal.querySelector(".fk-head"),
        msgs = modal.querySelector(".fk-msgs"), compose = modal.querySelector(".fk-compose"), noteEl = modal.querySelector(".fk-note");
  let data = { threads: getState()?.fock?.threads || [] }, slug = start || localStorage.getItem("rcc-fock-thread") || "", renaming = false;
  if (!data.threads.some((t) => t.slug === slug)) slug = data.threads[0]?.slug || "";
  const drafts = openFock.drafts ??= {};                               // unsent text per thread, kept across openings
  const shownPlans = new Set();
  let showNote = localStorage.getItem("rcc-fock-note") !== "hide";
  win.classList.toggle("nonote", !showNote);

  const thread = () => (data.thread && data.thread.slug === slug ? data.thread : null);
  const busyHere = () => ["replying", "queued"].includes(thread()?.status) || (thread()?.orders || []).some((o) => ["queued", "searching"].includes(o.status)) ||
    ["queued", "planning"].includes(thread()?.handover?.status);
  const set = (el, html) => { if (el.dataset.html !== html) { el.dataset.html = html; el.innerHTML = html; return true; } return false; };

  function renderList() {
    const fresh = new Set(unseen(data.threads).map((t) => t.slug));
    set(listEl, (data.threads || []).map((t) => `<div class="fk-t${t.slug === slug ? " on" : ""}" data-fk-thread="${esc(t.slug)}">` +
      `<div class="tt">${fresh.has(t.slug) && t.slug !== slug ? `<span class="fk-dot"></span>` : ""}${esc(t.title)}</div>` +
      `<div class="tm">${t.status === "replying" ? "Fock is writing" : t.status === "queued" ? "waiting for Fock" :
        t.handover === "planning" ? "with the lab master" : t.note_status === "answered" ? "answered" : t.handover === "planned" ? "handed over" :
        t.handover === "returned" ? "sent back, not ready" : t.note_status === "ready" ? "ready to hand over" : esc(when(t.updated))}` +
      `${t.orders ? " · Hartree searching" : ""}</div></div>`).join("") || `<p class="dk-muted" style="margin:.4em">No questions yet.</p>`);
  }

  function renderHead() {
    const t = thread();
    if (!t) return set(head, `<div><h2>New question</h2><div class="sub">Talk it through first; nothing becomes work until you click Make it work.</div></div>`);
    const h = t.handover || {}, replying = t.status === "replying";
    const label = h.status === "queued" ? "Waiting for the lab master" : h.status === "planning" ? "The lab master is planning it" :
      ["planned", "returned"].includes(h.status) ? "Make it work again" : "Make it work";
    const noteStatus = (t.note.match(/^status:\s*"?([\w-]+)/m) || [])[1];
    set(head, `<div style="min-width:0;flex:1">` + (renaming ? `<input data-fk-title value="${esc(t.title)}">` : `<h2>${esc(t.title)}</h2>`) +
      `<div class="sub">${t.project ? `project ${esc(t.project)} · ` : ""}started ${esc(when(t.created))}` +
      `${(t.orders || []).length ? ` · ${t.orders.length} work order${t.orders.length > 1 ? "s" : ""}` : ""}</div></div>` +
      `<div><div class="acts">` + (renaming ? `<button class="dk-btn fk-btn-s" data-fk-rename-save>Save</button><button class="dk-btn ghost fk-btn-s" data-fk-rename-cancel>Cancel</button>`
        : `<button class="dk-btn ghost fk-btn-s" data-fk-rename>Rename</button><button class="dk-btn ghost fk-btn-s" data-fk-note>${showNote ? "Hide note" : "Note"}</button>` +
          `<button class="dk-btn ghost fk-btn-s" data-fk-delete>Delete</button>` +
          `<button class="dk-btn fk-btn-s" data-fk-handover ${replying || ["queued", "planning"].includes(h.status) || noteStatus !== "ready" ? "disabled" : ""} ` +
          `title="${noteStatus !== "ready" ? "Locked until Fock marks the note ready: the question, what each result would mean and the assumptions in your words, and your explanation of the plan back to him" :
            "Fock takes the note to the lab master, who returns the plan's decisions for you to make. Nothing is drafted or runs until you decide"}">${label}</button>`) + `</div>` +
      (!renaming && noteStatus !== "ready" && !["queued", "planning"].includes(h.status) ? `<div class="fk-hint">Make it work opens when Fock marks the note ready</div>` : "") +
      (!renaming && h.status === "returned" ? `<div class="fk-hint">The lab master sent it back: not ready</div>` : "") + `</div>`);
  }

  function cardHTML(m, t) {
    if (m.kind === "order") {
      const o = (t.orders || []).find((x) => x.id === m.order) || {};
      const st = { queued: "queued, Hartree is busy", searching: "Hartree is searching", ready: "list ready", failed: "no list", cancelled: "cancelled" }[o.status] || o.status || "";
      return `<div class="fk-card"><span class="k">Work order ${esc(m.order)}</span>for Hartree <span class="dk-chip ${o.status === "ready" ? "converged" : "partial"}">${esc(st)}</span>` +
        `<div>${esc(m.text)}</div>${m.why ? `<div class="why">Why: ${esc(m.why)}</div>` : ""}</div>`;
    }
    if (m.kind === "list" || m.kind === "revision") {                   // a list for his order, or the user's revision of it
      const l = (t.lists || {})[m.list] || {};
      return `<div class="fk-card"><span class="k">${m.kind === "list" ? "Reading list" : "Revised"}</span>${esc(m.text)}` +
        (l.title && m.kind === "list" ? `<div>${esc(l.title)}</div>` : "") + `<div>` +
        (l.deleted ? `<span class="dk-muted">You deleted ${esc(m.list.split("-")[0])}.</span>` :
          (l.html ? `<a href="${esc(l.html)}" target="_blank">Open ${esc(m.list.split("-")[0])}</a> · ` : "") +
          `<a href="#" data-fk-hartree="${esc(m.list)}">Talk to Hartree about it</a>`) + `</div></div>`;
    }
    if (m.kind === "plan") {
      const k = m.time, open = shownPlans.has(k);
      return `<div class="fk-card"><span class="k">Lab master</span>${esc(m.text)}<div><button class="dk-btn ghost fk-btn-s" data-fk-plan="${esc(k)}">${open ? "Hide his plan" : "Read his plan"}</button></div>` +
        (open ? `<div class="plan">${md(m.plan_text || "(The plan file is gone.)")}</div>` : "") + `</div>`;
    }
    if (m.kind === "returned") {                                         // the lab master says it isn't ready; Fock answers once
      const k = m.time, open = shownPlans.has(k);
      return `<div class="fk-card back"><span class="k">Sent back</span>The lab master says it isn't ready: ${esc(m.text)}` +
        `<div><button class="dk-btn ghost fk-btn-s" data-fk-plan="${esc(k)}">${open ? "Hide his answer" : "Read his answer"}</button></div>` +
        (open ? `<div class="plan">${md(m.plan_text || "(His answer is gone.)")}</div>` : "") + `</div>`;
    }
    if (m.kind === "results") return `<div class="fk-card"><span class="k">Results</span>${esc(m.text)}` +   // closed tasks from this question
      (m.cards || []).map((c) => `<div class="res"><b>${c.html ? `<a href="${esc(c.html)}" target="_blank">${esc(c.task.split("-")[0])}</a>` : esc(c.task.split("-")[0])}</b> ` +
        `${esc(c.result || c.title || c.task)}</div>`).join("") + `</div>`;
    if (m.kind === "error") return `<div class="fk-card err">${esc(m.text)}${m.retry ? `<div><button class="dk-btn fk-btn-s" data-fk-retry>Try again</button></div>` : ""}</div>`;
    return `<div class="fk-card"><span class="k">${m.kind === "handover" ? "Make it work" : m.kind === "task" ? "Task" : m.kind === "stopped" ? "Stopped" : "Note"}</span>${esc(m.text)}</div>`;
  }

  let confirmEdit = null;                                             // Edit on a message he's answering: the second click
  const confirming = (mid) => confirmEdit?.mid === mid && Date.now() < confirmEdit.until;
  function renderMsgs() {
    const t = thread();
    if (!t) return set(msgs, `<div class="fk-intro"><h2>What are you wondering about?</h2>Fock thinks it through with you: he asks back, separates what's known ` +
      `from what's assumed, says which calculation would decide it, and keeps a question note. He can ask Hartree for papers. ` +
      `When the note is sharp, Make it work hands it to the lab master.</div>`);
    const part = t.partial, act = data.activity || {};
    const rows = (t.messages || []).map((m) => m.who === "hub" ? cardHTML(m, t) :
      `<div class="fk-m ${isOwner(m.who) ? "me" : m.who === "Hartree" ? "fk hz" : "fk"}"><div class="who">${isOwner(m.who) ? "You" : m.who === "Hartree" ? `Hartree · note on ${esc((m.list || "").split("-")[0])}` : "Fock"} · ${esc(when(m.time))}</div>` +
      `<div class="b"${m.usage?.seconds ? ` title="${m.usage.seconds} s · ${Math.round(((m.usage.input || 0) + (m.usage.cache_read || 0) + (m.usage.cache_write || 0)) / 1000)}k tokens in, ${m.usage.output || 0} out"` : ""}>${md(m.text)}</div>` +
      ((t.editable || []).includes(m.mid) ? `<div class="fk-edit"><button class="fk-link" data-fk-edit="${esc(m.mid)}" title="Take it back into the box to change it"` +
        (confirming(m.mid) ? ` style="color:#b42318;font-weight:600">Click again: stops Fock` : `>Edit`) + `</button></div>` : "") + `</div>`);
    if (t.status === "replying") rows.push(`<div class="fk-m fk"><div class="who">Fock</div>` + (part?.text ? `<div class="b">${md(part.text)}</div>` : "") +
      `<div class="fk-doing">${esc(part?.doing && part.doing !== "writing" ? "Fock is " + part.doing : part?.text ? "Fock is writing" : "Fock is thinking")}</div>` +
      (act.thread === slug ? `<button class="dk-btn ghost fk-btn-s fk-stop" data-fk-stop title="Stop him now; what he changed so far stays">Stop</button>` : "") + `</div>`);
    else if (t.status === "queued") rows.push(`<div class="fk-doing" style="margin-left:0">${act.thread && act.thread !== slug ? "Fock is answering another question; this one is next" : "Fock is about to answer"}</div>`);
    const near = msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 90;
    if (set(msgs, rows.join("")) && near) msgs.scrollTop = msgs.scrollHeight;
  }

  function renderCompose() {
    const t = thread(), key = t ? t.slug : "__new";
    const projects = getState()?.projects || [];
    set(compose, `<textarea data-fk-text data-attach="fock:${t ? esc(t.slug) : "new"}" placeholder="${t ? "Reply to Fock, push back, or add what you know" : "A question you're turning over, in a sentence or a paragraph"}"></textarea>` +
      `<div class="row"><span>${t ? "⌘↩ sends" : `<select data-fk-project><option value="">No project</option>${projects.map((p) => `<option value="${esc(p.slug)}">${esc(p.title)}</option>`).join("")}</select>`}</span>` +
      `<button class="dk-btn" data-fk-send>${t ? "Send" : "Start"}</button></div>`);
    const ta = compose.querySelector("textarea");
    if (ta.dataset.key !== key) { ta.dataset.key = key; ta.value = drafts[key] || ""; }
  }

  function renderNote() {
    const t = thread();
    if (!t) return set(noteEl, `<h3>Question note</h3><div class="body dk-muted">Fock keeps a note for each question: the question, why it matters, ` +
      `what the lab has, what the papers say, open points, and what would decide it.</div>`);
    set(noteEl, `<h3>Question note</h3><div class="path">${esc(t.note_path)}</div><div class="body">${noteHTML(t.note, t.lists)}</div>`);
  }

  let shownSlug = null;
  function render() {
    win.classList.toggle("nonote", !showNote);
    renderList();
    if (!renaming) renderHead();                                       // a refresh mustn't wipe a title being typed
    renderMsgs(); renderCompose(); renderNote();
    if (shownSlug !== (thread()?.slug ?? "")) { shownSlug = thread()?.slug ?? ""; msgs.scrollTop = msgs.scrollHeight; }
    if (thread()) markSeen(thread());
  }

  // Polling: every 1.5 s while Fock writes or something is under way for this thread, else every 8 s.
  let timer = null, closed = false;
  async function load() {
    try {
      const r = await fetch(`/api/fock?thread=${encodeURIComponent(slug)}`, { cache: "no-store" });
      if (r.ok) take(await r.json());
      else if (r.status === 404 && !load.told) { load.told = true; say(modal, "Fock needs a hub restart: quit and reopen the app when no agent is running.", false); }
    } catch (e) { /* the hub is restarting: keep what's shown */ }
  }
  function take(j) {
    if (!j || !j.threads) return;
    data = j;
    if (!slug && j.thread) slug = j.thread.slug;                       // a question just started
    if (slug && !data.threads.some((t) => t.slug === slug)) slug = "";
    if (slug) localStorage.setItem("rcc-fock-thread", slug);
    render();
  }
  async function poll() {
    if (closed) return;
    await load();
    clearTimeout(timer);
    timer = setTimeout(poll, busyHere() || (data.activity?.activity === "thinking") ? 1500 : 8000);
  }
  const select = (s) => { slug = s; renaming = false; localStorage.setItem("rcc-fock-thread", s); if (!s) render(); poll(); };
  modal.fockSelect = select;
  const act = async (body, btn) => {
    if (btn) { btn.disabled = true; }
    const j = await post(body);
    if (btn) btn.disabled = false;
    if (j?.threads) take(j);
    say(modal, j?.message || "The hub isn't reachable.", !!j?.ok);
    onChange?.();
    clearTimeout(timer); timer = setTimeout(poll, 1200);
    return j;
  };

  modal.addEventListener("click", async (e) => {
    const hl = e.target.closest("[data-fk-hartree]");                 // the office opens Hartree's window on that list
    if (hl) { e.preventDefault(); return dispatchEvent(new CustomEvent("rcc-hartree", { detail: { list: hl.dataset.fkHartree } })); }
    const b = e.target.closest("button, [data-fk-thread]");
    if (!b) { if (e.target === modal) close(); return; }
    const t = thread();
    if (b.dataset.fkThread) return select(b.dataset.fkThread);
    if (b.dataset.fkClose !== undefined) return close();
    if (b.dataset.fkNew !== undefined) { slug = ""; data.thread = null; render(); compose.querySelector("textarea").focus(); return; }
    if (b.dataset.fkSend !== undefined) return send(b);
    if (b.dataset.fkNote !== undefined) { showNote = !showNote; localStorage.setItem("rcc-fock-note", showNote ? "show" : "hide"); return render(); }
    if (b.dataset.fkPlan) { shownPlans.has(b.dataset.fkPlan) ? shownPlans.delete(b.dataset.fkPlan) : shownPlans.add(b.dataset.fkPlan); msgs.dataset.html = ""; return renderMsgs(); }
    if (!t) return;
    if (b.dataset.fkRename !== undefined) { renaming = true; renderHead(); head.querySelector("input")?.select(); return; }
    if (b.dataset.fkRenameCancel !== undefined) { renaming = false; return renderHead(); }
    if (b.dataset.fkRenameSave !== undefined) { const title = head.querySelector("input").value; renaming = false; return act({ action: "fock-rename", thread: t.slug, title }, b); }
    if (b.dataset.fkHandover !== undefined) return act({ action: "fock-handover", thread: t.slug }, b);
    if (b.dataset.fkRetry !== undefined) return act({ action: "fock-retry", thread: t.slug }, b);
    if (b.dataset.fkStop !== undefined) return act({ action: "fock-stop", thread: t.slug }, b);
    if (b.dataset.fkEdit) {                                             // Edit: the message comes back into the box
      const mid = b.dataset.fkEdit, queued = (t.pending || []).some((p) => p.mid === mid);
      if (!queued && t.status === "replying" && !confirming(mid)) {     // he's answering it: a second click stops him
        confirmEdit = { mid, until: Date.now() + 4000 };
        setTimeout(() => { msgs.dataset.html = ""; renderMsgs(); }, 4100);
        msgs.dataset.html = ""; return renderMsgs();
      }
      confirmEdit = null;
      const j = await act({ action: "fock-edit", thread: t.slug, mid }, b);
      if (j?.ok && typeof j.taken === "string") {
        const ta = compose.querySelector("textarea"), rest = ta.value.trim();
        ta.value = j.taken + (rest ? "\n\n" + rest : "");
        drafts[t.slug] = ta.value;
        ta.focus();
      }
      return;
    }
    if (b.dataset.fkDelete !== undefined && armed(b, "Click again to delete it and its note")) {
      const j = await act({ action: "fock-delete", thread: t.slug }, b);
      if (j?.ok) select(data.threads[0]?.slug || "");
    }
  });
  async function send(btn) {
    const ta = compose.querySelector("textarea"), text = ta.value.trim(), t = thread();
    if (!text) return;
    const j = t ? await act({ action: "fock-send", thread: t.slug, text }, btn)
                : await act({ action: "fock-new", text, project: compose.querySelector("[data-fk-project]")?.value || "" }, btn);
    if (j?.ok) {
      delete drafts[t ? t.slug : "__new"];
      compose.querySelector("textarea").value = "";
      msgs.scrollTop = msgs.scrollHeight;
    }
  }
  compose.addEventListener("input", (e) => { if (e.target.dataset.fkText !== undefined) drafts[e.target.dataset.key] = e.target.value; });
  modal.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && e.target.dataset.fkText !== undefined) { e.preventDefault(); send(compose.querySelector("[data-fk-send]")); }
    if (e.key === "Enter" && e.target.dataset.fkTitle !== undefined) { e.preventDefault(); modal.querySelector("[data-fk-rename-save]")?.click(); }
  });
  const close = () => { closed = true; clearTimeout(timer); document.removeEventListener("keydown", onKey, true); modal.remove(); onChange?.(); };
  const onKey = (e) => { if (e.key === "Escape" && !e.target.closest("textarea, input") && !document.querySelector(".hk-modal")) { e.stopPropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  render();
  poll();
  if (!slug) compose.querySelector("textarea").focus();
  return modal;
}
