#!/usr/bin/env python3
"""The hub's actions and queues: what the side-panel buttons and the Fock and Hartree windows do, the lab master's
queue, Hartree's queue, and the refresh, banner and queue ticks. hub/server.py loads this file and loads it again whenever it changes (checked
on every request and tick), so new buttons and queue rules work without restarting the hub. A version that fails
to load is logged and announced, and the last good one keeps running.

    POST /api/action, /api/upload   post: act (desk, board, library, slides), fock_act (the Fock window),
                                    hartree_act (the Hartree window; new searches from the side panel too),
                                    memory_act (the Memory window: the user's decisions on the lab's memory)
    GET /api/memory                 what the Memory window shows (hub/memory.py window)
    the nightly memory run          nightly_check (in local_tick): about 3 am, or at the next launch (hub/nightly.py)
    the lab master's one slot       lab_next: the user's asks first (Make it work, Review it again, requests typed while
                                    he was busy; oldest first), then auto-review, then the daily deck and paper notes
    Hartree's one slot              hartree_next: Fock's work orders and every list thread's waiting turns, oldest first
    ticks (hub/server.py's loops)   refresh_tick (state, every minute), local_tick (banners, 10 s), fock_tick (2 s)

What must outlive a reload lives in hub/server.py (`hub` below): the process registry (hub.reviewing, hub.hartree,
hub.fock), the locks and events, and the click guards. This module keeps nothing between calls; lasting records
are files in hub/lab/ (auto-review.json, card-reviews.json, requests.json, actions.log).
"""
import glob
import hashlib
import importlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
import time
import urllib.parse

import server as hub    # the shell, never reloaded: running processes, locks and guards survive this file's reloads
import site_config                  # site.env: the owner and the clusters; reloaded first, so the helpers below see it
importlib.reload(site_config)
import board
import projects
import questions
import readinglists
import deck as decks
import library
import notebooks
import ui_state
import memory                       # the lab's memory (hub/memory.py)
import taskid                       # task names: <CODE><NNN>-<slug> (hub/taskid.py)
import nightly                      # its nightly run (hub/nightly.py)
import build as builds              # the builder: hub fixes as reviewed code changes (hub/build.py)
import outlines                     # plans in two steps: the decisions first, then the drafts (hub/outlines.py)
import gallery                      # the Images window: the user's attached images (hub/gallery.py)
import usage                        # Claude usage limits in the side panel (hub/usage.py)
import reviewhold                   # his reviews held while their task's researcher runs (put-review)
import reviewsend                   # reviews he finished but didn't upload, and one retry of a cut-off review
import builder                     # the builder chat: Claude Code in the office (hub/builder.py)
for _helper in (board, projects, questions, readinglists, decks, library, memory, nightly, builds, outlines, gallery, usage,
                builder, reviewhold, reviewsend):
    importlib.reload(_helper)       # the helpers as they are on disk now, so new code here can use new helpers

HERE = hub.HERE
LAB = board.LAB                     # RCC_LAB_DIR moves it for a test server
DRY_RUN = hub.DRY_RUN               # a test server: hub/rcc commands are reported, not run; no banners
BOARD_ACTIONS = ("notif-dismiss", "todo-add", "todo-edit", "todo-toggle", "todo-delete", "todo-send", "milestone-add", "milestone-toggle",
                 "milestone-delete", "milestone-share", "item-done", "item-send", "item-to-board",
                 "item-build", "build-merge", "build-discard")
CARD_QUEUE = os.path.join(LAB, "card-reviews.json")   # out-of-date cards the user sent back to the lab master
REQUESTS = os.path.join(LAB, "requests.json")         # requests the user typed while the lab master was busy
AUTO = os.path.join(LAB, "auto-review.json")          # auto-review: the user's switch, today's count, what was reviewed
AUTO_DELAY = float(os.environ.get("RCC_AUTO_REVIEW_DELAY") or 300)   # seconds after the newest waiting report
AUTO_CAP = int(os.environ.get("RCC_AUTO_REVIEW_CAP") or 12)          # reviews he starts on his own, per day
LOST = ("The hub restarted during the lab master's run, so his answer was lost. Click Make it work to send the note "
        "again.")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def log(entry):
    with open(os.path.join(LAB, "actions.log"), "a") as f:
        f.write(json.dumps(dict(entry, time=now())) + "\n")


def run(args, timeout=180):
    if DRY_RUN and args[0] == "hub/rcc":
        return True, "(dry run) " + " ".join(args)
    out = subprocess.run(args, cwd=HERE, capture_output=True, text=True, timeout=timeout)
    return out.returncode == 0, (out.stdout + out.stderr).strip()[-2000:]


def first_line(path):
    with open(path, errors="replace") as f:
        for line in f:
            line = line.strip().lstrip("#*- ").strip().replace("**", "").replace("`", "")   # banners show plain text
            if line and not re.match(r"(?i)ready:\s*yes\b", line):     # skips a Make it work answer's Ready line
                return line[:140]
    return ""


def current_state():
    with open(ui_state.OUT) as f:
        return json.load(f)


# ---------- stopping a run (the user's Stop and Edit, 2026-12-04) ----------

def stop_tree(proc, grace=6):
    """End a run the user stopped: its launcher, Claude and every tool process under them. SIGTERM first, so the launcher's
    EXIT trap frees the thread (no partial reply, no activity); SIGKILL for what's left after `grace` seconds. Marks the
    Popen (rcc_stopped) so the code waiting on it knows the user stopped it. Returns True when the run has ended."""
    if not proc or proc.poll() is not None:
        return True
    proc.rcc_stopped = True
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    kids = {}
    for line in out.splitlines():
        try:
            pid, ppid = (int(x) for x in line.split())
        except ValueError:
            continue
        kids.setdefault(ppid, []).append(pid)
    tree, todo = [], [proc.pid]
    while todo:                                         # the run and its descendants, as they are now
        pid = todo.pop()
        tree.append(pid)
        todo += kids.get(pid, [])
    for pid in tree:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    try:
        proc.wait(grace)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(0.5)                                     # the launcher's EXIT trap (started after the snapshot) finishes
    for pid in tree:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        return False
    return True


class PidProc:
    """A run a previous hub started (its runner's pid is in the agent's activity file), shaped like a Popen for
    stop_tree."""
    def __init__(self, pid):
        self.pid = int(pid)

    def poll(self):
        try:
            os.kill(self.pid, 0)
            return None
        except OSError:
            return 0

    def wait(self, timeout=None):
        end = time.time() + (timeout or 0)
        while self.poll() is None:
            if timeout is not None and time.time() > end:
                raise subprocess.TimeoutExpired("pid {}".format(self.pid), timeout)
            time.sleep(0.2)
        return 0


def running_turn(slot, key, activity, field):
    """The run working on this thread or list: the hub's own, or one a previous hub started. None if there's none."""
    if slot.get(key[0]) == key[1] and slot.get("proc") and slot["proc"].poll() is None:
        return slot["proc"]
    act = activity()
    if act.get(field) == key[1] and act.get("pid"):
        return PidProc(act["pid"])
    return None


# ---------- the lab master's runs (one at a time, in hub.reviewing) ----------

def lab_busy():
    return bool(hub.reviewing["proc"] and hub.reviewing["proc"].poll() is None)


def lab_run(args, out, what):
    """Start one lab master run in his slot; its output goes to `out`. Callers hold hub.lab_lock and checked he's free."""
    with open(out, "w") as f:
        proc = subprocess.Popen(args, cwd=HERE, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
    hub.reviewing.update(proc=proc, what=what, started=now(), thread=None, paper=None)
    return proc


def keep_when_done(proc, part, final, what, todo=None, then=None, auto=False):
    """The office keeps showing the previous plan or review until the new one is complete; a run that
    ends without output changes nothing. Every finished one is also kept in hub/lab/history/
    (<time>-<what>.md; -review-auto.md for a review he started on his own).
    then(saved): called with the History file, or None when the run ended without output; a sentence it returns
    goes on the banner.
    Reviews he finished but didn't upload (a run cut off before its uploads) go to the cluster here, so the
    station stops listing them as unreviewed and the desk shows their cards (hub/reviewsend.py)."""
    since = time.time() - 5

    def wait():
        proc.wait()
        try:
            sent, failed, held, refused = send_reviews()
            if os.path.isfile(part) and os.path.getsize(part) > 0:
                history = os.path.join(LAB, "history")
                os.makedirs(history, exist_ok=True)
                saved = os.path.join(history, "{}-{}{}.md".format(time.strftime("%Y%m%d-%H%M%S"), what, "-auto" if auto else ""))
                shutil.copy(part, saved)
                os.replace(part, final)
                if todo:                                    # the answer to a to-do the user sent him
                    board.add_answer(todo, "lab master", os.path.relpath(saved, HERE))
                if then:
                    then(saved)
            else:
                if os.path.isfile(part):
                    os.remove(part)
                name = "automatic review" if auto else what
                if getattr(proc, "rcc_stopped", False):
                    text = "You stopped his {} run; the previous one is still on the panel.".format(name)
                elif reviewsend.run_end(since) == "error_max_turns":
                    text = "His {} run ran out of steps before he finished.".format(name)
                elif reviewsend.run_end(since) in reviewsend.CUT_OFF:
                    text = "His {} run broke off before he finished.".format(name)
                else:
                    text = "The {} run ended without output; the previous one is still on the panel.".format(name)
                extra = then(None) if then else None
                hub.notify("Lab master", " ".join(x for x in (text, sent_note(sent, failed, held, refused), extra)
                                                  if isinstance(x, str) and x))
                return
            if failed or held or refused:                   # a finished run: only an upload that didn't go needs saying
                hub.notify("Lab master", sent_note(sent, failed, held, refused))
        finally:
            hub.refresh_now.set()
    threading.Thread(target=wait, daemon=True).start()


def send_reviews():
    """Upload the reviews he finished that the cluster still lists as unreviewed, checked against the clusters as
    they are now (not the panel's last copy: a report that just arrived must not count as reviewed). Returns
    (sent, failed, held, refused) task ids (held: its researcher is running; refused: a report he hasn't fetched would
    have counted as reviewed, hub/reviewhold.py); logged when there were any."""
    if DRY_RUN:
        return [], [], [], []
    try:
        if not reviewsend.unsent(cached_state()):           # the panel's copy says nothing waits: no SSH needed
            return [], [], [], []
        fresh = {"floors": {name: ui_state.cluster_state(name, rcc) for name, rcc in ui_state.CLUSTERS.items()}}
        todo = reviewsend.unsent(fresh)
        sent, failed, held, refused = reviewsend.send(todo)
    except Exception as exc:                            # never in the way of the run's own ending
        print("sending his reviews failed:", exc)
        return [], [], [], []
    if todo:
        log({"action": "reviews-sent", "ok": not failed, "tasks": sent, "failed": failed, "held": held,
             "refused": refused, "message": "Sent his unsent reviews to the cluster: {}{}{}{}.".format(
                 ", ".join(taskid.short(t) for t in sent) or "none",
                 "; held while the researcher runs: " + ", ".join(taskid.short(t) for t in held) if held else "",
                 "; kept, a newer report there not fetched: " + ", ".join(taskid.short(t) for t in refused)
                 if refused else "",
                 "; failed: " + ", ".join(taskid.short(t) for t in failed) if failed else "")})
    return sent, failed, held, refused


def send_held(state):
    """After each refresh: reviews put-review held while their task's researcher ran go to the cluster once it has
    finished (hub/reviewhold.py). put-review asks the station again, in the background; a banner says when one went."""
    if DRY_RUN:
        return
    todo = reviewhold.due(state)
    if not todo:
        return

    def go():
        sent, failed, held, refused = reviewsend.send(todo)
        if sent or failed or refused:
            log({"action": "held-reviews-sent", "ok": not failed, "tasks": sent, "failed": failed, "held": held,
                 "refused": refused, "message": "Sent his reviews held while a researcher ran: {}{}{}.".format(
                     ", ".join(taskid.short(t) for t in sent) or "none",
                     "; not sent, a newer report there he hasn't fetched (his next review covers it): " +
                     ", ".join(taskid.short(t) for t in refused) if refused else "",
                     "; failed, tried again in 10 min: " + ", ".join(taskid.short(t) for t in failed) if failed else "")})
        if sent:
            hub.notify("Lab master", "The hub uploaded his review{} of {}, held while the researcher ran.".format(
                "s" if len(sent) > 1 else "", ", ".join(taskid.short(t) for t in sent)))
            hub.refresh_now.set()
    threading.Thread(target=go, daemon=True).start()


def sent_note(sent, failed, held=(), refused=()):
    """The banner's sentence about reviews the hub uploaded for him, or ""."""
    short = lambda ts: ", ".join(taskid.short(t) for t in ts)
    return " ".join(x for x in (
        "The hub sent the reviews he had finished ({}) to the cluster.".format(short(sent)) if sent else "",
        "His review of {} waits while the researcher runs; the hub uploads it when the run ends.".format(short(held)) if held else "",
        "His review of {} stayed here: a newer report there he hasn't fetched would have counted as reviewed; his "
        "next review covers both.".format(short(refused)) if refused else "",
        "Sending {} failed (is the SSH connection open?); it goes with his next run.".format(short(failed)) if failed else "") if x)


def mark_discussion(thread, **flags):
    """Set (or, with None, clear) flags on a Discuss thread: stopped_turn and took_back, after the user's Stop or Edit."""
    try:
        with open(thread) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    for k, v in flags.items():
        data.pop(k, None) if v is None else data.__setitem__(k, v)
    tmp = thread + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, thread)


