#!/usr/bin/env python3
"""The lab's memory for one researcher run: the facts kept for researchers, copied from the hub to config/memory/
(hub/rcc standards-sync), filtered by role, code, cluster and project. rcc-run adds the list to the run's prompt;
the researcher reads a fact in full with the Read tool.

  python3 station/lab_memory.py <role> <code> <cluster> [<project>] [--log <task>/.rcc/memory.tsv]

--log appends one "time, listed, role, name" line per fact listed; the guard adds "opened" lines when the researcher
reads one. The hub fetches the file to see which facts are used (hub/memory.py ingest_reads).
"""
import json
import os
import sys
import time

RCC_HOME = os.environ.get("RCC_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEM = os.path.join(RCC_HOME, "config", "memory")


def facts_for(role, code, cluster, project="", mem=MEM):
    try:
        with open(os.path.join(mem, "index.json")) as f:
            facts = json.load(f).get("facts") or []
    except (OSError, ValueError):
        return []
    out = []
    for fact in facts:
        who = fact.get("for") or ["researchers"]
        if "researchers" not in who and role not in who:
            continue
        if (fact.get("code") and fact["code"] != code) or (fact.get("cluster") and fact["cluster"] != cluster):
            continue
        if fact.get("project") and fact["project"] != project:
            continue
        if os.path.isfile(os.path.join(mem, fact["name"] + ".md")):
            out.append(fact)
    return out


def section(role, code, cluster, project="", mem=MEM):
    facts = facts_for(role, code, cluster, project, mem)
    if not facts:
        return ""
    lines = ["", "# The lab's memory", "",
             "Lessons, preferences and lasting decisions the lab keeps for researchers, one line each. Read one in "
             "full with the Read tool when it bears on your step: {}/<name>.md.".format(mem), ""]
    lines += ["- {}: {}".format(f["name"], f["description"]) for f in facts]
    return "\n".join(lines) + "\n"


def note_listed(log, role, facts):
    try:
        with open(log, "a") as f:
            for fact in facts:
                f.write("{}\tlisted\t{}\t{}\n".format(time.strftime("%Y-%m-%dT%H:%M:%S"), role, fact["name"]))
    except OSError:
        pass


if __name__ == "__main__":
    args = sys.argv[1:]
    log = None
    if "--log" in args:
        i = args.index("--log")
        log, args = args[i + 1] if i + 1 < len(args) else None, args[:i] + args[i + 2:]
    if len(args) < 3:
        sys.exit(__doc__.strip())
    sys.stdout.write(section(*args[:4]))
    if log:
        note_listed(log, args[0], facts_for(*args[:4]))
