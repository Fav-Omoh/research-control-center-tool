#!/usr/bin/env python3
"""A slide deck (hub/lab/decks/<id>.json) as an editable PowerPoint file, in the Editorial look.

    python3 hub/export_pptx.py <deck-id> <out.pptx>

Runs with a Python that has python-pptx, matplotlib and ase (a conda install's, or RCC_PPTX_PYTHON); hub/export.py
calls it. Text stays editable;
figures are the researchers' PNGs; structures are drawn with ASE. Long slides (results, references,
decisions, glossary) continue on extra slides, and each slide's speaker notes hold its full text.
"""
import json
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import taskid  # noqa: E402
import os
import re
import sys
import tempfile

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PALETTE = ["d9603b", "127a75", "d99a1e", "7b3f6e", "3d5a99"]
INK, MUTED, BG, RULE, WHITE = "2b2118", "7a6a58", "fbf5ea", "eadfcd", "ffffff"
HEAD, BODY = "Georgia", "Avenir Next"          # Georgia is on every Mac and PC; PowerPoint substitutes Avenir where missing
W, H = 13.333, 7.5
AUDIENCE = {"me": "for you", "group": "for your advisor or group"}


def rgb(hex6):
    return RGBColor.from_string(hex6)


def blend(hex6, amount, base=BG):
    """The project color mixed into the paper, for soft shapes (amount of color, 0 to 1)."""
    a, b = [int(hex6[i:i + 2], 16) for i in (0, 2, 4)], [int(base[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join("{:02x}".format(round(x * amount + y * (1 - amount))) for x, y in zip(a, b))


def said(f):
    return f.get("narrative") if isinstance(f, dict) else None


def lines_for(text, width_in, pt):
    """A rough line count, to size boxes (python-pptx can't measure text)."""
    per_line = max(10, int(width_in * 72 / (pt * 0.52)))
    return sum(max(1, -(-len(par) // per_line)) for par in (text or "").split("\n"))


class Deck:
    def __init__(self, deck):
        self.deck = deck
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.projects = [s["project"] for s in deck["slides"] if s["type"] == "question"]
        self.cite_keys = sorted(((k, r["n"]) for r in deck.get("references", []) for k in r["keys"]
                                 if not k.startswith(("doi:", "COD "))), key=lambda kv: -len(kv[0]))
        self.tmp = tempfile.mkdtemp(prefix="rcc-pptx-")
        self.count = 0

    def color(self, slug):
        at = self.projects.index(slug) if slug in self.projects else len(self.projects)
        return PALETTE[at % len(PALETTE)]

    # ----- drawing helpers -----
    def box(self, slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
        s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
        if line:
            s.line.color.rgb = rgb(line)
            s.line.width = Pt(0.75)
        else:
            s.line.fill.background()
        s.shadow.inherit = False
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            s.adjustments[0] = 0.06
        return s

    def text(self, slide, x, y, w, h, text, pt=14, font=BODY, color=INK, bold=False, italic=False, caps=False,
             anchor=MSO_ANCHOR.TOP, cites=False, spacing=None):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0)
        tf.margin_top = tf.margin_bottom = Inches(0.02)
        for n, par in enumerate(str(text or "").split("\n")):
            p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
            if spacing:
                p.space_after = Pt(spacing)
            self.runs(p, par.upper() if caps else par, pt, font, color, bold, italic, cites)
        return tb

    def runs(self, p, text, pt, font, color, bold=False, italic=False, cites=False):
        """One paragraph; **bold** spans, and a superscript reference number after each cited "Author Year"."""
        marks = []
        if cites:
            for key, n in self.cite_keys:
                i = text.find(key)
                if i >= 0 and not any(a <= i < b for a, b, _ in marks):
                    marks.append((i, i + len(key), n))
        pieces, at = [], 0
        for a, b, n in sorted(marks):
            pieces += [(text[at:b], False), ("[{}]".format(n), True)]
            at = b
        pieces.append((text[at:], False))
        for chunk, sup in pieces:
            for k, part in enumerate(re.split(r"\*\*(.+?)\*\*", chunk)):
                if not part:
                    continue
                r = p.add_run()
                r.text = part
                r.font.size, r.font.name, r.font.bold, r.font.italic = Pt(pt * (0.75 if sup else 1)), font, bold or k % 2 == 1, italic
                r.font.color.rgb = rgb(PALETTE[0] if sup and False else color)
                if sup:
                    r._r.get_or_add_rPr().set("baseline", "30000")

    def picture(self, slide, path, x, y, w, h):
        """An image fitted into a box, keeping its shape; returns its height."""
        if not path or not os.path.isfile(path):
            return 0
        iw, ih = Image.open(path).size
        scale = min(w / iw, h / ih)
        pw, ph = iw * scale, ih * scale
        slide.shapes.add_picture(path, Inches(x), Inches(y), Inches(pw), Inches(ph))
        return ph

    def card(self, slide, x, y, w, heading, body, pc, pt=12.5, accent=False, max_h=None):
        """A white panel with a colored heading; returns its height. With max_h (default: down to the
        footer), the text shrinks, to 9.5 pt at the least, until the panel fits."""
        body = body or "Not written yet."
        max_h = max_h or (H - 0.7 - y)
        size = lambda pt: 0.5 + lines_for(body, w - (0.55 if accent else 0.4), pt) * pt * 1.32 / 72
        while pt > 9.5 and size(pt) > max_h:
            pt -= 0.5
        h = min(size(pt), max_h) if size(pt) > max_h else size(pt)
        self.box(slide, x, y, w, h, WHITE, RULE, MSO_SHAPE.ROUNDED_RECTANGLE)
        self.text(slide, x + 0.2, y + 0.12, w - 0.4, 0.25, heading, 9.5, BODY, pc, bold=True, caps=True)
        if accent:
            self.box(slide, x + 0.2, y + 0.42, 0.05, h - 0.55, pc)
        self.text(slide, x + (0.35 if accent else 0.2), y + 0.38, w - (0.55 if accent else 0.4), h - 0.45, body, pt, cites=True)
        return h

    def bullets(self, slide, x, y, w, items, pt=12.5, color=INK):
        txt = "\n".join("•  " + i for i in items)
        h = lines_for(txt, w, pt) * pt * 1.35 / 72
        self.text(slide, x, y, w, h, txt, pt, color=color, cites=True, spacing=3)
        return h

    def table(self, slide, x, y, w, rows, widths, pc, pt=10.5):
        if not rows:
            return
        t = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(0.3 * len(rows))).table
        for c, cw in enumerate(widths):
            t.columns[c].width = Inches(w * cw)
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                cell = t.cell(r, c)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(blend(pc, 0.12) if r == 0 else (WHITE if r % 2 else "f6eee0"))
                cell.margin_left = cell.margin_right = Inches(0.08)
                tf = cell.text_frame
                tf.word_wrap = True
                tf.paragraphs[0].text = ""
                self.runs(tf.paragraphs[0], str(val), pt if r else pt - 0.5, BODY, pc if (r == 0 or c == 0) else INK, bold=(r == 0 or c == 0), cites=r > 0)

    # ----- one slide -----
    def page(self, pc, slug=None, framed=True, on_color=False):
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = rgb(pc if on_color else BG)
        if not on_color:
            self.box(slide, 0, 0, 0.12, H, pc)
            self.box(slide, W - 2.6, H - 1.9, 5.2, 5.2, blend(pc, 0.22), shape=MSO_SHAPE.OVAL)
        self.count += 1
        if framed:
            first = self.deck["slides"][0]
            self.box(slide, 0.85, H - 0.55, W - 1.45, 0.01, RULE)
            self.text(slide, 0.85, H - 0.48, 8, 0.25, "{} · {}".format(first["title"], first["range"]), 8.5, color=MUTED, caps=True)
            self.text(slide, W - 1.6, H - 0.48, 1, 0.25, "{}".format(self.count), 8.5, color=MUTED)
        return slide

    def kicker(self, slide, text, pc, y=0.5, color=INK):
        self.text(slide, 0.85, y, 11, 0.3, "●  " + text, 10, color=color, bold=True, caps=True)

    def h2(self, slide, text, y=0.82, pt=24):
        h = lines_for(text, 11.8, pt) * pt * 1.25 / 72
        self.text(slide, 0.85, y, 11.8, h, text, pt, HEAD, cites=True)
        return y + h + 0.2

    def notes(self, slide, *parts):
        slide.notes_slide.notes_text_frame.text = "\n\n".join(p for p in parts if p)

    def structure_png(self, url):
        """A ball-and-stick picture of a structure file (ASE), for the slide."""
        path = os.path.join(HERE, url.lstrip("/"))
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            from ase.io import read
            from ase.visualize.plot import plot_atoms
            atoms = read(path, format="vasp")
            fig, ax = plt.subplots(figsize=(5, 3.2))
            plot_atoms(atoms, ax, rotation="-80x,15y,0z", radii=0.45)
            ax.axis("off")
            out = os.path.join(self.tmp, os.path.basename(path) + ".png")
            fig.savefig(out, dpi=220, transparent=True, bbox_inches="tight")
            plt.close(fig)
            return out
        except Exception:
            return None

    def add(self, s):
        t, pc = s["type"], self.color(s.get("project"))
        first = self.deck["slides"][0]
        if t == "title":
            slide = self.page(PALETTE[2], framed=False)
            hero = s.get("hero")
            wide = 5.9 if hero else 11.5
            self.text(slide, 0.85, 1.75, wide, 0.3, "●  {} · {}".format(s["range"], AUDIENCE.get(s["audience"], s["audience"])), 10.5, bold=True, caps=True)
            self.text(slide, 0.85, 2.05, wide, 0.9, s["title"], 42, HEAD)
            summary = said(s["summary"]) or ""
            self.text(slide, 0.85, 3.1, wide, 2.7, summary, 16, cites=True)
            self.text(slide, 0.85, 5.95, wide, 0.4, "   ·   ".join(s["projects"]), 11, color=MUTED)
            if hero:
                hh = self.picture(slide, os.path.join(HERE, hero["url"].lstrip("/")), 7.0, 1.5, 5.75, 4.3)
                self.text(slide, 7.0, 1.6 + hh, 5.75, 0.6, "{} · {}".format(taskid.short(hero["task"]), hero["caption"]), 9.5, color=MUTED)
            self.notes(slide, summary)
        elif t == "divider":
            slide = self.page(pc, framed=False, on_color=True)
            self.text(slide, 1.1, 2.55, 11, 0.3, "●  PROJECT", 11, color=WHITE, bold=True)
            self.text(slide, 1.1, 2.9, 11.2, 1.6, s["title"], 46, HEAD, WHITE)
            self.text(slide, 1.1, 4.35, 10.5, 1.6, s.get("question") or "", 21, HEAD, WHITE, italic=True)
        elif t == "question":
            slide = self.page(pc)
            self.kicker(slide, s["title"], pc)
            y = self.h2(slide, s.get("question") or s["goal"])
            h1 = self.card(slide, 0.85, y, 5.8, "The project", s["goal"], pc)
            self.card(slide, 0.85, y + h1 + 0.2, 5.8, "Why it matters", said(s["why"]), pc)
            self.card(slide, 6.95, y, 5.8, "Where it sits in the field", said(s["field"]), pc)
            self.notes(slide, said(s["why"]), said(s["field"]))
        elif t == "known":
            slide = self.page(pc)
            self.kicker(slide, s["title"], pc)
            y = self.h2(slide, "Key results so far")
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in s["table"] if not re.match(r"^\s*\|[\s:|-]+\|\s*$", r)]
            n = max(len(r) for r in rows)
            self.table(slide, 0.85, y, 11.8, [r + [""] * (n - len(r)) for r in rows], [1 / n] * n, pc)
        elif t == "results":
            slide = self.page(pc)
            self.kicker(slide, s["title"], pc)
            y = self.h2(slide, "Results" + (" ({})".format(s["part"]) if s.get("part") else ""))
            self.table(slide, 0.85, y, 11.8, [["Task", "Finding"]] + [[taskid.short(r["task"]), said(r["headline"]) or r["result"]] for r in s["rows"]], [0.09, 0.91], pc)
        elif t == "result":
            slide = self.page(pc)
            self.kicker(slide, "{} · {}".format(self.title_of(s["project"]), taskid.short(s["task"])), pc)
            y = self.h2(slide, said(s["headline"]) or s["title"], pt=21)
            key, left = s.get("key") or {}, 0
            if s.get("figure"):
                fh = self.picture(slide, os.path.join(HERE, s["figure"]["url"].lstrip("/")), 0.85, y, 5.8, 3.0 if s.get("structure") else 4.2)
                self.text(slide, 0.85, y + fh + 0.05, 5.8, 0.4, s["figure"]["caption"], 9, color=MUTED)
                left = fh + 0.5
            elif key.get("value"):
                self.text(slide, 0.85, y + 0.9, 5.8, 1.1, key["value"], 60, HEAD, pc)
                self.text(slide, 0.85, y + 2.05, 5.8, 0.4, key.get("label") or "", 11, color=MUTED, caps=True)
                left = 2.6
            if s.get("structure"):
                png = self.structure_png(s["structure"]["url"])
                if png:
                    sh = self.picture(slide, png, 0.85, y + left, 3.6, max(0.8, 5.95 - y - left - 0.4))
                    self.text(slide, 0.85, y + left + sh + 0.02, 5.8, 0.3, s["structure"]["caption"], 9, color=MUTED)
            ry = y
            if key.get("value") and s.get("figure"):
                self.text(slide, 6.95, ry, 5.8, 0.7, key["value"], 34, HEAD, pc)
                self.text(slide, 6.95, ry + 0.68, 5.8, 0.3, key.get("label") or "", 10, color=MUTED, caps=True)
                ry += 1.1
            ry += self.card(slide, 6.95, ry, 5.8, "What it answers", said(s["answers"]), pc) + 0.15
            ry += self.card(slide, 6.95, ry, 5.8, "Against published values", said(s["published"]), pc, accent=True) + 0.15
            if (s.get("verdict") or {}).get("text") and ry < 5.6:
                ry += self.card(slide, 6.95, ry, 5.8, "How far to trust it", s["verdict"]["text"], pc, pt=11) + 0.1
            if s.get("cites"):
                self.text(slide, 6.95, min(ry, 6.55), 5.8, 0.3, "Sources: " + " ".join("[{}]".format(n) for n in s["cites"]), 10, color=MUTED)
            refs = {r["n"]: r["text"] for r in self.deck.get("references", [])}
            self.notes(slide, said(s["headline"]) or s["title"], said(s["answers"]), said(s["published"]),
                       (s.get("verdict") or {}).get("text"), "\n".join("[{}] {}".format(n, refs.get(n, "")) for n in s.get("cites", [])))
        elif t == "learned":
            slide = self.page(pc)
            self.kicker(slide, s["title"], pc)
            y = self.h2(slide, "What we learned")
            text = said(s["text"]) or "\n".join("•  " + p for p in s.get("points", []))
            self.card(slide, 0.85, y, 11.8, "", text, pc, pt=15)
            self.notes(slide, text)
        elif t == "next":
            slide = self.page(pc)
            self.kicker(slide, s["title"], pc)
            y = self.h2(slide, "Open questions and next steps")
            groups = [("Prepared", ["{}: {}{}".format(taskid.short(x["task"]), x["title"], " ({})".format(x["status"]) if x["status"] else "") for x in s.get("prepared", [])]),
                      ("Open questions", s.get("open", [])), ("Next", s.get("next", []))]
            groups = [g for g in groups if g[1]]
            cw = (11.8 - 0.3 * (len(groups) - 1)) / max(1, len(groups))
            for n, (head, items) in enumerate(groups):
                self.card(slide, 0.85 + n * (cw + 0.3), y, cw, head, "\n".join("•  " + i for i in items), pc, pt=11)
        elif t == "references":
            slide = self.page(pc)
            y = self.h2(slide, "References" + (" ({})".format(s["part"]) if s.get("part") else ""), y=0.6)
            half = -(-len(s["refs"]) // 2)
            for col, refs in enumerate((s["refs"][:half], s["refs"][half:])):
                self.text(slide, 0.85 + col * 6.05, y, 5.75, 5.6 - y + 0.8,
                          "\n".join("{}.  {}{}".format(r["n"], r["text"], "  " + r["url"].replace("https://", "") if r.get("url") else "") for r in refs),
                          10.5, spacing=6)
        elif t == "literature":
            slide = self.page(pc)
            y = self.h2(slide, "Reading lists", y=0.6)
            for l in s["lists"]:
                self.text(slide, 0.85, y, 11.8, 0.3, "{}{}: {}".format(l["id"][:4], " (new)" if l.get("new") else "", l.get("title") or l["prompt"][:110]), 10, color=pc, bold=True, caps=True)
                papers = ["{} {}, {}{}".format(self.first_author(p), p.get("year") or "", p.get("title") or "", ", " + p["venue"] if p.get("venue") else "") for p in l["papers"]]
                y += 0.35 + self.bullets(slide, 0.85, y + 0.32, 11.8, papers, 11) + 0.15
        elif t == "methods":
            slide = self.page(pc)
            y = self.h2(slide, "Methods", y=0.6)
            for m in s["systems"]:
                body = m["text"] + ("\nNot yet converged: " + "; ".join(m["open"]) if m.get("open") else "")
                y += self.card(slide, 0.85, y, 11.8, "{}  ·  {}".format(m["system"], m["status"]), body, pc, pt=11.5) + 0.15
        elif t == "desk":
            slide = self.page(pc)
            y = self.h2(slide, "Waiting on you", y=0.6)
            self.bullets(slide, 0.85, y, 11.8, [i["text"] for i in s["items"]], 14)
        elif t == "decisions":
            slide = self.page(pc)
            y = self.h2(slide, "Decisions you made" + (" ({})".format(s["part"]) if s.get("part") else ""), y=0.6)
            self.table(slide, 0.85, y, 11.8, [["Date", "Decision", "Your choice"]] +
                       [["✓ " + (i["time"] or "")[5:10], "{}: {}".format(taskid.short(i["task"]), i["question"]), i["choice"]] for i in s["items"]], [0.1, 0.6, 0.3], pc)
        elif t == "glossary":
            slide = self.page(pc)
            y = self.h2(slide, "Glossary" + (" ({})".format(s["part"]) if s.get("part") else ""), y=0.6)
            half = -(-len(s["terms"]) // 2)
            for col, terms in enumerate((s["terms"][:half], s["terms"][half:])):
                ty = y
                for term in terms:
                    self.text(slide, 0.85 + col * 6.05, ty, 5.75, 0.25, term["term"], 11, color=pc, bold=True)
                    dh = lines_for(term["def"], 5.75, 10.5) * 10.5 * 1.3 / 72
                    self.text(slide, 0.85 + col * 6.05, ty + 0.25, 5.75, dh, term["def"], 10.5)
                    ty += 0.3 + dh + 0.1

    def title_of(self, slug):
        return next((s["title"] for s in self.deck["slides"] if s["type"] == "question" and s["project"] == slug), slug or "")

    @staticmethod
    def first_author(p):
        a = p.get("authors") or []
        if isinstance(a, str):
            a = [x.strip() for x in a.strip("[]").replace("'", "").split(",") if x.strip()]
        return a[0] if a else ""


def pages(slides):
    """Long slides continue on extra slides (the same split as the PDF)."""
    out = []
    for s in slides:
        split = {"glossary": ("terms", 14), "references": ("refs", 10), "results": ("rows", 12), "decisions": ("items", 8), "desk": ("items", 8)}.get(s["type"])
        items = s.get(split[0], []) if split else []
        if not split or len(items) <= split[1]:
            out.append(s)
            continue
        parts = [items[i:i + split[1]] for i in range(0, len(items), split[1])]
        out += [dict(s, **{split[0]: part, "part": "{} of {}".format(n + 1, len(parts))}) for n, part in enumerate(parts)]
    return out


def main():
    deck_id, out = sys.argv[1], sys.argv[2]
    deck = json.load(open(os.path.join(HERE, "hub", "lab", "decks", deck_id + ".json")))
    d = Deck(deck)
    for s in pages([s for s in deck["slides"] if s["type"] != "result" or s.get("highlight")]):
        d.add(s)
    d.prs.save(out)
    print("{} slides".format(d.count))


if __name__ == "__main__":
    main()
