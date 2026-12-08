#!/usr/bin/env python3
"""Build clean Jupyter notebooks from the lab's results.

    python3 hub/notebooks.py            # fetch changed tasks, rebuild their notebooks and the lab notebook

- notebooks/tasks/<task>.ipynb: one per task (question, headline, results, figures, method,
  review, caveats, and the full reports folded away at the end).
- notebooks/lab-notebook.ipynb: a dated log of all tasks with a key-results table.
- notebooks/lab-standards.ipynb: hub/lab/STANDARDS.md and every system page, for the office's
  "Lab standards" link.
- notebooks/html/: the same notebooks as web pages, for the office's "open" links.

Content comes from each step's SUMMARY-<role>.json (written by researchers), with a fallback to
the report's Summary section for older steps. Figures are embedded, so notebooks read offline.
POTCARs are never fetched: the rsync filter includes only the files listed below (bulk outputs never; the
viewer's exports from rcc-structure are small by construction).
"""
import base64
import glob
import hashlib
import shutil
import json
import os
import re
import subprocess
import sys
import time

import site_config
import taskid  # noqa: E402  task names: <CODE><NNN>-<slug>

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(HERE, "results")
NB = os.path.join(HERE, "notebooks")
CLUSTERS = site_config.CLUSTERS                    # each cluster's kit folder, from site.env
# Each floor's researcher team, by the cluster's place in site.env (the same teams as ui/office.js).
TEAMS = [["Kohn", "Sham", "Perdew", "Burke", "Ernzerhof", "Becke", "Hohenberg", "Blöchl"],
         ["Kresse", "Hafner", "Vanderbilt", "Payne", "Car", "Parrinello", "Hedin", "Furthmüller"],
         ["Slater", "Wigner", "Seitz", "Bloch", "Mott", "Hubbard", "Anderson", "Pople"]]
NAMES = {c: TEAMS[n % len(TEAMS)] for n, c in enumerate(CLUSTERS)}
JUPYTER = next((p for p in [os.environ.get("RCC_JUPYTER") or ""] + [os.path.expanduser("~/{}/bin/jupyter".format(d))
                for d in ("anaconda3", "miniconda3", "miniforge3")] if p and os.path.exists(p)),
               shutil.which("jupyter") or "jupyter")        # RCC_JUPYTER, a conda install's, else PATH
ROLE_ORDER = {"setup": 0, "triage": 1, "analysis": 2}
built_status = globals().get("built_status", {})   # task -> status at the last HTML build; kept across the hub's per-minute reload


# ---------- fetching ----------

def fetch(cluster, task):
    """Copy the task's small result files; returns True if anything the notebook shows changed."""
    rcc = CLUSTERS[cluster]
    dest = os.path.join(RESULTS, task)
    os.makedirs(dest, exist_ok=True)
    out = subprocess.run(
        ["rsync", "-a", "--update", "--itemize-changes", "--prune-empty-dirs",   # --update: never replace a newer local file (the lab master's fresh review)
         "--include=BRIEF.md", "--include=REPORT-*.md", "--include=REVIEW-*.md", "--include=SUMMARY-*.json",
         "--include=analysis/", "--include=analysis/*.png", "--include=analysis/*.pdf", "--include=analysis/*.py", "--include=analysis/*.vasp",
         # the 3D viewer's extras from rcc-structure (each capped at 8 MB by the tool): manifest, trajectory, moments, density
         "--include=analysis/*.view.json", "--include=analysis/*.xdatcar", "--include=analysis/*.moments.json",
         "--include=analysis/*.density.bin",
         "--include=.rcc/", "--include=.rcc/task.json",
         # the station's records, for the desk cards' timelines: sbatch log, job checks, step briefs, kept reports
         "--include=.rcc/jobs.tsv", "--include=.rcc/checks/", "--include=.rcc/checks/*.json", "--include=.rcc/steps/",
         "--include=.rcc/steps/*.md", "--include=.rcc/reports/", "--include=.rcc/reports/*.md", "--include=.rcc/reports/*.json",
         "--include=.rcc/memory.tsv",                  # which lab memory facts its runs listed and opened (hub/memory.py)
         "--exclude=*",
         "{}:{}/tasks/{}/".format(cluster, rcc, task), dest + "/"],
        capture_output=True, text=True, timeout=120)
    return any(not re.search(r" \.rcc/(jobs\.tsv|memory\.tsv|checks|steps|reports|$)", line) for line in out.stdout.splitlines() if line.strip())


