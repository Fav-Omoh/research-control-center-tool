#!/usr/bin/env python3
"""The user's board (to-dos and milestones) and the lab master's open items, both kept in hub/lab/.

The lab master files corrections, follow-ups and checks it can't finish in one step:
    hub/rcc lab item add [--task SIL011] [--kind correction] [--role analysis] "text"
    hub/rcc lab item done <id> ["note"]
    hub/rcc lab item list [--all]
Kinds: correction, suggestion, check (researcher work on a task), decision (for the user),
hub (a code fix in this project). The office's side panel shows both lists and edits them
through hub/server.py.
"""
import argparse
import contextlib
import fcntl
import json
import os
import re

import taskid  # noqa: E402  task names: <CODE><NNN>-<slug>
import sys
import time
import site_config

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB = os.environ.get("RCC_LAB_DIR") or os.path.join(HERE, "hub", "lab")   # override for a test server
BOARD = os.path.join(LAB, "board.json")
ITEMS = os.path.join(LAB, "open-items.json")
DECISIONS = os.path.join(LAB, "decisions.jsonl")   # The user's one-click choices on desk cards
KINDS = ("correction", "suggestion", "check", "decision", "hub")
ROLES = ("analysis", "setup", "triage")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TASK = taskid.TASK_ID                                  # SIL001, LAB003 (and older T041)


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


@contextlib.contextmanager
def editing(path, default):
    """Read-modify-write under a lock, so the server and the lab master can't lose each other's edits."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load(path, default)
        yield data
        tmp = "{}.tmp-{}".format(path, os.getpid())
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)


def resolve_task(text):
    """'SIL011' (or an older 'T011') or a full id -> (full id, cluster) from the lab-wide ledger hub/lab/task-ids.txt."""
    m = TASK.search(text or "")
    if not m:
        raise ValueError("no task id like SIL011 or LAB003 in {!r}".format(text))
    ledger = os.path.join(HERE, "hub", "lab", "task-ids.txt")
    for line in open(ledger) if os.path.isfile(ledger) else []:
        parts = line.rstrip("\n").split("\t")
        if parts[0].startswith(m.group(0) + "-") or parts[0] == m.group(0):
            return parts[0], (parts[1] if len(parts) > 1 else site_config.DEFAULT_CLUSTER)
    raise ValueError("{} isn't in hub/lab/task-ids.txt".format(m.group(0)))


def next_id(data, rows, prefix):
    """IDs are never reused, so a click on a stale page can't hit a newer row."""
    nums = [int(r["id"][len(prefix):]) for r in rows if r.get("id", "").startswith(prefix) and r["id"][len(prefix):].isdigit()]
    last = data.setdefault("last_ids", {})
    last[prefix] = max(nums + [last.get(prefix, 0)]) + 1
    return "{}{:03d}".format(prefix, last[prefix])


def clean(text, limit):
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Write something first.")
    if len(text) > limit:
        raise ValueError("Keep it under {} characters.".format(limit))
    return text


# ---------- the user's board ----------

def load_board():
    return load(BOARD, {"todos": [], "milestones": []})


def add_todo(text, due="", task="", origin=None):
    """origin: the open item a to-do came from ({"id", "kind", "role"}), kept so it can be sent on with context."""
    text, due = clean(text, 1500 if origin else 300), (due or "").strip()
    if due and not DATE.match(due):
        raise ValueError("Due dates look like 2026-10-02.")
    task = resolve_task(task)[0] if (task or "").strip() else None
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        b["todos"].append({"id": next_id(b, b["todos"], "D"), "text": text, "due": due or None, "task": task,
                           "done": False, "created": stamp(), "origin": origin})
        return b["todos"][-1]


def edit_todo(row_id, text, due="", task=""):
    """Reword a to-do or change its due date or task; what was sent and answered stays with it."""
    due = (due or "").strip()
    if due and not DATE.match(due):
        raise ValueError("Due dates look like 2026-10-02.")
    task = resolve_task(task)[0] if (task or "").strip() else None
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        for row in b["todos"]:
            if row["id"] == row_id:
                row.update(text=clean(text, 1500 if row.get("origin") else 300), due=due or None, task=task)
                return row
    raise ValueError("That to-do is gone.")


