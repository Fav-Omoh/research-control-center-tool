#!/usr/bin/env python3
"""The station's answer to a cancel, in one line for the desk (hub/rcc <cluster> cancel runs this).

    python3 hub/cancel_verdict.py <task> <cluster> "<done|failed|pending>\n<the station's event line>"

done: what stopped (jobs, queued researcher runs), or that a task with no jobs is closed. failed: the station's
reason, and exit 1 so the desk records no choice. pending: the station hasn't answered within a minute.
"""
import json
import sys


def main():
    task, cluster, lines = sys.argv[1], sys.argv[2], sys.argv[3].strip().splitlines()
    verdict = lines[0].strip() if lines else "pending"
    try:
        ev = json.loads(lines[1]) if len(lines) > 1 else {}
    except ValueError:
        ev = {}
    if verdict == "done":
        jobs, runs = ev.get("jobs") or [], ev.get("queued_runs") or 0
        what = ["{} job{} stopped".format(len(jobs), "" if len(jobs) == 1 else "s")] if jobs else []
        what += ["{} queued researcher run{} dropped".format(runs, "" if runs == 1 else "s")] if runs else []
        print("Cancelled {}: {}.".format(task, ", ".join(what) if what else "it had no jobs, so it's closed"))
    elif verdict == "failed":
        sys.exit("The station didn't cancel {}: {}.".format(task, ev.get("detail") or "see hub/rcc {} status".format(cluster)))
    else:
        print("Cancel sent; the station hasn't answered yet. Check with: hub/rcc {} status".format(cluster))


if __name__ == "__main__":
    main()
