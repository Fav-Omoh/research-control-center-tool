#!/usr/bin/env python3
"""Create a task on a cluster from a local draft, then wake the station.

    python3 hub/push_task.py <cluster> <remote-rcc-dir> <draft-name> [--allow-untested]

A draft is hub/drafts/<name>/ with BRIEF.md, task.json and any input files. The task gets the
next free ID (T###-<name>), its context_dirs are appended to BRIEF.md as context packs, and the
draft moves to hub/drafts/pushed/<id>/. A draft's "project" files the task there; its "question"
links it to that Fock thread (hub/questions.py). A task on a system that isn't converged is refused
unless it is the system's convergence task or the user overrides it (--allow-untested, recorded in task.json).
Its "code" (script, vasp or qe) must match its system's, and "programs" (optional) must be that code's
executables; neither can be overridden. Researchers get the code's notes from task.json "code".

One Create at a time: a draft being created holds a .creating mark, so a second Create (a double click, the CLI
meanwhile) stops before it takes an id, and ids are handed out under a lock on the ledger. A push that fails after
taking its id removes the folder it made (while it has no task.json, so the station never saw it) and its ledger
line (T026, 2026-10-17: a second click two seconds after T025's left an empty folder).
"""
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import time
import site_config

ROLES = {"setup", "analysis", "triage"}
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ssh(cluster, command, **kw):
    return subprocess.run(["ssh", cluster, command], check=True, stdout=subprocess.PIPE,
                          universal_newlines=True, **kw).stdout


def main():
    cluster, rcc, name = sys.argv[1:4]
    override = "--allow-untested" in sys.argv[4:]
    draft = os.path.join(HERE, "hub", "drafts", name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,40}", name):
        sys.exit("Draft names are lowercase words joined by hyphens, e.g. silicon-bulk-scf")
    if not os.path.isdir(draft):
        pushed = os.path.join(HERE, "hub", "drafts", "pushed")
        done = sorted(d for d in (os.listdir(pushed) if os.path.isdir(pushed) else []) if d.endswith("-" + name))
        sys.exit("Already created as {}.".format(done[-1]) if done else "No draft hub/drafts/{}/.".format(name))
    mark = os.path.join(draft, ".creating")
    try:
        fd = os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - os.path.getmtime(mark) < 600:
            sys.exit("{} is being created right now; its task appears when that finishes.".format(name))
        fd = os.open(mark, os.O_WRONLY | os.O_TRUNC)       # left by a run that died 10 minutes ago or more
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        create(cluster, rcc, name, draft, override)
    finally:
        if os.path.exists(mark):
            os.remove(mark)


