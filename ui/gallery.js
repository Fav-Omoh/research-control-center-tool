// The Images window (2026-12-04): every image or PDF the user attached to a message to Fock, Hartree or the lab master
// (hub/lab/uploads/, listed by hub/gallery.py), newest first, with where each was sent. Tick images and delete them
// for good; the messages keep their line and their thumbnail says the image was deleted. An image in a message an
// agent hasn't answered yet can't be deleted until the answer is in. Opened from "Images" in the side panel.
import { addStyles, THEMES, armed, say } from "./deck.js?v=20261207a";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const size = (b) => (b >= 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1024)) + " KB");
const when = (t) => String(t || "").slice(0, 16).replace("T", " ");

export function openGallery({ post, openAgent }) {
  addStyles();
  if (!document.getElementById("gal-css")) {
    const css = document.createElement("style");
    css.id = "gal-css";
    css.textContent = `
    .gl-head { display: flex; align-items: baseline; gap: .8em; flex-wrap: wrap; margin-bottom: .7em; }
    .gl-head h2 { margin: 0; } .gl-head .meta { color: var(--muted); font-size: .85em; }
    .gl-tabs { display: flex; gap: .4em; margin-left: auto; }
    .gl-tabs .dk-btn.off { background: transparent; color: var(--ink); box-shadow: inset 0 0 0 1.5px var(--rule); }
    .gl-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: .8em; }
    .gl-tile { border: var(--card-border); background: var(--card); border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; }
    .gl-tile.sel { box-shadow: 0 0 0 2.5px #b42318; }
    .gl-pic { position: relative; height: 140px; background: #f3efe8; display: flex; align-items: center; justify-content: center; cursor: zoom-in; }
    .gl-pic img { max-width: 100%; max-height: 100%; object-fit: contain; }
    .gl-pic.pdf { cursor: default; }
    .gl-doc { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: .3em;
              color: var(--ink); text-decoration: none; font-size: .8em; }
    .gl-doc b { font-size: 2.6em; line-height: 1; }
    .gl-pic.pdf input { z-index: 1; }
    .gl-pic input { position: absolute; top: 8px; left: 8px; width: 18px; height: 18px; cursor: pointer; accent-color: #b42318; }
    .gl-info { padding: .45em .6em .55em; font-size: .78em; line-height: 1.35; }
    .gl-info .meta { color: var(--muted); }
    .gl-info a { color: inherit; }
    .gl-none { color: var(--muted); font-style: italic; }
    .gl-busy { color: #b7791f; }
    .gl-empty { color: var(--muted); padding: 2em 0; text-align: center; }
    .gl-view { position: absolute; inset: 0; z-index: 5; background: rgba(12,14,20,.92); display: flex; align-items: center; justify-content: center;
               cursor: zoom-out; border-radius: var(--radius); }
    .gl-view img { max-width: 94%; max-height: 92%; object-fit: contain; background: #fff; }
    `;
    document.head.appendChild(css);
  }
  const pal = THEMES.editorial.palette;
  let images = [], tab = "all", loaded = false;
  const picked = new Set();
  const modal = document.createElement("div");
  modal.className = "dk-modal";
  modal.dataset.theme = "editorial";
  modal.innerHTML = `<div class="dk-slide dk-picker" style="--pc:${pal[1]}"><div class="dk-art"></div><div class="gl-body dk-scroll"></div>` +
    `<div class="dk-foot"><button class="dk-btn" data-gl-delete hidden></button><button class="dk-btn ghost" data-gl-clear hidden>Clear selection</button>` +
    `<button class="dk-btn ghost" data-gl-close style="margin-left:auto">Close (Esc)</button></div></div>`;
  document.body.appendChild(modal);
  const slide = modal.querySelector(".dk-slide"), body = modal.querySelector(".gl-body");
  const delBtn = modal.querySelector("[data-gl-delete]"), clearBtn = modal.querySelector("[data-gl-clear]");

  const unused = () => images.filter((i) => !i.uses.length);
  function useHTML(u) {
    const name = esc(u.where);
    const link = u.fock ? `<a href="#" data-gl-fock="${esc(u.fock)}" title="Open the conversation">${name}</a>`
      : u.hartree ? `<a href="#" data-gl-hartree="${esc(u.hartree)}" title="Open the conversation">${name}</a>` : name;
    return `<div>${link}${u.busy ? ` <span class="gl-busy">· not answered yet</span>` : ""}</div>`;
  }
  function tile(i) {
    return `<div class="gl-tile${picked.has(i.path) ? " sel" : ""}" data-path="${esc(i.path)}">` +
      (i.kind === "pdf" ? `<div class="gl-pic pdf"><a class="gl-doc" href="${esc(i.url)}" target="_blank" title="Open the PDF"><b>📄</b><span>PDF</span></a>`
        : `<div class="gl-pic" data-gl-view><img src="${esc(i.url)}" loading="lazy" alt="">`) +
      `<input type="checkbox" data-gl-pick ${picked.has(i.path) ? "checked" : ""} title="Select to delete"></div>` +
      `<div class="gl-info"><div class="meta">${esc(when(i.when))} · ${size(i.bytes)}</div>` +
      (i.uses.length ? i.uses.map(useHTML).join("") : `<div class="gl-none">Not in any message</div>`) + `</div></div>`;
  }
  function render() {
    for (const p of [...picked]) if (!images.some((i) => i.path === p)) picked.delete(p);
    const shown = tab === "unused" ? unused() : images;
    const total = images.reduce((a, i) => a + i.bytes, 0);
    body.innerHTML = `<div class="gl-head"><h2>Your images and PDFs</h2><span class="meta">${images.length} file${images.length === 1 ? "" : "s"}` +
      `${images.length ? " · " + size(total) : ""}</span><div class="gl-tabs">` +
      `<button class="dk-btn${tab === "all" ? "" : " off"}" data-gl-tab="all">All</button>` +
      `<button class="dk-btn${tab === "unused" ? "" : " off"}" data-gl-tab="unused" title="Attached but never sent">Not in any message (${unused().length})</button></div></div>` +
      (!loaded ? `<div class="gl-empty">Loading…</div>`
        : shown.length ? `<div class="gl-grid">${shown.map(tile).join("")}</div>`
        : `<div class="gl-empty">${tab === "unused" ? "Every file is in a message." : "Nothing yet. Attach an image or PDF with 📎 Attach in a message to Fock, Hartree or the lab master."}</div>`);
    delBtn.hidden = clearBtn.hidden = !picked.size;
    delete delBtn.dataset.armed;
    delBtn.removeAttribute("style");
    delBtn.textContent = `Delete ${picked.size === 1 ? "1 file" : picked.size + " files"}`;
  }
  async function load() {
    const j = await fetch("/api/images", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
    if (j?.images) images = j.images;
    else say(modal, "The hub didn't answer.", false);
    loaded = true;
    render();
  }

  body.addEventListener("click", (e) => {
    const t = e.target;
    if (t.dataset.glTab) { tab = t.dataset.glTab; return render(); }
    if (t.dataset.glPick !== undefined) {
      const p = t.closest("[data-path]").dataset.path;
      t.checked ? picked.add(p) : picked.delete(p);
      return render();
    }
    if (t.dataset.glFock || t.dataset.glHartree) {
      e.preventDefault();
      close();
      return openAgent?.(t.dataset.glFock ? { fock: t.dataset.glFock } : { hartree: t.dataset.glHartree });
    }
    const pic = t.closest("[data-gl-view]");
    if (pic) {
      const v = document.createElement("div");
      v.className = "gl-view";
      v.title = "Click or Esc to go back";
      v.innerHTML = `<img src="${esc(pic.querySelector("img").src)}" alt="">`;
      v.onclick = () => v.remove();
      slide.appendChild(v);
    }
  });
  clearBtn.onclick = () => { picked.clear(); render(); };
  delBtn.onclick = async () => {
    if (!armed(delBtn, `Click again to delete ${picked.size === 1 ? "it" : "them"} for good`)) return;
    delBtn.disabled = true;
    const j = await post({ action: "img-delete", paths: [...picked] }).catch(() => null);
    delBtn.disabled = false;
    if (!j) return say(modal, "The hub didn't answer.", false);
    if (j.images) images = j.images;
    if (j.ok) picked.clear();
    say(modal, j.message, j.ok);
    render();
  };
  const close = () => { document.removeEventListener("keydown", onKey, true); modal.remove(); };
  const onKey = (e) => {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    const v = slide.querySelector(".gl-view");
    v ? v.remove() : close();
  };
  document.addEventListener("keydown", onKey, true);
  modal.querySelector("[data-gl-close]").onclick = close;
  modal.onclick = (e) => { if (e.target === modal) close(); };
  render();
  load();
}
