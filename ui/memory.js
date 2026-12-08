// The Memory window: the lab's shared memory (hub/memory.py) and the changes waiting for the user. Opened from "Lab
// memory" in the side panel, the binder shelf in HQ, or the morning notification. Left: what to look at. Middle:
// one line per card or fact. Right: the selected one in full, with Approve, Edit and Reject. One card at a time, by
// design: there is no Approve all, and waiting cards never expire. Every decision runs in the hub (memory_act).
import { addStyles, THEMES, armed, say } from "./deck.js?v=20261207a";
import { isOwner } from "./site.js?v=20261207a";              // the owner's messages carry their name (site.env)

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
const para = (s) => String(s || "").split(/\n{2,}/).map((p) => `<p>${inline(p).replace(/\n/g, "<br>")}</p>`).join("");
const KINDS = { add: ["Add", "#127a75"], merge: ["Merge", "#7b3f6e"], rewrite: ["Rewrite", "#b7791f"], archive: ["Archive?", "#d9603b"],
                restore: ["Restore?", "#3d5a99"], standards: ["Page", "#2b2118"] };
const WHO = { labmaster: "lab master", fock: "Fock", hartree: "Hartree", researchers: "researchers", setup: "setup", triage: "triage", analysis: "analysis",
              builder: "the builder (Claude Code)" };
const when = (t) => String(t || "").slice(0, 16).replace("T", " ");
// What each agent has in every run besides the memory (hub/labprompt.py, hub/fock, hub/hartree, cluster/bin/rcc-run).
const ALWAYS = {
  labmaster: "Always in his prompt: his role (the parts each mode needs), your Opus protocol and writing rule, STANDARDS.md and the systems, " +
    "the run's project pages, open items, your card choices, the library, his last few runs, and NOTEBOOK.md until you've decided every seed card.",
  fock: "Always in his prompt: his role and your writing rule. He reads project pages, results, STANDARDS.md and system pages when a question needs them.",
  hartree: "Always in his prompt: his role, your writing rule and the lab's reading lists, with the thread of the list he's working on. " +
    "He can read project pages and Fock's question notes, and leave Fock a note in the question's thread. From the memory he reads only facts that name him.",
  researchers: "Always in their prompt: their role, the code's notes, the cluster's notes, STANDARDS.md (their code's sections), the task's system page, and the step's brief.",
};

function cardTitle(c) {
  if (c.kind === "standards") return c.section ? `Add to ${c.file}: ${c.section.replace(/^#+\s*/, "")}` : `${c.base === "new" ? "New page" : "Change"} ${c.file}`;
  return c.fact?.description || c.summary || (c.names || []).join(" + ") || c.name || "";
}
const kindChip = (c) => { const [t, col] = KINDS[c.kind] || [c.kind, "#7a6a58"]; return `<span class="mm-kind" style="--k:${col}">${esc(t)}</span>`; };
const tagLine = (f) => [f.code && f.code.toUpperCase(), f.cluster && f.cluster[0].toUpperCase() + f.cluster.slice(1), f.project && `project ${f.project}`,
                        `for ${(f.for && f.for.length ? f.for : ["everyone"]).map((w) => WHO[w] || w).join(", ")}`].filter(Boolean).join(" · ");

function diffHTML(lines) {
  if (!lines?.length) return `<p class="dk-muted">No difference.</p>`;
  return `<pre class="mm-diff">${lines.map((l) => `<span class="${l.t === "+" ? "add" : l.t === "-" ? "del" : l.t === "@" ? "hunk" : ""}">` +
    `${l.t === "@" ? "⋯" : esc(l.t === " " ? "  " : l.t + " ")}${l.t === "@" ? "" : esc(l.line)}</span>`).join("\n")}</pre>`;
}

// Who a card came from (2026-12-04): each suggestion behind it, with Ask. Fock and Hartree answer in the
// conversation the suggestion came from; the lab master answers for himself, for researchers (one-off runs) and for the
// nightly review, in a short discussion kept with the card (hub/actions.py memory_ask).
const ASKWHO = { labmaster: "the lab master", fock: "Fock", hartree: "Hartree", setup: "a setup researcher", triage: "a triage researcher",
                 analysis: "an analysis researcher" };
const ASKNAME = { labmaster: "the lab master", fock: "Fock", hartree: "Hartree" };
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);