def stopped_note(thread):
    """The line that opens his next Discuss turn after the user stopped one (and clears the flags), or ""."""
    try:
        data = json.load(open(thread))
    except (OSError, ValueError):
        return ""
    if not data.get("stopped_turn"):
        return ""
    mark_discussion(thread, stopped_turn=None, took_back=None)
    return (f"({site_config.OWNER} stopped your previous answer before you finished. What you changed during it stays changed." +
            (" They took back the message it was answering: ignore it." if data.get("took_back") else "") + ")\n\n")


def add_message(thread, who, text):
    """Append one message to a Discuss thread (hub/lab/discuss/<task>.json)."""
    try:
        with open(thread) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {"task": os.path.basename(thread)[:-5], "messages": []}
    data["messages"].append({"who": who, "text": text, "time": now()})
    tmp = thread + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, thread)


def keep_reply(proc, part, thread):
    """When the lab master's Discuss turn ends, add his answer to the thread."""
    def wait():
        proc.wait()
        with hub.lab_lock:                              # Edit rewrites the thread under this lock too
            keep(proc, part, thread)
        hub.refresh_now.set()

    def keep(proc, part, thread):
        text = open(part, errors="replace").read().strip() if os.path.isfile(part) else ""
        if getattr(proc, "rcc_stopped", False):         # The user pressed Stop (or Edit, which takes the message back)
            if not getattr(proc, "rcc_taken_back", False):
                add_message(thread, "lab master", "(You stopped him before he answered.)")
            mark_discussion(thread, stopped_turn=True)
        else:
            add_message(thread, "lab master", text or "(He ended without an answer. Try again.)")
        if os.path.isfile(part):
            os.remove(part)
    threading.Thread(target=wait, daemon=True).start()


STOP_MARK = "(You stopped him before he answered.)"


def lab_stop_act(body):
    """The lab master's Stop (side panel and discussions), and Edit on a Discuss message he hasn't answered: it leaves
    the thread and its text goes back into the user's box (his run on it is stopped first). Returns (ok, message, extra)."""
    if body.get("action") == "lab-stop":
        with hub.lab_lock:
            if not lab_busy():
                return False, "He isn't running anything.", {}
            what = hub.reviewing.get("what") or "run"
            if not stop_tree(hub.reviewing["proc"]):
                return False, "He didn't stop; try again in a moment.", {}
        hub.refresh_now.set()
        label = {"auto-review": "review", "discuss": "answer"}.get(what, what)
        return True, "Stopped his {}. What he finished stays; the rest of that run is dropped.".format(label), {}
    try:                                                # discuss-edit: the thread, as the Discuss action finds it
        slug = body.get("project")
        full = "project-" + slug if slug else board.resolve_task(str(body.get("task") or ""))[0]
    except ValueError as exc:
        return False, str(exc), {}
    thread = os.path.join(LAB, "discuss", full + ".json")
    with hub.lab_lock:
        proc = hub.reviewing.get("proc")
        if lab_busy() and hub.reviewing.get("thread") == thread:
            proc.rcc_taken_back = True                  # his reply thread adds no "you stopped him" line
            if not stop_tree(proc):
                return False, "He didn't stop; try again in a moment.", {}
        try:
            data = json.load(open(thread))
        except (OSError, ValueError):
            return False, "No discussion here yet.", {}
        msgs = data.get("messages") or []
        i = len(msgs) - 1
        while i >= 0 and msgs[i].get("who") == "lab master" and msgs[i].get("text") == STOP_MARK:
            i -= 1
        if i < 0 or msgs[i].get("who") != site_config.OWNER:
            return False, "He has already answered; send a new message instead.", {}
        text = msgs[i].get("text") or ""
        data["messages"] = msgs[:i]                     # the message and any "you stopped him" line after it
        data.update(stopped_turn=True, took_back=True)  # he had it in his session: the next turn ignores it
        tmp = thread + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
        os.replace(tmp, thread)
    hub.refresh_now.set()
    return True, "Your message is back in the box.", {"taken": text}


def write_note(pid, locked=False):
    """Start Hartree reading one library PDF and writing its note (hub/hartree note), in his slot: one Hartree run at
    a time, so a busy Hartree leaves it queued and hartree_next starts it. 2026-12-06: notes moved from the lab
    master, whose queue made them wait behind every review and request."""
    if not locked:
        with hub.fock_lock:
            return write_note(pid, locked=True)
    if hartree_busy():
        return False, "Hartree is busy; the note is queued and starts when he's free."
    with open(os.path.join(readinglists.LIT, "last-note.txt"), "w") as f:
        hub.hartree["proc"] = subprocess.Popen(hub.HARTREE + ["note", pid], cwd=HERE, stdin=subprocess.DEVNULL,
                                               stdout=f, stderr=subprocess.STDOUT)
    hub.hartree["paper"] = pid
    hub.note_tries[pid] = time.time()
    hub.refresh_now.set()
    return True, "Hartree is reading the paper; his note appears in a few minutes."


def write_deck(deck_id):
    """Start the deck writer (a lab master run in deck mode); one lab master run at a time."""
    if not re.fullmatch(r"(daily|meeting)-[0-9-]+-(me|group)", deck_id or "") or \
            not os.path.isfile(os.path.join(decks.DECKS, deck_id + ".json")):
        return False, "No such deck."
    with hub.lab_lock:
        if lab_busy():
            return False, "The lab master is busy; ask again when he's back at his desk."
        lab_run(hub.LABMASTER + ["deck", deck_id], os.path.join(LAB, "last-deck.txt"), "deck")
    hub.deck_writes[deck_id] = time.time()
    hub.refresh_now.set()
    return True, "The lab master is writing the narrative; it fills in within a few minutes."


def start_review(auto=False):
    """hub/labmaster review in his slot, for the Review button or on his own (auto-review): his summary lands as
    the latest review and in History, with a banner. The reports waiting now count as reviewed for auto-review
    until they change. A review cut off before he finished (out of turns) is tried once more for what still waits
    (hub/reviewsend.py; auto_review_check starts it). Callers hold hub.lab_lock and checked he's free."""
    waiting = waiting_reports(cached_state())
    with board.editing(AUTO, {}) as a:
        a.setdefault("covered", {}).update(waiting)
        a["last"] = {"time": now(), "tasks": sorted(waiting), "auto": auto}
        if auto:
            a["count"] = a.get("count", 0) + 1
        reviewsend.start(a)                     # the one retry of a cut-off review, if this is it
    part = os.path.join(LAB, "last-review.txt.part")
    since = time.time() - 5
    proc = lab_run(hub.LABMASTER + ["review"], part, "auto-review" if auto else "review")
    started, tasks = now(), sorted(waiting)
    if auto:                                    # the timeline marks his passes and cards from this run "(auto)"
        log({"action": "auto-review", "auto": True, "ok": True, "tasks": tasks, "started": started,
             "message": "The lab master started reviewing on his own: {}.".format(", ".join(taskid.short(t) for t in tasks) or "nothing listed")})

    def done(saved):
        if auto:
            log({"action": "auto-review-done", "auto": True, "ok": bool(saved), "tasks": tasks, "started": started,
                 "message": os.path.relpath(saved, HERE) if saved else "ended without output"})
        if saved or getattr(proc, "rcc_stopped", False) or reviewsend.run_end(since) not in reviewsend.CUT_OFF:
            return None
        with board.editing(AUTO, {}) as a:
            return reviewsend.plan_retry(a, tasks, time.time())
    keep_when_done(proc, part, os.path.join(LAB, "last-review.txt"), "review", then=done, auto=auto)


def review_card(task, cluster, why):
    """Review it again, on an out-of-date desk card: the lab master rereads one task and rewrites its card
    (hub/labmaster card), in his slot. Queued while he's busy; lab_next starts it once he's free."""
    with board.editing(CARD_QUEUE, {"queue": []}) as d:
        if any(q["task"] == task for q in d["queue"]) or (d.get("running") or {}).get("task") == task:
            return True, "Already asked; he reviews this card when he's free."
        d["queue"].append({"task": task, "cluster": cluster, "why": why, "asked": now()})
    if lab_next() == "card" and (board.load(CARD_QUEUE, {}).get("running") or {}).get("task") == task:
        return True, "The lab master is on his way to review this card again."
    return True, "The lab master is busy; he reviews this card when he's free."


def start_card_review(q):
    """The oldest queued card review. His answer lands as his latest review."""
    with board.editing(CARD_QUEUE, {"queue": []}) as d:
        d["queue"] = [x for x in d["queue"] if x != q]
        d["running"] = dict(q, started=now())
    waiting = waiting_reports(cached_state())
    if q["task"] in waiting:                    # auto-review doesn't redo a report this run covers
        with board.editing(AUTO, {}) as a:
            a.setdefault("covered", {})[q["task"]] = waiting[q["task"]]
    part = os.path.join(LAB, "last-review.txt.part")
    proc = lab_run(hub.LABMASTER + ["card", q["task"], q["cluster"], q.get("why") or ""], part, "card")

    def done(saved):
        with board.editing(CARD_QUEUE, {"queue": []}) as d:
            d["running"] = None
    keep_when_done(proc, part, os.path.join(LAB, "last-review.txt"), "review", then=done)


def request_prompt(body):
    """A request as the lab master gets it (a typed ask, a reply to his latest plan or review, a shared to-do, a plan
    choice on a card): (prompt, message), or (None, why not)."""
    text = (body.get("text") or "").strip()
    if len(text) < 10:
        return None, "Describe what you want in a sentence or two."
    prompt, msg = text, "The lab master is planning your request. The plan and any drafted tasks will land on your desk."
    proj = body.get("project")
    if proj == "new":
        prompt = "This request starts a new project: create it first (hub/rcc lab project new) and file the drafts there. " + text
    elif proj in projects.load_index()["projects"]:
        prompt = ("This request is for project {0}: read hub/lab/projects/{0}.md first, put \"project\": \"{0}\" in each draft, "
                  "and update the page. ").format(proj)
        if projects.load_index()["projects"][proj].get("status") == "done":
            prompt += ("The project is marked done: this may open a new direction for it. Start from what it found "
                       f"(its page and finished tasks); it reopens when {site_config.OWNER} creates its first new task. ")
        prompt += text
    if body.get("about") in ("last_plan", "last_review"):   # The user answering his latest plan or review
        kind = body["about"][5:]
        try:
            with open(os.path.join(LAB, "last-{}.txt".format(kind))) as f:
                earlier = f.read()[-8000:]
        except OSError:
            return None, "That {} is gone.".format(kind)
        prompt = ("{owner} is replying to your latest {} (hub/lab/last-{}.txt), quoted below. Act on the reply: "
                  "update open items (hub/rcc lab item), drafts or notes as needed.\n\n{}\n\n{owner}'s reply: {}").format(
            kind, kind, earlier, text, owner=site_config.OWNER)
        msg = "Sent to the lab master. His answer appears as his latest plan."
    return prompt, msg


def start_request(job):
    """One request in his slot (callers hold hub.lab_lock and checked he's free). His answer lands as the latest plan.
    A plan request runs in two steps (hub/outlines.py): outline mode returns only the decisions, which become a desk
    card; after the user decides them, a draft job drafts exactly that. Replies to his latest plan or review run as is."""
    with open(os.path.join(LAB, "last-request.txt"), "w") as f:
        f.write(job["shown"])
    part = os.path.join(LAB, "last-plan.txt.part")
    if job.get("draft"):
        args = ["draft", job["draft"]]
    elif job.get("outline"):
        args = ["outline", job["prompt"]]
    else:
        args = [job["prompt"]]
    proc = lab_run(hub.LABMASTER + args, part, "plan")

    def then(saved):
        if job.get("draft"):
            outlines.set_status(job["draft"], "drafted" if saved else "waiting", plan=os.path.relpath(saved, HERE) if saved else None,
                                **({} if saved else {"choices": None}))
        elif job.get("outline") and saved:
            take_outline(saved, "request", request=job.get("shown") or "", project=job.get("project"))
    keep_when_done(proc, part, os.path.join(LAB, "last-plan.txt"), "plan", todo=job.get("todo"), then=then)


def take_outline(saved, source, request="", slug=None, project=None):
    """The outline at the end of his answer becomes a desk card; None when his answer has none (or it's malformed)."""
    try:
        with open(saved) as f:
            o = outlines.parse(f.read())
        return outlines.create(o, source, request=request, slug=slug, project=project, plan=os.path.relpath(saved, HERE)) if o else None
    except (OSError, outlines.OutlineError) as exc:
        print("outline not kept:", exc)
        return None


def start_queued_request(job):
    with board.editing(REQUESTS, {"queue": []}) as d:
        d["queue"] = [x for x in d["queue"] if x != job]
    start_request(job)


def lab_next(state=None, auto_due=None):
    """Start the lab master's next run if he's free. The user's asks go first, oldest first: Make it work hand-overs,
    Review it again, and requests typed while he was busy. Then, from the refresher (which passes the lab state):
    a review he starts on his own (auto_due, from auto_review_check), then the daily deck's narrative (library notes
    are Hartree's since 2026-12-06: hartree_next). Returns what started, or None."""
    with hub.lab_lock:
        if lab_busy():
            return None
        asks = []
        slug = questions.next_handover()
        if slug:
            asks.append(((questions.load_thread(slug).get("handover") or {}).get("time") or "", "handover", slug))
        for kind, path in (("card", CARD_QUEUE), ("request", REQUESTS)):
            queue = board.load(path, {}).get("queue") or []
            if queue:
                asks.append((queue[0].get("asked") or "", kind, queue[0]))
        if asks:
            _, kind, item = min(asks, key=lambda a: a[0])
            {"handover": start_handover, "card": start_card_review, "request": start_queued_request}[kind](item)
            hub.refresh_now.set()
            return kind
        if state is None:
            return None
        if auto_due:
            start_review(auto=True)
            hub.refresh_now.set()
            return "auto-review"
        if DRY_RUN:                                         # a test server leaves decks and notes to the real one
            return None
        daily = (state.get("decks") or {}).get("daily") or {}
        deleted = board.load(os.path.join(decks.DECKS, "seen.json"), {}).get("deleted")
        if daily.get("id") and not daily.get("empty") and daily.get("narrative_status") == "pending" \
                and daily["id"] not in hub.deck_writes and daily["id"] != deleted:
            return "deck" if write_deck(daily["id"])[0] else None      # once per day, and only when something happened
    return None


