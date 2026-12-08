"""The lab master's review waits while its task's researcher runs.

- put: hub/rcc put-review asks the station first. During a run it holds the upload here (hub/lab/review-hold.json)
  and says so; otherwise it uploads and clears the hold.
- due(state): after each refresh, the held reviews whose researcher has finished; the hub sends them with
  hub/rcc put-review (hub/actions.py: send_held), which asks the station again.
- kept: hub/rcc fetch keeps a local review newer than the cluster's (rsync --update), so a held review
  isn't replaced; this is the line it prints about one, held or never uploaded.

Uploads keep the review's own time (scp -p). The station counts a report as reviewed when REVIEW-labmaster.md is
newer than it, so a review written during step 8 and sent after step 8 ended leaves step 8's report waiting for
its own review (with the upload's time, step 8 would have looked reviewed).

A review written after a report reached the cluster would mark it reviewed even when he never fetched it
(2026-10-20: two triage-1 reviews uploaded after the next reports had landed hid them from the inbox). put compares
the cluster's reports with the copies the last fetch made (rsync -a keeps their times) and refuses, listing them,
when the review's time covers one he hasn't fetched. It drops any hold then: the review needs his pass first.

    python3 hub/reviewhold.py put <cluster> <kit> <task>
    python3 hub/reviewhold.py kept <cluster> <task>
"""
import json
import os
import subprocess
import sys
import time

import board
import taskid

HERE = board.HERE
RESULTS = os.path.join(HERE, "results")
HOLD = os.path.join(board.LAB, "review-hold.json")
NAME = "REVIEW-labmaster.md"
RETRY = 600                 # seconds between the hub's tries to send one held review
REFUSED = 3                 # put's exit code: a report he hasn't fetched would count as reviewed
SEP = "#reports"            # between the station's json and the task's report times in one SSH answer


def busy(t):
    """Is a researcher at work on this task (the station's json entry)?"""
    return bool(t.get("researcher_active")) or t.get("status") == "working"


