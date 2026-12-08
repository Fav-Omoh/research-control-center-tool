#!/usr/bin/env python3
"""The lab's paper library: papers the user picks from Hartree's reading lists or adds by DOI or arXiv id,
their PDFs, and Hartree's note on each (the lab master's until 2026-12-06), tagged by project. One library for
the whole lab.

    python3 hub/library.py list [--project <slug>]      one line per paper (the lab master's view)
    python3 hub/library.py brief                         a shorter line per paper, newest first (Fock's prompt)
    python3 hub/library.py show <pid>                    one paper's record, with its PDF and note paths
    python3 hub/library.py add <doi|arXiv:id> [--project <slug>]
    python3 hub/library.py tag <pid> <slug>...           file a paper under projects (after creating one)
    python3 hub/library.py untag <pid> <slug>
    python3 hub/library.py noted <pid>                   mark the note written (hub/hartree note runs this)

hub/library/library.json holds the records; papers/<pid>.pdf the PDFs the user uploads; notes/<pid>.md Hartree's
notes, which the user, Fock and the lab master read. A pid is the DOI or arXiv id made safe for a file name.
"""
import argparse
import glob
import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
import site_config  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(HERE, "hub", "library")
INDEX = os.path.join(LIB, "library.json")
PAPERS = os.path.join(LIB, "papers")
NOTES = os.path.join(LIB, "notes")
MAX_PDF = 80 * 1024 * 1024
FIELDS = ("title", "authors", "year", "venue", "kind", "cited_by", "peer_reviewed", "preprint", "why", "tag")


def pid_of(paper_id):
    """10.1038/nnano.2014.166 -> 10.1038_nnano.2014.166; arXiv:1502.04899 -> arXiv-1502.04899."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", paper_id.replace("arXiv:", "arXiv-").replace("/", "_")).strip("_")


def load():
    return board.load(INDEX, {"papers": {}})["papers"]


def get(pid):
    p = load().get(pid)
    if not p:
        raise ValueError("No paper {} in the library.".format(pid))
    return p


def reading_lists():
    """Hartree's finished lists: id -> list.json."""
    out = {}
    for path in sorted(glob.glob(os.path.join(HERE, "hub", "literature", "L[0-9][0-9][0-9]-*", "list.json"))):
        l = board.load(path, {})
        if l.get("status") == "ready":
            out[l["id"]] = l
    return out


def _project_of_list(list_id):
    import projects
    return next((s for s, p in projects.load_index()["projects"].items() if list_id in p["lists"]), None)


def _store(rec, project=None, by=site_config.OWNER):
    with board.editing(INDEX, {"papers": {}}) as d:
        old = d["papers"].get(rec["pid"])
        if old:                                          # already in: just add what's new (list, project)
            for key in ("lists", "projects"):
                old[key] = sorted(set(old.get(key, [])) | set(rec.get(key, [])))
            return old
        rec.update({"projects": sorted(set(rec.get("projects", [])) | ({project} if project else set())),
                    "added": board.stamp(), "added_by": by, "pdf": None, "note": None, "note_status": "none"})
        d["papers"][rec["pid"]] = rec
        return rec


def add_from_list(list_id, paper_id):
    """A paper from one of Hartree's reading lists, with his metadata; filed under the list's project."""
    l = reading_lists().get(list_id)
    if not l:
        raise ValueError("No reading list {}.".format(list_id))
    p = next((x for x in l.get("papers", []) if x.get("id") == paper_id), None)
    if not p:
        raise ValueError("{} isn't in {}.".format(paper_id, list_id))
    rec = {k: p.get(k) for k in FIELDS}
    rec.update({"pid": pid_of(paper_id), "id": paper_id, "lists": [list_id]})
    project = _project_of_list(list_id)
    return _store(rec, project)


def add_by_id(text, project=None):
    """A paper by DOI, arXiv id or link, checked against Crossref or arXiv (hub/lit's lookup)."""
    loader = importlib.machinery.SourceFileLoader("lit", os.path.join(HERE, "hub", "lit"))
    lit = importlib.util.module_from_spec(importlib.util.spec_from_loader("lit", loader))
    loader.exec_module(lit)
    paper_id = lit.norm_id(text.strip())
    if not paper_id:
        raise ValueError("Not a DOI or arXiv id: {}".format(text.strip()[:80]))
    rec = lit.verify(paper_id)
    if not rec:
        raise ValueError("{} has no record of {}.".format("arXiv" if lit.is_arxiv(paper_id) else "Crossref", paper_id))
    out = {k: rec.get(k) for k in FIELDS}
    out.update({"pid": pid_of(rec["id"]), "id": rec["id"], "lists": []})
    return _store(out, project)


def remove(pid):
    with board.editing(INDEX, {"papers": {}}) as d:
        if not d["papers"].pop(pid, None):
            raise ValueError("No paper {} in the library.".format(pid))
    for path in (os.path.join(PAPERS, pid + ".pdf"), os.path.join(NOTES, pid + ".md")):
        if os.path.isfile(path):
            os.remove(path)


