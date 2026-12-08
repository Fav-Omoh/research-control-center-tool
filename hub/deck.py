#!/usr/bin/env python3
"""Slide decks of the lab's science over a date range: the daily deck and meeting decks.

    python3 hub/deck.py build [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--audience me|group] [--outline]
    python3 hub/deck.py daily [--outline]    the daily deck: everything since the last one the user saw (up to 7 days)
    python3 hub/deck.py merge <deck-id>      fold the deck writer's <id>.narrative.json into the deck
    python3 hub/deck.py resolve <deck-id>    look up the deck's references online (Crossref, COD) and number them

A deck is hub/lab/decks/<id>.json. Code fills in everything the lab already records (result cards,
project pages, reading lists, references in reports, decisions, the desk); the fields marked
{"narrative": null} are left for the deck writer (science terms only, no compute), who writes them to
<id>.narrative.json; merge_narrative() folds that file in, so a rebuilt deck keeps its narrative and the
writer never edits the deck itself. The viewer shows the deck without narrative until then.
Each project gets a divider, its question, a results table, 2-3 highlighted results, what was learned,
and what's open; then numbered references, the reading lists, one methods slide for every system used,
and a glossary. Audience "me" adds what's waiting on the user and their decisions; "group" (advisor or group
meeting) adds the project's key results so far, for context.
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys
import time
from urllib.parse import quote
from urllib.request import urlopen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
import projects  # noqa: E402
import taskid  # noqa: E402
import systems  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(HERE, "results")
DECKS = os.path.join(HERE, "hub", "lab", "decks")
GLOSSARY = os.path.join(HERE, "hub", "lab", "glossary.json")   # the lab's terms, one plain definition each
REFS = os.path.join(HERE, "hub", "library", "refs.json")       # references looked up online, so builds never wait on the network
NARRATIVE = {"narrative": None}
# "Newkirk 1965", "van Benthem et al. 2001", "(Elliot 2010)": structure sources and literature values in reports.
CITE = re.compile(r"\b((?:van |de |von )?[A-Z][a-zA-Z\-]+(?: et al\.)?(?: and [A-Z][a-zA-Z\-]+)?),? \(?((?:19|20)\d{2})\)?")
COD = re.compile(r"\bCOD (\d{7})\b")
DOI = re.compile(r"\b10\.\d{4,9}/[^\s)\]>,;\"']+")
NOT_NAMES = {"Update", "Addendum", "Note", "Revision", "Step", "Table", "Figure", "January", "February", "March", "April",
             "May", "June", "July", "August", "September", "October", "November", "December", "PBE", "VASP", "Since",
             "In", "On", "The", "From", "At", "By", "Version", "Release", "Summer", "Winter", "Spring", "Fall", "Until",
             "Crossref", "OpenAlex", "Corrections", "Correction", "Erratum", "Review", "Reviewed"}


def read(path):
    return open(path, encoding="utf-8", errors="replace").read() if os.path.isfile(path) else ""


def in_range(stamp, start, end):
    return bool(stamp) and start <= stamp[:10] <= end


def task_floor_info():
    """Task id -> its live row (status, system, cluster) from the office state."""
    state = board.load(os.path.join(HERE, "ui", "state.json"), {})
    return {t["id"]: dict(t, cluster=c) for c, d in (state.get("floors") or {}).items() for t in d.get("tasks", [])}, state


def references(task):
    """Citations, DOIs and COD structure entries in a task's brief, reports and review, in order of first
    mention. Only what the lab wrote down: the deck never adds a reference of its own."""
    seen, out = set(), []
    for path in [os.path.join(RESULTS, task, "BRIEF.md")] + sorted(glob.glob(os.path.join(RESULTS, task, "RE*-*.md"))):
        text = read(path)
        found = ["{} {}".format(m.group(1), m.group(2)) for m in CITE.finditer(text)
                 if m.group(1).split()[-1] not in NOT_NAMES and m.group(1).split()[0] not in NOT_NAMES
                 and re.search(r"[a-z]", m.group(1).split()[-1])          # "CORRECTED 2026", "PDOS 2026" aren't authors
                 and int(m.group(2)) <= datetime.date.today().year]
        found += ["doi:" + d.rstrip(".,") for d in DOI.findall(text)]
        found += ["COD " + c for c in COD.findall(text)]
        for ref in found:
            key = ref.replace(" et al.", "")              # "Aimi et al. 2021" and "Aimi 2021" are one paper
            if key not in seen:
                seen.add(key)
                out.append(ref)
    return out


def method_line(task, rows):
    """Code, functional and pseudopotentials from the task's system page, with its convergence status."""
    slug = (rows.get(task) or {}).get("system")
    s = systems.load().get(slug) if slug else None
    if not s:
        return {"system": slug, "text": "", "status": "unknown"}
    text = read(s["path"])
    m = re.search(r"^- Method:\s*(.+?)(?=^- |\Z)", text, re.M | re.S)
    return {"system": slug, "text": " ".join(m.group(1).split()) if m else "", "status": s["status"], "open": s["open"][:6]}


