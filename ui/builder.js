// The builder chat (2026-12-07): Claude Code itself, in the office, so the owner needn't open a terminal. Chats on
// the left; the conversation in the middle, with each tool call as a line that opens to its input and output, and
// Approve / Deny on a call that needs the owner's OK; on the right, what's running: the session, its background
// tasks (each with Stop), the other chats at work, the context used. Under the message box: the permission mode,
// the model and the effort, as in the terminal; Stop (or Esc) interrupts. The hub keeps each session alive
// (hub/builder.py); the window polls /api/builder every second while it works. Files a reply names (2026-12-08: a
// report, a plot, its data) are links that open in the app's viewer, images show as previews under the reply, and
// the Running panel lists them all with Open (the Mac's own app) and Finder.
import { THEMES, armed, say } from "./deck.js?v=20261207a";
import { esc, md, when, fockStyles } from "./fock.js?v=20261207a";

const MODES = { default: "Ask before acting", acceptEdits: "Accept edits", plan: "Plan only", auto: "Auto (safety check)" };
const STATUS = { working: "working", waiting: "needs your OK", idle: "ready", starting: "starting", asleep: "asleep", stopped: "stopped" };
const MODELS = [["claude-opus-5-5", "Opus 5.5"], ["claude-sonnet-5-5", "Sonnet 5.5"], ["claude-haiku-5-5", "Haiku 5.5"]];
const TASK = { local_bash: "shell", local_agent: "agent", remote_agent: "agent", monitor: "monitor" };
const IMAGES = ["png", "jpg", "jpeg", "gif", "svg", "webp"];
const OPENABLE = [...IMAGES, "pdf", "tex", "bib", "csv", "dat", "txt", "md", "json", "docx", "pptx", "xlsx", "key"];   // hub/builder.py OPENABLE
const DOCS = ["pdf", "docx", "pptx", "xlsx", "key"];                // shown as a card under the reply, as images show as previews
const ext = (p) => p.split(".").pop().toLowerCase();
const base = (p) => p.split("/").pop();
const size = (n) => n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : n >= 1e3 ? `${Math.round(n / 1e3)} kB` : `${n} B`;
const live = (s) => ["working", "waiting", "starting"].includes(s);
const ago = (ms) => { const m = Math.max(0, Math.round((Date.now() - ms) / 60000)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

function styles() {
  fockStyles();
  if (document.getElementById("bd-css")) return;
  const css = document.createElement("style");
  css.id = "bd-css";
  css.textContent = `
  .bd-win { grid-template-columns: 220px minmax(0, 1fr) 270px !important; }
  .bd-dot { display: inline-block; width: .55em; height: .55em; border-radius: 50%; margin-right: .35em; vertical-align: .05em; background: #9aa3b2; }
  .bd-dot.working, .bd-dot.starting { background: #4f8ef7; animation: fk-blink 1.2s infinite; } .bd-dot.waiting { background: #d97706; }
  .bd-dot.idle { background: #127a75; } .bd-dot.stopped { background: #b42318; }
  .bd-tool { margin: .15em 0 .15em .2em; font-size: .84em; max-width: 92%; }
  .bd-tool .ln { cursor: pointer; padding: .2em .5em; border-left: 2px solid var(--rule); color: var(--ink); display: flex; gap: .5em; align-items: baseline; }
  .bd-tool .ln:hover { background: var(--card); }
  .bd-tool .nm { font-weight: 700; font-family: ui-monospace, Menlo, monospace; font-size: .92em; flex-shrink: 0; }
  .bd-tool .sm { color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; flex: 1; }
  .bd-tool .st { flex-shrink: 0; font-size: .9em; } .bd-tool .st.err { color: #b42318; } .bd-tool .st.ok { color: #127a75; } .bd-tool .st.ask { color: #d97706; font-weight: 600; }
  .bd-pre { font: .82em/1.4 ui-monospace, Menlo, monospace; background: var(--zebra); border-radius: 6px; padding: .5em .7em; margin: .3em 0 .4em .6em;
            white-space: pre-wrap; word-break: break-word; max-height: 22em; overflow: auto; }
  .bd-pre.old { background: color-mix(in srgb, #d92d20 13%, var(--bg)); } .bd-pre.new { background: color-mix(in srgb, #12b76a 13%, var(--bg)); }
  .bd-ask { margin: .4em 0 .9em .2em; max-width: 92%; padding: .65em .85em; border-radius: 10px; border: 2px solid #e0a54a;
            background: color-mix(in srgb, #e0a54a 12%, var(--bg)); color: var(--ink); }     /* follows the day and night themes */
  .bd-ask .k { font-size: .74em; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: #d97706; }
  .bd-ask .why { font-size: .8em; color: var(--muted); margin-top: .2em; }
  .bd-ask .bd-pre { background: var(--zebra); color: var(--ink); }
  .bd-ask .row { display: flex; gap: .45em; flex-wrap: wrap; align-items: center; margin-top: .5em; }
  .bd-ask input { flex: 1; min-width: 12em; font: .85em var(--b-font); border: 1px solid color-mix(in srgb, #e0a54a 60%, var(--bg)); border-radius: 8px;
                  padding: .35em .55em; background: var(--bg); color: var(--ink); }
  .bd-note { text-align: center; font-size: .78em; color: var(--muted); margin: .45em auto .6em; max-width: 80%; }
  .bd-turn { text-align: right; font-size: .7em; color: var(--muted); margin: -.3em .6em .7em; }
  .bd-run { border-left: 1px solid var(--rule); background: color-mix(in srgb, var(--card) 55%, var(--bg)); overflow: auto; font-size: .86em; }
  .bd-run h3 { font-family: var(--h-font); font-size: 1.15em; margin: 0 0 .5em; }
  .bd-run h4 { font-size: .74em; text-transform: uppercase; letter-spacing: .1em; color: var(--pc); margin: 1.1em 0 .4em; }
  .bd-run .it { padding: .35em .5em; border-radius: 8px; background: var(--card); margin-bottom: .3em; }
  .bd-run .it .tm { font-size: .82em; color: var(--muted); }
  .bd-run .it button { margin-top: .3em; }
  .bd-meter { height: .45em; border-radius: .3em; background: var(--zebra); overflow: hidden; margin: .3em 0 .2em; }
  .bd-meter > div { height: 100%; background: var(--pc); }
  .bd-foot { display: flex; gap: .4em; flex-wrap: wrap; align-items: center; }
  .bd-foot select { font-size: .95em !important; }
  .bd-shots { display: flex; flex-wrap: wrap; gap: .45em; margin-top: .55em; }
  .bd-shots a { display: block; } .bd-shots img { display: block; max-height: 210px; max-width: 100%; border-radius: 6px; border: 1px solid var(--rule); background: #fff; }
  .bd-doc { display: flex; gap: .4em; align-items: center; margin-top: .45em; font-size: .88em; padding: .3em .5em; border-radius: 8px; border: 1px solid var(--rule); }
  .bd-doc a.dk-btn { text-decoration: none; }
  .bd-doc .nm, .bd-run .fn { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .bd-run .fl { display: flex; gap: .3em; flex-wrap: wrap; margin-top: .25em; }
  `;
  document.head.appendChild(css);
}

function inputHTML(tool, input) {
  const i = input || {};
  if (tool === "Bash") return `<div class="bd-pre">${esc(i.command)}</div>${i.run_in_background ? `<div class="bd-note" style="text-align:left;margin:0 .6em">in the background</div>` : ""}`;
  if (tool === "Edit") return `<div class="bd-pre old">${esc(i.old_string)}</div><div class="bd-pre new">${esc(i.new_string)}</div>`;
  if (tool === "Write") return `<div class="bd-pre new">${esc(i.content)}</div>`;
  if (tool === "ExitPlanMode") return `<div class="plan" style="margin:.3em 0">${md(i.plan)}</div>`;
  const keys = Object.keys(i);
  return keys.length ? `<div class="bd-pre">${esc(JSON.stringify(i, null, 2))}</div>` : "";
}

// A file's address on the hub, with its time so a redrawn plot isn't the browser's old copy.
const href = (path, f) => "/" + path.split("/").map(encodeURIComponent).join("/") + (f ? `?v=${f.mtime}` : "");
const fileBtns = (path) => (OPENABLE.includes(ext(path)) ? `<button class="dk-btn ghost fk-btn-s" data-bd-open="${esc(path)}" title="Open in the Mac's own app (Preview, your LaTeX editor, ...)">Open</button>` : "") +
  `<button class="dk-btn ghost fk-btn-s" data-bd-reveal="${esc(path)}" title="Show it in Finder">Finder</button>`;

// The reply's file names as links (as written: `path`, [label](path), or a full path inside the project).
function linkFiles(html, refs, fmap) {
  if (!refs?.length) return html;
  const by = new Map(refs.map((r) => [esc(r.w), r.path]));
  const alt = [...by.keys()].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  const link = (path, label) => `<a href="${esc(href(path, fmap[path]))}" target="_blank" title="Open in the viewer">${label}</a>`;
  return html.replace(new RegExp(`\\[([^\\]<]+)\\]\\((${alt})\\)|(${alt})`, "g"), (m, label, inLink, bare) => link(by.get(inLink || bare), label || bare));
}

// Under a reply: its images as previews, its documents (a PDF report) as a card with View, Open and Finder.
function filesHTML(refs, fmap) {
  const fs = (refs || []).map((r) => fmap[r.path]).filter(Boolean);
  const shots = fs.filter((f) => f.kind === "image").slice(0, 6), docs = fs.filter((f) => DOCS.includes(ext(f.path))).slice(0, 6);
  return (shots.length ? `<div class="bd-shots">${shots.map((f) => `<a href="${esc(href(f.path, f))}" target="_blank" title="${esc(f.path)}"><img src="${esc(href(f.path, f))}" alt="${esc(base(f.path))}" loading="lazy"></a>`).join("")}</div>` : "") +
    docs.map((f) => `<div class="bd-doc"><span class="nm" title="${esc(f.path)}">📄 ${esc(base(f.path))}</span><a class="dk-btn fk-btn-s" href="${esc(href(f.path, f))}" target="_blank">View</a>${fileBtns(f.path)}</div>`).join("");
}

export function openBuilder(getState, { post, chat: start, onChange } = {}) {
  const open = document.querySelector(".bd-modal");
  if (open) { if (start) open.builderSelect?.(start); return open; }
  styles();
  const pal = THEMES.editorial.palette;
  const modal = document.createElement("div");
  modal.className = "dk-modal bd-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="fk-win bd-win" style="--pc:${pal[0]}">` +
    `<div class="fk-col fk-list"><h2>Builder</h2><button class="dk-btn" data-bd-new>New chat</button><div class="fk-threads"></div>` +
    `<div class="fk-hint" style="text-align:left;margin-bottom:.5em">Claude Code, in the office: the same as your terminal, with your memory. It asks before risky steps and commits its changes.</div>` +
    `<button class="dk-btn ghost fk-btn-s" data-bd-close>Close</button></div>` +
    `<div class="fk-col fk-chat"><div class="fk-head"></div><div class="fk-msgs"></div><div class="fk-compose"></div></div>` +
    `<div class="fk-col bd-run"></div></div>`;
  document.body.appendChild(modal);
  const listEl = modal.querySelector(".fk-threads"), head = modal.querySelector(".fk-head"), msgs = modal.querySelector(".fk-msgs"),
        compose = modal.querySelector(".fk-compose"), runEl = modal.querySelector(".bd-run");
  let data = { chats: [] }, cid = start || localStorage.getItem("rcc-builder-chat") || "", renaming = false;
  let log = { cid: null, entries: [] };                              // the open chat's entries, fetched in pieces
  const drafts = openBuilder.drafts ??= {}, opened = new Set(), notes = {};
  const set = (el, html) => { if (el.dataset.html !== html) { el.dataset.html = html; el.innerHTML = html; return true; } return false; };
  const chat = () => (data.chat && data.chat.id === cid ? data.chat : null);
  const st = () => chat()?.state || {};

  function renderList() {
    set(listEl, (data.chats || []).map((c) => `<div class="fk-t${c.id === cid ? " on" : ""}" data-bd-chat="${esc(c.id)}">` +
      `<div class="tt">${esc(c.title)}</div><div class="tm"><span class="bd-dot ${esc(c.status)}"></span>${esc(STATUS[c.status] || c.status)}` +
      `${c.tasks ? ` · ${c.tasks} in background` : ""} · ${esc(when(c.updated))}</div></div>`).join("") ||
      `<p class="dk-muted" style="margin:.4em">No chats yet.</p>`);
  }

  function renderHead() {
    const c = chat();
    if (!c) return set(head, `<div><h2>New chat</h2><div class="sub">Ask for anything you'd ask in the terminal.</div></div>`);
    set(head, `<div style="min-width:0;flex:1">` + (renaming ? `<input data-bd-title value="${esc(c.title)}">` : `<h2>${esc(c.title)}</h2>`) +
      `<div class="sub">${c.item ? `open item ${esc(c.item)} · ` : ""}started ${esc(when(c.created))}${st().model_now ? ` · ${esc(st().model_now)}` : ""}</div></div>` +
      `<div class="acts">` + (renaming ? `<button class="dk-btn fk-btn-s" data-bd-rename-save>Save</button><button class="dk-btn ghost fk-btn-s" data-bd-rename-cancel>Cancel</button>`
        : `<button class="dk-btn ghost fk-btn-s" data-bd-rename>Rename</button><button class="dk-btn ghost fk-btn-s" data-bd-delete>Delete</button>`) + `</div>`);
  }

  function askHTML(a) {
    return `<div class="bd-ask" data-bd-ask="${esc(a.id)}"><span class="k">Needs your OK</span> <b>${esc(a.tool)}</b> ${esc(a.summary || "")}` +
      (a.reason ? `<div class="why">${esc(a.reason)}</div>` : "") + inputHTML(a.tool, a.input) +
      `<div class="row"><button class="dk-btn fk-btn-s" data-bd-allow>Approve</button>` +
      (a.always ? `<button class="dk-btn ghost fk-btn-s" data-bd-always title="Approve, and don't ask again for this kind of step in this chat">Approve for this chat</button>` : "") +
      `<button class="dk-btn ghost fk-btn-s" data-bd-deny>Deny</button>` +
      `<input data-bd-note placeholder="With Deny: what to do instead (optional)" value="${esc(notes[a.id] || "")}"></div></div>`;
  }

  function renderMsgs() {
    const c = chat();
    if (!c) return set(msgs, `<div class="fk-intro"><h2>What should we build or fix?</h2>This is Claude Code, working in the project folder with your ` +
      `memory and settings, as in the terminal. It shows each step as it works, asks before anything that needs your OK, and commits its changes. ` +
      `Attach screenshots with the paperclip or by pasting.</div>`);
    const entries = log.cid === cid ? log.entries : [];
    const fmap = Object.fromEntries((c.files || []).map((f) => [f.path, f]));
    const results = {}, answers = {}, pending = st().pending || [];
    for (const e of entries) { if (e.k === "result") results[e.id] = e; if (e.k === "answer" && e.tool_use_id) answers[e.tool_use_id] = e; }
    const shownAsks = new Set(), rows = [];
    for (const e of entries) {
      if (e.k === "user") rows.push(`<div class="fk-m me"><div class="who">You · ${esc(when(e.time))}</div><div class="b">${md(e.text)}</div></div>`);
      else if (e.k === "text") rows.push(`<div class="fk-m fk"><div class="who">Builder · ${esc(when(e.time))}</div><div class="b">${linkFiles(md(e.text), e.files, fmap)}${filesHTML(e.files, fmap)}</div></div>`);
      else if (e.k === "note") rows.push(`<div class="bd-note">${esc(e.text)}</div>`);
      else if (e.k === "turn" && e.seconds >= 20) rows.push(`<div class="bd-turn">${e.seconds >= 60 ? `${Math.floor(e.seconds / 60)} min ${e.seconds % 60} s` : `${e.seconds} s`}</div>`);
      else if (e.k === "tool") {
        const r = results[e.id], a = answers[e.id], ask = pending.find((p) => p.tool_use_id === e.id), isOpen = opened.has(e.id);
        const stat = ask ? `<span class="st ask">needs your OK</span>` : r ? (r.error ? `<span class="st err">${a && !a.allow ? "denied" : "error"}</span>` : `<span class="st ok">${a ? (a.always ? "approved for this chat" : "approved") : "done"}</span>`) :
          live(c.status) ? `<span class="st">running</span>` : "";
        rows.push(`<div class="bd-tool"><div class="ln" data-bd-tool="${esc(e.id)}"><span class="nm">${esc(e.name)}</span><span class="sm">${esc(e.summary || "")}</span>${stat}</div>` +
          (isOpen ? inputHTML(e.name, e.input) + (r ? `<div class="bd-pre">${esc(r.text || "(no output)")}</div>` : "") : "") + `</div>`);
        if (ask) { rows.push(askHTML(ask)); shownAsks.add(ask.id); }
      }
    }
    for (const a of pending) if (!shownAsks.has(a.id)) rows.push(askHTML(a));
    if (c.status === "working" || c.status === "starting") {
      const s = st();
      rows.push(`<div class="fk-m fk"><div class="who">Builder</div>${s.partial ? `<div class="b">${md(s.partial)}</div>` : ""}` +
        `<div class="fk-doing">${esc(c.status === "starting" ? "Starting the session" : s.doing ? (s.doing === "writing" ? "Writing" : s.doing === "thinking" ? "Thinking" : s.doing) : "Working")}</div></div>`);
    }
    const near = msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 120;
    const focused = msgs.contains(document.activeElement) && document.activeElement.matches("input") ? document.activeElement.closest("[data-bd-ask]")?.dataset.bdAsk : null;
    if (set(msgs, rows.join("")) && near) msgs.scrollTop = msgs.scrollHeight;
    const inp = focused && msgs.querySelector(`[data-bd-ask="${CSS.escape(focused)}"] input`);
    if (inp && inp !== document.activeElement) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
  }

  function renderCompose() {
    const c = chat(), key = c ? c.id : "__new", s = st();
    const working = c && live(c.status);
    const models = ((s.models || []).length ? s.models.map((m) => [m.value, m.name]) : MODELS).filter(([v]) => v !== "default");
    if (s.model && !models.some(([v]) => v === s.model)) models.unshift([s.model, s.model]);   // e.g. a full model id
    const sel = (k, cur, opts) => `<select data-bd-set="${k}" title="${k === "mode" ? "Permission mode (shift+tab in the terminal)" : k === "model" ? "Model" : "Effort: the session restarts to apply it once it's quiet"}">` +
      opts.map(([v, n]) => `<option value="${esc(v)}"${v === (cur || "") ? " selected" : ""}>${esc(n)}</option>`).join("") + `</select>`;
    if (compose.dataset.key !== key) {                                 // the box is made once per chat, so a refresh never disturbs typing
      compose.dataset.key = key;
      compose.innerHTML = `<textarea data-bd-text data-key="${esc(key)}" data-attach="builder:${c ? esc(c.id) : "new"}"></textarea><div class="row"></div>`;
      compose.querySelector("textarea").value = drafts[key] || "";
    }
    compose.querySelector("textarea").placeholder = c ? (working ? "Add a message: it's taken in as soon as it can be" : "Reply, or ask for the next thing") : "What should it do?";
    set(compose.querySelector(".row"), `<span class="bd-foot">${sel("mode", s.mode || "default", Object.entries(MODES))}` +
      `${sel("model", s.model || "", [["", "Model: your default"], ...models])}` +
      `${sel("effort", s.effort || "", [["", "Effort: your default"], ...["low", "medium", "high", "xhigh", "max"].map((x) => [x, "Effort: " + x])])}</span>` +
      `<span style="display:flex;gap:.4em;align-items:center">⌘↩ sends${working ? " · Esc stops" : ""}` +
      (working ? `<button class="dk-btn ghost" data-bd-stop title="Interrupt it now, as Esc does in the terminal">Stop</button>` : "") +
      `<button class="dk-btn" data-bd-send>${c ? "Send" : "Start"}</button></span>`);
  }

  function renderRun() {
    const c = chat(), s = st();
    const others = (data.chats || []).filter((x) => x.id !== cid && live(x.status));
    let html = `<h3>Running</h3>`;
    if (c) {
      html += `<div><span class="bd-dot ${esc(c.status)}"></span><b>${esc(STATUS[c.status] || c.status)}</b>` +
        `${c.status === "working" && s.turn_started ? ` since ${esc(when(s.turn_started))}` : ""}</div>`;
      if ((s.pending || []).length) html += `<h4>Waiting for you</h4>` + s.pending.map((p) => `<div class="it" data-bd-goto="${esc(p.id)}" style="cursor:pointer"><b>${esc(p.tool)}</b> ${esc(p.summary || "")}</div>`).join("");
      html += `<h4>In the background</h4>` + ((s.tasks || []).map((t) => `<div class="it"><div>${esc(t.description || t.id)}</div>` +
        `<div class="tm">${esc(TASK[t.type] || t.type || "task")}${t.start ? ` · running ${esc(ago(t.start))}` : ""}</div>` +
        `<button class="dk-btn ghost fk-btn-s" data-bd-task="${esc(t.id)}">Stop</button></div>`).join("") || `<div class="dk-muted">Nothing.</div>`);
      const files = (c.files || []).slice().reverse();
      if (files.length) html += `<h4>Files</h4>` + files.slice(0, 20).map((f) => `<div class="it"><div style="display:flex;gap:.3em"><a class="fn" href="${esc(href(f.path, f))}" target="_blank" title="${esc(f.path)}">${esc(base(f.path))}</a></div>` +
        `<div class="tm">${esc(f.path.split("/").slice(0, -1).join("/") || ".")} · ${size(f.size)} · ${esc(when(new Date(f.mtime * 1000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 19)))}</div>` +
        `<div class="fl">${fileBtns(f.path)}</div></div>`).join("") + (files.length > 20 ? `<div class="dk-muted">${files.length - 20} more in its replies.</div>` : "");
      if (s.context?.max) html += `<h4>Context</h4><div class="bd-meter"><div style="width:${Math.min(100, s.context.pct || 0)}%"></div></div>` +
        `<div class="dk-muted">${Math.round((s.context.tokens || 0) / 1000)}k of ${s.context.max >= 1e6 ? `${+(s.context.max / 1e6).toFixed(1)}M` : `${Math.round(s.context.max / 1000)}k`} tokens (${s.context.pct || 0}%)</div>`;
      const lim = s.limit;
      if (lim && lim.utilization >= 0.75) html += `<h4>Usage</h4><div class="dk-muted">${esc(lim.rateLimitType === "five_hour" ? "5-hour" : lim.rateLimitType || "")} limit: ` +
        `${Math.round(lim.utilization * 100)}% used${lim.resetsAt ? `, resets ${esc(new Date(lim.resetsAt * 1000).toTimeString().slice(0, 5))}` : ""}</div>`;
      html += `<h4>Session</h4><div class="dk-muted">${c.status === "asleep" ? "Asleep: your next message resumes it." : c.status === "stopped" ? "It stopped; your next message starts it again." :
        "Live. It sleeps after 30 quiet minutes with nothing running."}</div>` +
        (["idle", "waiting", "working"].includes(c.status) ? `<button class="dk-btn ghost fk-btn-s" style="margin-top:.4em" data-bd-end title="End the Claude Code session once nothing runs; the chat stays and resumes on your next message">End session</button>` : "");
    }
    html += `<h4>Other chats</h4>` + (others.map((x) => `<div class="it" data-bd-chat="${esc(x.id)}" style="cursor:pointer"><div>${esc(x.title)}</div>` +
      `<div class="tm"><span class="bd-dot ${esc(x.status)}"></span>${esc(STATUS[x.status])}${x.tasks ? ` · ${x.tasks} in background` : ""}</div></div>`).join("") || `<div class="dk-muted">None at work.</div>`);
    set(runEl, html);
  }

  function render() {
    renderList();
    if (!renaming) renderHead();
    renderMsgs(); renderCompose(); renderRun();
  }

  let timer = null, closed = false;
  async function load() {
    const since = log.cid === cid ? log.entries.length : 0;
    try {
      const r = await fetch(`/api/builder?chat=${encodeURIComponent(cid)}&since=${since}`, { cache: "no-store" });
      if (!r.ok) return;
      const j = await r.json();
      data = j;
      if (cid && !(j.chats || []).some((c) => c.id === cid)) cid = "";
      if (j.chat) {
        if (log.cid !== j.chat.id) log = { cid: j.chat.id, entries: [] };
        if (j.chat.since === log.entries.length) log.entries.push(...(j.chat.entries || []));   // an overlapping poll's copy is dropped
      }
      if (cid) localStorage.setItem("rcc-builder-chat", cid);
      render();
    } catch (e) { /* the hub is restarting: keep what's shown */ }
  }
  async function poll() {
    if (closed) return;
    await load();
    clearTimeout(timer);
    timer = setTimeout(poll, (data.chats || []).some((c) => live(c.status)) ? 1000 : 4000);
  }
  const select = (id) => { cid = id; renaming = false; log = { cid: null, entries: [] }; if (id) localStorage.setItem("rcc-builder-chat", id); render(); poll(); };
  modal.builderSelect = select;
  const act = async (body, btn) => {
    if (btn) btn.disabled = true;
    const j = await post(body);
    if (btn) btn.disabled = false;
    if (!j?.ok || !["Sent.", "Approved.", "Denied.", "Renamed.", "Opened.", "Shown in Finder."].includes(j.message)) say(modal, j?.message || "The hub isn't reachable.", !!j?.ok);
    clearTimeout(timer); timer = setTimeout(poll, 300);
    onChange?.();
    return j;
  };

  async function send(btn) {
    const ta = compose.querySelector("textarea"), text = ta.value.trim(), c = chat();
    if (!text) return;
    const j = c ? await act({ action: "bld-send", chat: c.id, text }, btn) : await act({ action: "bld-new", text }, btn);
    if (j?.ok) {
      delete drafts[c ? c.id : "__new"];
      ta.value = "";
      if (!c && j.chat) select(j.chat);
      msgs.scrollTop = msgs.scrollHeight;
    }
  }
  const answer = (b, allow, always = false) => {
    const card = b.closest("[data-bd-ask]"), id = card.dataset.bdAsk, note = card.querySelector("[data-bd-note]")?.value || "";
    card.querySelectorAll("button").forEach((x) => { x.disabled = true; });
    delete notes[id];
    return act({ action: "bld-answer", chat: cid, id, allow, always, note });
  };

  modal.addEventListener("click", async (e) => {
    const b = e.target.closest("button, [data-bd-chat], [data-bd-tool], [data-bd-goto]");
    if (!b) { if (e.target === modal) close(); return; }
    if (b.dataset.bdChat) return select(b.dataset.bdChat);
    if (b.dataset.bdTool) { opened.has(b.dataset.bdTool) ? opened.delete(b.dataset.bdTool) : opened.add(b.dataset.bdTool); msgs.dataset.html = ""; return renderMsgs(); }
    if (b.dataset.bdGoto) return msgs.querySelector(`[data-bd-ask="${CSS.escape(b.dataset.bdGoto)}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    if (b.dataset.bdClose !== undefined) return close();
    if (b.dataset.bdNew !== undefined) { cid = ""; data.chat = null; render(); compose.querySelector("textarea").focus(); return; }
    if (b.dataset.bdSend !== undefined) return send(b);
    if (b.dataset.bdOpen) return act({ action: "bld-file", path: b.dataset.bdOpen, how: "open" }, b);
    if (b.dataset.bdReveal) return act({ action: "bld-file", path: b.dataset.bdReveal, how: "reveal" }, b);
    const c = chat();
    if (!c) return;
    if (b.dataset.bdStop !== undefined) return act({ action: "bld-stop", chat: c.id }, b);
    if (b.dataset.bdAllow !== undefined) return answer(b, true);
    if (b.dataset.bdAlways !== undefined) return answer(b, true, true);
    if (b.dataset.bdDeny !== undefined) return answer(b, false);
    if (b.dataset.bdTask) return act({ action: "bld-task-stop", chat: c.id, task: b.dataset.bdTask }, b);
    if (b.dataset.bdEnd !== undefined) return act({ action: "bld-end", chat: c.id }, b);
    if (b.dataset.bdRename !== undefined) { renaming = true; renderHead(); head.querySelector("input")?.select(); return; }
    if (b.dataset.bdRenameCancel !== undefined) { renaming = false; return renderHead(); }
    if (b.dataset.bdRenameSave !== undefined) { const title = head.querySelector("input").value; renaming = false; head.dataset.html = ""; return act({ action: "bld-rename", chat: c.id, title }, b); }
    if (b.dataset.bdDelete !== undefined && armed(b, "Click again to delete this chat")) {
      const j = await act({ action: "bld-delete", chat: c.id }, b);
      if (j?.ok) select("");
    }
  });
  modal.addEventListener("change", (e) => {
    const k = e.target.dataset.bdSet, c = chat();
    if (k && c) act({ action: "bld-setting", chat: c.id, key: k, value: e.target.value });
  });
  modal.addEventListener("input", (e) => {
    if (e.target.dataset.bdText !== undefined) drafts[e.target.dataset.key] = e.target.value;
    if (e.target.dataset.bdNote !== undefined) notes[e.target.closest("[data-bd-ask]").dataset.bdAsk] = e.target.value;
  });
  modal.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && e.target.dataset.bdText !== undefined) { e.preventDefault(); send(compose.querySelector("[data-bd-send]")); }
    if (e.key === "Enter" && e.target.dataset.bdTitle !== undefined) { e.preventDefault(); modal.querySelector("[data-bd-rename-save]")?.click(); }
  });
  const close = () => { closed = true; clearTimeout(timer); document.removeEventListener("keydown", onKey, true); modal.remove(); onChange?.(); };
  const onKey = (e) => {                                             // Esc: stop it while it works (as in the terminal), else close
    if (e.key !== "Escape" || document.querySelector(".hk-modal")) return;
    const c = chat();
    e.stopPropagation();
    if (c && ["working", "waiting"].includes(c.status)) return act({ action: "bld-stop", chat: c.id });
    if (!e.target.closest("textarea, input")) close();
  };
  document.addEventListener("keydown", onKey, true);
  render();
  poll();
  if (!cid) compose.querySelector("textarea").focus();
  return modal;
}