# ---------- auto-review: he reviews waiting reports on his own ----------

def cached_state():
    """ui/state.json as last written (read again only when the file changed)."""
    try:
        stamp = os.stat(ui_state.OUT).st_mtime_ns
    except OSError:
        return {}
    if _cache.get("stamp") != stamp:
        try:
            _cache.update(state=current_state(), stamp=stamp)
        except (OSError, ValueError):
            return _cache.get("state") or {}
    return _cache["state"]


_cache = {}


def report_sig(t):
    """What a waiting report is: a new step, status or report text changes it."""
    keys = ("step", "last_role", "status", "report_status", "report_file", "report_text")
    return hashlib.sha1(json.dumps([t.get(k) for k in keys]).encode()).hexdigest()[:12]


def waiting_reports(state):
    """Tasks whose newest report waits for his review (the station's needs_review), and what each report is.
    Not while a researcher is still working on the task."""
    return {t["id"]: report_sig(t) for d in (state.get("floors") or {}).values() for t in d.get("tasks") or []
            if t.get("id") and t.get("needs_review") and not t.get("researcher_active")}


def auto_review_check(state):
    """Auto-review's bookkeeping after each refresh, in hub/lab/auto-review.json (the office shows it). Returns the
    tasks to review now, or None. The trigger: the user's switch is on; some waiting report hasn't been covered by a
    review since it last changed (a review that ends with the same reports still waiting doesn't repeat, until
    something new arrives); the newest of them was first seen AUTO_DELAY ago (steps that finish together make one
    review); and fewer than AUTO_CAP ran today (a banner says when the cap stops one, once a day). Whether he's
    free, and what goes before him, is lab_next's."""
    waiting, t0, today = waiting_reports(state), time.time(), time.strftime("%Y-%m-%d")
    present = {t.get("id") for d in (state.get("floors") or {}).values() for t in d.get("tasks") or []}
    with board.editing(AUTO, {}) as a:
        a.setdefault("on", True)
        a.update(cap=AUTO_CAP, delay=AUTO_DELAY)
        if a.get("day") != today:
            a.update(day=today, count=0)
        seen = {k: v for k, v in (a.get("seen") or {}).items()    # (report, first seen); kept while its cluster is offline
                if (waiting.get(k) == v[0] or k not in present) and t0 - v[1] < 7 * 86400}
        for k, sig in waiting.items():
            seen.setdefault(k, [sig, t0])
        covered = a.get("covered") or {}
        new = sorted(k for k, sig in waiting.items() if covered.get(k) != sig)
        due = max(seen[k][1] for k in new) + AUTO_DELAY if new else None
        a.update(seen=seen, waiting=new, due=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(due)) if due else None)
        retry = reviewsend.retry_due(a, waiting, t0)   # a cut-off review's second try: not held by the switch or the cap
        if retry:
            return retry
        if not (a["on"] and new) or t0 < due:
            return None
        if a["count"] >= AUTO_CAP:
            if a.get("capped") != today:
                a["capped"] = today
                hub.notify("Lab master", "Auto-review is paused until tomorrow: he reviewed on his own {} times today. "
                           "Click Ask him to review to send him yourself.".format(a["count"]))
            return None
        return new


def restate(state):
    """ui/state.json again when auto-review's status changed in this refresh (the build ran before the check), so
    the office shows it now rather than a minute later."""
    lab = state.get("lab_master")
    status = ui_state.auto_review_state()
    if lab is None or lab.get("auto_review") == status:
        return
    lab["auto_review"] = status
    with hub.lock:
        tmp = ui_state.OUT + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f, indent=1)
        os.replace(tmp, ui_state.OUT)


def auto_switch(on):
    with board.editing(AUTO, {}) as a:
        a["on"] = bool(on)
    hub.refresh_now.set()
    return True, ("Auto-review is on: he reviews new reports on his own while the app is open." if on else
                  "Auto-review is off: he reviews when you ask.")


# ---------- the side panel's refresh and banners ----------

