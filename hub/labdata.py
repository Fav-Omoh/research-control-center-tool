#!/usr/bin/env python3
"""Where the lab's results are, across projects (2026-12-08: the builder gathers what already exists for a
report or a talk, whichever project it was filed under).

    python3 hub/labdata.py                       every task: id, project, cluster, status, title
    python3 hub/labdata.py silicon bands         the tasks whose id, title, project, system, brief or reports
                                                 mention every word (any case)
    python3 hub/labdata.py SIL005 SIL006         those tasks in full (by id): their records on this Mac, figures and
                                                 the scripts that drew them, plot data already here, cluster folders
    --files                                      in full for a word search too
    --project <id>                               only that project's tasks
    --json                                       the same as JSON

It only reads: results/<task>/ (the hub's copy of each task's records and small outputs), the task ledger, the
project index and the cluster settings. The calculations' own files stay on the cluster; this says where.
"""
import argparse
import glob
import json
import os
import re
import sys

import site_config

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(HERE, "results")
LEDGER = os.path.join(HERE, "hub", "lab", "task-ids.txt")
INDEX = os.path.join(HERE, "hub", "lab", "projects", "index.json")
PLOT_DATA = ("presentations/*/plot-data/figures/{}", "reports/*/data/{}")   # plot-ready data already on this Mac
FIG = (".png", ".pdf", ".svg")
DATA = (".json", ".csv", ".dat", ".md", ".txt")
TASK_ID = re.compile(r"^[a-z]+\d{3}$", re.I)                                   # SIL005: a task by its id


def read(path, default=""):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return default


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def cluster_dirs(cluster, task):
    """The task's folder (inputs and the small outputs) and its scratch run folder (the large ones), as ssh paths."""
    kit = site_config.CLUSTERS.get(cluster)
    env = site_config.load(os.path.join(HERE, "cluster", "config", "clusters", "{}.env".format(cluster)))
    out = {}
    if kit:
        out["task"] = "{}:{}/tasks/{}".format(cluster, kit, task)
    if env.get("RCC_SCRATCH_RUNS"):
        out["scratch"] = "{}:{}/{}".format(cluster, env["RCC_SCRATCH_RUNS"].rstrip("/"), task)
    return out


def tasks():
    """Every task the lab has made: the ledger's id and cluster, and the record in results/ when there is one."""
    seen = {}
    for line in read(LEDGER).splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip():
            seen[parts[0].strip()] = {"id": parts[0].strip(), "cluster": parts[1].strip(), "created": parts[2][:10] if len(parts) > 2 else ""}
    if os.path.isdir(RESULTS):
        for name in sorted(os.listdir(RESULTS)):
            if os.path.isdir(os.path.join(RESULTS, name)) and not name.startswith("."):
                seen.setdefault(name, {"id": name, "cluster": "", "created": ""})
    out = []
    for tid, t in sorted(seen.items()):
        meta = load_json(os.path.join(RESULTS, tid, "task.json")) or load_json(os.path.join(RESULTS, tid, ".rcc", "task.json")) or {}
        t.update({k: meta.get(k) or t.get(k) or "" for k in ("title", "project", "system", "cluster", "status", "code", "created")})
        t["created"] = str(t["created"])[:10]
        t["here"] = os.path.isdir(os.path.join(RESULTS, tid))
        out.append(t)
    return out


def text_of(t):
    """What a search reads: the task's names and its brief, reports, summaries and card."""
    d = os.path.join(RESULTS, t["id"])
    parts = [t["id"], t["title"], t["project"], t["system"], t["cluster"], t["code"]]
    for pat in ("BRIEF.md", "REPORT-*.md", "SUMMARY-*.json", "CARD.json", "REVIEW-*.md"):
        parts += [read(p) for p in glob.glob(os.path.join(d, pat))]
    return "\n".join(parts).lower()


