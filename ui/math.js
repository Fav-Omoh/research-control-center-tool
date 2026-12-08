// Formulas in the office (2026-12-03: "write in LaTeX whenever necessary"): agents write $...$ (inline) or
// $$...$$ (display), and this renders them with KaTeX (ui/vendor/katex/, offline) wherever text lands: the side
// panel, desk cards, reports, and every window (Fock, Hartree, Memory, Plan, projects, slides, library). It watches
// the page, so a module only has to put text in the DOM. Code, inputs and text boxes are left alone. Pandoc's rule
// keeps shell variables and prices out: no space just inside the dollars, and no digit right after the closing one.
import katex from "/ui/vendor/katex/katex.mjs";

const SKIP = new Set(["CODE", "PRE", "TEXTAREA", "INPUT", "SCRIPT", "STYLE", "SELECT", "OPTION", "KBD", "SAMP"]);
const MATH = /\$\$([^$]+?)\$\$|\$(?=[^\s$])([^$\n]+?)(?<=[^\s$\\])\$(?!\d)/g;

function skipped(node, root) {
  for (let p = node.parentElement; p; p = p.parentElement) {
    if (SKIP.has(p.tagName) || p.isContentEditable || p.classList.contains("katex") || p.classList.contains("nomath")) return true;
    if (p === root) break;
  }
  return false;
}

function render(text) {
  MATH.lastIndex = 0;
  if (!MATH.test(text)) return null;
  MATH.lastIndex = 0;
  const frag = document.createDocumentFragment();
  let last = 0, m, any = false;
  while ((m = MATH.exec(text))) {
    let html;
    try {
      html = katex.renderToString(m[1] ?? m[2], { displayMode: m[1] !== undefined, throwOnError: true, output: "html", strict: "ignore" });
    } catch (e) {
      continue;                                          // not valid TeX: leave the text as it was
    }
    frag.append(text.slice(last, m.index));
    const span = document.createElement("span");
    span.innerHTML = html;
    frag.append(span.firstChild);
    last = m.index + m[0].length;
    any = true;
  }
  if (!any) return null;
  frag.append(text.slice(last));
  return frag;
}

export function renderMath(root) {
  if (!root || !root.ownerDocument) return;
  if (root.nodeType === 3) root = root.parentElement;
  if (!root || skipped(root, null) || SKIP.has(root.tagName)) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.nodeValue.includes("$") && !skipped(n, root) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const n of nodes) {
    const frag = render(n.nodeValue);
    if (frag && n.parentNode) n.parentNode.replaceChild(frag, n);
  }
}

// Render what's on the page now, then whatever is added later (debounced to one pass per frame).
export function startMath() {
  if (!document.querySelector('link[href*="katex.min.css"]')) {
    document.head.appendChild(Object.assign(document.createElement("link"), { rel: "stylesheet", href: "/ui/vendor/katex/katex.min.css" }));
    const css = document.createElement("style");
    css.textContent = ".katex { font-size: 1.05em; } .katex-display { margin: .4em 0; overflow-x: auto; overflow-y: hidden; }";
    document.head.appendChild(css);
  }
  renderMath(document.body);
  const pending = new Set();
  let queued = false;
  new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === "characterData") pending.add(m.target);
      for (const a of m.addedNodes) pending.add(a);
    }
    if (!queued) {
      queued = true;
      requestAnimationFrame(() => {
        queued = false;
        for (const el of pending) if (el.isConnected) renderMath(el);
        pending.clear();
      });
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
}
