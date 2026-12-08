// Claude usage limits (2026-12-04), from hub/usage.py: the side panel's "Claude N%" chip and this window.
// Each limit the account has (the five-hour session, and weekly ones when the plan has them) with how much is used
// and when it resets; the rest of what /usage prints (what's contributing) folds open below. Check now runs
// claude -p /usage at once (no model call); otherwise the hub reads it every 5 minutes and after each agent run.
import { addStyles, THEMES, say } from "./deck.js?v=20261207a";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const hm = (t) => String(t || "").slice(11, 16);
export const usageColor = (pct) => (pct >= 90 ? "#b42318" : pct >= 70 ? "#b7791f" : "#127a75");

// The side panel's chip, at the end of the header's icon row: the fullest limit, e.g. "Claude 12%" (the title says which
// limit and when it resets).
export function usageChip(u) {
  const ws = (u?.windows || []).filter((w) => typeof w.pct === "number");
  if (!ws.length) return u?.error ? `<a href="#" data-usage class="us-chip" title="${esc(u.error)}">Claude ?</a>` : "";
  const top = ws.reduce((a, w) => (w.pct > a.pct ? w : a));
  const tip = ws.map((w) => `${w.label}: ${Math.round(w.pct)}% used${w.resets ? ", resets " + w.resets : ""}`).join("\n");
  const level = top.pct >= 90 ? "hot" : top.pct >= 70 ? "warn" : "ok";          // its colours: ui/office.html, day and night
  return `<a href="#" data-usage class="us-chip ${level}" title="${esc("Claude usage\n" + tip)}">Claude ${Math.round(top.pct)}%</a>`;
}

export function openUsage(getState, { post }) {
  addStyles();
  if (!document.getElementById("usage-css")) {
    const css = document.createElement("style");
    css.id = "usage-css";
    css.textContent = `
    .us-card { width: min(92vw, 620px) !important; aspect-ratio: auto !important; height: auto !important; max-height: 84vh; }
    .us-body { overflow: auto; }
    .us-win { margin: .2em 0 1em; }
    .us-win .top { display: flex; justify-content: space-between; align-items: baseline; gap: 1em; }
    .us-win .pct { font: 600 1.6em var(--h-font); }
    .us-win .reset { color: var(--muted); font-size: .85em; }
    .us-bar { height: 10px; border-radius: 5px; background: var(--rule); overflow: hidden; margin-top: .3em; }
    .us-bar span { display: block; height: 100%; border-radius: 5px; }
    .us-meta { color: var(--muted); font-size: .8em; margin: .2em 0 .8em; }
    .us-err { color: #b42318; font-size: .85em; margin-bottom: .6em; }
    .us-body details { font-size: .82em; } .us-body summary { cursor: pointer; color: var(--muted); }
    .us-body pre { white-space: pre-wrap; font: .95em ui-monospace, Menlo, monospace; background: var(--card); border: var(--card-border);
                   border-radius: 8px; padding: .7em .9em; margin-top: .5em; }
    `;
    document.head.appendChild(css);
  }
  const pal = THEMES.editorial.palette;
  let u = getState()?.usage || {};
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="dk-slide dk-picker us-card" style="--pc:${pal[1]}"><div class="us-body"></div>` +
    `<div class="dk-foot"><button class="dk-btn" data-us-check>Check now</button>` +
    `<button class="dk-btn ghost" data-us-close style="margin-left:auto">Close (Esc)</button></div></div>`;
  document.body.appendChild(modal);
  const body = modal.querySelector(".us-body"), checkBtn = modal.querySelector("[data-us-check]");

  function render() {
    const ws = u.windows || [];
    const fromRun = ws.map((w) => w.from_run).filter(Boolean).sort().pop();
    const asOf = [u.checked, fromRun].filter(Boolean).sort().pop();
    // The rest of /usage: what's contributing (sessions on this Mac only), without the limit lines shown above.
    const rest = String(u.text || "").split("\n").filter((l) => !/^Current [^:]+:\s*\d/.test(l) && !/^You are currently using/.test(l))
      .join("\n").replace(/\n{3,}/g, "\n\n").trim();
    body.innerHTML = `<h2 style="margin-top:0">Claude usage</h2>` +
      (u.error ? `<div class="us-err">The last check didn't work: ${esc(u.error)}</div>` : "") +
      (ws.length ? ws.map((w) => `<div class="us-win"><div class="top"><span>${esc(w.label)}</span>` +
          `<span><span class="pct" style="color:${usageColor(w.pct)}">${Math.round(w.pct)}%</span> used</span></div>` +
          `<div class="us-bar"><span style="width:${Math.min(100, w.pct)}%;background:${usageColor(w.pct)}"></span></div>` +
          `<div class="reset">${w.limited ? "Limit reached: the agents stop until it resets. " : ""}${w.resets ? "Resets " + esc(w.resets) : ""}</div></div>`).join("")
        : `<p>No reading yet. Click Check now.</p>`) +
      (asOf ? `<div class="us-meta">As of ${esc(hm(asOf))}${fromRun && fromRun === asOf ? " (from the last agent run)" : ""}. ` +
        `The hub reads /usage every 5 minutes, and each agent run reports the session's use.${u.checking ? " Checking now…" : ""}</div>` : "") +
      (rest ? `<details><summary>What's using it (sessions on this Mac)</summary><pre>${esc(rest)}</pre></details>` : "");
  }
  checkBtn.onclick = async () => {
    checkBtn.disabled = true;
    checkBtn.textContent = "Checking…";
    const j = await post({ action: "usage-check" }).catch(() => null);
    checkBtn.disabled = false;
    checkBtn.textContent = "Check now";
    if (j?.usage) u = j.usage;
    if (!j?.ok) say(modal, j?.message || "The hub didn't answer.", false);
    render();
  };
  const close = () => { document.removeEventListener("keydown", onKey, true); modal.remove(); };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  modal.querySelector("[data-us-close]").onclick = close;
  modal.onclick = (e) => { if (e.target === modal) close(); };
  render();
}
