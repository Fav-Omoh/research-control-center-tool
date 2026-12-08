#!/usr/bin/env python3
"""Projects and literature proposals, kept in hub/lab/.

Projects group tasks (T0xx) and reading lists (L0xx). The lab master keeps each project's page,
hub/lab/projects/<slug>.md, and uses these commands through hub/rcc:
    hub/rcc lab project list | show <slug> | new <slug> "<title>" "<goal>" --code <CODE> | link <slug> BTO016 L004 ... | status <slug> active|paused
    hub/rcc lab project code <slug> <CODE>         the user changes a project's code (only before its first task)|done
    hub/rcc lab lit propose --project <slug> [--task BTO016] "<search request>" "<why the project needs it>"
    hub/rcc lab lit suggestions | lit handled <L004> <n> ["note"]
Proposals become cards on the user's desk; nothing is searched until the user sends it to Hartree.
"""
import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402  (shares its lock, stamps and task resolution)
import taskid  # noqa: E402  (each project's code names its tasks: BTO001, BTO002, ...)
import site_config  # noqa: E402

HERE = board.HERE
DIR = os.path.join(board.LAB, "projects")
INDEX = os.path.join(DIR, "index.json")
PROPOSALS = os.path.join(board.LAB, "lit-proposals.json")
LIT = os.environ.get("RCC_LIT_DIR") or os.path.join(HERE, "hub", "literature")   # override for a test hub
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
LIST_ID = re.compile(r"\bL\d{3}\b")
PAGE = """# {title}

## Goal
{goal}

## Status
Started {date}.

## Current question
(one line)

## Key results
(none yet)

## Decisions
(each with its reason)

## Open questions

## Related
(other projects and lab-wide lessons this one uses, one line each: - <slug>: <why>)

## Next
"""


# ---------- projects ----------

def load_index():
    return board.load(INDEX, {"projects": {}})


def page_path(slug):
    return os.path.join(DIR, slug + ".md")


def code_taken(idx, code, slug=None):
    return any(p.get("code") == code for s, p in idx["projects"].items() if s != slug)


def new_project(slug, title, goal, code):
    """code: the project's task prefix (2 to 5 capital letters), suggested by the lab master; the user can change it until
    the project's first task exists (set_code)."""
    if not SLUG.match(slug or ""):
        raise ValueError("Slugs are lowercase words joined by dashes, like dopant-site-energies.")
    code = taskid.check_code(code)
    with board.editing(INDEX, {"projects": {}}) as idx:
        if slug in idx["projects"]:
            raise ValueError("Project {} already exists.".format(slug))
        if code_taken(idx, code):
            raise ValueError("Another project already uses the code {}.".format(code))
        idx["projects"][slug] = {"title": board.clean(title, 120), "goal": board.clean(goal, 400), "status": "active",
                                 "code": code, "created": board.stamp(), "tasks": [], "lists": []}
    if not os.path.isfile(page_path(slug)):
        with open(page_path(slug), "w") as f:
            f.write(PAGE.format(title=title, goal=goal, date=board.stamp()[:10]))
    return slug


def full_list(ref):
    m = LIST_ID.search(ref or "")
    hits = glob.glob(os.path.join(LIT, m.group(0) + "-*")) if m else []
    if not hits:
        raise ValueError("No reading list {!r}.".format(ref))
    return os.path.basename(hits[0])


def link(slug, refs):
    """Put tasks (BTO016) and reading lists (L004) in a project; each belongs to one project only."""
    done = []
    with board.editing(INDEX, {"projects": {}}) as idx:
        if slug not in idx["projects"]:
            raise ValueError("No project {} (hub/rcc lab project list).".format(slug))
        for ref in refs:
            key, full = ("lists", full_list(ref)) if LIST_ID.search(ref) else ("tasks", board.resolve_task(ref)[0])
            for p in idx["projects"].values():
                if full in p[key]:
                    p[key].remove(full)
            idx["projects"][slug][key].append(full)
            done.append(full)
        p = idx["projects"][slug]
        if p.get("status") == "done" and any(not LIST_ID.search(r) for r in refs):   # new work reopens a finished project
            p["status"] = "active"
            p.setdefault("reopened", []).append(board.stamp())
            print("Project {} was done; reopened for its new task.".format(slug))
    return done


