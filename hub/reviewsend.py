"""After a lab master run (2026-12-05): a review run that ran out of turns had written two reviews but not
uploaded them and never reached the third task, and nothing said so. The cluster's station decides which reports
still wait for review (REVIEW-labmaster.md there older than the newest report), and the desk hides a task's card
until it's reviewed, so three finished tasks looked gone.

- unsent(state): tasks the station still lists as waiting for review whose review he has finished here: the local copy
  of the cluster's newest report is the same text, and REVIEW-labmaster.md and CARD.json were both saved after it
  (a review without its card was cut off between the two, and the retry redoes it). Checked after every run of his,
  so one that failed to upload goes with the next.
- send(todo): uploads them (hub/rcc <cluster> put-review <task>), or put-review holds one while its task's
  researcher runs, or refuses one that would mark a report he hasn't fetched as reviewed (hub/reviewhold.py).
- run_end(since): how his run ended, from hub/lab/runs.jsonl ("error_max_turns" when he ran out of turns).
- A review that was cut off is tried once more: plan_retry when it ends, retry_due on each refresh, start when a
  review starts (hub/actions.py: keep_when_done, start_review, auto_review_check). The state is auto-review's
  file (hub/lab/auto-review.json)."""
import json
import os
import subprocess
import time

import reviewhold

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(HERE, "results")
RUNS = os.path.join(HERE, "hub", "lab", "runs.jsonl")
CUT_OFF = ("error_max_turns", "error_during_execution")     # the run ended before he finished
RETRY_DELAY = 120               # seconds: the refreshes after the uploads show what still waits


def unsent(state):
    """[(cluster, task)]: reviews he finished here that the cluster doesn't have yet."""
    out = []
    for cluster, d in (state.get("floors") or {}).items():
        for t in d.get("tasks") or []:
            tid, name = t.get("id"), t.get("report_file")
            if not tid or not t.get("needs_review") or not name or t.get("report_text") is None:
                continue
            folder = os.path.join(RESULTS, tid)
            try:
                with open(os.path.join(folder, name)) as f:
                    if f.read() != t["report_text"]:         # a newer report he hasn't fetched (or read) yet
                        continue
                report = os.path.getmtime(os.path.join(folder, name))
                if min(os.path.getmtime(os.path.join(folder, f)) for f in ("REVIEW-labmaster.md", "CARD.json")) > report:
                    out.append((cluster, tid))
            except OSError:
                continue
    return out


def send(todo, run=subprocess.run, is_held=reviewhold.held):
    """Upload each review; returns (sent, failed, held, refused) task lists. put-review holds one whose task's
    researcher is running, and the hub sends it when the run ends; it refuses one that would mark a report he
    hasn't fetched as reviewed, and his next review covers both (hub/reviewhold.py)."""
    sent, failed, held, refused = [], [], [], []
    for cluster, task in todo:
        try:
            code = run(["hub/rcc", cluster, "put-review", task], cwd=HERE, capture_output=True, text=True,
                       timeout=150).returncode
        except (OSError, subprocess.TimeoutExpired):
            code = 1
        (refused if code == reviewhold.REFUSED else failed if code else held if is_held(task) else sent).append(task)
    return sent, failed, held, refused


def run_end(since):
    """How the lab master's run that started at `since` ended ("success", "error_max_turns", ...), or None when it
    left no record. One run at a time, so the newest record since then is this run's."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(since))
    try:
        lines = open(RUNS).read().splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (row.get("at") or "") < stamp:
            return None
        return row.get("end")
    return None


def start(a):
    """A review starts: a pending retry becomes this run (marked until the next review starts)."""
    if a.pop("retry", None):
        a["retrying"] = True
    else:
        a.pop("retrying", None)


def plan_retry(a, tasks, now):
    """A review run was cut off: one more try for what still waits. Returns what the banner adds."""
    if a.pop("retrying", None):
        return "That was his second try, so the hub stops there: click Ask him to review to send him again."
    a["retry"] = {"tasks": sorted(tasks), "after": now + RETRY_DELAY}
    return "He tries once more in a couple of minutes for whatever still waits."


def retry_due(a, waiting, now):
    """The retry's tasks that still wait for review, once its time has come; None otherwise. It doesn't wait for
    the auto-review switch or today's cap: it finishes a review that already started."""
    r = a.get("retry")
    if not r:
        return None
    left = sorted(k for k in r.get("tasks") or [] if k in waiting)
    if not left:
        a.pop("retry")
        return None
    return left if now >= r.get("after", 0) else None
