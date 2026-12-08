#!/usr/bin/env python3
"""The lab master's system prompt, built for each run from what its mode needs, and "Your last few runs", the short
note that replaced his diary (docs/lab-memory-design.md, Lab master's context). Plain code, no model.

  python3 hub/labprompt.py build <mode> [--task T###] [--tasks T### ...] [--project <slug>] [--deck <id>]
                                  [--paper <pid>] [--question <slug>] [--state <file>]
      modes: terminal, review, card, plan, question, discuss, discuss-project, deck, note
  python3 hub/labprompt.py record <log> <mode> [<subject>]   after a run: one line in hub/lab/runs.jsonl
  python3 hub/labprompt.py runs [n]                          the note (the last n runs, 6 by default)
  python3 hub/labprompt.py sizes                             each mode's prompt in characters

hub/labmaster calls build and record. A section of ROLE.md that SECTIONS doesn't name loads in every mode, so a new
section is never lost; the prompt says which sections a mode left out.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB = os.environ.get("RCC_LAB_DIR") or os.path.join(HERE, "hub", "lab")
RESULTS = os.environ.get("RCC_RESULTS_DIR") or os.path.join(HERE, "results")
RUNS = os.path.join(LAB, "runs.jsonl")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memory  # noqa: E402
import questions  # noqa: E402
import taskid  # noqa: E402
import site_config  # noqa: E402

MODES = ("terminal", "review", "card", "plan", "question", "discuss", "discuss-project", "deck", "note")
REVIEW = ("review", "card", "terminal")
PLAN = ("plan", "question", "terminal")
WORK = tuple(m for m in MODES if m not in ("deck", "note"))     # the modes that touch tasks
# ROLE.md "## " sections by the start of their title, and the modes that load them.
SECTIONS = {
    "Clusters": WORK,
    "Your tools": WORK,
    "Planning a request": PLAN + ("discuss-project",),
    "Choosing the code": PLAN + ("discuss-project",),
    "Questions from Fock": ("question", "terminal"),
    "Reviewing": REVIEW + ("discuss",),
    "Systems and convergence": REVIEW + PLAN + ("discuss",),
    "Project maps": REVIEW + PLAN + ("discuss-project",),
    "The paper library": PLAN + ("discuss-project", "note"),
    "Starting a project": PLAN + ("discuss-project",),
    "Literature": PLAN + ("discuss-project",),
    "Teach-back": REVIEW + ("discuss",),
}
# The other layers, and the modes that load them (the design's loading table).
LAYERS = {
    "standards": REVIEW + PLAN + ("discuss",),
    "items": REVIEW + PLAN + ("discuss", "discuss-project"),        # discuss modes: only their task's or project's
    "milestones": WORK,
    "library": PLAN + ("discuss-project", "note"),
    "projects": WORK,
    "suggestions": PLAN + ("discuss-project",),
    "runs": REVIEW + PLAN,
}
TASK_ID = taskid.TASK_ID
ITEM_ID = re.compile(r"\bI\d{3,}\b")


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def run(*args):
    """A hub helper's output (python3 hub/<script> ...); a failing helper leaves its section empty, not the run."""
    try:
        return subprocess.run([sys.executable] + list(args), cwd=HERE, capture_output=True, text=True,
                              timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------- the role, by mode ----------

def role_sections(text):
    """[(title, text)]: the part before the first "## " heading has the title ""."""
    parts, title, lines = [], "", []
    for line in text.splitlines(keepends=True):
        if line.startswith("## "):
            parts.append((title, "".join(lines)))
            title, lines = line[3:].strip(), []
        lines.append(line)
    parts.append((title, "".join(lines)))
    return parts


def wanted(title, mode):
    for start, modes in SECTIONS.items():
        if title.startswith(start):
            return mode in modes
    return True


def role(mode):
    kept, left = [], []
    for title, text in role_sections(read(os.path.join(LAB, "ROLE.md"))):
        (kept if wanted(title, mode) else left).append((title, text))
    return "".join(t for _, t in kept), [t for t, _ in left]


# ---------- projects and tasks ----------

def task_dir(task):
    m = TASK_ID.search(task or "")
    hits = sorted(glob.glob(os.path.join(RESULTS, m.group(0) + "-*"))) if m else []
    return hits[0] if hits else None


def task_project(task):
    d = task_dir(task)
    if not d:
        return None
    try:
        with open(os.path.join(d, ".rcc", "task.json")) as f:
            return json.load(f).get("project") or None
    except (OSError, ValueError):
        return None


def approved_checks(tasks):
    """For each task from a question note: the checks the user approved there that are its own or still open (the note's
    Approved checks). A review then shows each one done or files it (2026-12-07: PRA004's held-out test was
    approved in the note, never reached a brief, and no review caught it)."""
    out = []
    for task in tasks:
        d = task_dir(task)
        try:
            with open(os.path.join(d, ".rcc", "task.json")) as f:
                slug = json.load(f).get("question")
        except (OSError, TypeError, ValueError):
            continue
        sid = taskid.short(os.path.basename(d))
        lines = ["- [{}] {}".format(tag, text) for tag, text in
                 questions.checks_in(read(os.path.join(LAB, "questions", "{}.md".format(slug))) if slug else "")
                 if tag.lower() == "open" or sid in TASK_ID.findall(tag)]
        if lines:
            out.append("{} (hub/lab/questions/{}.md):\n{}".format(sid, slug, "\n".join(lines)))
    return "\n\n".join(out)


def project_tasks(slug):
    out = []
    for path in glob.glob(os.path.join(RESULTS, "T*", ".rcc", "task.json")):
        try:
            with open(path) as f:
                if json.load(f).get("project") == slug:
                    out.append(TASK_ID.search(path).group(0))
        except (OSError, ValueError, AttributeError):
            continue
    return sorted(out)


def deck_projects(deck):
    try:
        with open(os.path.join(LAB, "decks", deck + ".json")) as f:
            slides = json.load(f).get("slides") or []
    except (OSError, ValueError):
        return []
    return sorted({s["project"] for s in slides if isinstance(s, dict) and s.get("project")})


def paper_projects(pid):
    try:
        return list(json.loads(run("hub/library.py", "show", pid)).get("projects") or [])
    except ValueError:
        return []


def question_project(slug):
    meta, _ = memory.split(read(os.path.join(LAB, "questions", slug + ".md")))
    return meta.get("project") or None


def projects_for(mode, a):
    """The projects this run is about (their pages and memory go in the prompt)."""
    if mode == "discuss-project":
        found = [a.project]
    elif mode in ("card", "discuss"):
        found = [task_project(a.task)]
    elif mode == "review":
        found = [task_project(t) for t in a.tasks]
    elif mode == "deck":
        found = deck_projects(a.deck)
    elif mode == "note":
        found = paper_projects(a.paper)
    elif mode == "question":
        found = [question_project(a.question)]
    else:
        found = [a.project]
    seen = []
    for p in found:
        if p and memory.SLUG.match(p) and p not in seen and os.path.isfile(os.path.join(LAB, "projects", p + ".md")):
            seen.append(p)
    return seen


def only_lines(text, ids):
    """The lines of a list that name one of these tasks."""
    keep = [l for l in text.splitlines() if set(TASK_ID.findall(l)) & set(ids)]
    return "\n".join(keep) + "\n" if keep else "None.\n"


# ---------- the memory and the last runs ----------

def memory_index(projects):
    facts = [f for f in memory.select("all", "all") if not f.get("project") or f["project"] in projects]
    head = ("Facts the lab keeps (hub/lab/memory/facts/<name>.md; read one when it bears on your work): lab-wide, and "
            "{}.\n\n".format("this run's projects (" + ", ".join(projects) + ")" if projects else "no project's"))
    return head + (memory.index_lines(facts, with_tags=True) or "No facts yet.\n")


def runs_note(n=6):
    rows = []
    for line in read(RUNS).splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    if not rows:
        return "No runs recorded yet.\n"
    return "".join(describe(r) + "\n" for r in rows[-n:])


def describe(r):
    end = "" if r.get("end") in ("success", None) else ", stopped: " + r["end"]
    head = "- {} {}{} ({} turns{})".format(r["at"][:16].replace("T", " "), r["mode"],
                                          " " + r["subject"] if r.get("subject") else "", r.get("turns", "?"), end)
    bits = []
    if r.get("tasks"):
        bits.append("tasks " + ", ".join(r["tasks"][:8]))
    for key, label in (("items_added", "filed"), ("items_closed", "closed"), ("drafts", "drafted"),
                       ("pages", "proposed")):
        if r.get(key):
            bits.append(label + " " + ", ".join(r[key][:8]))
    if r.get("suggested"):
        bits.append("{} memory suggestion(s)".format(r["suggested"]))
    if r.get("wrote"):
        bits.append("wrote " + ", ".join(r["wrote"][:6]) + (" and {} more".format(len(r["wrote"]) - 6)
                                                           if len(r["wrote"]) > 6 else ""))
    said = " Said: " + r["said"] if r.get("said") else ""
    return head + (": " + "; ".join(bits) + "." if bits else ".") + said


def rel(path):
    path = path or ""
    return os.path.relpath(path, HERE) if path.startswith(HERE + os.sep) else path


def record(log, mode, subject=""):
    """Read one run's stream-json log and append what it did to runs.jsonl."""
    uses, results, final = [], {}, {}
    for line in read(log).splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "assistant":
            for b in e.get("message", {}).get("content", []) or []:
                if b.get("type") == "tool_use":
                    uses.append(b)
        elif e.get("type") == "user":
            for b in e.get("message", {}).get("content", []) or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    c = b.get("content")
                    results[b.get("tool_use_id")] = c if isinstance(c, str) else " ".join(
                        x.get("text", "") for x in c or [] if isinstance(x, dict))
        elif e.get("type") == "result":
            final = e
    tasks, added, closed, drafts, pages, wrote, suggested = set(), [], [], [], [], [], 0
    for b in uses:
        i = b.get("input") or {}
        cmd, path = i.get("command") or "", rel(i.get("file_path"))
        tasks |= set(TASK_ID.findall(cmd + " " + path))
        if b.get("name") == "Bash":
            if re.search(r"hub/rcc lab item add\b", cmd):
                added += [x for x in ITEM_ID.findall(results.get(b.get("id"), ""))[:1] if x not in added]
            for m in re.finditer(r"hub/rcc lab item done (I\d+)", cmd):
                closed.append(m.group(1))
            suggested += len(re.findall(r"hub/rcc lab memory suggest\b", cmd))
            pages += [m.group(1) for m in re.finditer(r"hub/rcc lab memory propose-page (\S+)", cmd)]
        elif b.get("name") in ("Write", "Edit") and path:
            m = re.match(r"hub/drafts/([^/]+)/", path)
            if m and m.group(1) != "pages":
                drafts.append(m.group(1))
            elif not path.startswith(("hub/drafts/pages/", "hub/lab/state/")):
                wrote.append(re.sub(r"^results/(" + taskid.ID + r")[^/]*/", r"\1/", path))
    said = " ".join((final.get("result") or "").split())
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "mode": mode, "subject": subject,
           "turns": final.get("num_turns"), "end": final.get("subtype") or "no result",
           "tasks": sorted(tasks), "items_added": added, "items_closed": sorted(set(closed)),
           "drafts": sorted(set(drafts)), "pages": sorted(set(pages)), "suggested": suggested,
           "wrote": sorted(set(wrote)), "said": said[:200] + ("..." if len(said) > 200 else ""),
           "log": rel(log)}
    with open(RUNS, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    try:
        memory.opened_from_log("labmaster", log)                # which facts he opened in full (for "archive?")
    except Exception as exc:
        print("memory use not recorded:", exc, file=sys.stderr)
    return row


# ---------- the prompt ----------

def build(mode, a):
    projects = projects_for(mode, a)
    role_text, left = role(mode)
    out = [read(os.path.join(HERE, "opus", "SKILL.md")).split("\n---\n", 1)[-1].lstrip("\n"), role_text,
           read(os.path.join(HERE, "cluster", "config", "roles", "writing.md"))]

    def part(title, text):
        out.append("\n# {}\n\n{}".format(title, text if text.endswith("\n") else text + "\n"))

    if not memory.seed_done() and os.path.isfile(os.path.join(LAB, "NOTEBOOK.md")):   # until the seed is decided
        part("Lab notebook (hub/lab/NOTEBOOK.md; its facts are moving into the lab's memory)",
             read(os.path.join(LAB, "NOTEBOOK.md")))
    if mode in LAYERS["standards"]:
        part("Lab standards (hub/lab/STANDARDS.md)", read(os.path.join(LAB, "STANDARDS.md")))
        part("Systems (hub/lab/systems/)", run("hub/systems.py", "list"))
    part("The lab's memory (hub/rcc lab memory)", memory_index(projects))
    for p in projects:
        part("Project {} (hub/lab/projects/{}.md)".format(p, p), read(os.path.join(LAB, "projects", p + ".md")))
    if mode in LAYERS["items"]:
        items, decisions = run("hub/board.py", "list"), run("hub/board.py", "decisions")
        scope = ""
        if mode in ("discuss", "discuss-project"):
            ids = TASK_ID.findall(a.task or "") if mode == "discuss" else (project_tasks(a.project) if a.project else [])
            items, decisions = only_lines(items, ids), only_lines(decisions, ids)
            scope = ", " + ("task " + ids[0] if mode == "discuss" and ids else "project " + (a.project or "")) + " only"
        part("Open items (hub/rcc lab item list{})".format(scope), items)
    if mode in ("review", "card"):
        checks = approved_checks(a.tasks or ([a.task] if a.task else []))
        if checks:
            part(f"Checks {site_config.OWNER} approved for these tasks (their question notes' Approved checks)", checks)
    if mode in LAYERS["milestones"]:
        part(f"Milestones {site_config.OWNER} shared with you (plan toward these)", run("hub/board.py", "milestones"))
    if mode in LAYERS["items"]:
        part(f"{site_config.OWNER}'s recent choices on desk cards" + scope, decisions)
    if mode in LAYERS["library"]:
        part("The paper library (hub/rcc lab library list; notes in hub/library/notes/)", run("hub/library.py", "list"))
    if mode in LAYERS["projects"]:
        part("Projects (hub/rcc lab project list)", run("hub/projects.py", "project", "list"))
    if mode in LAYERS["suggestions"]:
        part("Hartree's suggestions for the lab (not yet handled)", run("hub/projects.py", "lit", "suggestions"))
    if mode in LAYERS["runs"]:
        part("Your last few runs (hub/lab/runs.jsonl)", runs_note())
    this = ["Mode: {}.".format(mode)]
    if left:
        this.append("Left out of your role for this mode: {} (the whole role: hub/lab/ROLE.md).".format(
            ", ".join(left)))
    if a.state:
        this.append("Your protocol state file for this run: {} (new each run; the hub removes it when the run ends)."
                    .format(rel(a.state)))
    part("This run", "\n".join(this))
    return site_config.render("".join(out))                        # {{OWNER}}, {{CLUSTERS}}, lab notes: site.env


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    p.add_argument("mode", choices=MODES)
    for opt in ("--task", "--project", "--deck", "--paper", "--question", "--state"):
        p.add_argument(opt, default="")
    p.add_argument("--tasks", nargs="*", default=[])
    p = sub.add_parser("record")
    p.add_argument("log")
    p.add_argument("mode")
    p.add_argument("subject", nargs="?", default="")
    sub.add_parser("runs").add_argument("n", nargs="?", type=int, default=6)
    sub.add_parser("sizes")
    a = ap.parse_args()
    if a.cmd == "build":
        sys.stdout.write(build(a.mode, a))
    elif a.cmd == "record":
        record(a.log, a.mode, a.subject)
    elif a.cmd == "runs":
        sys.stdout.write(runs_note(a.n))
    elif a.cmd == "sizes":
        blank = argparse.Namespace(task="", tasks=[], project="", deck="", paper="", question="", state="")
        for mode in MODES:
            print("{:16} {:7d}".format(mode, len(build(mode, blank))))


if __name__ == "__main__":
    main()
