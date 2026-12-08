// Slide decks (hub/deck.py builds them, the lab master writes their narrative): a full-screen viewer
// over the office. Arrow keys, a click on either half, or the buttons move between slides; Esc closes.
// Only highlighted results get their own slide; every result is in its project's table.
// The look is the Editorial theme (THEMES below).

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const said = (f) => (f && typeof f === "object" ? f.narrative : null);         // a narrative field, or null until written
const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
const AUDIENCE = { me: "for you", group: "for your advisor or group" };

// The look: Editorial (the user's pick, 2026-10-02), warm paper, serif headlines and a bold color per project.
export const THEMES = { editorial: { name: "Editorial", palette: ["#d9603b", "#127a75", "#d99a1e", "#7b3f6e", "#3d5a99"] } };
const theme = () => "editorial";

export function addStyles() {
  if (document.getElementById("deck-css")) return;
  const css = document.createElement("style");
  css.id = "deck-css";
  css.textContent = `
  .dk-modal { position: fixed; inset: 0; z-index: 50; background: rgba(12,14,20,.86); display: flex; flex-direction: column;
              align-items: center; justify-content: center; font-family: var(--b-font); }
  .dk-slide { position: relative; width: min(92vw, calc(84vh * 16 / 9)); aspect-ratio: 16 / 9; background: var(--bg); color: var(--ink);
              border-radius: var(--radius); box-shadow: 0 24px 70px rgba(0,0,0,.5); padding: 3.4% 4.2%; box-sizing: border-box;
              overflow: hidden; display: flex; flex-direction: column; font-size: clamp(11px, 1.15vw, 18px); line-height: 1.45; isolation: isolate; }
  .dk-slide > * { position: relative; z-index: 1; }
  .dk-art { position: absolute !important; inset: 0; z-index: 0 !important; pointer-events: none; }
  .dk-kicker { display: inline-flex; align-self: flex-start; align-items: center; gap: .5em; font-size: .76em; letter-spacing: .1em;
               text-transform: uppercase; color: var(--kicker); margin-bottom: .55em; font-weight: 600; }
  .dk-kicker::before { content: ""; width: .7em; height: .7em; border-radius: 50%; background: var(--pc); }
  .dk-slide h1 { font-family: var(--h-font); font-size: 2.6em; margin: 0 0 .35em; font-weight: var(--h-weight); line-height: 1.1; }
  .dk-slide h2 { font-family: var(--h-font); font-size: 1.6em; margin: 0 0 .55em; font-weight: var(--h-weight); line-height: 1.2; }
  .dk-slide h3 { font-size: .74em; margin: 0 0 .35em; text-transform: uppercase; letter-spacing: .1em; color: var(--pc); font-weight: 700; }
  .dk-slide p { margin: 0 0 .5em; }
  .dk-sec { background: var(--card); color: var(--card-ink); border-radius: calc(var(--radius) * .7); padding: .8em 1em;
            margin-bottom: .7em; border: var(--card-border); backdrop-filter: blur(6px); }
  .dk-sec p:last-child { margin-bottom: 0; }
  .dk-cols { display: grid; grid-template-columns: 1.1fr 1fr; gap: 3%; flex: 1; min-height: 0; }
  .dk-cols.single { grid-template-columns: 1fr; } .dk-cols.single .dk-fig { display: none; } .dk-cols.single .dk-scroll { max-width: 72%; }
  .dk-fig { display: flex; flex-direction: column; min-height: 0; gap: .4em; }
  .dk-fig img { max-width: 100%; max-height: 64%; object-fit: contain; align-self: flex-start; background: transparent;
                border: 1px solid var(--rule); border-radius: calc(var(--radius) * .6); box-sizing: border-box; }   /* white old plots and warm new ones both sit well */
  .dk-fig img.st { max-height: 30%; cursor: zoom-in; background: var(--st-bg); box-shadow: none; }
  .dk-cap { font-size: .76em; color: var(--muted); }
  .dk-box { border-left: 4px solid var(--pc); padding-left: .8em; }
  .dk-muted { color: var(--muted); font-size: .85em; }
  .dk-pending { color: var(--muted); font-style: italic; }
  .dk-slide table { border-collapse: separate; border-spacing: 0; width: 100%; font-size: .88em; }
  .dk-slide td, .dk-slide th { padding: .45em .7em; text-align: left; vertical-align: top; border-bottom: 1px solid var(--rule); }
  .dk-slide th { font-size: .8em; text-transform: uppercase; letter-spacing: .08em; color: var(--pc); border-bottom: 2px solid var(--pc); }
  .dk-slide tr:nth-child(even) td { background: var(--zebra); }
  .dk-slide td:first-child { font-weight: 700; color: var(--pc); white-space: nowrap; }
  .dk-slide ul { margin: .2em 0 .5em 1.1em; padding: 0; } .dk-slide li { margin: .2em 0; } .dk-slide li::marker { color: var(--pc); }
  .dk-scroll { overflow: auto; min-height: 0; flex: 1; }
  .dk-lead { font-size: 1.3em; max-width: 78%; line-height: 1.4; }
  .dk-chip { display: inline-block; font-size: .72em; padding: .15em .65em; border-radius: 1em; font-weight: 600; vertical-align: middle; }
  .dk-chip.untested { background: #fde2e2; color: #9b1c1c; } .dk-chip.partial { background: #fef0c7; color: #92400e; }
  .dk-chip.converged { background: #d7f5e6; color: #03543f; }
  .dk-foot { margin-top: auto; display: flex; flex-wrap: wrap; gap: .5em; }
  .dk-foot span { font-size: .78em; padding: .3em .8em; border-radius: 1em; background: var(--card); border: var(--card-border); }
  .dk-bar { width: min(92vw, calc(84vh * 16 / 9)); display: flex; justify-content: space-between; align-items: center; gap: 12px;
            color: #e5e7eb; font: 13px -apple-system, sans-serif; margin-top: 10px; }
  .dk-bar button { background: rgba(255,255,255,.12); color: #fff; border: 0; border-radius: 6px; padding: 6px 12px; font: inherit; cursor: pointer; }
  .dk-bar button:hover { background: rgba(255,255,255,.22); } .dk-bar button.on { background: #fff; color: #111; }
  .dk-styles { display: flex; gap: 4px; align-items: center; }
  .dk-frame { position: absolute !important; left: 4.2%; right: 4.2%; bottom: 2.2%; display: flex; justify-content: space-between;
              font-size: .68em; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); border-top: 1px solid var(--rule); padding-top: .5em; }
  .dk-slide { padding-bottom: 5.5% !important; }
  .dk-key { margin: 0 0 .7em; } .dk-key .v { font-family: var(--h-font); font-size: 2.6em; line-height: 1; color: var(--pc); font-weight: 600; }
  .dk-key .l { font-size: .8em; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); margin-top: .35em; }
  .dk-key.big { margin: auto 0; } .dk-key.big .v { font-size: 5em; }
  .dk-hero img { max-height: 78%; }
  .dk-slide.dk-on-color { background: var(--pc); color: #fff; padding: 0 !important; }
  .dk-on-color .dk-art { display: none; }
  .dk-divider { flex: 1; display: flex; flex-direction: column; justify-content: center; padding: 0 8%; }
  .dk-divider h1 { font-size: 4em !important; color: #fff; margin-bottom: .3em; }
  .dk-divider .dk-kicker { color: rgba(255,255,255,.85); } .dk-divider .dk-kicker::before { background: #fff; }
  .dk-divider .dk-lead { color: rgba(255,255,255,.92); font-family: var(--h-font); font-size: 1.6em; max-width: 80%; font-style: italic; }
  .dk-cite { color: var(--pc); font-weight: 600; font-size: .8em; }
  .dk-refs { margin: 0; padding-left: 2.2em; columns: 2; column-gap: 2.5em; font-size: .86em; }
  .dk-refs li { margin: 0 0 .5em; break-inside: avoid; } .dk-refs li::marker { color: var(--pc); font-weight: 700; }
  .dk-refs a { color: var(--pc); }
  .dk-say { position: fixed; z-index: 70; left: 50%; top: 18px; transform: translateX(-50%); color: #fff; padding: 9px 16px;
             border-radius: 10px; font: 600 14px -apple-system, sans-serif; box-shadow: 0 8px 24px rgba(0,0,0,.3); }
  .dk-term { border-bottom: 1.5px dotted var(--pc); cursor: help; }
  .dk-tip { position: fixed; z-index: 60; max-width: 26em; background: #2b2118; color: #fbf5ea; padding: .6em .8em; border-radius: 8px;
            font: 14px/1.4 "Avenir Next", -apple-system, sans-serif; box-shadow: 0 10px 30px rgba(0,0,0,.35); pointer-events: none; }
  .dk-gloss { display: grid; grid-template-columns: 1fr 1fr; gap: .6em 2.5em; margin: 0; }
  .dk-gloss div { break-inside: avoid; } .dk-gloss dt { font-weight: 700; color: var(--pc); }
  .dk-gloss dd { margin: .1em 0 0; font-size: .9em; }
  .dk-btn { font: 600 .85em var(--b-font); border: 0; border-radius: 999px; padding: .55em 1.2em; cursor: pointer;
            background: var(--pc); color: var(--btn-ink); }
  .dk-btn.ghost { background: transparent; color: var(--ink); box-shadow: inset 0 0 0 1.5px currentColor; }
  .dk-btn:disabled { opacity: .6; cursor: default; }
  .dk-picker { aspect-ratio: auto !important; height: min(84vh, 760px); cursor: default; }
  .dk-picker .dk-cols { grid-template-rows: minmax(0, 1fr); }      /* the deck list scrolls inside its column, above the footer */
  .dk-picker .dk-foot { padding-top: .9em; }
  .dk-row { display: flex; justify-content: space-between; align-items: center; gap: 1em; }
  .dk-row-actions { display: flex; gap: .5em; flex-shrink: 0; }
  .dk-form { display: flex; flex-direction: column; gap: .7em; }
  .dk-form label { display: flex; flex-direction: column; gap: .3em; font-size: .78em; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
  .dk-form input, .dk-form select { font: 1.15em var(--b-font); text-transform: none; letter-spacing: 0; color: var(--ink);
            background: var(--zebra); border: var(--card-border); border-radius: 10px; padding: .45em .7em; color-scheme: var(--scheme); }
  .dk-form .dk-btn { align-self: flex-start; }

  /* Editorial: warm paper, big serif headlines, a bold color per project */
  .dk-modal[data-theme=editorial] { --btn-ink: #fff; --scheme: light; --bg: #fbf5ea; --ink: #2b2118; --muted: #7a6a58; --kicker: #2b2118; --card: #fff; --card-ink: #2b2118;
    --card-border: 1px solid #eadfcd; --rule: #eadfcd; --zebra: #f6eee0; --radius: 6px; --h-font: "New York", "Iowan Old Style", Georgia, serif;
    --b-font: "Avenir Next", -apple-system, sans-serif; --h-weight: 600; --fig-shadow: 0 2px 0 #eadfcd; --st-bg: #fff; }
  .dk-modal[data-theme=editorial] .dk-slide h1 { font-size: 3.1em; }
  .dk-modal[data-theme=editorial] .dk-art { background:
      linear-gradient(var(--pc), var(--pc)) left top / .9% 100% no-repeat,
      radial-gradient(circle at 92% 108%, color-mix(in srgb, var(--pc) 22%, transparent) 0 22%, transparent 22.2%); }

  `;
  document.head.appendChild(css);
}