def details(t):
    """A task's files: records here, figures with the scripts beside them, plot data already captured, cluster folders."""
    d = os.path.join(RESULTS, t["id"])
    rel = lambda p: os.path.relpath(p, HERE)
    out = {"records": [], "figures": [], "scripts": [], "data": [], "plot_data": [], "on_cluster": cluster_dirs(t["cluster"], t["id"]) if t["cluster"] else {}}
    if os.path.isdir(d):
        out["records"] = [rel(p) for p in sorted(glob.glob(os.path.join(d, "*.md")) + glob.glob(os.path.join(d, "*.json")))]
        for root, dirs, files in os.walk(d):
            dirs[:] = sorted(x for x in dirs if not x.startswith("."))
            for f in sorted(files):
                p = os.path.join(root, f)
                if root == d:
                    continue
                if f.endswith(FIG):
                    out["figures"].append(rel(p))
                elif f.endswith(".py"):
                    out["scripts"].append(rel(p))
                elif f.endswith(DATA):
                    out["data"].append(rel(p))
    for pat in PLOT_DATA:
        for p in sorted(glob.glob(os.path.join(HERE, pat.format(t["id"])))):
            out["plot_data"].append({"folder": rel(p), "figures": len(glob.glob(os.path.join(p, "**", "*.png.json"), recursive=True)),
                                     "tables": len(glob.glob(os.path.join(p, "**", "*.csv"), recursive=True))})
    return out


def brief_list(paths, top):
    """Files as a short line: a folder with more than three of them as "folder/ (n files)"."""
    groups = {}
    for p in paths:
        groups.setdefault(os.path.dirname(os.path.relpath(p, top)), []).append(os.path.basename(p))
    out = []
    for folder, names in groups.items():
        if len(names) > 3:
            out.append("{}/ ({} files)".format(folder or ".", len(names)))
        else:
            out += [os.path.join(folder, n) for n in names]
    return ", ".join(out)


def projects():
    return (load_json(INDEX, {}) or {}).get("projects", {})


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hub/labdata.py", description="Find the lab's results across projects.")
    ap.add_argument("words", nargs="*", help="every word must appear (id, title, project, system, brief, reports)")
    ap.add_argument("--project", help="only this project's tasks")
    ap.add_argument("--files", action="store_true", help="list each match's files and cluster folders")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    words = [w.lower() for w in a.words]
    by_id = bool(words) and all(TASK_ID.match(w) for w in words)
    found = []
    for t in tasks():
        if a.project and t["project"] != a.project:
            continue
        if by_id and not any(t["id"].lower().startswith(w + "-") or t["id"].lower() == w for w in words):
            continue
        if words and not by_id and not all(w in text_of(t) for w in words):
            continue
        found.append(t)
    if a.files or by_id:
        for t in found:
            t.update(details(t))
    if a.json:
        print(json.dumps({"tasks": found, "projects": {k: v.get("title", "") for k, v in projects().items()}}, indent=1))
        return 0
    if not found:
        print("No task matches." if words or a.project else "No tasks yet.")
        return 1
    names = {k: v.get("title", "") for k, v in projects().items()}
    for t in found:
        print("{}  {}  {}  {}  {}".format(t["id"], t["project"] or "(no project)", t["cluster"] or "?", t["status"] or "?", t["created"]))
        if t["title"]:
            print("    " + t["title"][:150])
        if "records" in t:
            if t["here"]:
                print("    Here: results/{}/".format(t["id"]))
            for k, label in (("figures", "Figures"), ("scripts", "Scripts"), ("data", "Data")):
                if t[k]:
                    print("    {}: {}".format(label, brief_list(t[k], "results/" + t["id"]) if k == "data" else
                                              ", ".join(os.path.relpath(p, "results/" + t["id"]) for p in t[k])))
            for p in t["plot_data"]:
                print("    Plot data here: {}/ ({} figures, {} tables)".format(p["folder"], p["figures"], p["tables"]))
            for k, v in t["on_cluster"].items():
                print("    On the cluster ({}): {}".format("task folder" if k == "task" else "scratch, purged after 30 days", v))
    if not words and not a.project:
        print("\nProjects: " + "; ".join("{} ({})".format(k, v[:60]) for k, v in names.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