def tag(pid, slugs, on=True):
    with board.editing(INDEX, {"papers": {}}) as d:
        p = d["papers"].get(pid)
        if not p:
            raise ValueError("No paper {} in the library.".format(pid))
        tags = set(p.get("projects", []))
        p["projects"] = sorted(tags | set(slugs) if on else tags - set(slugs))
        return p


def attach_pdf(pid, data, by=site_config.OWNER, source=None, queue_note=True):
    """Save a PDF and, for one the user uploaded, queue the lab master's note. Hartree's open-access downloads
    (hub/lit pdf) keep their source and wait for the user's "Ask for his note" (notes cost lab master runs)."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("That file isn't a PDF.")
    if len(data) > MAX_PDF:
        raise ValueError("That PDF is over 80 MB.")
    get(pid)
    os.makedirs(PAPERS, exist_ok=True)
    path = os.path.join(PAPERS, pid + ".pdf")
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)
    with board.editing(INDEX, {"papers": {}}) as d:
        p = d["papers"][pid]
        p.update({"pdf": "hub/library/papers/{}.pdf".format(pid), "pdf_added": board.stamp(), "pdf_by": by,
                  "pdf_source": source})
        if queue_note:
            p["note_status"] = "queued"
        elif p.get("note_status") != "written":
            p["note_status"] = "none"
        return p


def noted(pid):
    path = os.path.join(NOTES, pid + ".md")
    if not os.path.isfile(path) or os.path.getsize(path) < 200:
        raise ValueError("No note at {}.".format(os.path.relpath(path, HERE)))
    with board.editing(INDEX, {"papers": {}}) as d:
        d["papers"][pid].update({"note": "hub/library/notes/{}.md".format(pid), "note_status": "written",
                                 "noted": board.stamp()})


def queued_notes():
    return sorted(pid for pid, p in load().items() if p.get("note_status") == "queued" and p.get("pdf"))


def cite(p):
    """A short reference line: First author et al. Year, Title, Venue, DOI."""
    authors = p.get("authors") or []
    if isinstance(authors, str):
        authors = [a.strip() for a in authors.strip("[]").replace("'", "").split(",") if a.strip()]
    first = authors[0].split()[-1] if authors else ""
    who = first + (" et al." if len(authors) > 1 else "")
    return "{} {}, {}{}, {}".format(who, p.get("year") or "", p.get("title") or "",
                                    ", " + p["venue"] if p.get("venue") else "", p.get("id") or "").strip(", ")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").add_argument("--project")
    sub.add_parser("brief")
    sub.add_parser("show").add_argument("pid")
    a = sub.add_parser("add"); a.add_argument("id"); a.add_argument("--project")
    t = sub.add_parser("tag"); t.add_argument("pid"); t.add_argument("slugs", nargs="+")
    u = sub.add_parser("untag"); u.add_argument("pid"); u.add_argument("slug")
    sub.add_parser("noted").add_argument("pid")
    args = ap.parse_args()
    try:
        if args.cmd == "list":
            papers = [p for p in load().values() if not args.project or args.project in p.get("projects", [])]
            for p in sorted(papers, key=lambda p: p.get("added", "")):
                print("- {} | {} | projects: {} | PDF: {} | note: {}".format(
                    p["pid"], cite(p)[:150], ", ".join(p.get("projects") or []) or "none",
                    p["pdf"] or "none", p["note"] or p.get("note_status", "none")))
            if not papers:
                print("(no papers{})".format(" for " + args.project if args.project else ""))
        elif args.cmd == "brief":
            papers = sorted(load().values(), key=lambda p: p.get("added", ""), reverse=True)
            for p in papers[:60]:
                print("- {} | {} | {} | {}".format(p["pid"], cite(p)[:110], ", ".join(p.get("projects") or []) or "no project",
                      "note" if p.get("note_status") == "written" else "PDF, no note yet" if p.get("pdf") else "no PDF"))
            if len(papers) > 60:
                print("({} older papers in hub/library/library.json)".format(len(papers) - 60))
            if not papers:
                print("(empty)")
        elif args.cmd == "show":
            print(json.dumps(get(args.pid), indent=1, ensure_ascii=False))
        elif args.cmd == "add":
            p = add_by_id(args.id, args.project)
            print("In the library: {} ({}).".format(p["pid"], cite(p)[:100]))
        elif args.cmd == "tag":
            p = tag(args.pid, args.slugs)
            print("{} is filed under {}.".format(args.pid, ", ".join(p["projects"])))
        elif args.cmd == "untag":
            tag(args.pid, [args.slug], on=False)
            print("Removed {} from {}.".format(args.slug, args.pid))
        elif args.cmd == "noted":
            noted(args.pid)
            print("Note recorded for {}.".format(args.pid))
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