// One slide's inner HTML.
function slideHTML(s, deck) {
  const pending = `<span class="dk-pending">Narrative not written yet.</span>`;
  const text = (f, fallback = "") => said(f) ? `<p>${inline(said(f))}</p>` : (fallback ? `<p>${inline(fallback)}</p>` : "");
  const list = (xs) => (xs || []).length ? `<ul>${xs.map((x) => `<li>${inline(x)}</li>`).join("")}</ul>` : "";   // plain text items
  const listHTML = (xs) => (xs || []).length ? `<ul>${xs.map((x) => `<li>${x}</li>`).join("")}</ul>` : "";       // items already escaped
  switch (s.type) {
    case "title":
      return `<div class="dk-cols${s.hero ? "" : " single"}" style="grid-template-columns:1fr 1fr;align-items:center"><div>` +
        `<div class="dk-kicker">${esc(s.range)} · ${esc(AUDIENCE[s.audience] || s.audience)}</div><h1>${esc(s.title)}</h1>` +
        (said(s.summary) ? `<p class="dk-lead" style="max-width:none">${inline(said(s.summary))}</p>` : pending) +
        `<div class="dk-foot" style="margin-top:1.4em">${s.projects.map((p) => `<span>${esc(p)}</span>`).join("")}</div></div>` +
        (s.hero ? `<div class="dk-fig dk-hero"><img src="${esc(s.hero.url)}" alt=""><div class="dk-cap">${esc(s.hero.task.split("-")[0])} · ${inline(s.hero.caption)}</div></div>` : "") +
        `</div>`;
    case "divider":
      return `<div class="dk-divider"><div class="dk-kicker">Project</div><h1>${esc(s.title)}</h1>` +
        (s.question ? `<p class="dk-lead">${inline(s.question)}</p>` : "") + `</div>`;
    case "question":
      return `<div class="dk-kicker">${esc(s.title)}</div><h2>${esc(s.question || s.goal)}</h2>` +
        `<div class="dk-cols" style="grid-template-columns:1fr 1fr"><div><div class="dk-sec"><h3>The project</h3><p>${inline(s.goal)}</p></div>` +
        `<div class="dk-sec"><h3>Why it matters</h3>${text(s.why) || pending}</div></div>` +
        `<div><div class="dk-sec"><h3>Where it sits in the field</h3>${text(s.field) || pending}</div></div></div>`;
    case "known": {
      const rows = s.table.filter((r) => !/^\s*\|[\s:|-]+\|\s*$/.test(r)).map((r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
      return `<div class="dk-kicker">${esc(s.title)}</div><h2>Key results so far</h2><div class="dk-scroll"><table>` +
        rows.map((r, n) => `<tr>${r.map((c) => n ? `<td>${inline(c)}</td>` : `<th>${inline(c)}</th>`).join("")}</tr>`).join("") + `</table></div>`;
    }
    case "results":
      return `<div class="dk-kicker">${esc(s.title)}</div><h2>Results</h2><div class="dk-scroll"><table><tr><th>Task</th><th>Finding</th></tr>` +
        s.rows.map((r) => `<tr><td style="white-space:nowrap">${esc(r.task.split("-")[0])}</td><td>${inline(said(r.headline) || r.result)}</td></tr>`).join("") +
        `</table></div>`;
    case "result":
      return `<div class="dk-kicker">${esc(deckProject(deck, s.project))} · ${esc(s.task.split("-")[0])}</div>` +
        `<h2>${inline(said(s.headline) || s.title)}</h2><div class="dk-cols${s.figure || s.structure || s.key?.value ? "" : " single"}"><div class="dk-fig">` +
        (s.key?.value && !s.figure ? keyHTML(s.key, true) : "") +
        (s.figure ? `<img src="${esc(s.figure.url)}" alt=""><div class="dk-cap">${inline(s.figure.caption)}</div>` : "") +
        (s.structure ? `<img class="st" data-structure="${esc(s.structure.url)}" data-title="${esc(s.structure.caption)}" alt="" title="Open in 3D">` +
                       `<div class="dk-cap">${inline(s.structure.caption)} (click to rotate)</div>` : "") +
        `</div><div class="dk-scroll">${s.key?.value && s.figure ? keyHTML(s.key) : ""}<div class="dk-sec"><h3>What it answers</h3>${text(s.answers) || pending}</div>` +
        `<div class="dk-sec"><h3>Against published values</h3><div class="dk-box">${said(s.published) ? inline(said(s.published)) : pending}</div></div>` +
        (s.verdict?.text ? `<div class="dk-sec"><h3>How far to trust it</h3><p class="dk-muted">${inline(s.verdict.text)}</p></div>` : "") +
        ((s.cites || []).length ? `<div class="dk-muted">Sources: ${s.cites.map((n) => `<span class="dk-cite">[${n}]</span>`).join(" ")}</div>` : "") + `</div></div>`;
    case "learned":
      return `<div class="dk-kicker">${esc(s.title)}</div><h2>What we learned</h2><div class="dk-scroll">` +
        `<div class="dk-sec">${said(s.text) ? `<p class="dk-lead" style="max-width:none;font-size:1.15em">${inline(said(s.text))}</p>` : list(s.points) || pending}</div></div>`;
    case "next":
      return `<div class="dk-kicker">${esc(s.title)}</div><h2>Open questions and next steps</h2><div class="dk-scroll">` +
        ((s.prepared || []).length ? `<div class="dk-sec"><h3>Prepared</h3>${list(s.prepared.map((x) => `${x.task.split("-")[0]}: ${x.title}${x.status ? ` (${x.status})` : ""}`))}</div>` : "") +
        ((s.open || []).length ? `<div class="dk-sec"><h3>Open questions</h3>${list(s.open)}</div>` : "") +
        ((s.next || []).length ? `<div class="dk-sec"><h3>Next</h3>${list(s.next)}</div>` : "") + `</div>`;
    case "references":
      return `<h2>References</h2><div class="dk-scroll"><ol class="dk-refs">` + s.refs.map((r) =>
        `<li value="${r.n}">${inline(r.text)}${r.url ? ` <a href="${esc(r.url)}">${esc(r.url.replace(/^https?:\/\/(doi\.org\/)?/, ""))}</a>` : ""}</li>`).join("") +
        `</ol><p class="dk-muted">Only what the lab's reports and reading lists cite. Entries marked "not on file" fill in once the paper is in the library.</p></div>`;
    case "literature":
      return `<h2>Reading lists</h2><div class="dk-scroll">` +
        s.lists.map((l) => `<h3>${esc(l.id.split("-")[0])}${l.new ? " (new)" : ""}: ${esc(l.title || l.prompt.slice(0, 90))}</h3>` +
          listHTML(l.papers.map((p) => `${esc((Array.isArray(p.authors) ? p.authors[0] : String(p.authors || "").split(",")[0]) || "")}` +
            `${p.year ? " " + esc(p.year) : ""}, <i>${esc(p.title)}</i>${p.venue ? ", " + esc(p.venue) : ""}`))).join("") + `</div>`;
    case "methods":
      return `<h2>Methods</h2><div class="dk-scroll">` + s.systems.map((m) =>
        `<h3>${esc(m.system)} <span class="dk-chip ${esc(m.status)}">${esc(m.status)}</span></h3><p>${inline(m.text)}</p>` +
        ((m.open || []).length ? `<p class="dk-muted">Not yet converged: ${esc(m.open.join("; "))}</p>` : "")).join("") + `</div>`;
    case "desk":                                                      // calls to action: each opens its card on the desk
      return `<h2>Waiting on you</h2><div class="dk-scroll">` + s.items.map((i) =>
        `<div class="dk-sec dk-row"><div>${inline(i.text)}</div><button class="dk-btn" data-goto="${esc(i.task)}">Open card</button></div>`).join("") + `</div>`;
    case "glossary":
      return `<h2>Glossary</h2><div class="dk-scroll"><dl class="dk-gloss">` +
        s.terms.map((t) => `<div><dt>${esc(t.term)}</dt><dd>${inline(t.def)}</dd></div>`).join("") + `</dl></div>`;
    case "decisions":                                                 // a record of choices already made, not a to-do list
      return `<h2>Decisions you made</h2><div class="dk-scroll"><table>` + s.items.map((i) =>
        `<tr><td>✓ ${esc((i.time || "").slice(5, 10))}</td><td>${esc(i.task.split("-")[0])}: ${inline(i.question)}<br><b>${inline(i.choice)}</b></td>` +
        `<td style="text-align:right">${onDesk(i.task) ? `<button class="dk-btn ghost" data-goto="${esc(i.task)}">Open card</button>` : ""}</td></tr>`).join("") +
        `</table><p class="dk-muted">To change a choice, open its card and use Discuss.</p></div>`;
    default:
      return `<h2>${esc(s.type)}</h2>`;
  }
}

// After each "Author Year" the narrative mentions (Wemple 1970), its reference number: Wemple 1970 [6].
function markCites(root, refs) {
  const keys = (refs || []).flatMap((r) => r.keys.filter((k) => !/^(doi:|COD )/.test(k)).map((k) => [k, r.n]))
    .sort((a, b) => b[0].length - a[0].length);
  if (!keys.length) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => n.parentElement.closest(".dk-gloss, .dk-refs, .dk-cite, h3, .dk-kicker, button, .dk-frame") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
  const nodes = [];
  for (let n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n);
  for (const n of nodes) {
    for (const [k, num] of keys) {
      const i = n.nodeValue.indexOf(k);
      if (i < 0) continue;
      const after = n.splitText(i + k.length);
      const sup = document.createElement("sup");
      sup.className = "dk-cite";
      sup.textContent = `[${num}]`;
      after.parentNode.insertBefore(sup, after);
      break;                                                       // one mark per text run is enough
    }
  }
}

// Underline each glossary term at its first use on a slide; hovering shows its definition.
function markTerms(root, glossary) {
  const terms = (glossary || []).filter((t) => t.term.length > 1)   // one-letter terms (A, R, M) would catch initials and articles
    .sort((a, b) => b.term.length - a.term.length);
  const word = (c) => /\w/.test(c);
  for (const { term, def } of terms) {
    const pat = new RegExp((word(term[0]) ? "(?<!\\w)" : "") + term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + (word(term.at(-1)) ? "(?!\\w)" : ""));
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => n.parentElement.closest(".dk-term, .dk-gloss, .dk-refs, h3, .dk-kicker, button") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const m = pat.exec(n.nodeValue);
      if (!m) continue;
      const hit = n.splitText(m.index);
      hit.splitText(term.length);
      const span = document.createElement("span");
      span.className = "dk-term";
      span.dataset.def = def;
      hit.replaceWith(span);
      span.appendChild(hit);
      break;                                                       // first use on the slide only
    }
  }
}

let onDesk = () => false;                                          // set by openDeck from the office's desk

const keyHTML = (k, big) => `<div class="dk-key${big ? " big" : ""}"><div class="v">${inline(k.value)}</div>` +
  (k.label ? `<div class="l">${inline(k.label)}</div>` : "") + `</div>`;

const deckProject = (deck, slug) => (deck.slides.find((x) => x.type === "question" && x.project === slug) || {}).title || slug || "";

// The lab glossary (hub/lab/glossary.json, grown by the deck writer) is read fresh, so an older deck gets new terms too.
function withGlossary(deck, lab) {
  const skip = new Set(["url", "id", "project", "task", "type", "written"]);
  const text = (x) => Array.isArray(x) ? x.map(text).join(" ") : x && typeof x === "object"
    ? Object.entries(x).filter(([k]) => !skip.has(k)).map(([, v]) => text(v)).join(" ") : typeof x === "string" ? x : "";
  const body = text(deck.slides.filter((s) => s.type !== "glossary")), word = (c) => /\w/.test(c);
  const used = Object.entries(lab?.terms || {}).filter(([t]) => new RegExp((word(t[0]) ? "(?<!\\w)" : "") +
    t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + (word(t.at(-1)) ? "(?!\\w)" : "")).test(body))
    .map(([term, e]) => ({ term, def: e.def })).sort((a, b) => a.term.toLowerCase().localeCompare(b.term.toLowerCase()));
  deck.glossary = used;
  deck.slides = deck.slides.filter((s) => s.type !== "glossary").concat(used.length ? [{ type: "glossary", terms: used }] : []);
  return deck;
}
// The app's web view shows no confirm() or alert() dialogs, so: a second click confirms, and messages
// appear in the window itself.
export function armed(btn, label = "Click again to delete") {
  if (btn.dataset.armed) return true;
  btn.dataset.armed = "1";
  const was = btn.textContent, style = btn.style.cssText;
  btn.textContent = label;
  btn.style.background = "#b42318"; btn.style.color = "#fff"; btn.style.boxShadow = "none";
  setTimeout(() => { delete btn.dataset.armed; btn.textContent = was; btn.style.cssText = style; }, 4000);
  return false;
}
export function say(modal, text, ok = true) {
  let bar = modal.querySelector(".dk-say");
  if (!bar) { bar = document.createElement("div"); bar.className = "dk-say"; modal.appendChild(bar); }
  bar.textContent = text;
  bar.style.background = ok ? "#127a75" : "#b42318";
  bar.hidden = false;
  clearTimeout(bar.timer);
  bar.timer = setTimeout(() => { bar.hidden = true; }, 5000);
}

const fetchDeck = async (id) => {
  const [deck, lab] = await Promise.all([fetch(`/hub/lab/decks/${encodeURIComponent(id)}.json`, { cache: "no-store" }).then((r) => r.json()),
                                         fetch("/hub/lab/glossary.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : {})).catch(() => ({}))]);
  return withGlossary(deck, lab);
};

export async function openDeck(id, { onClose, desk, post } = {}) {
  addStyles();
  onDesk = (task) => (typeof desk === "function" ? desk() : desk || []).includes(task);
  let deck = await fetchDeck(id);
  let slides = deck.slides.filter((s) => s.type !== "result" || s.highlight);
  let i = 0;
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = theme();
  modal.innerHTML = `<div class="dk-slide"></div><div class="dk-tip" hidden></div><div class="dk-bar"><button data-dk="prev">‹ Back</button>` +
    `<span class="dk-count"></span><span>${post ? `<button data-export="pptx" title="Editable slides, saved to Downloads">PowerPoint</button> ` +
      `<button data-export="pdf" title="One page per slide, saved to Downloads">PDF</button> ` : ""}` +
    `<button data-dk="next">Next ›</button> <button data-dk="close">Close (Esc)</button></span></div>`;
  document.body.appendChild(modal);
  const slideEl = modal.querySelector(".dk-slide"), count = modal.querySelector(".dk-count");
  const projects = deck.slides.filter((x) => x.type === "question").map((x) => x.project);
  const show = () => {
    const pal = THEMES[modal.dataset.theme].palette, at = projects.indexOf(slides[i].project);
    slideEl.style.setProperty("--pc", pal[(at < 0 ? projects.length : at) % pal.length]);
    const framed = !["title", "divider"].includes(slides[i].type);
    slideEl.classList.toggle("dk-on-color", slides[i].type === "divider");
    slideEl.innerHTML = `<div class="dk-art"></div>` + slideHTML(slides[i], deck) +
      (framed ? `<div class="dk-frame"><span>${esc(deck.slides[0].title)} · ${esc(deck.slides[0].range)}</span><span>${i + 1} / ${slides.length}</span></div>` : "");
    markTerms(slideEl, deck.glossary);
    markCites(slideEl, deck.references);
    count.textContent = `${i + 1} / ${slides.length}${deck.narrative_status === "written" ? "" : " · narrative not written yet"}`;
    const st = slideEl.querySelectorAll("img[data-structure]");
    if (st.length) import("./structure.js?v=20261019a").then((m) => st.forEach((img) => {
      m.structureThumb(img.dataset.structure, { width: 520, height: 300 }).then((src) => { img.src = src; }).catch(() => img.remove());
      img.onclick = (e) => { e.stopPropagation(); m.openStructure({ title: img.dataset.title, url: img.dataset.structure }); };
    }));
  };
  const go = (d) => { i = Math.max(0, Math.min(slides.length - 1, i + d)); tip.hidden = true; show(); };
  const tip = modal.querySelector(".dk-tip");
  slideEl.addEventListener("mouseover", (e) => {
    const t = e.target.closest(".dk-term");
    if (!t) return;
    const r = t.getBoundingClientRect();
    tip.textContent = t.dataset.def;
    tip.hidden = false;
    tip.style.left = Math.min(r.left, innerWidth - tip.offsetWidth - 12) + "px";
    tip.style.top = (r.bottom + 6 + tip.offsetHeight > innerHeight ? r.top - tip.offsetHeight - 6 : r.bottom + 6) + "px";
  });
  slideEl.addEventListener("mouseout", (e) => { if (e.target.closest(".dk-term")) tip.hidden = true; });
  // While the lab master is still writing, check every 15 s and fill the narrative in where you are.
  const watch = setInterval(async () => {
    if (deck.narrative_status === "written") return clearInterval(watch);
    try {
      const fresh = await fetchDeck(id);
      if (fresh.narrative_status === "written") {
        const at = slides[i];
        deck = fresh;
        slides = deck.slides.filter((s) => s.type !== "result" || s.highlight);
        i = Math.max(0, slides.findIndex((s) => s.type === at.type && s.project === at.project && s.task === at.task));
        show();
      }
    } catch (e) { /* the hub may be restarting */ }
  }, 15000);
  const close = () => { clearInterval(watch); document.removeEventListener("keydown", onKey, true); modal.remove(); onClose?.(); };
  const onKey = (e) => {
    if (document.querySelector(".st-modal")) return;            // the 3D viewer is open on top: its keys win
    if (e.key === "Escape") { e.stopPropagation(); close(); }
    else if (["ArrowRight", "PageDown", " "].includes(e.key)) { e.preventDefault(); go(1); }
    else if (["ArrowLeft", "PageUp"].includes(e.key)) { e.preventDefault(); go(-1); }
  };
  document.addEventListener("keydown", onKey, true);
  modal.querySelectorAll("[data-export]").forEach((b) => {
    b.onclick = async () => {
      const was = b.textContent;
      b.disabled = true; b.textContent = "Exporting…";
      const j = await post({ action: "deck-export", id, format: b.dataset.export });
      b.disabled = false; b.textContent = was;
      say(modal, j.message, j.ok);
    };
  });
  modal.querySelector("[data-dk=prev]").onclick = () => go(-1);
  modal.querySelector("[data-dk=next]").onclick = () => go(1);
  modal.querySelector("[data-dk=close]").onclick = close;
  slideEl.onclick = (e) => {
    const goto = e.target.closest("[data-goto]");
    if (goto) {                                                    // leave the slides for that card on the desk
      close();
      dispatchEvent(new CustomEvent("rcc-goto-card", { detail: { task: goto.dataset.goto } }));
      return;
    }
    if (e.target.closest("a, button, img[data-structure]")) return;
    const r = slideEl.getBoundingClientRect();
    go(e.clientX - r.left > r.width / 2 ? 1 : -1);
  };
  show();
  return close;
}

// The "Slides" link: today's deck, recent decks, and a meeting deck for any range and audience.
// (Its attributes avoid data-open: office.js claims every a[data-open] click for opening notebooks.)
export function openDeckPicker(state, { post, desk }) {
  addStyles();
  const d = state?.decks || {}, today = new Date(), iso = (t) => t.toISOString().slice(0, 10);
  const weekAgo = new Date(today.getTime() - 6 * 864e5);
  const range = (x) => (x.from === x.to ? x.from : `${x.from} to ${x.to}`);
  const status = (x) => x.empty ? `<span class="dk-chip">nothing happened</span>` :
    x.narrative_status === "written" ? `<span class="dk-chip converged">narrative written</span>` : `<span class="dk-chip partial">narrative pending</span>`;
  const row = (x) => `<div class="dk-sec dk-row"><div><b>${x.kind === "daily" ? "Daily" : "Meeting"}</b> · ${esc(range(x))}` +
    `<div class="dk-muted">${esc(AUDIENCE[x.audience] || x.audience)} ${status(x)}</div></div><div class="dk-row-actions">` +
    (x.empty ? "" : `<button class="dk-btn ghost" data-deck-write="${esc(x.id)}">${x.narrative_status === "written" ? "Rewrite" : "Write"} narrative</button>`) +
    `<button class="dk-btn ghost" data-deck-delete="${esc(x.id)}" title="Delete this deck and its narrative">Delete</button>` +
    `<button class="dk-btn" data-deck-show="${esc(x.id)}">Open</button></div></div>`;
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = theme();
  modal.innerHTML = `<div class="dk-slide dk-picker" style="--pc:${THEMES[theme()].palette[0]}"><div class="dk-art"></div>
    <h2>Slides</h2>
    <div class="dk-cols" style="grid-template-columns:1fr 1.25fr">
      <div><h3>New meeting deck</h3><div class="dk-sec dk-form">
        <label>From<input type="date" data-f="from" value="${iso(weekAgo)}"></label>
        <label>To<input type="date" data-f="to" value="${iso(today)}"></label>
        <label>For<select data-f="audience"><option value="me">you</option><option value="group">your advisor or group</option></select></label>
        <button class="dk-btn" data-build>Build deck</button>
        <p class="dk-muted">The slides appear at once; the lab master's narrative fills in within a few minutes.</p></div></div>
      <div class="dk-scroll"><h3>Decks</h3>${(d.recent || []).map(row).join("") || `<p class="dk-muted">None yet.</p>`}</div>
    </div>
    <div class="dk-foot" style="justify-content:space-between"><button class="dk-btn ghost" data-close>Close (Esc)</button>
      ${(d.recent || []).length ? `<button class="dk-btn ghost" data-deck-delete-all>Delete all decks</button>` : ""}</div></div>`;
  document.body.appendChild(modal);
  const close = () => { document.removeEventListener("keydown", onKey, true); modal.remove(); };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  modal.querySelector("[data-close]").onclick = close;
  modal.onclick = (e) => { if (e.target === modal) close(); };
  modal.querySelectorAll("[data-deck-show]").forEach((b) => { b.onclick = () => { close(); openDeck(b.dataset.deckShow, { desk, post }); }; });
  const removeDecks = async (btn, body) => {
    if (!armed(btn, body.all ? "Click again to delete every deck" : "Click again to delete")) return;
    const j = await post(body);
    if (!j.ok) return say(modal, j.message, false);
    d.recent = body.all ? [] : (d.recent || []).filter((x) => x.id !== body.id);   // redraw the list without them
    close();
    const again = openDeckPicker(state, { post, desk });
    say(again, j.message + (body.all || /^daily-/.test(body.id || "") ? " Today's daily deck rebuilds itself, without narrative." : ""));
  };
  modal.querySelectorAll("[data-deck-delete]").forEach((b) => { b.onclick = () => removeDecks(b, { action: "deck-delete", id: b.dataset.deckDelete }); });
  modal.querySelector("[data-deck-delete-all]")?.addEventListener("click", (e) => removeDecks(e.target, { action: "deck-delete", all: true }));
  modal.querySelectorAll("[data-deck-write]").forEach((b) => {
    b.onclick = async () => { b.disabled = true; b.textContent = (await post({ action: "deck-write", id: b.dataset.deckWrite })).message; };
  });
  modal.querySelector("[data-build]").onclick = async (e) => {
    const f = (k) => modal.querySelector(`[data-f=${k}]`).value, btn = e.target;
    btn.disabled = true; btn.textContent = "Building…";
    const j = await post({ action: "deck-build", from: f("from"), to: f("to"), audience: f("audience") });
    if (!j.ok || /nothing happened/.test(j.message)) { btn.disabled = false; btn.textContent = "Build deck"; say(modal, j.message, j.ok); return; }
    close();
    openDeck(`meeting-${f("from")}-${f("to")}-${f("audience")}`, { desk, post });
  };
  return modal;
}

// ---------- print (PDF export) ----------
// Every slide as one 16:9 page in the same look; long slides (glossary, references, the results table,
// decisions) continue on extra pages. hub/export.py prints ui/deck-print.html with hub/tools/webpdf (WebKit).
const chunk = (xs, n) => { const out = []; for (let i = 0; i < xs.length; i += n) out.push(xs.slice(i, i + n)); return out.length ? out : [[]]; };
function pages(slides) {
  const out = [];
  for (const s of slides) {
    const split = { glossary: ["terms", 16], references: ["refs", 10], results: ["rows", 12], decisions: ["items", 8], desk: ["items", 8] }[s.type];
    if (!split || (s[split[0]] || []).length <= split[1]) { out.push(s); continue; }
    chunk(s[split[0]], split[1]).forEach((part, n, all) => out.push({ ...s, [split[0]]: part, part: `${n + 1} of ${all.length}` }));
  }
  return out;
}

export async function renderPrint(root, id) {
  addStyles();
  const css = document.createElement("style");
  css.textContent = `
  @page { size: 13.333in 7.5in; margin: 0; }
  html, body { margin: 0; background: #fff; }
  .dk-print.dk-modal { position: static; inset: auto; background: none; display: block; }
  .dk-print .dk-slide { width: 13.333in; height: 7.5in; aspect-ratio: auto; border-radius: 0; box-shadow: none; font-size: 15px;
                        page-break-after: always; break-after: page; overflow: hidden; }
  .dk-print .dk-scroll { overflow: hidden; }
  .dk-print .dk-term { border-bottom: 0; }
  /* WebKit prints gradients that fade to transparent as black: solid shapes instead */
  .dk-print .dk-art { background: none !important; }
  .dk-print .dk-art::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: .12in; background: var(--pc); }
  .dk-print .dk-art::after { content: ""; position: absolute; width: 5.2in; height: 5.2in; right: -2.6in; bottom: -3.3in;
                             border-radius: 50%; background: var(--soft); }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }`;
  document.head.appendChild(css);
  const deck = await fetchDeck(id);
  const slides = pages(deck.slides.filter((s) => s.type !== "result" || s.highlight));
  const projects = deck.slides.filter((x) => x.type === "question").map((x) => x.project), pal = THEMES.editorial.palette;
  root.className = "dk-modal dk-print";
  root.dataset.theme = "editorial";
  root.innerHTML = slides.map((s, i) => {
    const at = projects.indexOf(s.project), framed = !["title", "divider"].includes(s.type);
    const pc = pal[(at < 0 ? projects.length : at) % pal.length];
    const mix = (a, b, t) => "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * t + parseInt(b.slice(i, i + 2), 16) * (1 - t)).toString(16).padStart(2, "0")).join("");
    return `<div class="dk-slide${s.type === "divider" ? " dk-on-color" : ""}" style="--pc:${pc};--soft:${mix(pc, "#fbf5ea", 0.22)}">` +
      `<div class="dk-art"></div>${slideHTML(s, deck).replace("</h2>", s.part ? ` <span class="dk-muted">(${s.part})</span></h2>` : "</h2>")}` +
      (framed ? `<div class="dk-frame"><span>${esc(deck.slides[0].title)} · ${esc(deck.slides[0].range)}</span><span>${i + 1} / ${slides.length}</span></div>` : "") + `</div>`;
  }).join("");
  root.querySelectorAll(".dk-slide").forEach((el) => markCites(el, deck.references));
  root.querySelectorAll(".dk-cap").forEach((c) => { c.textContent = c.textContent.replace(" (click to rotate)", ""); });
  const imgs = [...root.querySelectorAll("img:not([data-structure])")].map((im) => im.complete ? null : new Promise((r) => { im.onload = im.onerror = r; }));
  const st = [...root.querySelectorAll("img[data-structure]")];
  if (st.length) {
    const m = await import("./structure.js?v=20261019a");
    await Promise.all(st.map((img) => m.structureThumb(img.dataset.structure, { width: 900, height: 520 }).then((src) => { img.src = src; }).catch(() => img.remove())));
  }
  await Promise.all(imgs.filter(Boolean));
  document.title = "ready";
  return slides.length;
}
