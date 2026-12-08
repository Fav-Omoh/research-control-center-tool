// The paper library: papers the user picked (from Hartree's reading lists, or by DOI or arXiv id), their PDFs
// and Hartree's note on each (the lab master's until 2026-12-06), tagged by project. Opened from "Library" in the side panel; it uses
// the slides' Editorial look. Drop a PDF on a paper (or choose one) and Hartree reads it once and
// writes a note, which shows here.
import { addStyles, THEMES, armed, say } from "./deck.js?v=20261207a";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>").replace(/`([^`]+)`/g, "<code>$1</code>");
const authorsOf = (p) => (Array.isArray(p.authors) ? p.authors : String(p.authors || "").replace(/[[\]']/g, "").split(",").map((a) => a.trim()).filter(Boolean));
const citeLine = (p) => { const a = authorsOf(p); return `${a.length ? a[0] + (a.length > 1 ? " et al." : "") : ""}${p.year ? " " + p.year : ""}${p.venue ? ", " + p.venue : ""}`; };
const link = (p) => (p.id?.startsWith("arXiv:") ? `https://arxiv.org/abs/${p.id.slice(6)}` : `https://doi.org/${p.id}`);

// Just enough markdown for a note: headings, lists, tables, paragraphs.
function md(text) {
  const out = []; let list = null, table = null;
  const flush = () => { if (list) out.push(`<ul>${list.join("")}</ul>`); if (table) out.push(`<table>${table.join("")}</table>`); list = table = null; };
  for (const line of String(text || "").split("\n")) {
    if (/^\s*\|[\s:|-]+\|\s*$/.test(line)) continue;
    if (/^\s*\|/.test(line)) { if (list) flush(); (table ??= []).push("<tr>" + line.trim().replace(/^\||\|$/g, "").split("|").map((c) => `<td>${inline(c.trim())}</td>`).join("") + "</tr>"); continue; }
    if (/^\s*[-*] /.test(line)) { if (table) flush(); (list ??= []).push(`<li>${inline(line.replace(/^\s*[-*] /, ""))}</li>`); continue; }
    flush();
    if (/^#{1,3} /.test(line)) out.push(line.startsWith("# ") ? `<h2>${inline(line.slice(2))}</h2>` : `<h3>${inline(line.replace(/^#+ /, ""))}</h3>`);
    else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  flush();
  return out.join("");
}

export function openLibrary(getState, { post, token }) {
  addStyles();
  if (!document.getElementById("lib-css")) {
    const css = document.createElement("style");
    css.id = "lib-css";
    css.textContent = `
    .lb-tabs { display: flex; gap: .5em; margin-bottom: .8em; align-items: center; flex-wrap: wrap; }
    .lb-tabs .dk-btn.off { background: transparent; color: var(--ink); box-shadow: inset 0 0 0 1.5px var(--rule); }
    .lb-paper { margin-bottom: .7em; }
    .lb-paper .t { font-family: var(--h-font); font-size: 1.12em; font-style: italic; }
    .lb-paper .meta { font-size: .82em; color: var(--muted); margin: .15em 0 .4em; }
    .lb-paper .why { font-size: .85em; margin-bottom: .45em; }
    .lb-chips { display: flex; gap: .35em; flex-wrap: wrap; margin: .3em 0; }
    .lb-chip { font: 600 .72em var(--b-font); border-radius: 999px; padding: .25em .7em; cursor: pointer; border: 1.5px solid var(--pc);
               background: transparent; color: var(--pc); }
    .lb-chip.on { background: var(--pc); color: #fff; } .lb-chip.neutral.on { color: var(--bg); }
    .lb-chip.off { border: 1px dashed var(--muted); color: var(--muted); background: transparent; font-weight: 500; }
    .lb-chip.off:hover { border-style: solid; border-color: var(--pc); color: var(--pc); }
    .lb-filed { font-size: .72em; color: var(--muted); align-self: center; }
    .lb-drop { border: 2px dashed var(--rule); border-radius: 10px; padding: .55em .8em; font-size: .85em; color: var(--muted);
               display: flex; justify-content: space-between; align-items: center; gap: .6em; margin-top: .4em; }
    .lb-drop.over { border-color: var(--pc); background: color-mix(in srgb, var(--pc) 8%, transparent); color: var(--ink); }
    .lb-note { border-top: 1px solid var(--rule); margin-top: .6em; padding-top: .5em; font-size: .9em; }
    .lb-note h2 { font-size: 1.2em; } .lb-note table { font-size: .85em; }
    .lb-add { display: flex; gap: .5em; margin: .2em 0 .9em; }
    .lb-add input { flex: 1; font: 1em var(--b-font); padding: .45em .7em; border-radius: 10px; border: var(--card-border); background: var(--card); color: var(--ink); }
    .lb-list h3 { margin-top: 1em; }
    .lb-row { display: flex; justify-content: space-between; gap: 1em; align-items: flex-start; padding: .45em 0; border-bottom: 1px solid var(--rule); }
    .lb-row .t { font-style: italic; } .lb-row .meta { font-size: .8em; color: var(--muted); }
    `;
    document.head.appendChild(css);
  }
  const pal = THEMES.editorial.palette;
  let tab = "library", filter = "all";
  const openNotes = new Set(), notes = {};
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="dk-slide dk-picker" style="--pc:${pal[1]}"><div class="dk-art"></div><div class="lb-body dk-scroll"></div>` +
    `<div class="dk-foot"><button class="dk-btn ghost" data-lb-close>Close (Esc)</button></div></div>`;
  document.body.appendChild(modal);
  const body = modal.querySelector(".lb-body");
  const listCache = {};

  const projects = () => (getState()?.projects || []);
  const papers = () => (getState()?.library?.papers || []);
  const projColor = (slug) => pal[Math.max(0, projects().findIndex((p) => p.slug === slug)) % pal.length];

  function paperCard(p) {
    const status = p.note_status === "written" ? `<button class="dk-btn ghost" data-lb-note="${esc(p.pid)}">${openNotes.has(p.pid) ? "Hide note" : "Read note"}</button>`
      : p.note_status === "queued" ? `<span class="dk-chip partial">Hartree is reading it</span>`
      : p.pdf ? `<button class="dk-btn ghost" data-lb-asknote title="Hartree reads it once and writes his note">Ask for Hartree's note</button>` : "";
    // A PDF Hartree fetched (hub/lit pdf): where it came from, since an open copy may be a preprint.
    const by = p.pdf && p.pdf_by === "Hartree" ? ` · fetched by Hartree${p.pdf_source ? ": " + esc(String(p.pdf_source).replace(/^\S+\s*\(?|\)$/g, "")) : ""}` : "";
    return `<div class="dk-sec lb-paper" data-pid="${esc(p.pid)}"><div class="t">${esc(p.title)}</div>` +
      `<div class="meta">${esc(citeLine(p))} · <a href="${esc(link(p))}">${esc(p.id)}</a>${p.lists?.length ? " · from " + esc(p.lists.map((l) => l.split("-")[0]).join(", ")) : ""}</div>` +
      (p.why ? `<div class="why">${inline(p.why)}</div>` : "") +
      // Where it's filed, then the projects to file it under (2026-12-05: outlined project chips on an unfiled
      // paper read as tags). A filed project is a filled chip; the others are grey toggles after "File under".
      `<div class="lb-chips"><span class="lb-filed">${(p.projects || []).length ? "Filed under" : "Not filed"}</span>` +
        projects().filter((pr) => (p.projects || []).includes(pr.slug)).map((pr) => `<button class="lb-chip on" style="--pc:${projColor(pr.slug)}" ` +
          `data-lb-tag="${esc(pr.slug)}" title="Click to take it out of this project">${esc(pr.title)}</button>`).join("") +
        (projects().some((pr) => !(p.projects || []).includes(pr.slug)) ? `<span class="lb-filed">${(p.projects || []).length ? "· also file under" : "· file under"}</span>` : "") +
        projects().filter((pr) => !(p.projects || []).includes(pr.slug)).map((pr) => `<button class="lb-chip off" style="--pc:${projColor(pr.slug)}" ` +
          `data-lb-tag="${esc(pr.slug)}" title="Click to file it under this project">+ ${esc(pr.title)}</button>`).join("") + `</div>` +
      (p.pdf ? `<div class="lb-drop" data-lb-drop><span>PDF on file · <a href="/${esc(p.pdf)}" target="_blank">open</a>${by}</span>` +
               `<span style="display:flex;gap:.4em">${status}<label class="dk-btn ghost">Replace PDF<input type="file" accept="application/pdf" hidden data-lb-file></label></span></div>`
             : `<div class="lb-drop" data-lb-drop><span>Drop the PDF here</span><label class="dk-btn ghost">Choose PDF…<input type="file" accept="application/pdf" hidden data-lb-file></label></div>`) +
      (openNotes.has(p.pid) ? `<div class="lb-note">${notes[p.pid] ? md(notes[p.pid]) : "Loading the note…"}</div>` : "") +
      `<div style="text-align:right;margin-top:.4em"><button class="dk-btn ghost" data-lb-remove style="font-size:.75em">Remove</button></div></div>`;
  }

  async function listsHTML() {
    const lists = (getState()?.literature?.lists || []).filter((l) => l.status === "ready");
    await Promise.all(lists.filter((l) => !listCache[l.id]).map(async (l) => {
      try { listCache[l.id] = await (await fetch(`/hub/literature/${encodeURIComponent(l.id)}/list.json`, { cache: "no-store" })).json(); } catch (e) { listCache[l.id] = { papers: [] }; }
    }));
    const have = new Set(papers().map((p) => p.id));
    return lists.map((l) => `<div class="lb-list"><h3 title="${esc(l.prompt)}">${esc(l.id.split("-")[0])} · ${esc(l.title || l.prompt.slice(0, 110))}</h3>` +
      (listCache[l.id].papers || []).map((x) => `<div class="lb-row"><div><div class="t">${esc(x.title)}</div>` +
        `<div class="meta">${esc(citeLine(x))}${x.tag ? " · " + esc(x.tag) : ""}</div></div>` +
        (have.has(x.id) ? `<span class="dk-chip converged">in the library</span>`
                        : `<button class="dk-btn" data-lb-add="${esc(x.id)}" data-lb-list="${esc(l.id)}">Add</button>`) + `</div>`).join("") + `</div>`).join("") ||
      `<p class="dk-muted">No reading lists yet. Ask Hartree from the side panel.</p>`;
  }

  async function render() {
    const all = papers(), shown = all.filter((p) => filter === "all" || (filter === "none" ? !(p.projects || []).length : (p.projects || []).includes(filter)));
    const tabs = `<div class="lb-tabs"><h2 style="margin:0 1em 0 0">Library</h2>` +
      `<button class="dk-btn${tab === "library" ? "" : " off"}" data-lb-tab="library">Papers (${all.length})</button>` +
      `<button class="dk-btn${tab === "lists" ? "" : " off"}" data-lb-tab="lists">From Hartree's reading lists</button></div>`;
    if (tab === "lists") { body.innerHTML = tabs + await listsHTML(); return; }
    body.innerHTML = tabs +
      `<div class="lb-add"><input data-lb-doi placeholder="Add a paper by DOI, arXiv id or link"><button class="dk-btn" data-lb-adddoi>Add</button></div>` +
      `<div class="lb-chips" style="margin-bottom:.8em">${[["all", "All"], ...projects().map((p) => [p.slug, p.title]), ["none", "Not filed"]].map(([k, t]) =>
        `<button class="lb-chip${filter === k ? " on" : ""}${k === "all" || k === "none" ? " neutral" : ""}" style="--pc:${k === "all" || k === "none" ? "var(--ink)" : projColor(k)}" data-lb-filter="${esc(k)}">${esc(t)}</button>`).join("")}</div>` +
      (shown.map(paperCard).join("") || `<p class="dk-muted">${all.length ? "No papers here." : "No papers yet. Add them from Hartree's reading lists, or by DOI above."}</p>`);
  }

  // The hub's reply to a library action carries the library, so the window redraws at once.
  const take = (j) => { if (j?.library && getState()) getState().library = j.library; render(); return j; };
  const act = async (body) => take(await post(body));
  const refresh = async () => { try { Object.assign(getState(), await (await fetch("/ui/state.json", { cache: "no-store" })).json()); } catch (e) { /* keep the last state */ } render(); };
  async function upload(pid, file) {
    if (!file || !/pdf$/i.test(file.type || file.name)) return say(modal, "That isn't a PDF.", false);
    const r = await fetch(`/api/upload?pid=${encodeURIComponent(pid)}`, { method: "POST", headers: { "X-RCC-Token": token(), "Content-Type": "application/pdf" }, body: file });
    const j = take(await r.json());
    say(modal, j.message, j.ok);
  }

  body.addEventListener("click", async (e) => {
    const t = e.target, card = t.closest("[data-pid]"), pid = card?.dataset.pid;
    if (t.closest("[data-lb-tab]")) { tab = t.closest("[data-lb-tab]").dataset.lbTab; return render(); }
    if (t.closest("[data-lb-filter]")) { filter = t.closest("[data-lb-filter]").dataset.lbFilter; return render(); }
    if (t.dataset.lbAdd) { t.disabled = true; t.textContent = "Adding…"; await act({ action: "lib-add", list: t.dataset.lbList, id: t.dataset.lbAdd }); return; }
    if (t.dataset.lbAdddoi !== undefined) {
      const v = body.querySelector("[data-lb-doi]").value.trim(); if (!v) return;
      t.disabled = true; const j = await act({ action: "lib-add", id: v }); say(modal, j.message, j.ok); return;
    }
    if (t.dataset.lbTag && pid) { await act({ action: "lib-tag", pid, project: t.dataset.lbTag, on: !t.classList.contains("on") }); return; }
    if (t.dataset.lbNote) {
      if (openNotes.has(pid)) openNotes.delete(pid);
      else { openNotes.add(pid); fetch(`/hub/library/notes/${encodeURIComponent(pid)}.md`, { cache: "no-store" }).then((r) => r.text()).then((x) => { notes[pid] = x; render(); }); }
      return render();
    }
    if (t.dataset.lbAsknote !== undefined && pid) { t.disabled = true; const j = await act({ action: "lib-note", pid }); say(modal, j.message, j.ok); return; }
    if (t.dataset.lbRemove !== undefined && pid && armed(t, "Click again to remove (PDF and note too)")) { say(modal, (await act({ action: "lib-remove", pid })).message); return; }
  });
  body.addEventListener("change", (e) => { if (e.target.dataset.lbFile !== undefined) upload(e.target.closest("[data-pid]").dataset.pid, e.target.files[0]); });
  body.addEventListener("dragover", (e) => { const z = e.target.closest("[data-lb-drop]"); if (z) { e.preventDefault(); z.classList.add("over"); } });
  body.addEventListener("dragleave", (e) => e.target.closest("[data-lb-drop]")?.classList.remove("over"));
  body.addEventListener("drop", (e) => {
    const z = e.target.closest("[data-lb-drop]"); if (!z) return;
    e.preventDefault(); e.stopPropagation(); z.classList.remove("over");
    upload(z.closest("[data-pid]").dataset.pid, e.dataTransfer.files[0]);
  });
  const poll = setInterval(() => { if (papers().some((p) => p.note_status === "queued")) refresh(); }, 20000);
  const close = () => { clearInterval(poll); document.removeEventListener("keydown", onKey, true); modal.remove(); };
  const onKey = (e) => { if (e.key === "Escape" && !e.target.closest("input")) { e.stopPropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  modal.querySelector("[data-lb-close]").onclick = close;
  modal.onclick = (e) => { if (e.target === modal) close(); };
  render();
}