# ---------- reading ----------

def read(path):
    return open(path, encoding="utf-8", errors="replace").read() if os.path.isfile(path) else ""


def section(md, name):
    m = re.search(r"^##\s+{}\s*\n(.*?)(?=^##\s|\Z)".format(re.escape(name)), md, re.S | re.M | re.I)
    return m.group(1).strip() if m else ""


def summaries(task_dir):
    """Step summaries, oldest role first (setup, triage, analysis)."""
    out = []
    for path in glob.glob(os.path.join(task_dir, "SUMMARY-*.json")):
        try:
            s = json.load(open(path))
        except ValueError:
            continue
        s["_role"] = os.path.basename(path)[8:-5]
        s["_mtime"] = os.path.getmtime(path)
        out.append(s)
    return sorted(out, key=lambda s: (ROLE_ORDER.get(s["_role"].split("-")[0], 3), s["_mtime"]))


def latest_change(task_dir):
    times = [os.path.getmtime(p) for p in glob.glob(os.path.join(task_dir, "**", "*"), recursive=True) if os.path.isfile(p)]
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(max(times))) if times else "?"


def researcher(cluster, task):
    m = re.match(r"T(\d+)", task)
    names = NAMES.get(cluster, TEAMS[0])
    return names[int(m.group(1)) % len(names)] if m else "?"


# ---------- notebook JSON (nbformat 4.5, written directly) ----------

def cell_id(text):
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def md(text):
    return {"cell_type": "markdown", "id": cell_id(text), "metadata": {}, "source": text.splitlines(True)}


def image(rel_path, abs_path):
    data = base64.b64encode(open(abs_path, "rb").read()).decode()
    src = 'from IPython.display import Image\nImage(filename="{}", width=720)'.format(rel_path)
    return {"cell_type": "code", "id": cell_id(src), "metadata": {"jupyter": {"source_hidden": True}},
            "execution_count": None, "source": src.splitlines(True),
            "outputs": [{"output_type": "display_data", "metadata": {},
                         "data": {"image/png": data, "text/plain": ["<figure>"]}}]}