def set_code(slug, code):
    """The user changes a project's code; only before its first task, so task names never mix two codes."""
    code = taskid.check_code(code)
    with board.editing(INDEX, {"projects": {}}) as idx:
        p = idx["projects"].get(slug)
        if not p:
            raise ValueError("No project {}.".format(slug))
        if p.get("tasks"):
            raise ValueError("{} has tasks already ({}), so its code stays {}.".format(slug, taskid.short(p["tasks"][0]), p.get("code")))
        if code_taken(idx, code, slug):
            raise ValueError("Another project already uses the code {}.".format(code))
        p["code"] = code
    return code


def code_of(slug):
    """The code a new task in this project is named with; LAB for no project."""
    if not slug:
        return taskid.LAB
    p = load_index()["projects"].get(slug)
    if not p:
        raise ValueError("No project {} (hub/rcc lab project list).".format(slug))
    if not p.get("code"):
        raise ValueError("Project {} has no code yet: hub/rcc lab project code {} <CODE>.".format(slug, slug))
    return p["code"]


def set_status(slug, status):
    if status not in ("active", "paused", "done"):
        raise ValueError("Status is active, paused or done.")
    with board.editing(INDEX, {"projects": {}}) as idx:
        if slug not in idx["projects"]:
            raise ValueError("No project {}.".format(slug))
        idx["projects"][slug]["status"] = status


def project_of(ref):
    for slug, p in load_index()["projects"].items():
        if ref in p["tasks"] or ref in p["lists"]:
            return slug
    return None


def sections(text):
    """Markdown '## Heading' -> body text, for the few fields the office shows."""
    out, head = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            head = line[3:].strip().lower()
            out[head] = []
        elif head:
            out[head].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


# ---------- project maps (hub/lab/projects/<slug>.map.json, drawn as a metro map) ----------

STATION_STATUS = ("answered", "current", "open", "next")


def map_path(slug):
    return os.path.join(DIR, slug + ".map.json")


def check_map(slug, data=None):
    """Problems with a project's map, as short lines (empty when it's fine)."""
    if data is None:
        try:
            with open(map_path(slug)) as f:
                data = json.load(f)
        except OSError:
            return ["No map file {}.".format(os.path.relpath(map_path(slug), HERE))]
        except ValueError as exc:
            return ["Not valid JSON: {}".format(exc)]
    errs = []
    phases = [p.get("id") for p in data.get("phases") or []]
    lines = [l.get("id") for l in data.get("lines") or []]
    tasks = set(load_index()["projects"].get(slug, {}).get("tasks", []))
    if not phases:
        errs.append("phases is empty.")
    if not lines:
        errs.append("lines is empty.")
    for l in data.get("lines") or []:
        if not (l.get("id") and l.get("material") and l.get("element")):
            errs.append("Line {!r} needs id, material and element (the atom whose colour the line takes).".format(l.get("id")))
    ids = set()
    for st in data.get("stations") or []:
        sid = st.get("id")
        if not sid or sid in ids:
            errs.append("Station ids must be unique and present ({!r}).".format(sid))
        ids.add(sid)
        if st.get("phase") not in phases:
            errs.append("Station {} has phase {!r}, not one of {}.".format(sid, st.get("phase"), phases))
        if not st.get("lines") or any(x not in lines for x in st["lines"]):
            errs.append("Station {} needs lines from {}.".format(sid, lines))
        if st.get("status") not in STATION_STATUS:
            errs.append("Station {} status must be one of {}.".format(sid, ", ".join(STATION_STATUS)))
        if not st.get("question"):
            errs.append("Station {} needs a question.".format(sid))
        for t in st.get("tasks") or []:
            if t not in tasks:
                errs.append("Station {} lists {}, which isn't in this project (hub/rcc lab project link).".format(sid, t))
        for c in st.get("compare") or []:
            if not os.path.isfile(os.path.join(HERE, "results", c.get("task") or "", c.get("file") or "")):
                errs.append("Station {} compares results/{}/{}, which isn't on this Mac (structures go in analysis/*.vasp).".format(sid, c.get("task"), c.get("file")))
        for d in st.get("decisions") or []:
            if not d.get("choice"):
                errs.append("A decision on station {} needs a choice (and a why).".format(sid))
    if sum(1 for st in data.get("stations") or [] if st.get("status") == "current") > 1:
        errs.append("Only one station can be current (you are here).")
    if len(data.get("tiles") or []) > 6:
        errs.append("At most 6 tiles.")
    for t in data.get("tiles") or []:
        if t.get("station") and t["station"] not in ids:
            errs.append("Tile {!r} points to unknown station {!r}.".format(t.get("label"), t["station"]))
    return errs