def restart_station(cluster):
    """A station that died (its login node rebooted, or the process was killed) is started again. Not one
    the user stopped on purpose, and at most one try per 15 minutes; a banner says how it went. Its status is read
    first: one whose check only ran long (a busy login node) is RUNNING again by then and is left alone, and one
    whose process is alive but stuck gets a banner instead of a second station beside it."""
    hub.station_restarts[cluster] = time.time()

    def go():
        try:
            status = subprocess.run(["hub/rcc", cluster, "status"], cwd=HERE, capture_output=True, text=True,
                                    timeout=120).stdout.split("\n", 1)[0]
        except (OSError, subprocess.TimeoutExpired):
            return                      # the cluster isn't answering; the next try comes in 15 minutes
        if " RUNNING" in status and "NOT RUNNING" not in status:
            return
        old = re.search(r"NOT RUNNING on (\S+) \(pid (\d+)\), last check (\d+) s", status)
        if old:
            host, pid, age = old.groups()
            try:
                alive = "station.py" in subprocess.run(
                    ["ssh", cluster, '[ "$(hostname)" = {} ] && ps -o args= -p {}'.format(shlex.quote(host), pid)],
                    capture_output=True, text=True, timeout=60).stdout
            except (OSError, subprocess.TimeoutExpired):
                return
            if alive:
                hub.notify("Station", "The {} station hasn't checked for {} min, but its process is still alive (pid {} "
                           "on {}), so the hub left it running.".format(cluster.title(), int(age) // 60, pid, host))
                return
        try:
            r = subprocess.run(["hub/rcc", cluster, "start"], cwd=HERE, capture_output=True, text=True, timeout=120)
            up = "RUNNING" in r.stdout and "NOT RUNNING" not in r.stdout.split("\n", 1)[0]
        except (OSError, subprocess.TimeoutExpired):
            up = False
        hub.notify("Station", "The {} station had stopped; the hub started it again.".format(cluster.title()) if up else
                   "The {} station has stopped and the hub couldn't start it. Run: hub/rcc {} start".format(cluster.title(), cluster))
        hub.refresh_now.set()
    threading.Thread(target=go, daemon=True).start()


def library_state():
    return {"papers": sorted(library.load().values(), key=lambda p: p.get("added", ""), reverse=True)}


def notify_desk(state):
    """A banner for each new approval or decision on the user's desk (plans are announced by local_tick)."""
    seen = hub.seen
    items = {(i["cluster"], i["task"], i["kind"]): i for i in state.get("inbox", []) if i["kind"] != "plan"}
    if quiet():                                     # maintenance: take stock only
        seen["desk"] = set(items)
        return
    for key in sorted(set(items) - seen.get("desk", set(items))):
        hub.notify("On your desk", "{} ({})".format(items[key]["text"], key[0].title()))
    seen["desk"] = set(items)
    out = {c for c, d in (state.get("floors") or {}).items() if (d.get("claude") or {}).get("signed_in") is False}
    for c in sorted(out - seen.get("signed_out", out)):  # researchers can't start there (station.claude_auth)
        hub.notify("Claude signed out", "{}: researchers can't start until you sign in again (in Terminal: ssh {}, then claude auth login).".format(c.title(), c))
    seen["signed_out"] = out


JOB_ENDS = {"TIMEOUT": "timed out", "OUT_OF_MEMORY": "ran out of memory", "FAILED": "failed", "NODE_FAIL": "failed (node failure)",
            "CANCELLED": "was cancelled"}


def banner(title, text):
    """A macOS banner alone (hub.notify also adds a list entry; these callers add theirs with a kind and a link)."""
    if DRY_RUN:
        return
    script = "display notification {} with title {}".format(json.dumps(text[:220], ensure_ascii=False),
                                                           json.dumps(title, ensure_ascii=False))
    subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def quiet():
    """hub/lab/quiet-until holds a Unix time: until then the job and task banners only take stock (the builder sets it
    while renaming or moving task folders, so nothing is announced twice)."""
    try:
        with open(os.path.join(LAB, "quiet-until")) as f:
            return time.time() < float(f.read().strip() or 0)
    except (OSError, ValueError):
        return False


def notify_results(state):
    """The station's verdicts in the Notifications list and as macOS banners, for the office's scenes. Each job checked since the last pass: converged or stopped cleanly is good news; failed, timed out or not
    converged is trouble; several of one task in a pass make one line. And each task that became done. The first pass
    after a start only takes stock."""
    seen = hub.seen
    checks = set(glob.glob(os.path.join(ui_state.RESULTS, "*", ".rcc", "checks", "*.json")))
    if quiet():                                     # maintenance (renamed tasks): take stock, announce nothing
        seen["checks"] = checks
        seen["done"] = {t["id"] for d in (state.get("floors") or {}).values() for t in d.get("tasks", []) if t.get("status") == "done"}
        return
    fresh = sorted(checks - seen["checks"]) if "checks" in seen else []
    seen["checks"] = checks
    floors = state.get("floors") or {}
    where = {t["id"]: c.title() for c, d in floors.items() for t in d.get("tasks", [])}
    ended = {}
    for path in fresh:                                  # results/<task>/.rcc/checks/<job>.json
        task = path.split(os.sep)[-4]
        c = board.load(path, {})
        verdict = ("converged" if c.get("converged") else "stopped cleanly before the time limit" if c.get("clean_stop")
                   else JOB_ENDS.get(c.get("sacct_state"), "didn't converge"))
        ended.setdefault(task, []).append((os.path.basename(path)[:-5], verdict, c.get("calc_type") or ""))
    for task, jobs in sorted(ended.items()):
        head = "{} ({})".format(taskid.short(task), where.get(task, "cluster"))
        if len(jobs) == 1:
            job, verdict, calc = jobs[0]
            text = "{}: job {} {}{}.".format(head, job, verdict, " ({})".format(calc) if calc else "")
        else:
            counts = {}
            for _, verdict, _ in jobs:
                counts[verdict] = counts.get(verdict, 0) + 1
            text = "{}: {} jobs checked: {}.".format(head, len(jobs), ", ".join("{} {}".format(n, v) for v, n in counts.items()))
        verdicts = {v for _, v, _ in jobs}
        kind = ("trouble" if verdicts - {"converged", "stopped cleanly before the time limit", "was cancelled"} else
                "good" if verdicts - {"was cancelled"} else "info")
        board.add_notification("Jobs", text, kind, {"task": task})
        banner("Jobs", text)
    done = {t["id"]: t for d in floors.values() for t in d.get("tasks", []) if t.get("status") == "done"}
    for task in sorted(set(done) - seen.get("done", set(done))):
        text = "{} is done: {}.".format(taskid.short(task), (done[task].get("title") or task).rstrip("."))
        board.add_notification("Tasks", text, "good", {"task": task})
        banner("Tasks", text)
    seen["done"] = set(done)


def refresh_tick():
    """Every minute, or right after an action: ui/state.json, the notebooks, Fock's closed results, the lab
    master's queue (auto-review included), stations that died, and the click guards."""
    with hub.lock:                      # one refresh at a time; the file is replaced atomically
        importlib.reload(ui_state)      # pick up edits to the state and notebook builders without a restart
        importlib.reload(notebooks)
        state = ui_state.build()
        if not DRY_RUN:                 # a test server leaves the notebooks to the real one
            notebooks.build(state)
    _cache.clear()
    notify_desk(state)
    try:
        notify_usage(state)
    except Exception as exc:
        print("usage notification failed:", exc)
    try:
        notify_results(state)
    except Exception as exc:                        # the scenes are extras: never let them stop a refresh
        print("job notifications failed:", exc)
    try:                                            # tasks from Fock's questions that the user closed go back to him
        if questions.results_due(state):
            hub.fock_wake.set()
    except Exception as exc:
        print("Fock's results check failed:", exc)
    try:                                            # researchers' "lessons" become suggestions for the lab's memory,
        memory.ingest()                             # and their runs' use of facts (.rcc/memory.tsv) is counted
        memory.ingest_reads()
    except Exception as exc:
        print("memory ingest failed:", exc)
    try:
        due = auto_review_check(state)
    except Exception as exc:
        print("auto-review check failed:", exc)
        due = None
    lab_next(state, due)
    restate(state)
    try:
        send_held(state)
    except Exception as exc:
        print("sending held reviews failed:", exc)
    for c, d in (state.get("floors") or {}).items():          # bring back a station that died
        st = d.get("station") or {}
        if d.get("online") and st.get("host") and not st.get("running") and st.get("note") not in ("stopped", "once") \
                and time.time() - hub.station_restarts.get(c, 0) > 900 and not DRY_RUN:
            restart_station(c)
    on_desk = {i["task"] for i in state.get("inbox", [])}
    for guard in (hub.approved, hub.corrected):         # the station acted: the next desk item is a new decision
        for t in [t for t in guard if t not in on_desk]:
            guard.pop(t, None)


def notify_usage(state):
    """A banner once per limit when Claude usage passes 90% (at 100% the agents stop until it resets); again only
    after it reset (fell below 50%). The first pass after a restart only notes what's already past 90%."""
    first = "usage_warned" not in hub.seen
    warned = hub.seen.setdefault("usage_warned", set())
    for w in (state.get("usage") or {}).get("windows") or []:
        label, pct = w.get("label"), w.get("pct") or 0
        if pct < 50:
            warned.discard(label)
        elif pct >= 90 and label not in warned:
            warned.add(label)
            if not first:
                hub.notify("Claude usage", "{}: {}% used{}. At 100% the agents stop until it resets.".format(
                    label, round(pct), ", resets " + w["resets"] if w.get("resets") else ""))


def local_tick():
    """Every 10 s: a banner when Hartree finishes a reading list or the lab master finishes a plan or review; the
    nightly memory run when it's due."""
    try:
        nightly_check()
    except Exception as exc:
        print("nightly check failed:", exc)
    if not DRY_RUN:                                 # Claude usage limits: claude -p /usage every 5 minutes, no model call
        try:
            usage.check_if_due()
        except Exception as exc:
            print("usage check failed:", exc)
    seen = hub.seen
    if not DRY_RUN:
        try:
            builder_notices()
        except Exception as exc:
            print("builder notices failed:", exc)
    ready = {l["id"]: l for l in ui_state.literature_state()["lists"] if l.get("status") == "ready"}
    for lid in sorted(set(ready) - seen.get("lists", set(ready))):
        l = ready[lid]
        hub.notify("Hartree", "Reading list {} is ready: {} papers. {}".format(lid[:4], l["count"], l["prompt"][:100]))
    seen["lists"] = set(ready)
    for name, label in (("last-plan.txt", "Lab master's plan is on your desk."), ("last-review.txt", "Lab master's review is on your desk.")):
        path = os.path.join(LAB, name)
        stamp = os.path.getmtime(path) if os.path.isfile(path) and os.path.getsize(path) > 0 else None
        if name in seen and stamp and stamp != seen[name]:
            hub.notify("Lab master", label + " " + first_line(path))
        seen[name] = stamp
    if DRY_RUN:                                     # a test server never copies anything to the clusters
        return
    # Researchers read the standards, system pages and their part of the lab's memory from the clusters: copy them
    # over after each change (memory.py rewrites memory/cluster/index.json after every memory change).
    pages = ([os.path.join(HERE, "hub", "lab", "STANDARDS.md"), os.path.join(HERE, "hub", "lab", "memory", "cluster", "index.json")]
             + glob.glob(os.path.join(HERE, "hub", "lab", "systems", "*.md")))
    stamp = max([os.path.getmtime(p) for p in pages if os.path.isfile(p)] + [0])
    pending = [c for c in site_config.CLUSTERS if seen.get("standards-" + c) != stamp]
    for c in pending:
        if subprocess.run(["hub/rcc", c, "standards-sync"], cwd=HERE, capture_output=True, timeout=120).returncode == 0:
            seen["standards-" + c] = stamp          # a failed copy (no SSH) is retried on the next pass


# ---------- the lab's memory: the nightly run and the Memory window (hub/memory.py, hub/nightly.py) ----------

def nightly_busy():
    proc = getattr(hub, "nightly_proc", None)       # kept on the shell, so it outlives this file's reloads
    return bool(proc and proc.poll() is None)


def nightly_check():
    """About 3 am while the app is open, otherwise at the next launch. A test server runs it only with RCC_NIGHTLY=1."""
    if (DRY_RUN and os.environ.get("RCC_NIGHTLY") != "1") or nightly_busy() or not nightly.due():
        return
    start_nightly()


def start_nightly(force=False):
    os.makedirs(nightly.RUNS, exist_ok=True)
    with open(os.path.join(nightly.RUNS, "last-run.txt"), "w") as out:
        proc = subprocess.Popen(["python3", "hub/nightly.py", "run"] + (["--force"] if force else []), cwd=HERE,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
    hub.nightly_proc = proc

    def done():
        proc.wait()
        try:
            st = memory.nightly_state()
            status, cards, pages = st.get("status") or "", memory.waiting(), memory.waiting_pages()
            if status.startswith("failed") or status == "running":
                hub.notify("Lab memory", "The nightly memory run didn't finish ({}). Run it again from the Memory "
                           "window.".format(status if status != "running" else "it stopped"))
            elif st.get("filed") or st.get("pages"):
                seed = sum(1 for c in cards if c.get("seed"))
                text = "{} change{} wait for you in the Memory window{}".format(
                    len(cards), "" if len(cards) == 1 else "s", " ({} from the notebook)".format(seed) if seed else "")
                if pages:
                    text += "; {} project page edit{} to look at".format(len(pages), "" if len(pages) == 1 else "s")
                hub.notify("Lab memory", text + ".")
        finally:
            hub.refresh_now.set()
    threading.Thread(target=done, daemon=True).start()
    return proc


def memory_act(body):
    """The Memory window's buttons: the user's decisions, run in the hub (hub/memory.py refuses them in an agent's run)."""
    action, ident = body.get("action"), str(body.get("id") or "")
    name = str(body.get("name") or "")
    if action == "mem-approve":
        edit = body.get("edit") if isinstance(body.get("edit"), dict) else None
        memory.approve(ident, edit)
        message = "Approved{}.".format(" with your edits" if edit else "")
    elif action == "mem-reject":
        memory.reject(ident, str(body.get("note") or "")[:500])
        message = "Rejected. It won't be proposed again."
    elif action == "mem-remember":
        who = body.get("for") if isinstance(body.get("for"), list) else None
        fact, _ = memory.remember(str(body.get("description") or ""), str(body.get("text") or ""), who,
                                  body.get("project") or None, body.get("code") or None, body.get("cluster") or None)
        message = "Remembered as {}.".format(fact)
    elif action in ("mem-archive", "mem-restore", "mem-delete"):
        kind = action[4:]
        memory.direct(kind, name)
        message = {"archive": "Archived {}.", "restore": "Restored {}.", "delete": "Deleted {} for good."}[kind].format(name)
    elif action == "mem-undo":
        message = "Undid {} ({}).".format(ident, memory.undo(ident))
    elif action == "mem-page-keep":
        memory.page_keep(ident)
        message = "Kept."
    elif action == "mem-page-undo":
        memory.page_undo(ident)
        message = "The page is back as it was before that edit."
    elif action == "mem-edit":
        fields = body.get("fact") if isinstance(body.get("fact"), dict) else {}
        memory.edit_fact(name, fields, archived=bool(body.get("archived")))
        message = "Saved. The agents it's for read the new text from their next run."
    elif action == "mem-keep":
        memory.keep_fact(name)
        message = "Kept. It won't come up as archive? for {} days.".format(memory.KEEP_DAYS)
    elif action == "mem-purge":
        n = memory.purge_rejected(None if body.get("all") else [ident])
        message = "Purged {} rejected card{}. The same changes still won't be proposed again.".format(n, "" if n == 1 else "s")
    elif action == "mem-run":
        if nightly_busy():
            return False, "The memory run is going already.", {}
        start_nightly(force=True)
        message = "The memory run started; its cards show here when it's done (a few minutes when there's news)."
    elif action == "mem-ask":
        return memory_ask(ident, str(body.get("to") or ""), str(body.get("suggestion") or ""), str(body.get("text") or ""))
    else:
        return False, "Unknown memory action.", {}
    return True, message, {}


# ---------- who a memory card came from, and asking them about it (2026-12-04) ----------

ASKER = {"labmaster": "the lab master", "fock": "Fock", "hartree": "Hartree", "setup": "a setup researcher",
         "triage": "a triage researcher", "analysis": "an analysis researcher"}


def card_origin(c, sugg):
    """Who suggested a waiting card and where, and whom the user can ask: Fock in the question thread where he suggested
    it, Hartree in the list's thread, and the lab master for everything else (his own suggestions and page cards,
    researchers' lessons and the nightly review's merges and rewrites, which have no conversation to go back to)."""
    rows = []
    for sid in c.get("suggestions") or []:
        s = sugg.get(sid)
        if not s:
            continue
        r = {k: s.get(k) for k in ("id", "by", "fact", "why", "at", "task", "project")}
        if s.get("thread") and os.path.isfile(questions.thread_path(s["thread"])):
            r.update(thread=s["thread"], where=questions.load_thread(s["thread"]).get("title") or s["thread"])
        if s.get("list"):
            try:
                lid = readinglists.resolve(s["list"])
                r.update(list=lid, where=readinglists.load_list(lid).get("title") or lid)
            except ValueError:
                pass
        r["ask"] = "fock" if r["by"] == "fock" and r.get("thread") else "hartree" if r["by"] == "hartree" and r.get("list") \
            else "labmaster"
        rows.append(r)
    thread = os.path.join(LAB, "discuss", "memory-{}.json".format(c["id"]))
    talk = board.load(thread, {}).get("messages", []) if os.path.isfile(thread) else []
    return {"suggested": rows, "by": c.get("by") or ("labmaster" if c.get("kind") == "standards" else "nightly"),
            "discussion": talk, "writing": os.path.isfile(thread[:-5] + ".part")}


def memory_view():
    """What the Memory window shows, with each card's origin."""
    w = dict(memory.window(), running=nightly_busy())
    sugg = {s["id"]: s for s in memory.load(memory.SUGGESTIONS, {"items": []})["items"]}
    for c in w["cards"]:
        try:
            c["origin"] = card_origin(c, sugg)
        except Exception as exc:                         # never let this hide the cards
            c["origin"] = {"suggested": [], "error": str(exc)}
    return w


def card_brief(c, origin):
    """The card as the lab master gets it in his first turn about it."""
    lines = ["Card {} ({}), filed {} for night {}.".format(c["id"], c["kind"], c.get("filed", "?"), c.get("night", "?"))]
    f = c.get("fact") or {}
    if f:
        lines.append("Fact: {}\n{}".format(f.get("description", ""), f.get("body", "")))
    if c.get("names"):
        lines.append("Facts it changes: " + ", ".join(c["names"]))
    elif c.get("name"):
        lines.append("Fact it changes: " + c["name"])
    if c["kind"] == "standards":
        lines.append("Page change to hub/lab/{}{}. Summary: {}".format(c.get("file", "?"), " (new page)" if c.get("base") == "new" else "",
                                                                      c.get("summary", "")))
    lines.append("Why (as filed): " + (c.get("why") or ""))
    if c.get("sources"):
        lines.append("Sources: " + "; ".join(c["sources"]))
    for r in origin["suggested"]:
        lines.append("Suggestion {} by {} on {}: \"{}\" Why: {}{}{}".format(
            r["id"], ASKER.get(r["by"], r["by"]), r.get("at", "?"), r.get("fact", ""), r.get("why") or "-",
            " Task: {}.".format(r["task"]) if r.get("task") else "", " In: {}.".format(r["where"]) if r.get("where") else ""))
    if not origin["suggested"]:
        lines.append("No agent suggestion behind it: {}.".format("you proposed it yourself" if origin["by"] == "labmaster"
                                                                   else "the nightly review wrote it from its digest"))
    return "\n".join(lines)


def memory_ask(card_id, to, sid, text):
    """The user asks about a waiting card: Fock or Hartree in the conversation the suggestion came from (they answer
    there, on their own queue), or the lab master in a short discussion kept with the card."""
    text = " ".join(text.split()) if "\n" not in text else text.strip()
    if len(text) < 2:
        return False, "Write your question first.", {}
    c = next((x for x in memory.waiting() if x["id"] == card_id), None)
    if not c:
        return False, "That card isn't waiting any more.", {}
    sugg = {s["id"]: s for s in memory.load(memory.SUGGESTIONS, {"items": []})["items"]}
    origin = card_origin(c, sugg)
    row = next((r for r in origin["suggested"] if r["id"] == sid), None)
    about = "About lab memory card {} (waiting for my review), from {}suggestion {}: \"{}\"".format(
        card_id, "your " if row else "", sid, row.get("fact", "")) if row else ""
    if to == "fock":
        if not row or row["ask"] != "fock":
            return False, "Fock didn't suggest this one.", {}
        questions.add_message(row["thread"], site_config.OWNER, "{}\n\n{}".format(about, text), pending=True)
        fock_tick()
        return True, "Sent to Fock, in \u201c{}\u201d. He answers there.".format(row["where"]), {"open": {"fock": row["thread"]}}
    if to == "hartree":
        if not row or row["ask"] != "hartree":
            return False, "Hartree didn't suggest this one.", {}
        readinglists.add_message(row["list"], site_config.OWNER, "{}\n\n{}".format(about, text), pending=True)
        fock_tick()
        return True, "Sent to Hartree, in {}'s conversation. He answers there.".format(row["list"][:4]), {"open": {"hartree": row["list"]}}
    if to != "labmaster":
        return False, "Ask Fock, Hartree or the lab master.", {}
    thread = os.path.join(LAB, "discuss", "memory-{}.json".format(card_id))
    os.makedirs(os.path.dirname(thread), exist_ok=True)
    context = thread[:-5] + ".context.md"
    if not os.path.isfile(context):
        with open(context, "w") as f:
            f.write(card_brief(c, origin) + "\n")
    with hub.lab_lock:
        if lab_busy():
            return False, "The lab master is busy with something else; ask again in a minute.", {}
        add_message(thread, site_config.OWNER, text)
        part = thread[:-5] + ".part"
        keep_reply(lab_run(hub.LABMASTER + ["discuss-memory", card_id, text, context], part, "discuss"), part, thread)
    return True, "Asked the lab master. His answer appears here in a minute or two.", {}


# ---------- the old builder's changes: Merge and Discard (hub/build.py) ----------
# Send to builder starts a builder chat now (below); a change the old one-shot builder left ready still merges here.

def build_act(body):
    """Merge and Discard on a hub-fix item's change. They're the user's (hub/build.py refuses them in any agent's run)."""
    action, item = body.get("action"), str(body.get("id") or "").upper()
    if action == "build-merge":
        merged, after = builds.merge(item)
        return True, "Merged as {}. {}".format(merged, after or "")
    builds.discard(item)
    return True, "Discarded; {} stays open.".format(item)


# ---------- the builder chat: Claude Code in the office (hub/builder.py, ui/builder.js) ----------

def builder_act(body):
    """The Builder window's buttons, and Send to builder on an open item: (ok, message, extra)."""
    action, cid = body.get("action"), str(body.get("chat") or "")
    if DRY_RUN and action in ("item-build", "bld-new", "bld-send"):
        return False, "A test server doesn't start the builder.", {}
    try:
        if action == "item-build":
            item = str(body.get("id") or "").upper()
            it = board.get_item(item)
            if not it or it.get("status") not in ("open", "sent"):
                return False, "Only open items go to the builder.", {}
            have = builder.summary()["items"].get(item)
            if have:
                return True, "{} has a builder chat already.".format(item), {"open": {"builder": have}}
            text = "Open item {} ({}, filed {} by {}{}):\n\n{}".format(
                item, it.get("kind"), (it.get("created") or "")[:10], it.get("by") or "the lab master",
                ", about task " + it["task"] if it.get("task") else "", it.get("text") or "")
            title = "{}: {}".format(item, re.sub(r"\s+", " ", it.get("text") or "")[:70])
            cid = builder.new(text, item=item, title=title)
            builder.ensure_host(cid)
            return True, "The builder is on {}.".format(item), {"open": {"builder": cid}}
        if action == "bld-new":
            cid = builder.new(body.get("text"), model=body.get("model") or None)
            builder.ensure_host(cid)
            return True, "Sent.", {"chat": cid}
        if action == "bld-send":
            builder.send(cid, body.get("text"))
            builder.ensure_host(cid)
            return True, "Sent.", {}
        if action in ("bld-stop", "bld-answer", "bld-task-stop", "bld-end") and not builder.host_alive(cid):
            return False, "Its session isn't running" + (" any more, so that request is gone." if action == "bld-answer" else "."), {}
        if action == "bld-stop":
            builder.request(cid, "interrupt")
            return True, "Stopping.", {}
        if action == "bld-answer":
            allow = bool(body.get("allow"))
            builder.request(cid, "answer", id=str(body.get("id") or ""), allow=allow, always=bool(body.get("always")),
                            note=str(body.get("note") or "")[:2000])
            return True, ("Approved for this chat." if body.get("always") else "Approved.") if allow else "Denied.", {}
        if action == "bld-task-stop":
            builder.request(cid, "stop_task", task=str(body.get("task") or ""))
            return True, "Stopping that task.", {}
        if action == "bld-end":
            builder.request(cid, "end")
            return True, "The session ends once nothing is running; your next message resumes it.", {}
        if action == "bld-setting":
            key, value = body.get("key"), str(body.get("value") or "")
            when = builder.setting(cid, key, value)
            if when == "next":
                return True, "Set; it applies when the session starts again.", {}
            return True, "The effort applies once the session is quiet (it restarts)." if key == "effort" else "Set.", {}
        if action == "bld-rename":
            builder.rename(cid, body.get("title"))
            return True, "Renamed.", {}
        if action == "bld-delete":
            builder.delete(cid)
            return True, "Deleted.", {}
        if action == "bld-file":                                   # a file a reply named: Open, or Show in Finder
            if DRY_RUN:
                return False, "A test server doesn't open files.", {}
            how = "reveal" if body.get("how") == "reveal" else "open"
            builder.open_file(body.get("path"), how)
            return True, "Shown in Finder." if how == "reveal" else "Opened.", {}
    except subprocess.CalledProcessError:
        return False, "The Mac couldn't open it.", {}
    except builder.BuilderError as exc:
        return False, str(exc), {}
    return False, "Unknown builder action.", {}


def builder_notices():
    """Banners for the builder chat: an approval waiting 15 s or more, and a turn of a minute or more that ended.
    The first pass after a restart only takes stock."""
    seen = hub.seen.setdefault("builder", {})
    quiet, t = "_ready" not in seen, time.time()
    stamp = lambda s: time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%S")) if s else t
    for c in builder.chats():
        s = seen.setdefault(c["id"], {"asks": set(), "status": c["status"]})
        for p in c["pending"]:
            if p["id"] not in s["asks"] and t - stamp(p.get("time")) >= 15:
                s["asks"].add(p["id"])
                if not quiet:
                    hub.notify("Builder", "Needs your OK in \u201c{}\u201d: {}".format(c["title"][:60], p.get("summary") or "a tool call"))
        if s["status"] in ("working", "waiting") and c["status"] in ("idle", "asleep") and t - stamp(c.get("turn_started")) >= 60 \
                and not quiet:
            hub.notify("Builder", "Done in \u201c{}\u201d: {}".format(c["title"][:60], (c.get("last") or "").split("\n")[0][:150]))
        s["status"] = c["status"]
    seen["_ready"] = True


# ---------- plans in two steps: the outline the user decides (hub/outlines.py) ----------

def outline_text(o, choices, note):
    """An outline and the user's current choices, as the user's message to Fock."""
    lines = ["The lab master's plan for this question is an outline, waiting for my choices: {} ({}).".format(o["title"], o["id"])]
    for d in o["decisions"]:
        c = (choices or {}).get(d["id"]) or {}
        pick = c.get("other") or (d["options"][c["option"]]["label"] if isinstance(c.get("option"), int) and c["option"] < len(d["options"]) else "not chosen yet")
        rec = d["options"][d["recommend"]]["label"] if d.get("recommend") is not None else "none"
        lines.append("- {} Options: {}. He recommends: {}. My choice: {}.".format(
            d["question"], "; ".join(x["label"] for x in d["options"]), rec, pick))
    if note:
        lines.append("My note: " + note)
    lines.append("Push back where a choice doesn't serve the question or rests on something we haven't checked.")
    return "\n".join(lines)


def outline_act(body):
    action, oid = body.get("action"), str(body.get("task") or body.get("id") or "")
    o = outlines.load(oid)
    if action == "outline-drop":
        outlines.set_status(oid, "dropped", dropped=now())
        return True, "Dropped. Nothing was drafted."
    if action == "outline-ask-fock":
        if not o.get("slug"):
            return False, "This plan didn't come from one of Fock's notes."
        questions.add_message(o["slug"], site_config.OWNER, outline_text(o, body.get("choices"), body.get("note") or ""), pending=True)
        hub.fock_wake.set()
        return True, "Sent to Fock; his answer appears in the question's thread."
    outlines.decide(oid, body.get("choices"), body.get("note") or "")             # outline-draft
    job = {"draft": oid, "prompt": "", "shown": "Draft plan {}: {}".format(oid, o["title"]), "asked": now()}
    with hub.lab_lock:
        if lab_busy():
            with board.editing(REQUESTS, {"queue": []}) as d:
                d["queue"].append(job)
            return True, "Your choices are saved; the lab master drafts the plan when he's free."
        start_request(job)
    return True, "The lab master is drafting the plan with your choices. The drafts land on your desk."


# ---------- Fock, the user's thinking partner (hub/fock; his records are hub/questions.py) ----------

def hartree_busy():                                 # also a search started before a hub restart
    return bool(hub.hartree["proc"] and hub.hartree["proc"].poll() is None) or questions.lit_running()


def fock_busy():
    return bool(hub.fock["proc"] and hub.fock["proc"].poll() is None) or questions.activity().get("activity") != "idle"


def start_turn(slug):
    """One Fock turn with everything waiting in the thread; he appends his own reply when he's done."""
    prompt = questions.take_turn(slug)
    if prompt:
        hub.fock["thread"] = slug
        with open(os.path.join(questions.FOCK, "last-turn.txt"), "w") as f:
            hub.fock["proc"] = subprocess.Popen(hub.FOCK + ["turn", slug, prompt], cwd=HERE, stdin=subprocess.DEVNULL,
                                                stdout=f, stderr=subprocess.STDOUT)


def start_order(o):
    """Hartree takes Fock's work order: a reading list tagged with the order and the question, and its thread, whose
    first turn searches at once (an order is specific; no clarifying questions)."""
    proj = o.get("project") if o.get("project") in projects.load_index()["projects"] else None
    try:
        lid = readinglists.new_list(questions.order_text(o), who="Fock", project=proj, order=o)
    except ValueError as exc:
        questions.order_failed(o, str(exc))
        return
    questions.set_order(o["id"], status="searching", started=now(), list=lid)
    start_lit_turn(lid)


# ---------- Hartree, the literature researcher (hub/hartree; his threads are hub/readinglists.py) ----------

def start_lit_turn(lid):
    """One Hartree turn with everything waiting in the list's thread; the runner adds his answer when he's done."""
    prompt = readinglists.take_turn(lid)
    if prompt:
        hub.hartree["list"] = lid
        with open(os.path.join(readinglists.LIT, "last-run.txt"), "w") as f:
            hub.hartree["proc"] = subprocess.Popen(hub.HARTREE + ["turn", lid, prompt], cwd=HERE, stdin=subprocess.DEVNULL,
                                                   stdout=f, stderr=subprocess.STDOUT)


def hartree_next():
    """Hartree's queue, when his slot is free: Fock's oldest queued work order, the list thread that has waited
    longest (the user's new searches, replies and Search now, retries) and the oldest library note take turns by age,
    oldest first, so no kind waits behind a stream of the others. Called under hub.fock_lock (fock_tick)."""
    if hartree_busy():
        return None
    waiting = []
    o = questions.next_order()
    if o:
        waiting.append((o.get("created") or "", "order", o))
    due = readinglists.next_pending()
    if due:
        waiting.append((due[0], "turn", due[1]))
    if not DRY_RUN:                                     # library notes (a test server leaves them to the real one)
        papers = library.load()                         # one try an hour each, so a note that fails doesn't loop
        notes = [pid for pid in library.queued_notes() if time.time() - hub.note_tries.get(pid, 0) > 3600]
        if notes:
            first = min(notes, key=lambda pid: papers[pid].get("pdf_added") or papers[pid].get("added") or "")
            waiting.append((papers[first].get("pdf_added") or papers[first].get("added") or "", "note", first))
    if not waiting:
        return None
    _, kind, item = min(waiting, key=lambda w: w[0])
    if kind == "note":
        write_note(item, locked=True)
    else:
        start_order(item) if kind == "order" else start_lit_turn(item)
    return kind


def hartree_check():
    """A turn whose process ended without the runner closing it (a crash) gets a Try again card; so does a thread left
    replying by a hub restart."""
    h = hub.hartree
    if h.get("list") and not (h["proc"] and h["proc"].poll() is None):
        readinglists.turn_ended(h["list"])
        h["list"] = None
    elif not h.get("list") and not hartree_busy():
        for r in readinglists.summary():
            if r["status"] in ("replying", "searching") and (readinglists.load_thread(r["id"]).get("status") == "replying"):
                readinglists.turn_ended(r["id"])


def order_check(o):
    """A work order Hartree is on: its list is ready (Fock gets it), or its turn ended without one (the order fails;
    a list the user gets finished later in Hartree's window is still delivered). A list Hartree asked about waits."""
    lst = readinglists.load_list(o["list"]) if o.get("list") else questions.find_list(o["id"])
    if lst and lst.get("status") == "ready":
        questions.deliver(o, lst)
    elif o["status"] != "searching":
        return
    elif not o.get("list"):                             # started by a hub from before the threads
        if not hartree_busy():
            questions.order_failed(o)
    elif not lst:                                       # its list is gone
        questions.order_failed(o)
    elif lst.get("status") != "clarifying" and readinglists.load_thread(o["list"]).get("status") not in ("replying", "queued"):
        if readinglists.load_thread(o["list"]).get("stopped_turn"):    # The user pressed Stop
            questions.order_failed(o, f"{site_config.OWNER} stopped Hartree's search before the list was done.")
        else:
            questions.order_failed(o)


def lit_new(body):
    """A new search from the user (the side panel or the Hartree window) or a suggested search the user sent from the desk:
    the list and its thread now, Hartree's turn when his slot is free. The user's own searches start with his clarifying
    questions (the windows send ask; Search now doesn't); a suggested search never does."""
    proj = body.get("project") if body.get("project") in projects.load_index()["projects"] else None
    busy = hartree_busy() or bool(readinglists.next_pending()) or bool(questions.next_order())
    try:
        lid = readinglists.new_list(body.get("text"), project=proj, proposal=body.get("proposal") or None,
                                    skip=not body.get("ask") or bool(body.get("proposal")))
    except ValueError as exc:
        return False, str(exc), {}
    fock_tick()
    asks = bool(body.get("ask")) and not body.get("proposal")
    msg = ("Hartree is busy; {} waits in his queue.".format(lid[:4]) if busy else
           "Hartree is reading your request; his questions appear in his window." if asks else
           "Hartree is searching; {} fills in within a few minutes.".format(lid[:4]))
    return True, msg, readinglists.window(lid)


def hartree_act(body):
    """The Hartree window's buttons. Replies carry the lists and the open thread, so the window redraws at once."""
    action = body.get("action")
    if action in ("hartree-new", "literature"):
        return lit_new(body)
    try:
        lid = readinglists.resolve(body.get("list"))
        if action == "hartree-send":
            text = (body.get("text") or "").strip()
            if len(text) < 2:
                return False, "Write something first.", readinglists.window(lid)
            busy = hartree_busy()
            readinglists.add_message(lid, site_config.OWNER, text, pending=True)
            msg = "Sent." if not busy else "He reads this when he's done writing." if hub.hartree.get("list") == lid \
                else "Hartree is busy with another list; yours is next in his queue."
        elif action == "hartree-now":
            readinglists.search_now(lid)
            msg = "Hartree skips the questions and searches."
        elif action == "hartree-retry":
            readinglists.retry(lid)
            msg = "Sent again."
        elif action in ("hartree-stop", "hartree-edit"):        # Stop, and Edit (takes back an unanswered message)
            mid = str(body.get("mid") or "")
            with hub.fock_lock:                                 # his turns start under this lock too
                proc = running_turn(hub.hartree, ("list", lid), readinglists.activity, "list")
                queued = any(p.get("mid") == mid for p in readinglists.load_thread(lid).get("pending") or []) if mid else False
                if action == "hartree-stop" and not proc:
                    raise ValueError("Hartree isn't working on this list.")
                stop = proc is not None and (action == "hartree-stop" or not queued)
                if stop:
                    if not stop_tree(proc):
                        raise ValueError("Hartree didn't stop; try again in a moment.")
                    readinglists.stopped(lid)
                    if hub.hartree.get("list") == lid:
                        hub.hartree["list"] = None
                if action == "hartree-edit":
                    body["taken"] = readinglists.take_back(lid, mid)
            msg = "Stopped. What he changed during the turn stays." if action == "hartree-stop" else \
                "Stopped Hartree; your message is back in the box." if stop else "Your message is back in the box."
        elif action in ("hartree-delete", "hartree-drop"):         # under the lock his turns start under
            with hub.fock_lock:
                if hub.hartree.get("list") == lid and hub.hartree["proc"] and hub.hartree["proc"].poll() is None:
                    raise ValueError("Hartree is working on this list; wait until he's done.")
                if action == "hartree-delete":
                    readinglists.delete_list(lid)
                    msg, lid = "Deleted.", None
                else:
                    msg = readinglists.drop_paper(lid, str(body.get("paper") or ""))
            hub.refresh_now.set()
        else:
            return False, "Unknown action.", {}
    except ValueError as exc:
        return False, str(exc), readinglists.window(body.get("list"))
    fock_tick()
    out = readinglists.window(lid)
    if action == "hartree-edit":
        out["taken"] = body.get("taken")
    return True, msg, out


def start_handover(slug):
    """Make it work: the lab master plans the question like a request from the user. His plan lands as usual
    (latest plan, History), and the note links it. An answer that says the question isn't ready goes back to
    Fock (questions.handover_status reads its Ready line). Callers hold hub.lab_lock and checked he's free."""
    with open(os.path.join(LAB, "last-request.txt"), "w") as f:
        f.write("Question from Fock: " + (questions.load_thread(slug).get("title") or slug))
    part = os.path.join(LAB, "last-plan.txt.part")
    hub.planning.add(slug)                          # before "planning", so lost_handovers never sees it unattended
    proc = lab_run(hub.LABMASTER + ["question", slug], part, "plan")
    questions.handover_status(slug, "planning")

    def done(saved):
        try:
            if saved:
                questions.handover_status(slug, "planned", plan=questions.rel(saved))
                take_outline(saved, "question", request="Question from Fock: " + (questions.load_thread(slug).get("title") or slug),
                             slug=slug, project=questions.load_thread(slug).get("project"))
            else:
                questions.handover_status(slug, "failed", note="The lab master's run ended without a plan. Try Make it work again.")
        finally:
            hub.planning.discard(slug)
    keep_when_done(proc, part, os.path.join(LAB, "last-plan.txt"), "plan", then=done)


def lost_handovers():
    """A hand-over still "planning" with no run of this hub behind it (the hub restarted during his run, so nothing
    will collect his answer) fails, and the thread says so: the user clicks Make it work again."""
    for path in glob.glob(os.path.join(questions.THREADS, "*.json")):
        t = board.load(path, {})
        if (t.get("handover") or {}).get("status") == "planning" and t.get("slug") and t["slug"] not in hub.planning:
            questions.handover_status(t["slug"], "failed", note=LOST)


def fock_tick():
    """Fock's and Hartree's queues: a turn that died is closed, a ready list goes to Fock, a hand-over the hub lost
    fails, and the next Hartree turn (a work order or a list thread), Make it work and Fock turn start whenever their
    slots are free (each agent keeps one run at a time; the lab master's slot is lab_next's)."""
    with hub.fock_lock:
        fock = hub.fock
        lit_seen = lambda: [readinglists.activity().get("activity")] + [(r["id"], r["status"], r["rev"]) for r in readinglists.summary()]
        before = json.dumps([questions.office_state(), lit_seen()], sort_keys=True)
        if fock["thread"] and not (fock["proc"] and fock["proc"].poll() is None):
            questions.turn_ended(fock["thread"])               # the runner normally answers; this catches a crash
            fock["thread"] = None
        elif not fock["thread"] and questions.activity().get("activity") == "idle":
            for r in questions.summary():                      # left "replying" by a turn the hub lost (restart)
                if r["status"] == "replying":
                    questions.turn_ended(r["slug"])
        lost_handovers()
        try:                                                   # Hartree's side never holds up Fock's
            hartree_check()
            for o in [o for o in questions.load_orders() if o.get("status") == "searching" or
                      (o.get("status") == "failed" and o.get("list"))]:
                order_check(o)
            hartree_next()                                     # a work order or a list thread, oldest first
        except Exception as exc:
            print("Hartree's queue failed:", exc, flush=True)
        lab_next()                                             # Make it work, and his other queued asks
        if not fock_busy() and questions.next_pending():
            start_turn(questions.next_pending())
        if json.dumps([questions.office_state(), lit_seen()], sort_keys=True) != before:
            hub.refresh_now.set()                              # the office shows who's walking where


def fock_act(body):
    """The Fock window's buttons. Replies carry the thread list and the open thread, so the window redraws at once."""
    action, slug = body.get("action"), str(body.get("thread") or "")
    try:
        if action == "fock-new":
            proj = body.get("project") if body.get("project") in projects.load_index()["projects"] else None
            busy = fock_busy()
            slug = questions.new_thread(body.get("text"), proj)
            msg = "Fock is answering another question; yours is next." if busy else "Fock is thinking about it."
        elif action == "fock-send":
            text = (body.get("text") or "").strip()
            if len(text) < 2:
                return False, "Write something first.", questions.window(slug)
            busy = fock_busy()
            questions.add_message(slug, site_config.OWNER, text, pending=True)
            msg = "Sent." if not busy else "He reads this when he's done writing." if hub.fock["thread"] == slug \
                else "Fock is answering another question; yours is next."
        elif action == "fock-handover":
            busy = lab_busy()
            questions.handover_request(slug)
            if busy:
                questions.add_message(slug, "hub", "The lab master is busy: the note waits on his desk, and he starts when he's free.", kind="handover")
            msg = "The lab master is busy; he takes it when he's free." if busy else "Fock is taking the note to the lab master."
        elif action == "fock-rename":
            questions.rename(slug, body.get("title"))
            msg = "Renamed."
        elif action == "fock-delete":
            questions.delete(slug)
            msg, slug = "Deleted.", ""
        elif action == "fock-retry":
            questions.retry(slug)
            msg = "Sent again."
        elif action in ("fock-stop", "fock-edit"):              # Stop, and Edit (takes back an unanswered message)
            mid = str(body.get("mid") or "")
            with hub.fock_lock:                                 # no turn starts while it stops and takes back
                proc = running_turn(hub.fock, ("thread", slug), questions.activity, "thread")
                queued = any(p.get("mid") == mid for p in questions.load_thread(slug).get("pending") or []) if mid else False
                if action == "fock-stop" and not proc:
                    raise ValueError("Fock isn't working on this question.")
                stop = proc is not None and (action == "fock-stop" or not queued)
                if stop:
                    if not stop_tree(proc):
                        raise ValueError("Fock didn't stop; try again in a moment.")
                    questions.stopped(slug)
                    if hub.fock["thread"] == slug:
                        hub.fock["thread"] = None
                if action == "fock-edit":
                    taken = questions.take_back(slug, mid)
            msg = "Stopped. What he changed during the turn stays." if action == "fock-stop" else \
                "Stopped Fock; your message is back in the box." if stop else "Your message is back in the box."
        else:
            return False, "Unknown action.", {}
    except ValueError as exc:
        return False, str(exc), questions.window(slug)
    fock_tick()
    out = questions.window(slug)
    if action == "fock-edit":
        out["taken"] = taken
    return True, msg, out


# ---------- the desk, the board, the library and slides ----------

APPLY_RULES = ("Append to your existing REPORT-{role}.md (never replace it): start your part with its own Status "
               "line (the station reads the last one), and update SUMMARY-{role}.json if anything in it changes.")


def task_info(state, cluster, task):
    return next((t for t in (state.get("floors", {}).get(cluster) or {}).get("tasks", []) if t.get("id") == task), None)


def task_on(state, cluster, name):
    """A task's full name on that cluster's floor, from its full name or its number (SIL005); None if it isn't there."""
    for t in (state.get("floors", {}).get(cluster) or {}).get("tasks", []):
        if name and name in (t.get("id"), taskid.short(t.get("id"))):
            return t["id"]
    return None


def followup_run(state, item, task, do, why):
    """The hub/rcc call for a card's followup choice, as (args, None) or (None, why not). It starts the researcher on
    this task, or on the task the option names (do.task, do.cluster): a choice that decides another task's next step
    starts that step (2026-12-07: they chose one task's fit for the next at 23:13, the choice was only recorded,
    and the next task sat blocked until they asked why)."""
    role = do.get("role") if do.get("role") in ("setup", "analysis", "triage") else "analysis"
    cluster = do.get("cluster") or item["cluster"]
    target = task_on(state, cluster, do["task"]) if do.get("task") else task
    if not target:
        return None, "{} isn't a task on {}; ask the lab master to fix the card.".format(do["task"], cluster.title())
    text = "{} {}\n\n{}".format(why, do.get("text", ""), APPLY_RULES.format(role=role))
    return ["hub/rcc", cluster, "run", target, role, text], None


def board_action(action, body, state):
    """The user's board and the lab master's open items (hub/board.py); files in hub/lab/."""
    rid = str(body.get("id") or "")
    try:
        if action == "notif-dismiss":
            n = board.dismiss_notifications(None if rid == "all" else rid)
            return True, "Dismissed {} notification{}.".format(n, "" if n == 1 else "s")
        if action == "todo-add":
            row = board.add_todo(body.get("text"), body.get("due"), body.get("task"))
            return True, "Added to your board" + (" (due {})".format(row["due"]) if row["due"] else "") + "."
        if action == "todo-edit":
            board.edit_todo(rid, body.get("text"), body.get("due"), body.get("task"))
            return True, "Saved."
        if action == "milestone-add":
            row = board.add_milestone(body.get("title"), body.get("target"), body.get("tasks"))
            return True, "Milestone added" + (" with {} task(s).".format(len(row["tasks"])) if row["tasks"] else ".")
        if action in ("todo-toggle", "milestone-toggle"):
            kind = action.split("-")[0]
            row = board.toggle(kind, rid)
            return True, ("Done." if row["done"] else "Back on your list.") if kind == "todo" else \
                         ("Milestone reached." if row["reached"] else "Milestone reopened.")
        if action in ("todo-delete", "milestone-delete"):
            board.delete(action.split("-")[0], rid)
            return True, "Deleted."
        if action == "milestone-share":
            row = board.share_milestone(rid)
            return True, "Shared with the lab master." if row["shared"] else "Private again."
        if action == "todo-send":                                    # the researcher on the to-do's task does it
            todo = board.get_todo(rid)
            if not todo:
                return False, "That to-do is gone."
            if not todo.get("task"):
                return False, "Link it to a task first, or ask the lab master."
            last = (todo.get("sent") or [{}])[-1]
            if last.get("to", "").startswith("researcher") and time.time() - time.mktime(time.strptime(last["time"], "%Y-%m-%dT%H:%M:%S")) < 900:
                return False, "Already sent at {}.".format(last["time"][11:16])
            full, cluster = board.resolve_task(todo["task"])
            t = task_info(state, cluster, full)
            if not t:
                return False, "{} isn't visible on {} right now (is the SSH connection open?).".format(taskid.short(full), cluster)
            if t.get("status") in ("job_running", "working", "queued") or t.get("researcher_active"):
                return False, "{} is busy ({}); send it when that finishes.".format(taskid.short(full), t.get("status"))
            role, note = (todo.get("origin") or {}).get("role") or "analysis", (body.get("note") or "").strip()
            ok, message = run(["hub/rcc", cluster, "run", full, role,
                               "{owner}'s to-do ({}): {}{} Do only this. ".format(todo["id"], todo["text"], f" {site_config.OWNER}'s note: " + note if note else "", owner=site_config.OWNER) +
                               APPLY_RULES.format(role=role)])
            if ok:
                board.mark_sent(todo["id"], "researcher on " + taskid.short(full), task=full, cluster=cluster, after_step=t.get("step"))
            return ok, message
        it = board.get_item(rid.upper())
        if not it:
            return False, "No open item {}.".format(rid)
        if action == "item-done":
            board.set_item(it["id"], "done", f"closed by {site_config.OWNER}", expect=("open", "sent"))
            return True, "{} closed.".format(it["id"])
        if action == "item-to-board":
            board.set_item(it["id"], "moved", f"moved to {site_config.OWNER}'s board", expect=("open", "sent"))   # first, so a repeat click can't duplicate
            board.add_todo(it["text"], "", it["task"] or "", origin={"id": it["id"], "kind": it["kind"], "role": it["role"]})
            return True, "{} is on your board now.".format(it["id"])
        # item-send: one follow-up researcher on the item's task
        if it["status"] != "open":
            return False, "{} is already {}.".format(it["id"], it["status"])
        if not it.get("task") or it["kind"] not in ("correction", "suggestion", "check"):
            return False, "Only corrections, suggestions and checks on a task go to a researcher."
        t = task_info(state, it["cluster"], it["task"])
        if not t:
            return False, "{} isn't visible on {} right now (is the SSH connection open?).".format(taskid.short(it["task"]), it["cluster"])
        if t.get("status") in ("job_running", "working", "queued") or t.get("researcher_active"):
            return False, "{} is busy ({}); send it when that finishes.".format(taskid.short(it["task"]), t.get("status"))
        label = {"correction": "correction", "suggestion": "follow-up", "check": "check"}[it["kind"]]
        board.set_item(it["id"], "sent", expect=("open",))           # before sending, so a second click can't repeat it
        ok, message = run(["hub/rcc", it["cluster"], "run", it["task"], it["role"],
                           "Lab master's {} ({}): {} Do only this. ".format(label, it["id"], it["text"]) +
                           APPLY_RULES.format(role=it["role"])])
        if not ok:
            with board.editing(board.ITEMS, {"items": []}) as d:     # nothing was sent: reopen it
                for i in d["items"]:
                    if i["id"] == it["id"]:
                        i["status"] = "open"
        return ok, message
    except ValueError as exc:
        return False, str(exc)


def act(body):
    action, task, cluster = body.get("action"), body.get("task", ""), body.get("cluster", site_config.DEFAULT_CLUSTER)
    state = current_state()
    inbox = {i["task"]: i for i in state.get("inbox", [])}
    if action == "todo-ask":                                         # The user shares one to-do from the private board
        todo = board.get_todo(str(body.get("id") or ""))
        if not todo:
            return False, "That to-do is gone."
        note, o = (body.get("note") or "").strip(), todo.get("origin") or {}
        prompt = ("{owner} is sharing one to-do from their private board{}. To-do: {}{}{} {owner}'s note: {} "
                  "Act on it: answer, plan or draft tasks, and update or close open items (hub/rcc lab item). "
                  "Say briefly what you did.").format(
            " (it came from your open item {}, a {})".format(o["id"], o["kind"]) if o.get("id") else "", todo["text"],
            " Linked task: {}.".format(todo["task"]) if todo.get("task") else "",
            " Due {}.".format(todo["due"]) if todo.get("due") else "", note or "(none)", owner=site_config.OWNER)
        body = {"action": "request", "text": prompt, "todo": todo["id"],
                "shown": "to-do {}: {}{}".format(todo["id"], todo["text"][:120], " · " + note if note else "")}
        action = "request"
    if action == "project-code":                                    # The user sets a project's task prefix (before its first task)
        try:
            code = projects.set_code(str(body.get("project") or ""), str(body.get("code") or ""))
        except ValueError as exc:
            return False, str(exc)
        return True, "Its tasks will be named {0}001, {0}002, ...".format(code)
    if action == "discuss":                                         # one turn of the Discuss box on a desk card
        text = (body.get("text") or "").strip()
        if len(text) < 2:
            return False, "Write something first."
        slug = body.get("project")
        try:
            if slug:
                if slug not in projects.load_index()["projects"]:
                    return False, "No project {}.".format(slug)
                full, mode = "project-" + slug, hub.LABMASTER + ["discuss-project", slug]
            else:
                full = board.resolve_task(task)[0]
                mode = hub.LABMASTER + ["discuss", full]
        except ValueError as exc:
            return False, str(exc)
        thread = os.path.join(LAB, "discuss", full + ".json")
        os.makedirs(os.path.dirname(thread), exist_ok=True)
        shown, teach = text, body.get("teach") if isinstance(body.get("teach"), dict) else None
        if teach:                                                   # The user answering a check-your-understanding question
            shown = "Q: {}\nMy answer: {}".format(teach.get("q", ""), text)
            text = ("Teach-back: you asked {owner} \"{}\" (your model answer: \"{}\"). {owner}'s answer: \"{}\". "
                    "Give feedback in 2 to 4 sentences: what's right, what's missing or off, and why. "
                    "End with one short follow-up question only if it would deepen the idea.").format(
                teach.get("q", ""), teach.get("a", ""), text, owner=site_config.OWNER)
        with hub.lab_lock:
            if lab_busy():
                return False, "The lab master is busy with something else; try again in a minute."
            add_message(thread, site_config.OWNER, shown)
            part = thread[:-5] + ".part"
            proc = lab_run(mode + [stopped_note(thread) + text], part, "discuss")
            hub.reviewing["thread"] = thread                # Edit on this message stops this run
            keep_reply(proc, part, thread)
        return True, "Sent. His reply appears in the thread in a minute or two."
    if action == "review":
        with hub.lab_lock:
            if lab_busy():
                return False, "The lab master is busy with something else; try again when he's back at his desk."
            start_review()
        return True, "The lab master is on his way to review."
    if action == "request":                                         # queued while he's busy: the user's asks go before his own
        prompt, msg = request_prompt(body)
        if not prompt:
            return False, msg
        job = {"prompt": prompt, "shown": body.get("shown") or (body.get("text") or "").strip(), "todo": body.get("todo"), "asked": now(),
               "outline": not body.get("about"), "project": body.get("project") if body.get("project") not in ("", "new") else None}
        with hub.lab_lock:
            busy = lab_busy()
            if busy:
                with board.editing(REQUESTS, {"queue": []}) as d:
                    d["queue"].append(job)
            else:
                start_request(job)
        if body.get("todo"):
            board.mark_sent(body["todo"], "lab master")
            msg = "Sent to the lab master. His answer appears as his latest plan."
        return True, "The lab master is busy; your request waits on his desk and starts when he's free." if busy else msg
    if action == "auto-review-switch":                              # the lab master's section: Auto-review on or off
        return auto_switch(body.get("on"))
    if action == "literature":                                      # a new search: its list and thread, queued for Hartree
        ok, message, _ = lit_new(body)
        return ok, message
    if action == "open":
        path = os.path.realpath(os.path.join(HERE, body.get("file", "")))
        if not path.startswith(os.path.join(HERE, "notebooks") + os.sep) or not path.endswith(".ipynb") or not os.path.isfile(path):
            return False, "Only notebooks in notebooks/ can be opened."
        return run(["open", path])
    if action in BOARD_ACTIONS:
        return board_action(action, body, state)
    if action in ("lib-add", "lib-remove", "lib-tag", "lib-note"):   # the paper library
        try:
            if action == "lib-add":
                p = (library.add_from_list(str(body.get("list") or ""), str(body.get("id") or "")) if body.get("list")
                     else library.add_by_id(str(body.get("id") or ""), body.get("project") or None))
                return True, "In the library: {}. Drop its PDF on it when you have one.".format(library.cite(p)[:90])
            if action == "lib-remove":
                library.remove(str(body.get("pid") or ""))
                return True, "Removed from the library."
            if action == "lib-tag":
                slug = str(body.get("project") or "")
                if slug not in projects.load_index()["projects"]:
                    return False, "No project {}.".format(slug)
                library.tag(str(body.get("pid") or ""), [slug], on=bool(body.get("on")))
                return True, "Filed." if body.get("on") else "Unfiled."
            pid = str(body.get("pid") or "")
            if not (library.get(pid).get("pdf")):
                return False, "Drop the paper's PDF on it first."
            with board.editing(library.INDEX, {"papers": {}}) as d:
                d["papers"][pid]["note_status"] = "queued"
            hub.note_tries.pop(pid, None)
            return write_note(pid)
        except ValueError as exc:
            return False, str(exc)
    if action == "deck-seen":                                       # the daily deck opened: tomorrow's starts here
        decks.mark_seen()
        return True, "Seen."
    if action == "deck-delete":                                     # one deck, or every deck ("all")
        try:
            ids = [d["id"] for d in decks.recent(1000)] if body.get("all") else [str(body.get("id") or "")]
            for deck_id in ids:
                decks.delete(deck_id)
        except ValueError as exc:
            return False, str(exc)
        hub.refresh_now.set()
        return True, "Deleted {} deck{}.".format(len(ids), "" if len(ids) == 1 else "s")
    if action == "deck-export":                                     # PowerPoint or PDF, to Downloads
        import export
        importlib.reload(export)                                    # the exporter as it is on disk now
        try:
            out = export.export(str(body.get("id") or ""), body.get("format"), hub.PORT)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        return True, "Saved to Downloads: {}".format(os.path.basename(out))
    if action == "deck-write":
        return write_deck(str(body.get("id") or ""))
    if action == "deck-build":                                      # a meeting deck for any range and audience
        start, end, who = str(body.get("from") or ""), str(body.get("to") or ""), body.get("audience")
        if not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end)) or start > end or who not in ("me", "group"):
            return False, "Pick a start date, an end date after it, and an audience."
        d = decks.build(start, end, who)
        if d["empty"]:
            return True, "Built {}: nothing happened in that range.".format(d["id"])
        ok, msg = write_deck(d["id"]) if d["narrative_status"] != "written" else (True, "")
        return True, "Built {}. {}".format(d["id"], msg if ok else "Narrative later: " + msg)
    if action == "recheck":                                         # a task stuck at "job running" after its jobs ended
        if cluster not in site_config.CLUSTERS or not taskid.FULL.match(task):
            return False, "Unknown task."
        return run(["hub/rcc", cluster, "recheck", task])
    if action == "cancel":                                          # stop a task's jobs: a guard card, or an option on a lab master card
        if cluster not in site_config.CLUSTERS or not taskid.FULL.match(task):
            return False, "Unknown task."
        reason = (body.get("reason") or (inbox.get(task) or {}).get("gate") or "").strip()
        return run(["hub/rcc", cluster, "cancel", task, f"{site_config.OWNER}: " + reason if reason else f"{site_config.OWNER}, from the desk"])
    item = inbox.get(task)
    if not item:
        return False, "That item isn't on your desk any more."
    if action == "review-card":                                     # Review it again, on an out-of-date card
        card = item.get("card") or {}
        if card.get("source") != "lab master":
            return False, "Only the lab master's cards can be reviewed again; ask him to review the report."
        return review_card(task, item["cluster"], (card.get("outdated") or {}).get("brief") or "")
    if action in ("stop-frozen", "keep-frozen"):                    # a job the station flagged as frozen
        fz = next((i for i in state.get("inbox", []) if i["task"] == task and i["kind"] == "frozen"), None)
        if not fz:                                                  # (a task can have another card too)
            return False, "That job isn't flagged as frozen any more."
        return run(["hub/rcc", fz["cluster"], action, task])
    if action == "keep":                                            # a job outside the standards that the user lets finish
        if item["kind"] != "guard":
            return False, "Nothing to keep."
        return run(["hub/rcc", item["cluster"], "allow-untested", task])
    if action in ("lit-send", "lit-skip"):                          # a search the lab master proposed
        if item["kind"] != "search":
            return False, "That isn't a suggested search."
        if action == "lit-skip":
            projects.set_proposal(task, "skipped")
            return True, "Skipped. The lab master sees that next time."
        text = (body.get("text") or item["request"]).strip()
        ok, message = act({"action": "literature", "text": text, "project": item["project"], "proposal": task})
        if ok:
            projects.set_proposal(task, "sent", sent_text=text)
        return ok, message
    if action == "decide":                                          # a one-click choice on the lab master's card
        card = item.get("card") or {}
        if card.get("source") != "lab master":
            return False, "Only cards the lab master has reviewed have one-click choices."
        dec = next((d for d in card.get("decisions") or [] if d.get("id") == body.get("decision")), None)
        try:
            opt = dec["options"][int(body.get("option"))]
        except (TypeError, ValueError, IndexError, KeyError):
            return False, "That choice isn't on the card any more."
        if dec["id"] in board.decided(task, card.get("stamp")):
            return False, "Already decided."
        do = opt.get("do") or {"type": "record"}
        kind, why = do.get("type"), "{owner} decided on {}'s card: {} -> {}.".format(taskid.short(task), dec["question"], opt["label"], owner=site_config.OWNER)
        if kind in ("approve", "accept"):
            ok, message = act({"action": kind, "task": task, "cluster": item["cluster"]})
        elif kind in ("cancel", "keep"):                            # may target another task's jobs (do.task)
            ok, message = act({"action": kind, "task": do.get("task") or task, "cluster": do.get("cluster") or item["cluster"],
                               "reason": do.get("text", "")})
        elif kind == "followup":                                  # on this task, or on the one the option names
            args, error = followup_run(state, item, task, do, why)
            ok, message = run(args) if args else (False, error)
        elif kind == "plan":
            ok, message = act({"action": "request", "text": "{} {}".format(why, do.get("text", "")),
                               "shown": "{} · {}: {}".format(taskid.short(task), dec["question"], opt["label"])})
        else:
            ok, message = True, "Recorded."
        if ok:
            board.record_decision(task, card.get("stamp"), dec["id"], dec["question"], opt["label"], kind or "record", message)
        return ok, message
    if action == "accept":
        if item["kind"] == "plan":
            return False, "Plans are created, not accepted."
        return run(["hub/rcc", item["cluster"], "accept", task])
    if action == "approve":
        if item["kind"] not in ("approval", "decision") or item.get("report_status") == "BLOCKED":
            return False, "This item can't be approved; reply to the researcher instead."
        if item.get("role") not in ("setup", "triage"):
            return False, "Nothing new to submit after an analysis; accept it or reply to the researcher."
        if time.time() - hub.approved.get(task, 0) < 900:
            return False, "Already approved; the station is submitting it."
        if not item.get("submit_dir"):                              # the card shows this folder; send exactly it
            return False, "Not submitted: {}.".format(item.get("submit_why") or "the station named no job script")
        if item.get("gate") and not body.get("override"):         # outside the lab standards: only the user overrides
            return False, "Not submitted: {}. Use Approve anyway to override for this task.".format(item["gate"])
        ok, message = run(["hub/rcc", item["cluster"], "approve", task, item["submit_dir"]] +
                          (["--allow-untested"] if body.get("override") else []))
        if ok:
            hub.approved[task] = time.time()
        return ok, message
    if action == "retry":                                           # the run itself failed: the same step again
        retry = item.get("retry") or {}
        if not item.get("run_error") or not retry.get("instructions"):
            return False, "Nothing to try again: the researcher's run didn't fail."
        ok, out = run(["hub/rcc", item["cluster"], "auth"])
        try:
            signed = json.loads(out[out.index("{"):]).get("signed_in") if ok else None
        except ValueError:
            signed = None
        if signed is False:
            return False, ("Claude is still signed out on {0}. In Terminal: ssh {1}, then claude auth login. "
                           "Then click Try again.").format(item["cluster"].title(), item["cluster"])
        return run(["hub/rcc", item["cluster"], "run", task, retry.get("role") or item.get("role") or "setup", retry["instructions"]])
    if action == "reply":
        text = (body.get("text") or "").strip()
        if not text:
            return False, "Write the instructions first."
        role = item.get("role") or "setup"
        return run(["hub/rcc", item["cluster"], "run", task, role,   # the append rule too, as review-send
                    f"{site_config.OWNER}'s reply: " + text + "\n\n" + APPLY_RULES.format(role=role)])
    if action == "review-send":
        t = task_info(state, item["cluster"], task)
        if not (t and t.get("review_text")):
            return False, "There is no lab master review for this item."
        if t.get("needs_review"):
            return False, "The review is older than the latest report; ask the lab master to review it first."
        if time.time() - hub.corrected.get(task, 0) < 900:
            return False, "Already sent; a researcher is applying them."
        role = item.get("role") or "analysis"
        ok, message = run(["hub/rcc", item["cluster"], "run", task, role,
                           f"{site_config.OWNER} asks you to apply the corrections in the latest pass of the lab master's review "
                           "(REVIEW-labmaster.md), and nothing else. " + APPLY_RULES.format(role=role)])
        if ok:
            hub.corrected[task] = time.time()
        return ok, message
    if action == "create":
        if item["kind"] != "plan":
            return False, "Only drafted plans can be created."
        try:
            with open(os.path.join(HERE, "hub", "drafts", os.path.basename(task), "task.json")) as f:
                target = json.load(f).get("cluster", site_config.DEFAULT_CLUSTER)
        except (OSError, ValueError):
            pushed = os.path.join(HERE, "hub", "drafts", "pushed")
            done = [d for d in (os.listdir(pushed) if os.path.isdir(pushed) else []) if d.endswith("-" + os.path.basename(task))]
            if done:
                return False, "Already created as {}.".format(sorted(done)[-1])
            return False, "That draft has no readable task.json."
        if target not in site_config.CLUSTERS:
            return False, "Unknown cluster {!r} in the draft.".format(target)
        return run(["hub/rcc", target, "new-task", task] + (["--allow-untested"] if body.get("override") else []))
    if action == "set-aside":                                       # Don't create: the draft leaves the desk, kept
        if item["kind"] != "plan":
            return False, "Only drafted plans can be set aside."
        name = os.path.basename(task)
        src = os.path.join(HERE, "hub", "drafts", name)
        if os.path.exists(os.path.join(src, ".creating")):
            return False, "It's being created right now."
        dest = os.path.join(HERE, "hub", "drafts", "dismissed", "{}-{}".format(name, time.strftime("%Y%m%d-%H%M%S")))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            os.rename(src, dest)
        except OSError as exc:
            return False, "Couldn't set it aside: {}".format(exc)
        hub.refresh_now.set()
        return True, "Not created. The draft is kept in hub/drafts/dismissed/{}.".format(os.path.basename(dest))
    return False, "Unknown action."


MUSIC_EXT = (".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac")


def music_files():
    """Audio files in assets/music/ ({name, file, mode}): a file in assets/music/<mode>/ (lofi, piano, jazz) plays in that
    mode, a file at the top in the mode ui/office.js lists it under, or in every mode when it lists it nowhere."""
    root = os.path.join(HERE, "assets", "music")
    out = []
    for folder in [""] + sorted(d for d in (os.listdir(root) if os.path.isdir(root) else [])
                                if os.path.isdir(os.path.join(root, d)) and not d.startswith(".")):
        for name in sorted(os.listdir(os.path.join(root, folder))):
            stem, ext = os.path.splitext(name)
            if ext.lower() in MUSIC_EXT and not name.startswith("."):
                out.append({"name": stem, "file": folder + "/" + name if folder else name, "mode": folder or None})
    return out


# ---------- the HTTP API (hub/server.py checks the token and origin, then calls these) ----------

def get(path):
    """GET /api/... answers the shell doesn't keep itself, or None (not ours: served as a file)."""
    if path.split("?")[0] == "/api/fock":                           # the Fock window polls its thread while he writes
        slug = (urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("thread") or [""])[0]
        return questions.window(slug)
    if path.split("?")[0] == "/api/hartree":                        # the Hartree window, the same way
        lid = (urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("list") or [""])[0]
        return readinglists.window(lid)
    if path.split("?")[0] == "/api/site":                           # the owner's name and the clusters (ui/site.js)
        return site_config.public()
    if path.split("?")[0] == "/api/music":                          # the office's music: what's in assets/music/
        return {"files": music_files()}
    if path.split("?")[0] == "/api/memory":                         # the Memory window
        return memory_view()
    if path.split("?")[0] == "/api/images":                         # the Images window
        return {"images": gallery.images()}
    if path.split("?")[0] == "/api/outline":                        # the Plan window
        oid = (urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("id") or [""])[0]
        try:
            return outlines.load(oid)
        except outlines.OutlineError as exc:
            return {"error": str(exc)}
    if path.split("?")[0] == "/api/builder":                        # the Builder window polls its chat
        q = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
        try:
            since = max(0, int((q.get("since") or ["0"])[0]))
        except ValueError:
            since = 0
        return builder.window((q.get("chat") or [""])[0], since)
    if path.split("?")[0] == "/api/build":                          # a builder's change, as a diff
        item = (urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("item") or [""])[0].upper()
        try:
            return {"item": item, "diff": builds.diff(item), "build": builds.entry(item)}
        except builds.BuildError as exc:
            return {"item": item, "error": str(exc)}
    return None


IMAGE_SIGS = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF87a", "gif"), (b"GIF89a", "gif"), (b"RIFF", "webp"),
              (b"%PDF-", "pdf"))