def get_todo(row_id):
    return next((t for t in load_board()["todos"] if t["id"] == row_id), None)


def mark_sent(row_id, to, **extra):
    """Record that the user sent a to-do to the lab master or a researcher (it stays on the board).
    For a researcher, extra holds the task and its step count then, so the hub can tell when that run's report is in."""
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        for row in b["todos"]:
            if row["id"] == row_id:
                row.setdefault("sent", []).append(dict(extra, to=to, time=stamp()))
                return row
    raise ValueError("That to-do is gone.")


def add_answer(row_id, by, file):
    """The lab master's reply to a to-do, kept as a file in hub/lab/history/ (the panel shows it on the to-do)."""
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        for row in b["todos"]:
            if row["id"] == row_id:
                row.setdefault("answers", []).append({"by": by, "time": stamp(), "file": file})
                return row


def share_milestone(row_id):
    """Shared milestones go into the lab master's prompt; the rest of the board stays private."""
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        for row in b["milestones"]:
            if row["id"] == row_id:
                row["shared"] = not row.get("shared")
                return row
    raise ValueError("That milestone is gone.")


def shared_milestones():
    return [m for m in load_board()["milestones"] if m.get("shared") and not m.get("reached")]


def add_milestone(title, target="", tasks=""):
    title, target = clean(title, 160), (target or "").strip()
    if target and not DATE.match(target):
        raise ValueError("Target dates look like 2026-10-15.")
    linked = []
    for t in TASK.findall(tasks or ""):
        full = resolve_task(t)[0]
        if full not in linked:
            linked.append(full)
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        b["milestones"].append({"id": next_id(b, b["milestones"], "M"), "title": title, "target": target or None,
                                "tasks": linked, "reached": False, "created": stamp()})
        return b["milestones"][-1]


def toggle(kind, row_id):
    """Flip a to-do's done flag or a milestone's reached flag."""
    key, flag = {"todo": ("todos", "done"), "milestone": ("milestones", "reached")}[kind]
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        for row in b[key]:
            if row["id"] == row_id:
                row[flag] = not row.get(flag)
                row[flag + "_at"] = stamp() if row[flag] else None
                return row
    raise ValueError("That {} is gone.".format(kind))


def delete(kind, row_id):
    key = {"todo": "todos", "milestone": "milestones"}[kind]
    with editing(BOARD, {"todos": [], "milestones": []}) as b:
        before = len(b[key])
        b[key] = [r for r in b[key] if r["id"] != row_id]
        if len(b[key]) == before:
            raise ValueError("That {} is gone.".format(kind))


# ---------- notifications (kept until the user dismisses them) ----------

NOTIFICATIONS = os.path.join(LAB, "notifications.json")


# What the office plays for each one (ui/cartoon.js): "good" news brings a delivery truck, "trouble" a fire truck,
# "chatter" a speech bubble over the agent, "info" nothing more than the list and the banner.
NOTIF_KINDS = ("good", "trouble", "chatter", "info")
NOTHING_FOR_OWNER = re.compile(r"\bneeds? nothing from you\b|\bnothing (?:for|from) you\b|\bnothing needs you\b")
BAD_END = re.compile(r"\b(?:failed|timed out|ran out of memory|didn't converge|node failure)\b")
GOOD_END = re.compile(r"\b(?:converged|stopped cleanly|is done)\b")


def notification_kind(title, text):
    """A notification's kind, from its title and wording, so ones kept before kinds existed classify too."""
    t = (text or "").lower()
    if title in ("Hub", "Station") or "ended without output" in t:
        return "trouble"                                  # a hub or run error, a station stopped or restarted
    if title in ("Jobs", "Tasks"):                        # the station's verdicts (hub/actions.py notify_results)
        return "trouble" if BAD_END.search(t) else "good" if GOOD_END.search(t) else "info"
    if title == "Hartree":
        return "good" if " is ready" in t else "chatter"
    if title == "Fock":
        return "chatter"
    if title == "Lab master":
        if "auto-review is paused" in t:
            return "info"
        return "good" if "review is on your desk" in t and NOTHING_FOR_OWNER.search(t) else "chatter"
    if title == "On your desk":                           # results in is good news; approvals and choices are info
        return "good" if t.startswith("results for ") else "info"
    return "info"


