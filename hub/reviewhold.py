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


def busy(t):
    """Is a researcher at work on this task (the station's json entry)?"""
    return bool(t.get("researcher_active")) or t.get("status") == "working"


def running(cluster, kit, task, run=subprocess.run):
    """Why the review must wait (a sentence), or None when the task's researcher is idle. A station that doesn't
    answer counts as busy: the hub tries again later."""
    try:
        out = run(["ssh", cluster, kit + "/bin/rcc-station json"], capture_output=True, text=True, timeout=90)
        tasks = json.loads(out.stdout).get("tasks") if out.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        tasks = None
    short = taskid.short(task)
    if tasks is None:
        return "the {} station didn't say whether a researcher is running on {}".format(cluster, short)
    t = next((t for t in tasks if t.get("id") == task), None)
    if t and busy(t):
        return "{}'s {} researcher is running (step {})".format(short, t.get("last_role") or "", t.get("step") or "?")
    return None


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
    why = running(cluster, kit, task, run)
    if why:
        hold(task, cluster, why)
        print("Held, not uploaded: {}. The hub uploads the review when the run ends; fetch keeps it here "
              "meanwhile, and a pass you add before then goes up with it.".format(why))
        return 0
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
