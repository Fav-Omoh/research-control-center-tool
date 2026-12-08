// The Plan window: the lab master's outline of a plan, one decision at a time, for the user to decide before anything is
// drafted (hub/outlines.py). Opened from the outline card on the desk. Each decision lists his options with the one he
// recommends and why; the user picks one or writes their own. "Draft it with my choices" needs every decision made.
// For a plan from one of Fock's notes, "Ask Fock" sends the outline and the current choices to his thread.
import { addStyles, THEMES, say } from "./deck.js?v=20261207a";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

export async function openOutline(id, { post, onChange }) {
  addStyles();
  if (!document.getElementById("ol-css")) {
    const css = document.createElement("style");
    css.id = "ol-css";
    css.textContent = `
    .ol-body { overflow: auto; flex: 1; min-height: 0; padding-right: .4em; }
    .ol-goal { font-size: 1.02em; margin: .2em 0 .5em; } .ol-meta { font-size: .8em; color: var(--muted); margin-bottom: .7em; }
    .ol-steps { margin: .2em 0 .8em 1.1em; font-size: .9em; }
    .ol-dec { background: var(--card); border: var(--card-border); border-radius: 8px; padding: .7em .9em; margin-bottom: .7em; }
    .ol-dec h3 { margin: 0 0 .45em; font-size: .78em; } .ol-q { font-family: var(--h-font); font-size: 1.05em; margin-bottom: .45em; }
    .ol-opt { display: flex; gap: .55em; align-items: flex-start; padding: .35em .4em; border-radius: 6px; cursor: pointer; font-size: .9em; }
    .ol-opt:hover { background: var(--zebra); } .ol-opt input { margin-top: .25em; accent-color: #127a75; }
    .ol-opt .d { color: var(--muted); font-size: .9em; } .ol-rec { font: 700 .66em var(--b-font); text-transform: uppercase; letter-spacing: .06em;
                 color: #fff; background: #127a75; border-radius: 4px; padding: .15em .4em; margin-left: .4em; }
    .ol-why { font-size: .82em; color: var(--muted); margin: .3em .4em 0; }
    .ol-other { width: 100%; box-sizing: border-box; font: .88em var(--b-font); padding: .4em .55em; border-radius: 6px; border: var(--card-border); margin-top: .3em; }
    .ol-acts { display: flex; gap: .5em; flex-wrap: wrap; align-items: center; padding-top: .6em; }
    .ol-acts textarea { flex: 1 1 100%; min-height: 3.2em; font: .88em var(--b-font); padding: .45em .6em; border-radius: 6px; border: var(--card-border); }
    `;
    document.head.appendChild(css);
  }
  const o = await (await fetch(`/api/outline?id=${encodeURIComponent(id)}`, { cache: "no-store" })).json().catch(() => ({ error: "The hub didn't answer." }));
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = "editorial";
  const pal = THEMES.editorial.palette;
  const decided = () => {
    const out = {};
    for (const d of o.decisions || []) {
      const other = modal.querySelector(`[data-other="${d.id}"]`)?.value.trim();
      const pick = modal.querySelector(`input[name="${d.id}"]:checked`)?.value;
      if (other) out[d.id] = { other };
      else if (pick !== undefined && pick !== "other") out[d.id] = { option: Number(pick) };
    }
    return out;
  };
  const body = o.error ? `<p>${esc(o.error)}</p>` :
    `<div class="ol-goal">${esc(o.goal || "")}</div><div class="ol-meta">${esc(o.id)} · ${o.source === "question" ? "from a question you worked through with Fock" : "from your request"}` +
    `${o.cost ? " · cost: " + esc(o.cost) : ""}</div>` +
    ((o.steps || []).length ? `<h3>Steps</h3><ol class="ol-steps">${o.steps.map((s) => `<li>${esc(String(s).replace(/^\d+[.)]\s*/, ""))}</li>`).join("")}</ol>` : "") +
    (o.decisions || []).map((d, n) => `<div class="ol-dec"><h3>Decision ${n + 1} of ${o.decisions.length}</h3><div class="ol-q">${esc(d.question)}</div>` +
      d.options.map((x, k) => `<label class="ol-opt"><input type="radio" name="${d.id}" value="${k}"><span><b>${esc(x.label)}</b>` +
        `${d.recommend === k ? `<span class="ol-rec">recommended</span>` : ""}${x.detail ? `<div class="d">${esc(x.detail)}</div>` : ""}</span></label>`).join("") +
      `<label class="ol-opt"><input type="radio" name="${d.id}" value="other"><span><b>Other</b><input class="ol-other" data-other="${d.id}" placeholder="Your own answer"></span></label>` +
      (d.why ? `<div class="ol-why">His reason: ${esc(d.why)}</div>` : "") + `</div>`).join("") +
    ((o.settled || []).length ? `<h3>Already settled by the lab</h3><ul class="ol-steps">${o.settled.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : "") +
    (o.notes ? `<h3>His notes</h3><p style="font-size:.9em">${esc(o.notes)}</p>` : "");
  modal.innerHTML = `<div class="dk-slide dk-picker" style="--pc:${pal[1]}"><div class="dk-art"></div>` +
    `<h2 style="margin:0 0 .2em">${esc(o.title || "Plan")}</h2><div class="ol-body">${body}</div>` +
    (o.error || o.status !== "waiting" ? "" : `<div class="ol-acts"><textarea data-note placeholder="A note for the lab master (optional)"></textarea>` +
      `<button class="dk-btn" data-draft>Draft it with my choices</button>` +
      (o.slug ? `<button class="dk-btn ghost" data-fock title="Sends the outline and your choices to Fock's thread; he pushes back before anything is drafted">Ask Fock about these choices</button>` : "") +
      `<button class="dk-btn ghost" data-drop>Drop this plan</button>`) +
    `<button class="dk-btn ghost" data-close>Close (Esc)</button></div></div>`;
  document.body.appendChild(modal);
  modal.querySelectorAll(".ol-other").forEach((el) => el.addEventListener("input", () => {
    const r = modal.querySelector(`input[name="${el.dataset.other}"][value="other"]`); if (r && el.value.trim()) r.checked = true;
  }));
  const close = () => { document.removeEventListener("keydown", key, true); modal.remove(); onChange?.(); };
  const key = (e) => { if (e.key === "Escape" && !e.target.closest("input, textarea")) { e.stopPropagation(); close(); } };
  document.addEventListener("keydown", key, true);
  modal.addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (e.target === modal || b?.dataset.close !== undefined) return close();
    if (!b) return;
    const note = modal.querySelector("[data-note]")?.value || "";
    if (b.dataset.draft !== undefined) {
      const choices = decided();
      const open = (o.decisions || []).filter((d) => !choices[d.id]);
      if (open.length) return say(modal, `Decide every choice first (${open.length} open).`, false);
      b.disabled = true;
      const j = await post({ action: "outline-draft", task: o.id, choices, note });
      say(modal, j?.message || "The hub didn't answer.", !!j?.ok);
      if (j?.ok) setTimeout(close, 1200); else b.disabled = false;
    } else if (b.dataset.fock !== undefined) {
      const j = await post({ action: "outline-ask-fock", task: o.id, choices: decided(), note });
      say(modal, j?.message || "The hub didn't answer.", !!j?.ok);
    } else if (b.dataset.drop !== undefined) {
      if (!b.dataset.armed) { b.dataset.armed = "1"; b.textContent = "Click again to drop it"; return; }
      const j = await post({ action: "outline-drop", task: o.id });
      say(modal, j?.message || "The hub didn't answer.", !!j?.ok);
      if (j?.ok) setTimeout(close, 800);
    }
  });
}