def ask(cluster, kit, task, run=subprocess.run):
    """One SSH call: (the station's tasks, {report name: mtime} for this task's REPORT-*.md there). None for a part
    that didn't come back."""
    cmd = "{k}/bin/rcc-station json && echo '{s}' && find {k}/tasks/{t} -maxdepth 1 -name 'REPORT-*.md' " \
          "-printf '%T@ %f\\n'".format(k=kit, t=task, s=SEP)
    try:
        out = run(["ssh", cluster, cmd], capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    head, sep, tail = (out.stdout or "").partition("\n" + SEP + "\n")
    try:
        tasks = json.loads(head).get("tasks") if sep else None
    except ValueError:
        tasks = None
    reports = None
    if tasks is not None and out.returncode == 0:           # find's status: the task folder is there
        reports = {}
        for line in tail.splitlines():
            m, _, name = line.partition(" ")
            try:
                reports[name] = float(m)
            except ValueError:
                pass
    return tasks, reports


def running(tasks, cluster, task):
    """Why the review must wait (a sentence), or None when the task's researcher is idle. A station that doesn't
    answer counts as busy: the hub tries again later."""
    short = taskid.short(task)
    if tasks is None:
        return "the {} station didn't say whether a researcher is running on {}".format(cluster, short)
    t = next((t for t in tasks if t.get("id") == task), None)
    if t and busy(t):
        return "{}'s {} researcher is running (step {})".format(short, t.get("last_role") or "", t.get("step") or "?")
    return None


def unseen(reports, task, review):
    """[(name, mtime)], oldest first: the cluster's reports the last fetch didn't copy that a review dated `review`
    would mark reviewed. A fetched copy keeps the cluster's time to the second; the upload keeps the review's time
    in whole seconds, and the station counts a report reviewed unless the review is older than it."""
    out = []
    for name, m in reports.items():
        try:
            fetched = int(os.path.getmtime(os.path.join(RESULTS, task, name))) >= int(m)
        except OSError:
            fetched = False
        if not fetched and int(review) >= m:
            out.append((name, m))
    return sorted(out, key=lambda r: r[1])


def hold(task, cluster, why):
    with board.editing(HOLD, {}) as h:
        r = h.setdefault(task, {"since": board.stamp()})
        r.update(cluster=cluster, why=why)


def release(task):
    with board.editing(HOLD, {}) as h:
        h.pop(task, None)


def held(task):
    return task in board.load(HOLD, {})


def put(cluster, kit, task, run=subprocess.run):
    """hub/rcc put-review: upload results/<task>/REVIEW-labmaster.md, or hold it while the researcher runs."""
    path = os.path.join(RESULTS, task, NAME)
    if not os.path.isfile(path):
        print("No results/{}/{} to upload.".format(task, NAME), file=sys.stderr)
        return 1
    tasks, reports = ask(cluster, kit, task, run)
    why = running(tasks, cluster, task)
    if not why and reports is None:
        why = "the {} station didn't list {}'s reports".format(cluster, taskid.short(task))
    if why:
        hold(task, cluster, why)
        print("Held, not uploaded: {}. The hub uploads the review when the run ends; fetch keeps it here "
              "meanwhile, and a pass you add before then goes up with it.".format(why))
        return 0
    new = unseen(reports, task, os.path.getmtime(path))
    if new:
        release(task)
        names = ", ".join("{} ({})".format(n, time.strftime("%H:%M", time.localtime(m))) for n, m in new)
        print("Not uploaded: {} on {} came after your last fetch, and this review would mark {} reviewed. Fetch "
              "(hub/rcc {} fetch {}), review {} in {}, then put-review again.".format(
                  names, cluster, "it" if len(new) == 1 else "them", cluster, task,
                  "it" if len(new) == 1 else "them", NAME), file=sys.stderr)
        return REFUSED
    out = run(["scp", "-q", "-p", path, "{}:{}/tasks/{}/{}".format(cluster, kit, task, NAME)])
    if out.returncode:
        return out.returncode
    release(task)
    print("Review uploaded to {}.".format(task))
    return 0


def due(state, now=None):
    """[(cluster, task)]: held reviews to send now, their researcher finished on a cluster that answers, each tried
    at most every RETRY seconds. A hold whose task left its cluster, or whose review is gone here, is dropped."""
    now = time.time() if now is None else now
    floors = state.get("floors") or {}
    out = []
    with board.editing(HOLD, {}) as h:
        for task, r in list(h.items()):
            d = floors.get(r.get("cluster")) or {}
            if not d.get("online") or d.get("slow"):
                continue
            t = next((t for t in d.get("tasks") or [] if t.get("id") == task), None)
            if t is None or not os.path.isfile(os.path.join(RESULTS, task, NAME)):
                h.pop(task)
                continue
            if busy(t) or ("tried" in r and now - r["tried"] < RETRY):
                continue
            r["tried"] = now
            out.append((r["cluster"], task))
    return out


def kept(cluster, task):
    """hub/rcc fetch kept a local review that differs from the cluster's: what to say about it."""
    r = board.load(HOLD, {}).get(task)
    if r:
        return ("Kept results/{}/{}: newer than {}'s copy, held since {} ({}); the hub uploads it when the run "
                "ends.".format(task, NAME, cluster, (r.get("since") or "?")[11:16], r.get("why") or "a researcher ran"))
    return "Kept results/{}/{}: it is newer than {}'s copy and not uploaded. Upload it: hub/rcc {} put-review {}".format(
        task, NAME, cluster, cluster, task)


def main(argv):
    if argv[:1] == ["put"] and len(argv) == 4:
        return put(*argv[1:])
    if argv[:1] == ["kept"] and len(argv) == 3:
        print(kept(*argv[1:]))
        return 0
    print(__doc__.rsplit("\n\n", 1)[-1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
