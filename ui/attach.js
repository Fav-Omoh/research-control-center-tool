// Images and PDFs in conversations with Fock, Hartree and the lab master (2026-12-03; PDFs 2026-12-04). A
// message box marked data-attach="<where>" gets a "📎 Attach" button, and takes pasted or dropped files too. Each goes
// to the hub (POST /api/upload?image=1, saved in hub/lab/uploads/) and the box gets a line "[image: <path>]" or
// "[pdf: <path>]"; the agent reads that file before answering. A PDF line shows as a link that opens it. Wherever a message shows that line, it becomes a thumbnail that opens full size, or
// "(image deleted)" once the user deleted it in the Images window (ui/gallery.js).
let session = null;
const token = async () => (session ??= (await (await fetch("/api/session", { cache: "no-store" })).json()).token);
const IMAGE = /\[(image|pdf): (hub\/lab\/uploads\/[\w./-]+?\.(?:png|jpg|gif|webp|pdf))\]/g;
const takes = (f) => /^image\//.test(f.type) || f.type === "application/pdf";

async function upload(file, where) {
  const r = await fetch(`/api/upload?image=1&to=${encodeURIComponent(where)}`, {
    method: "POST", headers: { "X-RCC-Token": await token(), "Content-Type": file.type || "application/octet-stream" }, body: file });
  return r.json().catch(() => ({ ok: false, message: "The hub didn't answer." }));
}

function insert(ta, text) {
  const at = ta.selectionStart ?? ta.value.length;
  ta.value = ta.value.slice(0, at) + text + ta.value.slice(at);
  ta.selectionStart = ta.selectionEnd = at + text.length;
  ta.dispatchEvent(new Event("input", { bubbles: true }));            // the window's draft keeps it
  ta.focus();
}

async function attach(ta, files) {
  for (const f of files) {
    if (!takes(f)) continue;
    const j = await upload(f, ta.dataset.attach);
    if (j.ok) insert(ta, `${ta.value && !ta.value.endsWith("\n") ? "\n" : ""}[${j.kind === "pdf" ? "pdf" : "image"}: ${j.path}]\n`);
    else ta.setAttribute("title", j.message || "The file wasn't attached.");
  }
}

function decorate(root) {
  for (const ta of root.querySelectorAll ? root.querySelectorAll("textarea[data-attach]") : []) {
    if (ta.dataset.attachReady) continue;
    ta.dataset.attachReady = "1";
    const pick = Object.assign(document.createElement("input"), { type: "file", accept: "image/*,application/pdf", multiple: true, hidden: true });
    const b = Object.assign(document.createElement("button"), { type: "button", className: "att-btn", textContent: "📎 Attach",
                                                                  title: "Attach an image or a PDF (or paste or drop one in the box)" });
    b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); pick.click(); };
    pick.onchange = () => { attach(ta, [...pick.files]); pick.value = ""; };
    ta.after(b, pick);
  }
}

function thumbnails(root) {
  const el = root.nodeType === 3 ? root.parentElement : root;
  if (!el || el.closest?.("textarea, code, pre, .att-img")) return;
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (/\[(image|pdf): /.test(n.nodeValue) && !n.parentElement.closest("textarea, code, pre") ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const n of nodes) {
    const text = n.nodeValue, frag = document.createDocumentFragment();
    let last = 0, m, any = false;
    IMAGE.lastIndex = 0;
    while ((m = IMAGE.exec(text))) {
      frag.append(text.slice(last, m.index));
      const path = m[2], gone = (what) => Object.assign(document.createElement("span"), { className: "att-gone", textContent: `(${what} deleted)`, title: path });
      let a;
      if (m[1] === "pdf") {
        a = Object.assign(document.createElement("a"), { href: "/" + path, target: "_blank", className: "att-pdf", title: "Open the PDF",
                                                         textContent: "📄 PDF · " + path.split("/").pop() });
        fetch("/" + path, { method: "HEAD", cache: "no-store" }).then((r) => { if (r.status === 404) a.replaceWith(gone("PDF")); }).catch(() => {});
      } else {
        a = Object.assign(document.createElement("a"), { href: "/" + path, target: "_blank", className: "att-img", title: "Open full size" });
        const img = Object.assign(document.createElement("img"), { src: "/" + path, loading: "lazy", alt: "attached image" });
        img.onerror = () => a.replaceWith(gone("image"));
        a.append(img);
      }
      frag.append(a);
      last = m.index + m[0].length;
      any = true;
    }
    if (any) { frag.append(text.slice(last)); n.parentNode.replaceChild(frag, n); }
  }
}

export function startAttach() {
  const css = document.createElement("style");
  css.textContent = `button.att-btn { align-self: flex-start; width: auto; flex: none; font: 12px -apple-system, sans-serif; margin: 4px 6px 0 0; padding: 3px 9px; border-radius: 6px; border: 1px solid #d4c9b8;
                       background: #fff; color: #2b2118; cursor: pointer; } button.att-btn:hover { background: #f6eee0; }
                     .att-img { display: inline-block; margin: 4px 4px 4px 0; } .att-gone { color: #8a7a68; font-style: italic; }
                     .att-pdf { display: inline-block; margin: 4px 4px 4px 0; padding: 4px 10px; border-radius: 6px; border: 1px solid #eadfcd;
                       background: #fff; color: #2b2118; text-decoration: none; font: 12px -apple-system, sans-serif; } .att-img img { max-height: 160px; max-width: 100%; border-radius: 6px;
                       border: 1px solid #eadfcd; vertical-align: middle; }
                     textarea[data-attach].att-over { outline: 2px dashed #127a75; }`;
  document.head.appendChild(css);
  decorate(document);
  thumbnails(document.body);
  document.addEventListener("paste", (e) => {
    const ta = e.target.closest?.("textarea[data-attach]");
    const files = [...(e.clipboardData?.files || [])].filter(takes);
    if (ta && files.length) { e.preventDefault(); attach(ta, files); }
  }, true);
  document.addEventListener("dragover", (e) => {
    const ta = e.target.closest?.("textarea[data-attach]");
    if (ta) { e.preventDefault(); ta.classList.add("att-over"); }
  }, true);
  document.addEventListener("dragleave", (e) => e.target.closest?.("textarea[data-attach]")?.classList.remove("att-over"), true);
  document.addEventListener("drop", (e) => {
    const ta = e.target.closest?.("textarea[data-attach]");
    if (!ta) return;
    ta.classList.remove("att-over");
    const files = [...(e.dataTransfer?.files || [])].filter(takes);
    if (files.length) { e.preventDefault(); e.stopPropagation(); attach(ta, files); }
  }, true);
  const pending = new Set();
  let queued = false;
  new MutationObserver((muts) => {
    for (const m of muts) for (const a of m.addedNodes) pending.add(a);
    if (!queued) {
      queued = true;
      requestAnimationFrame(() => {
        queued = false;
        for (const el of pending) if (el.isConnected) { if (el.nodeType === 1) decorate(el.parentNode || el); thumbnails(el); }
        pending.clear();
      });
    }
  }).observe(document.body, { childList: true, subtree: true });
}