def result_slide(card, slug, highlight):
    task = card["task"]
    url = lambda f: "/results/{}/{}".format(task, f) if f else None
    fig, struct = card.get("figure") or {}, card.get("structure") or {}
    return {"type": "result", "project": slug, "task": task, "written": card.get("written"), "highlight": highlight,
            "title": card.get("title") or task, "why": card.get("why", ""), "result": card.get("result", ""),
            "figure": {"url": url(fig.get("file")), "caption": fig.get("caption", "")} if fig.get("file") else None,
            "structure": {"url": url(struct.get("file")), "caption": struct.get("caption", "")} if struct.get("file") else None,
            "verdict": card.get("verdict") or {}, "points": card.get("points") or [], "refs": references(task),
            "headline": dict(NARRATIVE),      # the result in science terms (the card's line can mention compute)
            "key": {"value": None, "label": None},   # the one number to show big, e.g. "3.017 eV" / "indirect gap, A→Γ"
            "answers": dict(NARRATIVE),       # how this calculation moves the project's question
            "published": dict(NARRATIVE)}     # how it compares with published values, citing only the deck's references


def default_highlights(cards, n=3):
    """Until the deck writer picks, highlight reviewed results with figures, later tasks first (they build on earlier ones)."""
    ranked = sorted(cards, key=lambda c: (c.get("source") != "researcher", bool(c.get("figure")), c["task"]), reverse=True)
    return {c["task"] for c in ranked[:n]}