# ---------- literature proposals (lab master -> the user -> Hartree) and suggestions (Hartree -> lab master) ----------

def propose(project, request, why, task=""):
    if project not in load_index()["projects"]:
        raise ValueError("No project {} (hub/rcc lab project list).".format(project))
    full = board.resolve_task(task)[0] if (task or "").strip() else None
    with board.editing(PROPOSALS, {"proposals": []}) as d:
        row = {"id": board.next_id(d, d["proposals"], "P"), "created": board.stamp(), "project": project, "task": full,
               "request": board.clean(request, 800), "why": board.clean(why, 300), "status": "proposed"}
        d["proposals"].append(row)
        return row


def load_proposals():
    return board.load(PROPOSALS, {"proposals": []})["proposals"]


def set_proposal(pid, status, **extra):
    with board.editing(PROPOSALS, {"proposals": []}) as d:
        for p in d["proposals"]:
            if p["id"] == pid:
                if p["status"] != "proposed":
                    raise ValueError("{} is already {}.".format(pid, p["status"]))
                p.update(extra, status=status, closed=board.stamp())
                return p
    raise ValueError("No proposal {}.".format(pid))


def attach_list(pid, list_id):
    with board.editing(PROPOSALS, {"proposals": []}) as d:
        for p in d["proposals"]:
            if p["id"] == pid:
                p["list"] = list_id


def context_line(slug):
    """One paragraph telling Hartree which project a search serves."""
    p = load_index()["projects"].get(slug)
    if not p:
        return ""
    q = sections(open(page_path(slug)).read()).get("current question", "") if os.path.isfile(page_path(slug)) else ""
    return ("This search is for the lab's project \"{}\": {}{}{} If a paper offers a method, benchmark or value this "
            "project could use, add it for the lab master with hub/lit suggest (one line each, at most 3).").format(
        p["title"], p["goal"], " Current question: {}.".format(q.splitlines()[0].rstrip(".")) if q.strip() and not q.startswith("(") else "",
        " The project's work so far is finished; this search may open a new direction for it." if p.get("status") == "done" else "")


def suggestions(include_handled=False):
    """Hartree's suggestions for the lab, from each reading list (list.json "suggestions")."""
    rows = []
    for path in sorted(glob.glob(os.path.join(LIT, "L[0-9][0-9][0-9]-*", "list.json"))):
        data = board.load(path, {})
        for n, s in enumerate(data.get("suggestions") or [], 1):
            if include_handled or not s.get("handled"):
                rows.append({"list": data.get("id"), "n": n, "text": s.get("text", ""), "time": s.get("time"),
                             "project": project_of(data.get("id")), "handled": s.get("handled")})
    return rows


def handle_suggestion(ref, n, note=""):
    path = os.path.join(LIT, full_list(ref), "list.json")
    with board.editing(path, {}) as data:
        items = data.get("suggestions") or []
        if not 1 <= n <= len(items):
            raise ValueError("{} has no suggestion {}.".format(ref, n))
        items[n - 1]["handled"] = note or "seen by the lab master"


# ---------- command line (hub/rcc lab project|lit ...) ----------