def notification_link(title, text):
    """What a click on its scene opens: a task's card, a reading list, the lab master's latest plan or review, or a
    cluster's section of the panel. None when there's nothing to open."""
    t = text or ""
    if title == "Lab memory":
        return {"memory": True}                           # the Memory window
    if title == "Builder":
        return {"section": "items"}                       # the open items, where the builder's change waits
    if title == "Lab master" and ("plan is on your desk" in t or "review is on your desk" in t):
        return {"lab": "last_plan" if "plan is on your desk" in t else "last_review"}
    m = re.search(r"\b(L\d{3})\b", t)
    if title == "Hartree" and m:
        return {"list": m.group(1)}
    m = re.search(r"\b(" + taskid.ID + r"(?:-[a-z0-9]+)*)", t)
    if m:
        return {"task": m.group(1)}
    names = {c["name"].lower(): c["id"] for c in site_config.CLUSTER_LIST}
    m = re.search(r"\b(" + "|".join(re.escape(c["name"]) for c in site_config.CLUSTER_LIST) + r")\b", t) if names else None
    if title == "Station" and m:
        return {"section": names[m.group(1).lower()]}
    return None


def add_notification(title, text, kind=None, link=None):
    """hub/server.py's notify() calls this with the title and text; hub/actions.py may name the kind and the link."""
    with editing(NOTIFICATIONS, {"items": []}) as d:
        title, text = clean(title, 80), clean(text, 400)
        item = {"id": next_id(d, d["items"], "N"), "time": stamp(), "title": title, "text": text,
                "kind": kind if kind in NOTIF_KINDS else notification_kind(title, text)}
        if link:
            item["open"] = link
        d["items"].append(item)
        d["items"] = d["items"][-300:]                    # a long history isn't needed; dismissed ones age out


def active_notifications(limit=50):
    """Newest first, each with its kind and what a click opens (filled in for ones kept before kinds existed)."""
    return [dict(n, kind=n.get("kind") or notification_kind(n["title"], n["text"]),
                 open=n.get("open") or notification_link(n["title"], n["text"]))
            for n in load(NOTIFICATIONS, {"items": []})["items"] if not n.get("dismissed")][-limit:][::-1]


def dismiss_notifications(nid=None):
    """One notification by id, or all of them."""
    with editing(NOTIFICATIONS, {"items": []}) as d:
        n = 0
        for item in d["items"]:
            if not item.get("dismissed") and (nid is None or item["id"] == nid):
                item["dismissed"] = stamp()
                n += 1
        return n


# ---------- the user's decisions on desk cards ----------

def record_decision(task, card_stamp, decision_id, question, label, action, result=""):
    with open(DECISIONS, "a") as f:
        f.write(json.dumps({"time": stamp(), "task": task, "card": card_stamp, "decision": decision_id,
                            "question": question, "choice": label, "action": action, "result": result[:300]},
                           ensure_ascii=False) + "\n")


def load_decisions():
    rows = []
    if os.path.isfile(DECISIONS):
        for line in open(DECISIONS):
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def decided(task, card_stamp):
    """decision id -> the row the user chose, for one version of a task's card."""
    return {r["decision"]: r for r in load_decisions() if r["task"] == task and r["card"] == card_stamp}


# ---------- the lab master's open items ----------

def load_items():
    return load(ITEMS, {"items": []})["items"]


def visible_items(closed=10):
    """Open and sent items, plus the most recently closed ones, for the office."""
    items = load_items()
    live = [i for i in items if i["status"] in ("open", "sent")]
    shut = sorted((i for i in items if i["status"] not in ("open", "sent")),
                  key=lambda i: i.get("closed") or "", reverse=True)[:closed]
    return live + shut