def build(start, end, audience="me", kind="meeting"):
    rows, state = task_floor_info()
    index = projects.load_index()["projects"]
    home = {t: slug for slug, p in index.items() for t in p["tasks"]}
    cards = [board.load(p, {}) for p in sorted(glob.glob(os.path.join(RESULTS, "*", "CARD.json")))]
    cards = [c for c in cards if c.get("task") and in_range(c.get("written"), start, end)]
    prepared = [c for c in cards if c.get("step", "analysis") != "analysis"]     # set up, not yet a result
    cards = [c for c in cards if c.get("step", "analysis") == "analysis"]
    carded = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(RESULTS, "*", "CARD.json"))}
    for path in sorted(glob.glob(os.path.join(RESULTS, "*", "SUMMARY-analysis.json"))):
        task = os.path.basename(os.path.dirname(path))        # results from before the lab master wrote cards
        when = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))
        if task in carded or not in_range(when, start, end):
            continue
        sm = board.load(path, {})
        fig = (sm.get("figures") or [{}])[0] if isinstance(sm.get("figures"), list) else {}
        cards.append({"task": task, "step": "analysis", "written": when, "source": "researcher",
                      "title": sm.get("title") or task, "why": sm.get("question", ""), "result": sm.get("headline", ""),
                      "figure": {"file": fig.get("file"), "caption": fig.get("caption", "")} if fig.get("file") else None,
                      "structure": sm.get("structure") if isinstance(sm.get("structure"), dict) else None,
                      "verdict": {}, "points": (sm.get("caveats") or [])[:3] if isinstance(sm.get("caveats"), list) else []})
    decisions = [d for d in board.load_decisions() if in_range(d.get("time"), start, end)]
    ledger = {}
    for line in read(os.path.join(HERE, "hub", "lab", "task-ids.txt")).splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            ledger[parts[0]] = parts[2][:10]
    created = [t for t, day in ledger.items() if in_range(day, start, end)]
    lists = {}
    for path in sorted(glob.glob(os.path.join(HERE, "hub", "literature", "L[0-9][0-9][0-9]-*", "list.json"))):
        l = board.load(path, {})
        if l.get("status") == "ready":
            lists[l["id"]] = l

    active = []                                          # projects with results, prepared work or new tasks in the range
    for slug in index:
        if any(home.get(c["task"]) == slug for c in cards + prepared) or any(home.get(t) == slug for t in created):
            active.append(slug)

    days = "{} to {}".format(start, end) if start != end else start
    slides = [{"type": "title", "title": "Lab update" if kind == "meeting" else "Today in the lab",
               "range": days, "audience": audience, "projects": [index[s]["title"] for s in active],
               "summary": dict(NARRATIVE)}]           # the range in one or two sentences
    for slug in active:
        p, page = index[slug], read(projects.page_path(slug))
        sec = projects.sections(page)
        first = lambda key: next((l.strip() for l in (sec.get(key) or "").splitlines() if l.strip() and not l.startswith("(")), "")
        bullets = lambda key: [l.lstrip("-* ").strip() for l in (sec.get(key) or "").splitlines() if l.strip().startswith(("-", "*"))]
        mine = [c for c in cards if home.get(c["task"]) == slug]
        asked = first("current question")
        if not asked or re.match(r"(?i)none\b", asked):     # a finished project's page says "None open": show its goal
            asked = p["goal"]
        slides.append({"type": "divider", "project": slug, "title": p["title"], "question": asked})
        slides.append({"type": "question", "project": slug, "title": p["title"], "goal": p["goal"],
                       "question": first("current question"),
                       "why": dict(NARRATIVE),        # why the question matters now
                       "field": dict(NARRATIVE)})     # where it sits among the field's open problems (from the reading lists)
        if audience == "group":                          # context an advisor lacks: what the project already established
            known = [r for r in (sec.get("key results") or "").splitlines() if r.strip().startswith("|")]
            if len(known) > 2:
                slides.append({"type": "known", "project": slug, "title": p["title"], "table": known[:12]})
        if mine:                                         # every result in one table, then the highlights in full
            picks = default_highlights(mine)
            ordered = sorted(mine, key=lambda c: c["task"])                     # task order is work order
            slides.append({"type": "results", "project": slug, "title": p["title"], "rows": [
                {"task": c["task"], "title": c.get("title") or c["task"], "result": c.get("result", ""),
                 "headline": dict(NARRATIVE)} for c in ordered]})
            slides += [result_slide(c, slug, c["task"] in picks) for c in ordered]
            slides.append({"type": "learned", "project": slug, "title": p["title"],
                           "points": [pt for c in mine for pt in (c.get("points") or [])][:8],
                           "text": dict(NARRATIVE)})    # what the range's results add up to, caveats included
        slides.append({"type": "next", "project": slug, "title": p["title"],
                       "prepared": [{"task": c["task"], "title": c.get("title", ""), "status": (rows.get(c["task"]) or {}).get("status", "")}
                                    for c in prepared if home.get(c["task"]) == slug],
                       "open": bullets("open questions")[:6], "next": bullets("next")[:6]})
    used = [lists[l] for slug in active for l in index[slug]["lists"] if l in lists]
    if used:                                             # the projects' reading lists (what the work cites is in References)
        slides.append({"type": "literature", "lists": [
            {"id": l["id"], "title": l.get("title") or "", "prompt": l.get("prompt", ""), "project": next((s for s in index if l["id"] in index[s]["lists"]), None),
             "new": in_range(l.get("created"), start, end),
             "papers": [{k: x.get(k) for k in ("title", "authors", "year", "venue", "id", "why", "tag")}
                        for x in (l.get("papers") or [])[:3]]} for l in used]})
    if audience == "me":
        desk = [{"task": i["task"], "kind": i["kind"], "text": i["text"]} for i in state.get("inbox", [])]
        if desk:
            slides.append({"type": "desk", "items": desk})
        if decisions:
            slides.append({"type": "decisions", "items": [
                {"time": d["time"], "task": d["task"], "question": d.get("question", ""), "choice": d.get("choice", "")} for d in decisions]})
    systems_used = []                                    # one methods slide for every system the range's results used
    for c in cards:
        slug = (rows.get(c["task"]) or {}).get("system")
        if slug and slug not in [m["system"] for m in systems_used]:
            systems_used.append(method_line(c["task"], rows))
    if systems_used:
        slides.insert(len(slides) - sum(1 for x in slides if x["type"] in ("desk", "decisions")),
                      {"type": "methods", "systems": systems_used})
    deck = {"id": "{}-{}-{}".format(kind, end, audience) if kind == "daily" else "{}-{}-{}-{}".format(kind, start, end, audience),
            "kind": kind, "audience": audience, "from": start, "to": end, "empty": not active,
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "narrative_status": "pending" if cards else "none", "slides": slides}
    merge_narrative(deck)
    finish(deck)
    save(deck)
    return deck