def create(cluster, rcc, name, draft, override):
    meta = json.load(open(os.path.join(draft, "task.json")))
    if not os.path.isfile(os.path.join(draft, "BRIEF.md")):
        sys.exit("Draft has no BRIEF.md")
    first = meta.get("first_role", "setup")
    plan = meta.get("plan", {})
    used = {first} | {step["role"] for step in plan.values() if isinstance(step, dict)}
    if not used <= ROLES or not meta.get("title"):
        sys.exit("task.json needs a title, and roles must be among: " + ", ".join(sorted(ROLES)))

    import systems
    if meta.get("code") not in systems.CODES:
        sys.exit('task.json needs "code": one of {} (got {!r}).'.format(", ".join(sorted(systems.CODES)), meta.get("code")))
    why, can_override = systems.gate(meta)
    if why and not (override and can_override):
        sys.exit("Not created: {}.".format(why) + (" {owner} can override for this task: hub/rcc {} new-task {} --allow-untested".format(
            cluster, name, owner=site_config.OWNER) if can_override else ""))
    if why:
        meta["untested_system_ok"] = f"{site_config.OWNER}, " + time.strftime("%Y-%m-%dT%H:%M:%S")
    if meta.get("cluster", cluster) != cluster:
        sys.exit("This draft is for {0}; create it with: hub/rcc {0} new-task {1}".format(meta["cluster"], name))
    # Task names are <CODE><NNN>-<slug> (hub/taskid.py): the project's code (SIL001) or LAB for work with no project,
    # numbered per code across both clusters, so ids never clash. hub/lab/task-ids.txt records every id handed out.
    import projects
    import taskid
    try:
        code = projects.code_of(meta.get("project"))
    except ValueError as exc:
        sys.exit("Not created: {}".format(exc))
    ledger = os.path.join(HERE, "hub", "lab", "task-ids.txt")
    with open(ledger, "a+") as led:
        fcntl.flock(led, fcntl.LOCK_EX)                  # one id at a time, lab-wide
        led.seek(0)
        known = led.read().split() + ssh(cluster, "ls {}/tasks".format(rcc)).split()
        if os.path.isdir(os.path.join(HERE, "results")):
            known += os.listdir(os.path.join(HERE, "results"))
        task_id = "{}-{}".format(taskid.next_id(code, known), name)
        remote = "{}/tasks/{}".format(rcc, task_id)
        ssh(cluster, "mkdir {0} && mkdir {0}/.rcc".format(shlex.quote(remote)))   # not -p: never an existing folder
        line = "{}\t{}\t{}\n".format(task_id, cluster, time.strftime("%Y-%m-%d"))
        led.write(line)

    try:
        subprocess.run(["rsync", "-a", "--exclude=task.json", "--exclude=.creating", draft + "/",
                        "{}:{}/".format(cluster, remote)], check=True)
        for context_dir in meta.get("context_dirs", []):
            if not context_dir.startswith(("/", "~")):
                context_dir = "{}/tasks/{}".format(rcc, context_dir)
            ssh(cluster, "{0}/bin/rcc-context {1} >> {2}/BRIEF.md".format(rcc, context_dir, remote))

        meta.update({"id": task_id, "status": "new", "first_role": first,
                     "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "created_by": "lab master",
                     "steps": []})
        meta.setdefault("cluster", cluster)
        ssh(cluster, "cat > {}/.rcc/task.json && touch {}/run/poke".format(remote, rcc),
            input=json.dumps(meta, indent=2))
    except (subprocess.CalledProcessError, OSError) as exc:
        undo(cluster, remote, ledger, line)
        why = "exit {}".format(exc.returncode) if isinstance(exc, subprocess.CalledProcessError) else exc
        sys.exit("Not created: sending the draft to {} failed ({}). Nothing was left behind; try Create again.".format(
            cluster, why))

    if meta.get("project"):                         # the draft names its project; file the new task there
        try:
            import projects
            projects.link(meta["project"], [task_id])
        except (ImportError, ValueError) as exc:
            print("Note: not linked to project {!r}: {}".format(meta["project"], exc))
    if meta.get("question"):                        # drafted from a question note; its result goes back to Fock
        try:
            import questions
            questions.link_task(meta["question"], task_id, cluster)
        except (ImportError, ValueError, OSError) as exc:
            print("Note: not linked to question {!r}: {}".format(meta["question"], exc))

    os.makedirs(os.path.join(HERE, "hub", "drafts", "pushed"), exist_ok=True)
    os.remove(os.path.join(draft, ".creating"))
    shutil.move(draft, os.path.join(HERE, "hub", "drafts", "pushed", task_id))
    print("Created {} on {}. The station starts its {} researcher within seconds.".format(
        task_id, cluster, first))


def undo(cluster, remote, ledger, line):
    """A push that failed after taking its id: its folder goes, while it has no task.json (so the station never saw
    it), and so does its ledger line, so the id is free again."""
    try:
        ssh(cluster, "test ! -e {0}/.rcc/task.json && rm -rf {0}".format(shlex.quote(remote)))
    except subprocess.CalledProcessError:
        print("Note: {} on the cluster wasn't removed; check it.".format(remote))
    with open(ledger, "r+") as led:
        fcntl.flock(led, fcntl.LOCK_EX)
        lines = led.readlines()
        if line in lines:
            lines.remove(line)
            led.seek(0)
            led.truncate()
            led.writelines(lines)


if __name__ == "__main__":
    main()