export function openMemory(getState, { post, onChange, card, openAgent }) {
  addStyles();
  if (!document.getElementById("mm-css")) {
    const css = document.createElement("style");
    css.id = "mm-css";
    css.textContent = `
    .mm-top { display: flex; align-items: baseline; gap: 1em; margin-bottom: .6em; flex-wrap: wrap; }
    .mm-top h2 { margin: 0; } .mm-status { font-size: .8em; color: var(--muted); flex: 1; }
    .mm-grid { display: grid; grid-template-columns: 12.5em minmax(0, 1fr) minmax(0, 1.3fr); gap: 1.1em; flex: 1; min-height: 0; }
    .mm-col { overflow: auto; min-height: 0; }
    .mm-nav button { display: flex; justify-content: space-between; width: 100%; text-align: left; font: .85em var(--b-font); color: var(--ink);
                     background: transparent; border: 0; border-radius: 8px; padding: .38em .6em; cursor: pointer; }
    .mm-nav button:hover { background: var(--zebra); } .mm-nav button.on { background: var(--ink); color: var(--bg); }
    .mm-nav .n { font-weight: 700; } .mm-nav .hot { color: #fff; background: #127a75; border-radius: 1em; padding: 0 .5em; }
    .mm-nav h4 { font-size: .68em; text-transform: uppercase; letter-spacing: .1em; color: var(--muted); margin: .9em .6em .25em; }
    .mm-item { display: flex; gap: .55em; align-items: flex-start; padding: .5em .6em; border-radius: 8px; cursor: pointer; border: 1px solid transparent; }
    .mm-item:hover { background: var(--zebra); } .mm-item.on { border-color: var(--ink); background: var(--card); }
    .mm-item .t { font-size: .88em; line-height: 1.35; } .mm-item .m { font-size: .72em; color: var(--muted); margin-top: .15em; }
    .mm-kind { flex: none; font: 700 .64em var(--b-font); text-transform: uppercase; letter-spacing: .06em; color: #fff; background: var(--k);
               border-radius: 4px; padding: .25em .45em; margin-top: .15em; }
    .mm-group { font-size: .68em; text-transform: uppercase; letter-spacing: .1em; color: var(--muted); margin: .8em .6em .3em; }
    .mm-detail h3 { margin-top: .9em; } .mm-detail .desc { font-family: var(--h-font); font-size: 1.1em; line-height: 1.3; margin: .3em 0 .4em; }
    .mm-detail .desc code, .mm-detail p code { font-size: .82em; } .mm-summary { font-size: .8em; color: var(--muted); margin: 0 .6em .6em; }
    .mm-detail .tags { font-size: .78em; color: var(--muted); margin-bottom: .6em; }
    .mm-old { border-left: 3px solid var(--rule); padding-left: .7em; margin: .4em 0; font-size: .88em; }
    .mm-problem { background: #fde2e2; color: #9b1c1c; border-radius: 8px; padding: .5em .8em; font-size: .85em; margin: .5em 0; } .mm-problem.warn { background: #fef0c7; color: #92400e; }
    .mm-acts { display: flex; gap: .5em; flex-wrap: wrap; align-items: center; margin: .9em 0 .4em; position: sticky; bottom: 0; background: var(--bg); padding: .5em 0; }
    .mm-acts input { flex: 1; min-width: 10em; font: .85em var(--b-font); padding: .45em .6em; border-radius: 8px; border: var(--card-border); background: var(--card); color: var(--ink); }
    .mm-diff { font: .74em/1.45 ui-monospace, Menlo, monospace; background: var(--card); border: var(--card-border); border-radius: 8px; padding: .6em .8em;
               white-space: pre-wrap; word-break: break-word; max-height: 26em; overflow: auto; }
    .mm-diff .add { background: #d7f5e6; color: #03543f; display: inline-block; width: 100%; } .mm-diff .del { background: #fde2e2; color: #9b1c1c; display: inline-block; width: 100%; }
    .mm-diff .hunk { color: var(--muted); }
    .mm-form label { display: block; font-size: .72em; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin: .7em 0 .25em; }
    .mm-form input:not([type=checkbox]), .mm-form textarea, .mm-form select { width: 100%; box-sizing: border-box; font: .9em var(--b-font); padding: .45em .6em; border-radius: 8px;
               border: var(--card-border); background: var(--card); color: var(--ink); }
    .mm-form textarea { min-height: 6em; resize: vertical; } .mm-form textarea.big { min-height: 18em; font-family: ui-monospace, Menlo, monospace; font-size: .78em; }
    .mm-checks { display: flex; flex-wrap: wrap; gap: .3em .9em; font-size: .85em; } .mm-checks input { -webkit-appearance: none; appearance: none; width: 1.05em; height: 1.05em; margin: 0; cursor: pointer;
                       border: 1.5px solid #7a6a58; border-radius: 4px; background: #fff; flex: none; }
    .mm-checks input:checked { border-color: #127a75; background: #127a75 url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'><path d='M3.5 8.5l3 3 6-7' fill='none' stroke='white' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'/></svg>") center / 95% no-repeat; }
    .mm-checks label { display: flex; align-items: center; gap: .35em; cursor: pointer; white-space: nowrap; text-transform: none; letter-spacing: 0; color: var(--ink); font-size: 1em; margin: 0; }
    .mm-row3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: .6em; }
    .mm-origin { border-left: 3px solid var(--rule); padding: .2em 0 .3em .7em; margin: .4em 0 .7em; font-size: .9em; }
    .mm-origin .q { font-family: var(--h-font); margin: .2em 0; } .mm-origin button { margin-top: .35em; }
    .mm-talk { margin: .6em 0; } .mm-msg { background: var(--card); border: var(--card-border); border-radius: 8px; padding: .45em .7em; margin: .4em 0; font-size: .9em; }
    .mm-msg.me { background: var(--zebra); } .mm-msg .who { font-size: .72em; color: var(--muted); margin-bottom: .2em; } .mm-msg p { margin: .2em 0; }
    .mm-ask textarea { width: 100%; box-sizing: border-box; min-height: 4.5em; font: .9em var(--b-font); padding: .5em .65em; border-radius: 8px; border: var(--card-border); background: var(--card); color: var(--ink); }
    .mm-askacts { display: flex; gap: .5em; margin: .5em 0 .8em; }
    .mm-sent { font-size: .85em; background: #d7f5e6; color: #03543f; border-radius: 8px; padding: .45em .7em; margin: .5em 0; }
    .mm-index { font: .78em/1.5 ui-monospace, Menlo, monospace; white-space: pre-wrap; background: var(--card); border: var(--card-border); border-radius: 8px; padding: .7em .9em; }
    `;
    document.head.appendChild(css);
  }
  const pal = THEMES.editorial.palette;
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="dk-slide dk-picker" style="--pc:${pal[1]}"><div class="dk-art"></div>` +
    `<div class="mm-top"><h2>Lab memory</h2><span class="mm-status"></span><button class="dk-btn ghost" data-mm-run>Run tonight's review now</button></div>` +
    `<div class="mm-grid"><div class="mm-col mm-nav"></div><div class="mm-col mm-list"></div><div class="mm-col mm-detail"></div></div>` +
    `<div class="dk-foot"><button class="dk-btn ghost" data-mm-close>Close (Esc)</button></div></div>`;
  document.body.appendChild(modal);
  const $ = (sel) => modal.querySelector(sel);
  let data = null, view = "tonight", pick = card || null, editing = false, agent = "labmaster";   // card: a desk card's waiting page
  let asking = null, sent = null;                                   // Ask about a card: {card, to, sid, text}; the hub's answer
  modal.memorySelect = (id) => { view = "tonight"; pick = id; editing = false; render(); };

  const facts = () => data?.facts || [];
  function items() {                                                // the middle column for the current view
    if (!data) return [];
    if (view === "tonight") return data.cards.map((c) => ({ id: c.id, kind: "card", obj: c }));
    if (view === "pages") return data.pages.map((p) => ({ id: p.id, kind: "page", obj: p }));
    if (view === "lab") return facts().filter((f) => !f.project).map((f) => ({ id: f.name, kind: "fact", obj: f }));
    if (view.startsWith("project:")) return facts().filter((f) => f.project === view.slice(8)).map((f) => ({ id: f.name, kind: "fact", obj: f }));
    if (view === "archive") return data.archive.map((f) => ({ id: f.name, kind: "archived", obj: f }));
    if (view === "stale") return facts().filter((f) => f.use?.stale).map((f) => ({ id: f.name, kind: "fact", obj: f }));
    if (view === "suggestions") return data.suggestions.map((s) => ({ id: s.id, kind: "suggestion", obj: s }));
    if (view === "rejected") return data.rejected.map((h) => ({ id: h.id, kind: "log", obj: h }));
    if (view === "history") return data.history.map((h) => ({ id: h.id, kind: "log", obj: h }));
    return [];
  }

  function status() {
    const n = data?.nightly || {};
    const run = data?.running ? "The memory run is going now…" :
      n.last ? `Last run ${when(n.started || n.last)}: ${esc(n.status || "")}.` : "No nightly run yet.";
    const seed = data && !data.seed_done && data.cards.some((c) => c.seed)
      ? ` The lab master keeps reading the notebook until you've gone through its ${data.cards.filter((c) => c.seed).length} cards.` : "";
    $(".mm-status").innerHTML = run + seed;
    $("[data-mm-run]").disabled = !!data?.running;
  }

  function nav() {
    const n = (k) => k ? `<span class="n${k ? " hot" : ""}">${k}</span>` : "";
    const count = (x) => x ? `<span class="n">${x}</span>` : "";
    const b = (key, label, right) => `<button class="${view === key ? "on" : ""}" data-mm-view="${esc(key)}"><span>${label}</span>${right || ""}</button>`;
    const projects = data?.projects || [];
    $(".mm-nav").innerHTML =
      `<h4>For you</h4>` + b("tonight", "Waiting cards", n(data?.cards.length)) + b("pages", "Project page edits", n(data?.pages.length)) +
      b("remember", "Remember this") +
      `<h4>Memory</h4>` + b("lab", "Lab-wide", count(facts().filter((f) => !f.project).length)) +
      (facts().some((f) => f.use?.stale) ? b("stale", "Archive?", n(facts().filter((f) => f.use?.stale).length)) : "") +
      projects.map((p) => b("project:" + p, esc(p), count(facts().filter((f) => f.project === p).length))).join("") +
      `<h4>Behind the scenes</h4>` + b("suggestions", "Today's suggestions", count(data?.suggestions.length)) +
      b("agents", "What each agent sees") + b("archive", "Archive", count(data?.archive.length)) +
      b("rejected", "Rejected", count(data?.rejected.length)) + b("history", "History");
  }

  function line(it) {
    const o = it.obj;
    if (it.kind === "card") return `${kindChip(o)}<div><div class="t">${esc(cardTitle(o))}</div><div class="m">${o.seed ? "from the notebook · " : ""}${esc(o.night || "")}` +
      `${(o.origin?.suggested || []).length ? " · from " + [...new Set(o.origin.suggested.map((r) => (ASKWHO[r.by] || r.by).replace(/^(the|an?) /, "")))].map(esc).join(", ") : ""}` +
      `${o.origin?.discussion?.length ? " · discussed" : ""}${o.problem ? " · <b>no longer applies</b>" : ""}</div></div>`;
    if (it.kind === "page") return `<span class="mm-kind" style="--k:#7a6a58">Edit</span><div><div class="t">projects/${esc(o.slug)}.md</div><div class="m">by the lab master, found ${esc(o.night)}</div></div>`;
    if (it.kind === "suggestion") return `<div><div class="t">${esc(o.fact)}</div><div class="m">${esc(o.id)} · ${esc(WHO[o.by] || o.by)} · ${when(o.at)}${o.task ? " · " + esc(o.task) : ""}</div></div>`;
    if (it.kind === "log") return `<span class="mm-kind" style="--k:${o.action === "reject" ? "#b42318" : o.action === "approve" ? "#127a75" : "#7a6a58"}">${esc(o.action)}</span>` +
      `<div><div class="t">${esc(o.what || "")}</div><div class="m">${esc(o.id)} · ${when(o.at)}${o.edited ? " · edited" : ""}${o.note ? " · " + esc(o.note) : ""}</div></div>`;
    return `<div><div class="t">${esc(o.description)}</div><div class="m">${o.use?.stale ? "<b>archive?</b> · " : ""}${esc(tagLine(o))}</div></div>`;
  }

  function list() {
    const el = $(".mm-list");
    if (view === "remember" || view === "agents") { el.innerHTML = ""; return; }
    const its = items();
    if (!its.length) {
      el.innerHTML = `<p class="dk-muted" style="padding:.5em">${{ tonight: "Nothing waits for you. New cards come with the nightly run, about 3 am.",
        pages: "No project page edits to look at.", suggestions: "No new suggestions today.", archive: "The archive is empty.",
        rejected: "Nothing rejected yet.", history: "No changes yet.", stale: "Nothing unused." }[view] || "No facts here yet."}</p>`;
      return;
    }
    const left = data.nightly?.skipped || [];
    let html = view !== "tonight" ? "" : (data.nightly?.summary ? `<p class="mm-summary">${inline(data.nightly.summary)}</p>` : "") +
      (left.length ? `<details class="mm-summary"><summary>What the last run left out, and why (${left.length})</summary>` +
                     `<ul>${left.map((x) => `<li>${inline(x)}</li>`).join("")}</ul></details>` : ""), group = null;
    for (const it of its) {
      const g = view === "tonight" ? (it.obj.seed ? "From the notebook (the seed)" : "Tonight's changes") : null;
      if (g && g !== group) { html += `<div class="mm-group">${g}</div>`; group = g; }
      html += `<div class="mm-item${pick === it.id ? " on" : ""}" data-mm-pick="${esc(it.id)}">${line(it)}</div>`;
    }
    if (view === "rejected") html = `<div style="margin:0 .6em .6em"><button class="dk-btn ghost" data-mm-purgeall>Purge all rejected</button></div>` + html;
    el.innerHTML = html;
  }

  const factBlock = (f) => `<div class="desc">${inline(f.description)}</div><div class="tags">${esc(tagLine(f))}${f.name ? " · " + esc(f.name) : ""}</div>${para(f.body)}`;
  const factForm = (f) => {
    const who = f.for?.length ? f.for : [];
    const opt = (vals, cur, none) => `<option value="">${none}</option>` + vals.map((v) => `<option ${v === cur ? "selected" : ""}>${esc(v)}</option>`).join("");
    return `<div class="mm-form"><label>One line (the rule itself)</label><input data-f="description" maxlength="200" value="${esc(f.description || "")}">` +
      `<label>Text</label><textarea data-f="body">${esc(f.body || "")}</textarea>` +
      `<label>Who reads it (none ticked: lab master, Fock and researchers)</label><div class="mm-checks">${(data.readers || []).map((w) =>
        `<label><input type="checkbox" data-who="${w}" ${who.includes(w) ? "checked" : ""}>${esc(WHO[w] || w)}</label>`).join("")}</div>` +
      `<div class="mm-row3"><div><label>Project</label><select data-f="project">${opt(data.projects || [], f.project, "lab-wide")}</select></div>` +
      `<div><label>Code</label><select data-f="code">${opt(data.codes || [], f.code, "any")}</select></div>` +
      `<div><label>Cluster</label><select data-f="cluster">${opt(data.clusters || [], f.cluster, "any")}</select></div></div></div>`;
  };
  const readForm = () => {
    const f = {};
    modal.querySelectorAll(".mm-detail [data-f]").forEach((el) => { f[el.dataset.f] = el.value.trim() || null; });
    f.for = [...modal.querySelectorAll(".mm-detail [data-who]:checked")].map((el) => el.dataset.who);
    return f;
  };

  function detail() {
    const el = $(".mm-detail");
    if (view === "remember") {
      el.innerHTML = `<h3>Remember this</h3><p class="dk-muted">Your own fact, written at once. The agents it's for see it from their next run.</p>` +
        factForm({}) + `<div class="mm-acts"><button class="dk-btn" data-mm-remember>Remember</button></div>`;
      return;
    }
    if (view === "agents") {
      el.innerHTML = `<h3>What each agent sees</h3><div class="lb-tabs" style="display:flex;gap:.4em;flex-wrap:wrap;margin:.4em 0 .7em">` +
        Object.keys(data?.agents || {}).map((a) => `<button class="dk-btn${a === agent ? "" : " ghost"}" data-mm-agent="${a}">${esc(WHO[a] || a)}</button>`).join("") + `</div>` +
        `<p>${ALWAYS[agent] || ""}</p>` +
        `<h3>From the lab's memory</h3><p class="dk-muted">${agent === "labmaster" ? "Every fact, with who reads it; a run lists lab-wide facts and its own projects'." :
          agent === "researchers" ? "Every researcher fact; each run lists only its role's, code's, cluster's and project's." :
          agent === "hartree" ? "Only facts that name him (about literature), lab-wide or for the list's project." :
          "Lab-wide facts for him, plus the project of the thread in front of him."}</p>` +
        `<div class="mm-index">${esc(data?.agents?.[agent] || "No facts yet: they arrive as you approve fact cards (Add, Merge, Rewrite). Page cards change STANDARDS.md or a system page instead.")}</div>`;
      return;
    }
    const it = items().find((x) => x.id === pick);
    if (!it) { el.innerHTML = `<p class="dk-muted" style="margin-top:2em">${items().length ? "Pick one on the left to see it in full." : ""}</p>`; return; }
    const o = it.obj;
    if (it.kind === "card") {
      let html = `<div class="mm-group" style="margin-left:0">${kindChip(o)} ${o.seed ? "from the notebook · " : ""}${esc(o.id)} · ${esc(o.night || "")}${o.by ? " · proposed by " + esc(WHO[o.by] || o.by) : ""}</div>`;
      if (o.problem) html += `<div class="mm-problem">This card no longer applies: ${esc(o.problem)}. Reject it, or edit it so it does.</div>`;
      if (editing) {
        html += o.kind === "standards"
          ? `<div class="mm-form"><label>${o.section ? "The section's text" : "The page's new text"}</label><textarea class="big" data-f="text">${esc(o.text || "")}</textarea></div>`
          : ["archive", "restore"].includes(o.kind) ? `<p class="dk-muted">Nothing to edit on this card.</p>` : factForm(o.fact || {});
        html += `<div class="mm-acts"><button class="dk-btn" data-mm-save>Approve with my edits</button><button class="dk-btn ghost" data-mm-cancel>Cancel</button></div>`;
        el.innerHTML = html;
        return;
      }
      if (o.kind === "standards") html += `<div class="desc">${esc(cardTitle(o))}</div>${o.summary ? para(o.summary) : ""}<h3>The change</h3>${diffHTML(o.diff)}`;
      else if (o.fact) html += factBlock(o.fact);
      if (o.old?.length) html += `<h3>${o.kind === "merge" ? "The facts it merges (they go to the archive)" : o.kind === "rewrite" ? "The fact now" : "The fact"}</h3>` +
        o.old.map((f) => `<div class="mm-old">${factBlock(f)}</div>`).join("");
      html += `<h3>Why</h3>${para(o.why)}`;
      if (o.sources?.length) html += `<h3>Sources</h3><p class="dk-muted">${o.sources.map(esc).join(" · ")}</p>`;
      if (o.origin) html += originHTML(o, o.origin);
      if (o.similar?.length) html += `<h3>Similar facts in memory</h3><ul>${o.similar.map((f) => `<li>${esc(f.description)} <span class="dk-muted">(${esc(f.name)})</span></li>`).join("")}</ul>`;
      html += `<div class="mm-acts"><button class="dk-btn" data-mm-approve ${o.problem ? "disabled" : ""}>Approve</button>` +
        `${o.kind === "archive" || o.kind === "restore" ? "" : `<button class="dk-btn ghost" data-mm-edit>Edit</button>`}` +
        `<input data-mm-note placeholder="Why not (optional, helps the next proposals)"><button class="dk-btn ghost" data-mm-reject>Reject</button>` +
        `<button class="dk-btn ghost" data-mm-next title="Leave it waiting">Later</button></div>`;
      el.innerHTML = html;
      return;
    }
    if (it.kind === "page") {
      el.innerHTML = `<div class="desc">projects/${esc(o.slug)}.md</div><div class="tags">The lab master's edits found ${esc(o.night)}. Keep them, or put the page back as it was.</div>` +
        (o.stale ? `<div class="mm-problem">The page changed again since; undo the newer edit first.</div>` : "") + diffHTML(o.diff) +
        `<div class="mm-acts"><button class="dk-btn" data-mm-pkeep>Keep</button><button class="dk-btn ghost" data-mm-pundo ${o.stale ? "disabled" : ""}>Undo these edits</button>` +
        `<a class="dk-btn ghost" href="/hub/lab/projects/${encodeURIComponent(o.slug)}.md" target="_blank">See the page</a></div>`;
      return;
    }
    if ((it.kind === "fact" || it.kind === "archived") && editing) {
      el.innerHTML = `<div class="mm-group" style="margin-left:0">${it.kind === "archived" ? "Archived fact" : "Fact"} · ${esc(o.name)}</div>` + factForm(o) +
        `<div class="mm-acts"><button class="dk-btn" data-mm-fsave>Save</button><button class="dk-btn ghost" data-mm-cancel>Cancel</button></div>`;
      return;
    }
    if (it.kind === "fact" || it.kind === "archived") {
      el.innerHTML = factBlock(o) + `<p class="dk-muted">Since ${esc(o.created || "?")}${o.updated && o.updated !== o.created ? ", changed " + esc(o.updated) : ""}${o.source ? " · from " + esc(o.source) : ""}</p>` +
        (o.use ? useHTML(o.use) : "") +
        `<div class="mm-acts">${o.use?.stale ? `<button class="dk-btn" data-mm-keep>Keep it</button>` : ""}<button class="dk-btn ghost" data-mm-edit>Edit</button>${it.kind === "fact" ? `<button class="dk-btn ghost" data-mm-archive>Archive</button>`
          : `<button class="dk-btn" data-mm-restore>Restore</button><button class="dk-btn ghost" data-mm-delete>Delete for good</button>`}</div>`;
      return;
    }
    if (it.kind === "suggestion") {
      el.innerHTML = `<div class="desc">${esc(o.fact)}</div><div class="tags">${esc(o.id)} · suggested by ${esc(WHO[o.by] || o.by)} · ${when(o.at)}` +
        `${o.task ? " · task " + esc(o.task) : ""}${o.project ? " · project " + esc(o.project) : ""}</div>${o.why ? `<h3>Why</h3>${para(o.why)}` : ""}` +
        `<p class="dk-muted">Suggestions change nothing. Tonight's run turns them into cards, or sets them aside with a reason.</p>`;
      return;
    }
    el.innerHTML = `<div class="desc">${esc(o.what || o.action)}</div><div class="tags">${esc(o.id)} · ${esc(o.action)} by ${esc(o.by)} · ${when(o.at)}</div>` +
      (o.note ? para("Your note: " + o.note) : "") +
      (o.undoable ? `<div class="mm-acts"><button class="dk-btn ghost" data-mm-undo>Undo this change</button></div>` : "") +
      (view === "rejected" ? `<p class="dk-muted">Purging removes its text and your note. A fingerprint stays, so the same change is never proposed again.</p>` +
        `<div class="mm-acts"><button class="dk-btn ghost" data-mm-purge>Purge</button></div>` : "");
  }

  function originHTML(c, og) {
    const rows = og.suggested || [];
    let h = `<h3>Where it came from</h3>`;
    h += rows.length ? rows.map((r) => {
      const who = ASKWHO[r.by] || r.by, proxy = r.ask === "labmaster" && r.by !== "labmaster";
      const where = r.thread ? ` in your conversation \u201c${esc(r.where)}\u201d` : r.list ? ` in reading list ${esc(r.list.split("-")[0])} (\u201c${esc(r.where)}\u201d)` :
        r.task ? ` while working on ${esc(r.task)}` : "";
      return `<div class="mm-origin"><div><b>${esc(cap(who))}</b> suggested it${where}, ${when(r.at)}:</div><div class="q">\u201c${esc(r.fact)}\u201d</div>` +
        (r.why ? `<div class="dk-muted">Why: ${esc(r.why)}</div>` : "") +
        `<button class="dk-btn ghost fk-btn-s" data-mm-ask="${esc(r.ask)}" data-sid="${esc(r.id)}">${proxy ? "Ask the lab master about it" : "Ask " + ASKNAME[r.ask]}</button>` +
        (proxy ? `<span class="dk-muted"> ${esc(cap(who))} can't be reached after its run; the lab master reads its report and answers.</span>` : "") + `</div>`;
    }).join("") : `<div class="mm-origin"><div>${og.by === "labmaster" ? "The lab master proposed this himself." :
        "The nightly review wrote it from its digest; no single agent suggested it."}</div>` +
      `<button class="dk-btn ghost fk-btn-s" data-mm-ask="labmaster" data-sid="">Ask the lab master about it</button></div>`;
    if (og.discussion?.length || og.writing) h += `<div class="mm-talk">` + (og.discussion || []).map((m) =>
      `<div class="mm-msg${isOwner(m.who) ? " me" : ""}"><div class="who">${isOwner(m.who) ? "You" : "Lab master"} · ${when(m.time)}</div>${para(m.text)}</div>`).join("") +
      (og.writing ? `<div class="dk-muted">The lab master is writing…</div>` : "") + `</div>`;
    if (asking?.card === c.id) h += `<div class="mm-ask"><textarea data-mm-q placeholder="Your question for ${ASKNAME[asking.to]}">${esc(asking.text || "")}</textarea>` +
      `<div class="mm-askacts"><button class="dk-btn" data-mm-send>Send</button><button class="dk-btn ghost" data-mm-askcancel>Cancel</button></div></div>`;
    if (sent?.card === c.id) h += `<div class="mm-sent">${esc(sent.message)}${sent.open ? ` <a href="#" data-mm-open>Open the conversation</a>` : ""}</div>`;
    return h;
  }

  // How a fact is used: runs that listed it (the lab master's don't count: he sees every fact), times opened in full.
  function useHTML(u) {
    const seen = u.seen ? `listed in ${u.seen.count} run${u.seen.count === 1 ? "" : "s"} (${Object.entries(u.seen.by || {}).map(([w, k]) => `${esc(WHO[w] || w)} ${k}`).join(", ")}), last ${when(u.seen.last)}` : "not listed in any run yet";
    const opened = u.opened ? `opened ${u.opened.count} time${u.opened.count === 1 ? "" : "s"}, last ${when(u.opened.last)} by ${esc(WHO[u.opened.by] || u.opened.by)}` : "never opened in full";
    return `<h3>Use</h3><p class="dk-muted">${seen}; ${opened}.${u.kept ? ` You kept it on ${esc(u.kept)}.` : ""}</p>` +
      (u.stale ? `<div class="mm-problem warn">Archive? No run listed or opened it in ${data.stale_days} days. ` +
        `Keep it (you won't be asked again for ${data.keep_days} days) or archive it; archived facts can be restored.</div>` : "");
  }

  function render() {
    if (!data) { $(".mm-list").innerHTML = `<p class="dk-muted">Loading…</p>`; return; }
    const its = items();
    if (!["remember", "agents"].includes(view) && !its.some((x) => x.id === pick)) { pick = its[0]?.id ?? null; editing = false; }
    status(); nav(); list(); detail();
  }

  async function load() {
    try { data = await (await fetch("/api/memory", { cache: "no-store" })).json(); } catch (e) { say(modal, "The hub didn't answer.", false); }
    if (document.activeElement?.dataset?.mmQ === undefined) render();   // not while the user types a question
  }
  async function act(body, after) {
    const order = items().map((x) => x.id), at = order.indexOf(pick);
    const j = await post(body);
    if (!j) return say(modal, "The hub didn't answer.", false);
    say(modal, j.message, j.ok);
    if (j.memory) data = j.memory;
    if (j.ok) {                                                     // on to the next one in the same view
      editing = false;
      const left = items().map((x) => x.id);
      pick = after === "stay" ? pick : left.find((id) => order.indexOf(id) > at) ?? left[left.length - 1] ?? null;
      onChange?.();
    }
    render();
    return j;
  }

  modal.addEventListener("click", async (e) => {
    const t = e.target.closest("button, [data-mm-pick], [data-mm-open]");
    if (!t || t.disabled) return;
    const d = t.dataset;
    if (d.mmView) { view = d.mmView; pick = null; editing = false; return render(); }
    if (d.mmPick) { pick = d.mmPick; editing = false; return render(); }
    if (d.mmAgent) { agent = d.mmAgent; return render(); }
    if (d.mmClose !== undefined) return close();
    if (d.mmRun !== undefined) { await act({ action: "mem-run" }, "stay"); setTimeout(load, 1500); return; }
    if (d.mmAsk) {
      asking = { card: pick, to: d.mmAsk, sid: d.sid || "", text: "" }; sent = null; render();
      const q = $("[data-mm-q]"); q?.focus(); q?.closest(".mm-ask")?.scrollIntoView({ block: "center" }); return;
    }
    if (d.mmAskcancel !== undefined) { asking = null; return render(); }
    if (d.mmOpen !== undefined) { e.preventDefault(); if (sent?.open) openAgent?.(sent.open); return; }
    if (d.mmSend !== undefined && asking) {
      const text = $("[data-mm-q]")?.value.trim() || "";
      if (!text) return;
      t.disabled = true;
      const j = await act({ action: "mem-ask", id: asking.card, to: asking.to, suggestion: asking.sid, text }, "stay");
      if (j?.ok) { sent = { card: asking.card, message: j.message, open: j.open || null }; asking = null; render(); }
      else t.disabled = false;
      return;
    }
    if (d.mmEdit !== undefined) { editing = true; return render(); }
    if (d.mmCancel !== undefined) { editing = false; return render(); }
    if (d.mmNext !== undefined) {
      const ids = items().map((x) => x.id);
      pick = ids[(ids.indexOf(pick) + 1) % ids.length]; return render();
    }
    if (d.mmApprove !== undefined) return act({ action: "mem-approve", id: pick });
    if (d.mmSave !== undefined) {
      const card = data.cards.find((c) => c.id === pick);
      const edit = card.kind === "standards" ? { text: modal.querySelector(".mm-detail [data-f=text]").value } : { fact: readForm() };
      return act({ action: "mem-approve", id: pick, edit });
    }
    if (d.mmFsave !== undefined) {
      const f = readForm();
      if (!f.description) return say(modal, "A fact needs its one line.", false);
      return act({ action: "mem-edit", name: pick, archived: view === "archive", fact: f }, "stay");
    }
    if (d.mmKeep !== undefined) return act({ action: "mem-keep", name: pick }, "stay");
    if (d.mmPurge !== undefined && armed(t, "Click again to purge")) return act({ action: "mem-purge", id: pick });
    if (d.mmPurgeall !== undefined && armed(t, "Click again: purge every rejected card")) return act({ action: "mem-purge", all: true });
    if (d.mmReject !== undefined) return act({ action: "mem-reject", id: pick, note: modal.querySelector("[data-mm-note]")?.value || "" });
    if (d.mmPkeep !== undefined) return act({ action: "mem-page-keep", id: pick });   // a project page edit (P####), not a fact's Keep it
    if (d.mmPundo !== undefined && armed(t, "Click again: the page goes back")) return act({ action: "mem-page-undo", id: pick });
    if (d.mmArchive !== undefined && armed(t, "Click again to archive")) return act({ action: "mem-archive", name: pick });
    if (d.mmRestore !== undefined) return act({ action: "mem-restore", name: pick });
    if (d.mmDelete !== undefined && armed(t, "Click again: deleted for good")) return act({ action: "mem-delete", name: pick });
    if (d.mmUndo !== undefined && armed(t, "Click again to undo")) return act({ action: "mem-undo", id: pick }, "stay");
    if (d.mmRemember !== undefined) {
      const f = readForm();
      if (!f.description) return say(modal, "Write the fact in one line first.", false);
      return act({ action: "mem-remember", description: f.description, text: f.body || "", for: f.for, project: f.project, code: f.code, cluster: f.cluster }, "stay");
    }
  });

  modal.addEventListener("input", (e) => { if (e.target.dataset?.mmQ !== undefined && asking) asking.text = e.target.value; });
  const poll = setInterval(() => { if (data?.running || data?.cards?.some((c) => c.origin?.writing)) load(); }, 5000);
  const close = () => { clearInterval(poll); document.removeEventListener("keydown", onKey, true); modal.remove(); onChange?.(); };
  const onKey = (e) => { if (e.key === "Escape" && !e.target.closest("input, textarea, select")) { e.stopPropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  modal.onclick = (e) => { if (e.target === modal) close(); };
  render();
  load();
}