def finish(deck):
    """What depends on the narrative and on the lab's shared files: glossary, title figure, references."""
    attach_glossary(deck)
    pick_hero(deck)
    citations(deck)


def save(deck):
    os.makedirs(DECKS, exist_ok=True)
    path = os.path.join(DECKS, deck["id"] + ".json")
    with open(path + ".tmp", "w") as f:
        json.dump(deck, f, indent=1, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def merge_narrative(deck):
    """Fold <id>.narrative.json (the deck writer's text) into the deck's narrative fields. Its shape:
    {"summary": str, "projects": {slug: {"why", "field", "learned": str, "highlights": [task ids],
     "rows": {task: str}, "results": {task: {"headline", "key": {"value", "label"}, "answers", "published"}}}},
     "glossary": {term: definition}}"""
    text = board.load(os.path.join(DECKS, deck["id"] + ".narrative.json"), None)
    if not isinstance(text, dict):
        return False
    put = lambda field, value: field.update(narrative=value.strip()) if isinstance(value, str) and value.strip() else None
    projs = text.get("projects") or {}
    for s in deck["slides"]:
        p = projs.get(s.get("project")) or {}
        if s["type"] == "title":
            put(s["summary"], text.get("summary"))
        elif s["type"] == "question":
            put(s["why"], p.get("why"))
            put(s["field"], p.get("field"))
        elif s["type"] == "results":
            for r in s["rows"]:
                put(r["headline"], (p.get("rows") or {}).get(r["task"]))
        elif s["type"] == "result":
            r = (p.get("results") or {}).get(s["task"]) or {}
            for key in ("headline", "answers", "published"):
                put(s[key], r.get(key))
            k = r.get("key") if isinstance(r.get("key"), dict) else {}
            if isinstance(k.get("value"), str) and k["value"].strip():
                s["key"] = {"value": k["value"].strip(), "label": (k.get("label") or "").strip()}
            if isinstance(p.get("highlights"), list) and p["highlights"]:
                s["highlight"] = s["task"] in p["highlights"]
        elif s["type"] == "learned":
            put(s["text"], p.get("learned"))
    new = {k.strip(): v.strip() for k, v in (text.get("glossary") or {}).items()
           if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()}
    if new:                                              # the writer's new terms join the lab glossary; existing ones stay
        with board.editing(GLOSSARY, {"terms": {}}) as g:
            for k, v in new.items():
                g["terms"].setdefault(k, {"def": v, "added": time.strftime("%Y-%m-%d"), "deck": deck["id"]})
    deck["narrative_status"] = "written"
    return True


# ---------- glossary and title figure ----------

def deck_text(x):
    """Every string a reader sees in the deck (not urls or ids), for finding glossary terms."""
    if isinstance(x, dict):
        return " ".join(deck_text(v) for k, v in x.items() if k not in ("url", "id", "project", "task", "type", "written"))
    if isinstance(x, list):
        return " ".join(deck_text(v) for v in x)
    return x if isinstance(x, str) else ""


def attach_glossary(deck):
    """The lab glossary's terms that this deck uses, as deck["glossary"] and a closing glossary slide."""
    terms = board.load(GLOSSARY, {"terms": {}}).get("terms", {})
    text = deck_text([s for s in deck["slides"] if s["type"] != "glossary"])
    used = []
    for term, entry in terms.items():
        pattern = re.escape(term)
        if re.search(r"\w", term[:1]) and re.search(r"\w", term[-1:]):
            pattern = r"(?<!\w)" + pattern + r"(?!\w)"       # D3 in PBE-D3, but not s0 inside s0_sym, nor in a longer word
        if re.search(pattern, text):
            used.append({"term": term, "def": entry.get("def", "")})
    used.sort(key=lambda t: t["term"].lower())
    deck["glossary"] = used
    deck["slides"] = [s for s in deck["slides"] if s["type"] != "glossary"]
    if used:
        deck["slides"].append({"type": "glossary", "terms": used})


def pick_hero(deck):
    """The title slide's figure: the first highlighted result with a figure, in project order."""
    hero = next((s for s in deck["slides"] if s["type"] == "result" and s.get("highlight") and s.get("figure")), None)
    deck["slides"][0]["hero"] = {"url": hero["figure"]["url"], "caption": hero["figure"]["caption"], "task": hero["task"],
                                 "title": hero.get("title", "")} if hero else None


# ---------- citations ----------
# A report cites a paper as a DOI, a COD structure entry, or "Author Year". Each becomes one numbered
# reference with its full citation: from the library or a reading list when the paper is there, else
# from Crossref or COD (looked up by resolve(), never during a build). "Author Year" is matched to a
# known paper by first author and year, so a DOI and its "Author Year" become one reference.

def _surname(name):
    name = re.sub(r"\s+et al\.?$", "", name.strip())
    return name.split(" and ")[0].split()[-1].lower() if name else ""


LATEX = {r"\,c": "ç", r"\~o": "õ", r"\~a": "ã", r"\'e": "é", r"\'a": "á", r"\'i": "í", r"\'o": "ó", r'\"u': "ü", r'\"o': "ö",
         r'\"a': "ä", r"\`e": "è", r"\^o": "ô", r"\c{c}": "ç"}


def clean(text):
    r"""Titles and names as Crossref and COD send them: tags (<sub>), entities (&lt;) and TeX accents (\~o) removed."""
    import html
    text = html.unescape(html.unescape(str(text or "")))
    text = re.sub(r"<[^>]+>", "", text)
    for k, v in LATEX.items():
        text = text.replace(k, v)
    return " ".join(text.replace("{", "").replace("}", "").split())


def _record(p, source):
    """A paper record (library, reading list, Crossref, COD) as a citation."""
    authors = p.get("authors") or []
    if isinstance(authors, str):
        authors = [a.strip() for a in authors.strip("[]").replace("'", "").split(",") if a.strip()]
    authors = [clean(a) for a in authors if clean(a)]
    p = dict(p, title=clean(p.get("title")), venue=clean(p.get("venue")))
    names = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
    doi = p.get("id") if p.get("id") and not str(p.get("id")).startswith("arXiv:") else p.get("doi")
    return {"text": "{}{}. {}{}.".format(names, " ({})".format(p["year"]) if p.get("year") else "", p.get("title") or "",
                                         ". " + p["venue"] if p.get("venue") else ""),
            "doi": doi, "url": "https://doi.org/" + doi if doi else None, "first": _surname(authors[0]) if authors else "",
            "surnames": [_surname(a) for a in authors],      # reports often cite a paper by its second or third author
            "year": str(p.get("year") or ""), "source": source, "resolved": True}


def known_papers():
    """Every paper the lab has details for: Hartree's lists, the library, and earlier lookups."""
    out = {}
    for l in glob.glob(os.path.join(HERE, "hub", "literature", "L[0-9][0-9][0-9]-*", "list.json")):
        for p in board.load(l, {}).get("papers") or []:
            if p.get("id"):
                out["doi:" + p["id"].lower()] = _record(p, "reading list")
    for p in board.load(os.path.join(HERE, "hub", "library", "library.json"), {"papers": {}})["papers"].values():
        if p.get("id"):
            out["doi:" + p["id"].lower()] = _record(p, "library")
    out.update(board.load(REFS, {}))
    return out


def lookup(ref):
    """One reference looked up online, or None (offline, or the service is down: tried again next time)."""
    try:
        if ref.startswith("doi:"):
            w = json.load(urlopen("https://api.crossref.org/works/" + quote(ref[4:]), timeout=20))["message"]
            return _record({"id": ref[4:], "title": (w.get("title") or [""])[0],
                            "year": ((w.get("issued") or {}).get("date-parts") or [[None]])[0][0],
                            "venue": (w.get("container-title") or [""])[0],
                            "authors": ["{} {}".format(a.get("given", ""), a.get("family", "")).strip() for a in w.get("author") or []]},
                           "Crossref")
        if ref.startswith("COD "):
            import cod                             # the main COD site, or its mirror when it's down
            cif = cod.fetch("{}.cif".format(ref[4:]), timeout=20)[0].decode("utf-8", "replace")
            def field(k):                          # one-line values, or ;-delimited blocks on the lines after
                m = re.search(r"^" + k + r"[ \t]+'?([^'\n]+)'?[ \t]*$", cif, re.M)
                if m and m.group(1).strip() not in (";", "?", "."):
                    return m.group(1).strip()
                m = re.search(r"^" + k + r"\s*\n;\s*(.*?)\n;", cif, re.M | re.S)
                return " ".join(m.group(1).split()) if m else ""
            names = re.findall(r"^\s*'([^']+, [^']+)'\s*$", cif.split("_publ_author_name", 1)[-1].split("_publ", 1)[0], re.M)
            rec = _record({"doi": field("_journal_paper_doi") or None, "title": field("_publ_section_title"),
                           "year": field("_journal_year"), "venue": field("_journal_name_full"),
                           "authors": [" ".join(reversed(a.split(", "))) for a in names]}, "COD")
            rec["text"] += " Structure: COD {}.".format(ref[4:])
            return rec
    except Exception:
        return None
    return None


def citations(deck, network=False):
    """Number the deck's references in order of first use; result slides get their numbers in "cites"."""
    known = known_papers()
    order = list(dict.fromkeys(r for s in deck["slides"] if s["type"] == "result" for r in s.get("refs", [])))
    if network:
        for ref in order:
            key = ref.lower() if ref.startswith("doi:") else ref
            if key in known or not ref.startswith(("doi:", "COD ")):
                continue
            rec = lookup(ref)
            if rec:
                known[key] = rec
                with board.editing(REFS, {}) as cache:
                    cache[key] = rec
    refs, by_ident = [], {}

    def number(ref):
        key = ref.lower() if ref.startswith("doi:") else ref
        rec = known.get(key)
        if not rec and not ref.startswith(("doi:", "COD ")):          # "Wemple 1970": find the paper by author and year
            m = re.match(r"(.+?),?\s+((?:19|20)\d{2})$", ref)
            if m:
                who = _surname(m.group(1))
                rec = next((r for r in known.values() if r.get("year") == m.group(2) and r.get("first") == who), None) or \
                    next((r for r in known.values() if r.get("year") == m.group(2) and who in (r.get("surnames") or [])), None)
        ident = ((rec or {}).get("doi") or "").lower() or (rec or {}).get("text") or key
        if ident not in by_ident:
            if rec:
                text, url = rec["text"], rec.get("url")
            elif ref.startswith("COD "):
                text, url = "Crystallography Open Database entry {}.".format(ref[4:]), "https://www.crystallography.net/cod/{}.html".format(ref[4:])
            elif ref.startswith("doi:"):
                text, url = "DOI {} (details not looked up yet).".format(ref[4:]), "https://doi.org/" + ref[4:]
            else:
                text, url = "{} (full details not on file).".format(ref), None
            refs.append({"n": len(refs) + 1, "text": text, "url": url, "keys": [], "resolved": bool(rec)})
            by_ident[ident] = refs[-1]
        entry = by_ident[ident]
        if ref not in entry["keys"]:
            entry["keys"].append(ref)
        return entry["n"]

    for s in deck["slides"]:
        if s["type"] == "result":
            s["cites"] = sorted(set(number(r) for r in s.get("refs", [])))
    deck["references"] = refs
    deck["slides"] = [s for s in deck["slides"] if s["type"] != "references"]
    if refs:                                             # after the projects, before reading lists, methods and the rest
        at = next((n for n, s in enumerate(deck["slides"]) if s["type"] in ("literature", "methods", "desk", "decisions", "glossary")),
                  len(deck["slides"]))
        deck["slides"].insert(at, {"type": "references", "refs": refs})


# ---------- the daily deck ----------

def daily():
    """Since the day the user last saw a daily deck (that day included, so nothing after their look is missed),
    so a Monday covers the weekend; at most the last 7 days."""
    today = datetime.date.today()
    seen = board.load(os.path.join(DECKS, "seen.json"), {}).get("daily")
    start = today - datetime.timedelta(days=6)
    if seen and seen != today.isoformat():
        start = max(start, datetime.date.fromisoformat(seen))
    elif seen == today.isoformat():                     # already looked today: keep today's range as it was
        prior = board.load(os.path.join(DECKS, "daily-{}-me.json".format(today.isoformat())), {})
        start = datetime.date.fromisoformat(prior.get("from") or today.isoformat())
    return build(start.isoformat(), today.isoformat(), "me", kind="daily")


def delete(deck_id):
    """A deck and its narrative. Today's daily deck rebuilds itself (it's the live daily view), without
    narrative: it's marked so the lab master doesn't write it again today."""
    if not re.fullmatch(r"(daily|meeting)-[0-9-]+-(me|group)", deck_id or ""):
        raise ValueError("No such deck.")
    gone = 0
    for path in (os.path.join(DECKS, deck_id + ".json"), os.path.join(DECKS, deck_id + ".narrative.json")):
        if os.path.isfile(path):
            os.remove(path)
            gone += 1
    if deck_id == "daily-{}-me".format(datetime.date.today().isoformat()):
        with board.editing(os.path.join(DECKS, "seen.json"), {}) as d:
            d["deleted"] = deck_id
    return gone


def prune(days=14):
    """Daily decks older than `days` go by themselves; meeting decks stay until the user deletes them."""
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    for path in glob.glob(os.path.join(DECKS, "daily-*-me.json")):
        day = os.path.basename(path)[6:16]
        if day < cutoff:
            delete(os.path.basename(path)[:-5])


def ensure_daily(max_age=300):
    """Today's daily deck, rebuilt when older than max_age seconds (cheap: local files only)."""
    path = os.path.join(DECKS, "daily-{}-me.json".format(datetime.date.today().isoformat()))
    if not os.path.isfile(path):
        prune()
    if os.path.isfile(path) and time.time() - os.path.getmtime(path) < max_age:
        return board.load(path, {})
    return daily()


def mark_seen():
    with board.editing(os.path.join(DECKS, "seen.json"), {}) as d:
        d["daily"] = datetime.date.today().isoformat()


def recent(n=12):
    """The newest decks, for the office's deck list."""
    out = []
    for path in glob.glob(os.path.join(DECKS, "*.json")):
        if path.endswith((".narrative.json", "seen.json", ".tmp")):
            continue
        d = board.load(path, {})
        if d.get("id"):
            out.append({k: d.get(k) for k in ("id", "kind", "audience", "from", "to", "generated", "narrative_status", "empty")})
    return sorted(out, key=lambda d: d["generated"] or "", reverse=True)[:n]


# ---------- command line ----------

def outline(deck):
    """The deck as plain text, for reviewing content without the viewer."""
    out = ["{} · {} · audience: {}".format(deck["slides"][0]["title"], deck["slides"][0]["range"], deck["audience"])]
    for n, s in enumerate(deck["slides"], 1):
        t = s["type"]
        if t == "title":
            out.append("{:2}. TITLE: projects {}; summary [narrative]; figure {}".format(
                n, ", ".join(s["projects"]) or "none", (s.get("hero") or {}).get("task", "none")))
        elif t == "divider":
            out.append("{:2}. DIVIDER: {}".format(n, s["title"]))
        elif t == "question":
            out.append("{:2}. QUESTION ({}): {} | now: {} | [narrative] why it matters; where it sits in the field".format(
                n, s["title"], s["goal"][:80], s["question"][:80]))
        elif t == "known":
            out.append("{:2}. KEY RESULTS SO FAR ({}): {} table rows from the project page".format(n, s["title"], len(s["table"]) - 2))
        elif t == "results":
            out.append("{:2}. RESULTS TABLE ({}): {}".format(n, s["title"], ", ".join(taskid.short(r["task"]) for r in s["rows"])))
        elif t == "result":
            if not s["highlight"]:
                continue
            out.append("{:2}. HIGHLIGHT {}: {} | key {} | cites {}".format(
                n, taskid.short(s["task"]), s["title"][:70], (s.get("key") or {}).get("value"), s.get("cites")))
        elif t == "learned":
            out.append("{:2}. WHAT WE LEARNED ({}): {} card points; synthesis [narrative]".format(n, s["title"], len(s["points"])))
        elif t == "next":
            out.append("{:2}. OPEN AND NEXT ({}): prepared {}; {} open questions, {} next steps".format(
                n, s["title"], ", ".join("{} ({})".format(taskid.short(x["task"]), x["status"]) for x in s["prepared"]) or "none",
                len(s["open"]), len(s["next"])))
        elif t == "references":
            out.append("{:2}. REFERENCES: {} ({} with full details)".format(n, len(s["refs"]), sum(1 for r in s["refs"] if r["resolved"])))
        elif t == "literature":
            out.append("{:2}. READING LISTS: {}".format(n, ", ".join(l["id"][:4] + (" (new)" if l["new"] else "") for l in s["lists"])))
        elif t == "desk":
            out.append("{:2}. WAITING ON YOU: {}".format(n, "; ".join(i["text"][:60] for i in s["items"])))
        elif t == "decisions":
            out.append("{:2}. DECISIONS YOU MADE: {}".format(n, len(s["items"])))
        elif t == "methods":
            out.append("{:2}. METHODS: {}".format(n, "; ".join("{} [{}]".format(m["system"], m["status"]) for m in s["systems"])))
        elif t == "glossary":
            out.append("{:2}. GLOSSARY: {} terms".format(n, len(s["terms"])))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    today = datetime.date.today()
    b.add_argument("--from", dest="start", default=(today - datetime.timedelta(days=6)).isoformat())
    b.add_argument("--to", dest="end", default=today.isoformat())
    b.add_argument("--audience", choices=("me", "group"), default="me")
    b.add_argument("--outline", action="store_true")
    sub.add_parser("daily").add_argument("--outline", action="store_true")
    sub.add_parser("merge").add_argument("id")
    sub.add_parser("resolve").add_argument("id")
    args = ap.parse_args()
    if args.cmd in ("merge", "resolve"):
        deck = board.load(os.path.join(DECKS, args.id + ".json"), None)
        if not deck:
            sys.exit("No deck " + args.id)
        if args.cmd == "merge":
            if not merge_narrative(deck):
                sys.exit("No readable {}.narrative.json".format(args.id))
            finish(deck)
            print("Merged the narrative into {}.".format(args.id))
        else:
            attach_glossary(deck)
            pick_hero(deck)
            citations(deck, network=True)
            refs = deck.get("references", [])
            print("{} references, {} with full details.".format(len(refs), sum(1 for r in refs if r["resolved"])))
        save(deck)
        return
    deck = daily() if args.cmd == "daily" else build(args.start, args.end, args.audience)
    print(outline(deck) if args.outline else deck["id"])


if __name__ == "__main__":
    main()