MAX_IMAGE = 10 * 1024 * 1024
MAX_UPLOAD = 50 * 1024 * 1024                       # a PDF; images stay under MAX_IMAGE


def save_image(where, data):
    """An image or PDF the user attached to a message (Fock, Hartree, the lab master, the builder): hub/lab/uploads/<kind>/<id>/<time>.<ext>.
    The message carries "[image: <path>]" or "[pdf: <path>]"; the agent reads the file before answering. Returns the path."""
    m = re.fullmatch(r"(fock|hartree|task|project|lab|builder)(?::([A-Za-z0-9][A-Za-z0-9._-]{0,80}))?", where or "")
    if not m or ".." in (m.group(2) or ""):
        raise ValueError("Unknown place for an image.")
    ext = next((e for sig, e in IMAGE_SIGS if data.startswith(sig)), None)
    if ext == "webp" and data[8:12] != b"WEBP":
        ext = None
    if not ext:
        raise ValueError("Attach a PNG, JPEG, GIF or WebP image, or a PDF.")
    if ext != "pdf" and len(data) > MAX_IMAGE:
        raise ValueError("Attach an image under 10 MB.")
    folder = os.path.join(LAB, "uploads", m.group(1), m.group(2) or "general")
    os.makedirs(folder, exist_ok=True)
    name = "{}-{}.{}".format(time.strftime("%Y%m%d-%H%M%S"), hashlib.sha1(data).hexdigest()[:6], ext)
    with open(os.path.join(folder, name), "wb") as f:
        f.write(data)
    return os.path.relpath(os.path.join(folder, name), HERE)