def main():
    parser = argparse.ArgumentParser(prog="hub/rcc lab", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="area", required=True)
    pr = sub.add_parser("project").add_subparsers(dest="cmd", required=True)
    pr.add_parser("list")
    x = pr.add_parser("show"); x.add_argument("slug")
    x = pr.add_parser("new"); x.add_argument("slug"); x.add_argument("title"); x.add_argument("goal")
    x.add_argument("--code", required=True, help="the project's task prefix, 2 to 5 capital letters (BTO)")
    x = pr.add_parser("code"); x.add_argument("slug"); x.add_argument("code")
    x = pr.add_parser("link"); x.add_argument("slug"); x.add_argument("refs", nargs="+")
    x = pr.add_parser("status"); x.add_argument("slug"); x.add_argument("status")
    x = pr.add_parser("map-check"); x.add_argument("slug")
    lt = sub.add_parser("lit").add_subparsers(dest="cmd", required=True)
    x = lt.add_parser("propose"); x.add_argument("--project", required=True); x.add_argument("--task", default="")
    x.add_argument("request"); x.add_argument("why")
    lt.add_parser("suggestions")
    x = lt.add_parser("handled"); x.add_argument("list"); x.add_argument("n", type=int); x.add_argument("note", nargs="?", default="")
    x = lt.add_parser("attach"); x.add_argument("proposal"); x.add_argument("list")      # used by hub/hartree
    x = lt.add_parser("context"); x.add_argument("slug")                                 # used by hub/hartree
    args = parser.parse_args()
    try:
        if args.area == "project":
            idx = load_index()["projects"]
            if args.cmd == "list":
                for slug, p in idx.items():
                    q = sections(open(page_path(slug)).read()).get("current question", "") if os.path.isfile(page_path(slug)) else ""
                    print("{} ({}) [{}] {} · {} tasks, {} lists · now: {}".format(slug, p.get("code", "no code"), p["status"], p["title"], len(p["tasks"]),
                                                                          len(p["lists"]), q.splitlines()[0] if q else "-"))
                if not idx:
                    print("No projects yet.")
            elif args.cmd == "show":
                print(open(page_path(args.slug)).read() if os.path.isfile(page_path(args.slug)) else "No page for " + args.slug)
                p = idx.get(args.slug, {})
                print("\nTasks: {}\nLists: {}".format(", ".join(p.get("tasks", [])) or "-", ", ".join(p.get("lists", [])) or "-"))
            elif args.cmd == "new":
                new_project(args.slug, args.title, args.goal, args.code)
                print("Created {} (code {}); its page is {}.".format(args.slug, args.code.upper(), os.path.relpath(page_path(args.slug), HERE)))
            elif args.cmd == "code":
                print("{}'s tasks will be named {}001, {}002, ...".format(args.slug, *[set_code(args.slug, args.code)] * 2))
            elif args.cmd == "map-check":
                errs = check_map(args.slug)
                print("Map OK." if not errs else "Map problems:\n- " + "\n- ".join(errs))
                if errs:
                    sys.exit(1)
            elif args.cmd == "link":
                print("Linked to {}: {}".format(args.slug, ", ".join(link(args.slug, args.refs))))
            else:
                set_status(args.slug, args.status)
                print("{} is {}.".format(args.slug, args.status))
        elif args.area == "lit":
            if args.cmd == "propose":
                p = propose(args.project, args.request, args.why, args.task)
                print("Proposed {}; it's on {owner}'s desk to send to Hartree, edit or skip.".format(p["id"], owner=site_config.OWNER))
            elif args.cmd == "suggestions":
                rows = suggestions()
                for s in rows:
                    print("{} #{} [{}] {}".format(s["list"][:4], s["n"], s["project"] or "unfiled", s["text"]))
                if not rows:
                    print("No new suggestions from Hartree.")
            elif args.cmd == "attach":
                attach_list(args.proposal, args.list)
            elif args.cmd == "context":
                print(context_line(args.slug))
            else:
                handle_suggestion(args.list, args.n, args.note)
                print("Marked {} #{} handled.".format(args.list, args.n))
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