def get_item(item_id):
    return next((i for i in load_items() if i["id"] == item_id), None)


def add_item(text, task="", kind="correction", role="analysis", by="lab master"):
    if kind not in KINDS:
        raise ValueError("kind must be one of " + ", ".join(KINDS))
    if role not in ROLES:
        raise ValueError("role must be one of " + ", ".join(ROLES))
    full, cluster = resolve_task(task) if (task or "").strip() else (None, None)
    if kind in ("correction", "suggestion", "check") and not full:
        raise ValueError("A {} needs --task (use kind decision or hub for items without one).".format(kind))
    with editing(ITEMS, {"items": []}) as d:
        d["items"].append({"id": next_id(d, d["items"], "I"), "created": stamp(), "by": by, "task": full,
                           "cluster": cluster, "kind": kind, "role": role, "text": clean(text, 1500),
                           "status": "open"})
        return d["items"][-1]


def set_item(item_id, status, note="", expect=None):
    """Mark an item sent, done or moved; `expect` guards against double clicks."""
    with editing(ITEMS, {"items": []}) as d:
        for i in d["items"]:
            if i["id"] == item_id:
                if expect and i["status"] not in expect:
                    raise ValueError("{} is already {}.".format(item_id, i["status"]))
                i["status"] = status
                i["sent" if status == "sent" else "closed"] = stamp()
                if note:
                    i["note"] = clean(note, 300)
                return i
    raise ValueError("No open item {}.".format(item_id))


def main():
    parser = argparse.ArgumentParser(prog="hub/rcc lab item", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="file a new open item")
    add.add_argument("text")
    add.add_argument("--task", default="", help="task id such as SIL011 or LAB003 (needed for researcher work)")
    add.add_argument("--kind", default="correction", choices=KINDS)
    add.add_argument("--role", default="analysis", choices=ROLES,
                     help="researcher that would do it (setup only for input changes)")
    done = sub.add_parser("done", help="close an item")
    done.add_argument("id")
    done.add_argument("note", nargs="?", default="")
    sub.add_parser("milestones", help=f"milestones {site_config.OWNER} shared with the lab master (for his prompt)")
    sub.add_parser("decisions", help=f"{site_config.OWNER}'s recent choices on desk cards (for the lab master's prompt)")
    lst = sub.add_parser("list", help="open and sent items")
    lst.add_argument("--all", action="store_true", help="include closed items")
    args = parser.parse_args(sys.argv[2:] if sys.argv[1:2] == ["item"] else sys.argv[1:])
    try:
        if args.cmd == "decisions":
            rows = load_decisions()[-15:]
            for r in rows:
                print("{} {} · {}: {}".format(r["time"][:16].replace("T", " "), taskid.short(r["task"]), r["question"], r["choice"]))
            if not rows:
                print("None yet.")
        elif args.cmd == "milestones":
            rows = shared_milestones()
            for m in rows:
                print("{} {}{}{}".format(m["id"], m["title"], " (target {})".format(m["target"]) if m.get("target") else "",
                                         " · tasks: " + ", ".join(taskid.short(t) for t in m["tasks"]) if m.get("tasks") else ""))
            if not rows:
                print("None shared.")
        elif args.cmd == "add":
            i = add_item(args.text, args.task, args.kind, args.role)
            print("Filed {} ({}{}).".format(i["id"], i["kind"], ", " + i["task"] if i["task"] else ""))
        elif args.cmd == "done":
            i = set_item(args.id.upper(), "done", args.note)
            print("Closed {}.".format(i["id"]))
        else:
            rows = load_items() if args.all else [i for i in load_items() if i["status"] in ("open", "sent")]
            for i in rows:
                print("{} {:5} {:10} {} ({}) {}".format(i["id"], i["status"], i["kind"], taskid.short(i["task"]) or "-",
                                                      i["role"], i["text"][:220]))
            if not rows:
                print("No open items.")
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