def write_nb(path, cells, title):
    nb = {"cells": cells, "nbformat": 4, "nbformat_minor": 5,
          "metadata": {"title": title, "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                       "language_info": {"name": "python"}}}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    json.dump(nb, open(tmp, "w"), indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def table(rows, cols, keys):
    if not rows:
        return ""
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        lines.append("| " + " | ".join(str(r.get(k, "")).replace("|", "/") for k in keys) + " |")
    return "\n".join(lines)


# ---------- building ----------

def task_notebook(cluster, task, info):
    d = os.path.join(RESULTS, task)
    meta = json.load(open(os.path.join(d, ".rcc", "task.json"))) if os.path.isfile(os.path.join(d, ".rcc", "task.json")) else {}
    sums = summaries(d)
    latest = sums[-1] if sums else {}
    reports = sorted(glob.glob(os.path.join(d, "REPORT-*.md")), key=os.path.getmtime)
    review = read(os.path.join(d, "REVIEW-labmaster.md"))
    status = info.get("status") or meta.get("status", "?")
    steps = " → ".join("{} ({})".format(s.get("role"), s.get("report_status", "running")) for s in meta.get("steps", [])) or "none yet"
    title = latest.get("title") or info.get("title") or meta.get("title") or task
    cells = [md("# {} · {}\n\n**Status:** {} · **Cluster:** {} · **Researcher:** {} · **Steps:** {}  \n"
                "_Updated {} from the task's reports. Full reports are at the end._".format(
                    taskid.short(task), title, status.replace("_", " "), cluster.title(), researcher(cluster, task), steps,
                    latest_change(d)))]
    question = latest.get("question") or section(read(os.path.join(d, "BRIEF.md")), "Goal")
    if question:
        cells.append(md("## Question\n\n" + question))
    # Results: prefer the latest summary that has numbers; fall back to the report's Summary section.
    with_results = [s for s in sums if s.get("results")]
    best = with_results[-1] if with_results else latest
    headline = best.get("headline") or (section(read(reports[-1]), "Summary") if reports else "")
    if headline or best.get("results"):
        cells.append(md("## Result\n\n" + (headline or "") + "\n\n" +
                        table(best.get("results", []), ["Quantity", "Value", "Unit", "Note"], ["quantity", "value", "unit", "note"])))
    figures = [f for s in sums for f in s.get("figures", [])]
    if not figures:
        figures = [{"file": os.path.relpath(p, d), "caption": os.path.basename(p)} for p in sorted(glob.glob(os.path.join(d, "analysis", "*.png")))]
    seen = set()
    for f in figures:
        path = os.path.join(d, f.get("file", ""))
        if f.get("file") in seen or not os.path.isfile(path):
            continue
        seen.add(f["file"])
        cells.append(image(os.path.relpath(path, os.path.join(NB, "tasks")), path))
        if f.get("caption"):
            cells.append(md("*" + f["caption"] + "*"))
    method = best.get("method") or latest.get("method")
    if method:
        cells.append(md("## How\n\n" + table(method, ["Setting", "Value"], ["setting", "value"])))
    if review:
        verdict = next((l for l in review.splitlines() if l.lower().startswith("verdict")), "")
        cells.append(md("## Lab master's review\n\n" + (verdict or "See the full review below.")))
    caveats = [c for s in sums for c in s.get("caveats", [])]
    nxt = best.get("next") or latest.get("next") or []
    if caveats or nxt:
        cells.append(md(("## Caveats\n\n" + "\n".join("- " + c for c in dict.fromkeys(caveats)) + "\n\n" if caveats else "") +
                        ("## Next\n\n" + "\n".join("- " + n for n in nxt) if nxt else "")))
    folded = [("Lab master's review", review)] if review else []
    folded += [(os.path.basename(p), read(p)) for p in reversed(reports)]
    if folded:
        cells.append(md("## Full reports\n\n" + "\n\n".join(
            "<details><summary>{}</summary>\n\n{}\n\n</details>".format(name, text) for name, text in folded)))
    cells.append(md("_Files on {}: `{}/tasks/{}`_".format(cluster.title(), CLUSTERS[cluster], task)))
    write_nb(os.path.join(NB, "tasks", task + ".ipynb"), cells, title)
    when = max([s.get("ended") or s.get("started") or "" for s in meta.get("steps", [])] + [meta.get("created", "")])
    return {"task": task, "cluster": cluster, "title": title, "status": status, "when": when,
            "headline": headline.strip().split("\n\n")[0].replace("\n", " ")[:500] if headline else "",
            "results": best.get("results", [])}


def reading_lists():
    """Hartree's finished reading lists (hub/literature/L###-*/list.json) as lab-notebook log items."""
    items = []
    for path in glob.glob(os.path.join(HERE, "hub", "literature", "L[0-9][0-9][0-9]-*", "list.json")):
        try:
            d = json.load(open(path))
        except ValueError:
            continue
        if d.get("status") != "ready":
            continue
        papers = d.get("papers", [])
        peer = sum(1 for p in papers if p.get("peer_reviewed"))
        items.append((d.get("rendered") or d.get("created") or "", d["id"],
                      "### {} · {} · Reading list\n**{} papers** ({} peer reviewed) · Hartree\n\n{}\n\n"
                      "[Open the reading list](literature/{}.ipynb)".format(
                          (d.get("rendered") or "")[:10], d["id"][:4], len(papers), peer,
                          "You asked: " + d.get("prompt", "")[:300], d["id"])))
    return items


def lab_notebook(entries):
    cells = [md("# Lab notebook · Research Control Center\n\n"
                "A dated log of every task, newest first, with links to each task's notebook. "
                "Rebuilt automatically as results come in (latest result {}).\n\n"
                "_What the lab has learned (lessons, your preferences, lasting decisions) is in the lab's memory: "
                "the Memory window._".format(max((e["when"] for e in entries), default="")[:16].replace("T", " ")))]
    rows = [dict(r, task=taskid.short(e["task"])) for e in sorted(entries, key=lambda e: e["task"]) for r in e["results"][:2]]
    if rows:
        cells.append(md("## Key results\n\nThe headline numbers of each task; every task notebook has its full table.\n\n" +
                        table(rows, ["Task", "Quantity", "Value", "Unit", "Note"], ["task", "quantity", "value", "unit", "note"])))
    log = ["## Log"]
    items = [((e["when"] or ""), e["task"], "### {} · {} · {}\n**{}** · {}\n\n{}\n\n[Open the task notebook](tasks/{}.ipynb)".format(
        (e["when"] or "")[:10], taskid.short(e["task"]), e["title"], e["status"].replace("_", " "), e["cluster"].title(),
        e["headline"], e["task"])) for e in entries]
    items += reading_lists()
    log += [text for _, _, text in sorted(items, reverse=True)]
    cells.append(md("\n\n".join(log)))
    write_nb(os.path.join(NB, "lab-notebook.ipynb"), cells, "Lab notebook")


def standards_sources():
    return [os.path.join(HERE, "hub", "lab", "STANDARDS.md")] + sorted(glob.glob(os.path.join(HERE, "hub", "lab", "systems", "*.md")))


def lab_standards(path):
    """The lab standards, then one section per system (its page, headings one level down)."""
    std, pages = standards_sources()[0], standards_sources()[1:]
    cells = [md(read(std) or "# Lab standards")]
    rows = []
    for page in pages:
        text = read(page)
        status = (re.search(r"^- Status:\s*(\S+)", text, re.M) or [None, "untested"])[1]
        projects_line = (re.search(r"^- Projects:\s*(.+)$", text, re.M) or [None, ""])[1]
        title = (re.search(r"^# (.+)$", text, re.M) or [None, os.path.basename(page)[:-3]])[1]
        rows.append({"system": title, "status": status, "projects": projects_line})
        cells.append(md(re.sub(r"^(#+) ", r"#\1 ", text, flags=re.M)))
    if rows:
        cells.insert(1, md("# The lab's systems\n\nEach system's converged parameters, with the task that tested each one.\n\n" +
                           table(rows, ["System", "Status", "Projects"], ["system", "status", "projects"])))
    write_nb(path, cells, "Lab standards")


def to_html(paths):
    if not paths or not os.path.exists(JUPYTER):
        return
    out_dir = os.path.join(NB, "html")
    os.makedirs(out_dir, exist_ok=True)
    for p in paths:
        sub = "tasks" if os.path.basename(os.path.dirname(p)) == "tasks" else ""
        subprocess.run([JUPYTER, "nbconvert", "--to", "html", "--no-input", "--log-level=ERROR",
                        "--output-dir", os.path.join(out_dir, sub), p], capture_output=True, timeout=120)
        # Links between notebooks point at .ipynb files; in the HTML copies they must point at .html.
        html = os.path.join(out_dir, sub, os.path.basename(p)[:-6] + ".html")
        if os.path.isfile(html):
            with open(html) as f:
                text = f.read()
            fixed = re.sub(r'href="((?!https?:)[^"]+)\.ipynb"', r'href="\1.html"', text)
            if fixed != text:
                with open(html, "w") as f:
                    f.write(fixed)


def build(state=None, force=False):
    state = state or json.load(open(os.path.join(HERE, "ui", "state.json")))
    entries, changed = [], []
    for cluster, data in state.get("floors", {}).items():
        if not data.get("online") or cluster not in CLUSTERS:
            continue
        for info in data.get("tasks", []):
            task = info["id"]
            nb_path = os.path.join(NB, "tasks", task + ".ipynb")
            fresh = fetch(cluster, task) or force or not os.path.isfile(nb_path)
            entries.append(task_notebook(cluster, task, info))  # cheap: rebuilt from local files
            if fresh or info.get("status") != built_status.get(task):
                changed.append(nb_path)
            built_status[task] = info.get("status")
    lab_path = os.path.join(NB, "lab-notebook.ipynb")
    lists_newer = os.path.isfile(lab_path) and any(
        os.path.getmtime(p) > os.path.getmtime(lab_path)
        for p in glob.glob(os.path.join(HERE, "hub", "literature", "L[0-9][0-9][0-9]-*", "list.json")))
    if entries and (changed or force or not os.path.isfile(lab_path) or lists_newer):
        lab_notebook(entries)
        to_html(changed + [lab_path])
    std_path = os.path.join(NB, "lab-standards.ipynb")
    if force or not os.path.isfile(std_path) or any(
            os.path.getmtime(p) > os.path.getmtime(std_path) for p in standards_sources() if os.path.isfile(p)):
        lab_standards(std_path)
        to_html([std_path])
    return changed


if __name__ == "__main__":
    changed = build(force="--force" in sys.argv)
    print("rebuilt {} task notebook(s); lab notebook at notebooks/lab-notebook.ipynb".format(len(changed)))