def post(path, headers, rfile):
    """POST /api/action (a button), /api/upload (a PDF dropped on a library paper) or /api/upload?image=1&to=<where>
    (an image attached to a message): (HTTP status, reply)."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
    if path.startswith("/api/upload") and query.get("image"):
        n = int(headers.get("Content-Length") or 0)
        if not n or n > MAX_UPLOAD:
            return 400, {"ok": False, "message": "Attach an image under 10 MB or a PDF under 50 MB."}
        try:
            rel = save_image((query.get("to") or [""])[0], rfile.read(n))
        except ValueError as exc:
            return 400, {"ok": False, "message": str(exc)}
        kind = "pdf" if rel.endswith(".pdf") else "image"
        return 200, {"ok": True, "path": rel, "url": "/" + rel, "kind": kind,
                     "message": "PDF attached." if kind == "pdf" else "Image attached."}
    if path.startswith("/api/upload"):
        pid = (urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("pid") or [""])[0]
        n = int(headers.get("Content-Length") or 0)
        if not n or n > library.MAX_PDF:
            return 400, {"ok": False, "message": "Send a PDF under 80 MB."}
        try:
            library.attach_pdf(pid, rfile.read(n))
        except ValueError as exc:
            return 400, {"ok": False, "message": str(exc)}
        hub.refresh_now.set()
        return 200, {"ok": True, "message": "PDF saved. The lab master reads it and writes his note when he's free.",
                     "library": library_state()}
    extra, body = {}, None
    try:
        body = json.loads(rfile.read(int(headers.get("Content-Length", 0)) or 0) or b"{}")
        if isinstance(body, dict) and str(body.get("action") or "").startswith("fock-"):   # the Fock window
            ok, message, extra = fock_act(body)
        elif isinstance(body, dict) and (str(body.get("action") or "").startswith("hartree-") or body.get("action") == "literature"):
            ok, message, extra = hartree_act(body)                  # the Hartree window, and new searches
        elif isinstance(body, dict) and str(body.get("action") or "").startswith("outline-"):
            try:
                ok, message = outline_act(body)             # the Plan window
            except outlines.OutlineError as exc:
                ok, message = False, str(exc)
        elif isinstance(body, dict) and (str(body.get("action") or "").startswith("bld-") or body.get("action") == "item-build"):
            ok, message, extra = builder_act(body)          # the builder chat (hub/builder.py)
        elif isinstance(body, dict) and body.get("action") in ("build-merge", "build-discard"):
            try:
                ok, message = build_act(body)               # the builder (hub/build.py)
            except (builds.BuildError, memory.MemoryError_) as exc:
                ok, message = False, str(exc)
            extra = {"builds": builds.load()}
        elif isinstance(body, dict) and str(body.get("action") or "").startswith("mem-"):
            try:
                ok, message, extra = memory_act(body)               # the Memory window
            except memory.MemoryError_ as exc:
                ok, message, extra = False, str(exc), {}
            extra["memory"] = memory_view()                       # so it redraws at once
        elif isinstance(body, dict) and body.get("action") in ("lab-stop", "discuss-edit"):   # Stop and Edit, lab master
            ok, message, extra = lab_stop_act(body)
        elif isinstance(body, dict) and body.get("action") == "usage-check":   # Check now, in the usage window
            rec = usage.check()
            ok, message = not rec.get("error") or bool(rec.get("windows")), rec.get("error") or "Checked."
            extra = {"usage": usage.state()}
        elif isinstance(body, dict) and body.get("action") == "img-delete":    # the Images window
            try:
                with hub.fock_lock:                                 # no Fock turn starts while it checks and deletes
                    ok, message = True, gallery.delete(body.get("paths") or [])
            except gallery.GalleryError as exc:
                ok, message = False, str(exc)
            extra = {"images": gallery.images()}
        else:
            ok, message = act(body)
    except Exception as exc:
        ok, message = False, str(exc)
    log({"action": body.get("action") if isinstance(body, dict) else None,
         "task": body.get("task") if isinstance(body, dict) else None, "ok": ok, "message": message[-300:],
         **({"id": body["id"]} if isinstance(body, dict) and body.get("id") else {}),
         **({"text": str(body.get("text") or "")[:1000]} if isinstance(body, dict) and body.get("action") == "reply" else {}),
         **({"thread": body["thread"]} if isinstance(body, dict) and body.get("thread") else {}),
         **({"list": str(body["list"])[:60]} if isinstance(body, dict) and body.get("list") else {})})
    hub.refresh_now.set()
    reply = {"ok": ok, "message": message, **extra}
    if isinstance(body, dict) and body.get("action") in BOARD_ACTIONS:   # so the panel updates at once
        reply.update(board=board.load_board(), open_items=board.visible_items())
    if isinstance(body, dict) and str(body.get("action") or "").startswith("lib-"):   # the library window redraws at once
        reply["library"] = library_state()
    return 200, reply
