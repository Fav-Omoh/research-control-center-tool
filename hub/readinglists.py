#!/usr/bin/env python3
"""Hartree's conversations: one thread per reading list.

Hartree (hub/hartree, Opus) finds papers; the user refines each list by talking with him, as with Fock. A new search from
the user starts with one or two clarifying questions (the list is `clarifying`) unless the user clicks Search now. Fock's work
orders and the lab master's suggested searches that the user sent skip them; Hartree states his assumptions in the list
instead. A refinement changes the list in place (its id stays) and logs a revision (hub/lit revise). Every turn
resumes the Claude session that made the list, or gets a recap when it's gone. The hub (hub/actions.py) starts his
turns in his one slot; this file keeps the records:
    hub/literature/L###-slug/list.json     the list, kept by hub/lit (Hartree's only tool), with its revisions
    hub/literature/L###-slug/thread.json   messages, his Claude session id, status, what waits for him
    hub/literature/L###-slug/thread.part   the reply he is writing (only while a turn runs)
    hub/literature/activity.json           what he's doing, for the office (only while a turn runs)
A list from before the threads gets its thread when the user first writes in it: the request, his closing note, and the
session id from his log (hub/literature/logs/<time>-L###.jsonl).

    python3 hub/readinglists.py list           reading lists and their threads, newest first
    python3 hub/readinglists.py show <L###>    one thread's messages
"""
import argparse
import glob
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "hub"))
import board  # noqa: E402
import takeback  # noqa: E402  (Stop and Edit: hub/takeback.py)
import projects  # noqa: E402
import questions  # noqa: E402
import site_config  # noqa: E402

LIT = questions.LIT                                     # RCC_LIT_DIR moves it for a test hub
ACTIVITY = os.path.join(LIT, "activity.json")
LOGS = os.path.join(LIT, "logs")
LIST_ID = re.compile(r"^L\d{3}-[a-z0-9-]+$")
_loader = importlib.machinery.SourceFileLoader("lit", os.path.join(HERE, "hub", "lit"))
lit = importlib.util.module_from_spec(importlib.util.spec_from_loader("lit", _loader))
_loader.exec_module(lit)                                # hub/lit's change log helpers (rev_line, changes, ...)

WHO = {"ask": f"New request from {site_config.OWNER}.",
       "now": f"New request from {site_config.OWNER}, who asked you to search now, without questions.",
       "order": "Work order {order} from Fock, {owner}'s thinking partner, for a question they are working on ({owner} reads "
                "the list too).",
       "proposal": f"A search the lab master suggested for a project; {site_config.OWNER} read it and sent it."}
ASK = (f"Run hub/lit title, then ask {site_config.OWNER} one or two clarifying questions (scope, years, theory or experiment, what the "
       "list is for); ask deeper ones if the request is vague. Don't search until they answer.")
SEARCH = ("It's specific enough: don't ask questions. Title it, search, add the papers with reasons, record your "
          "strategy and each assumption you had to make (hub/lit assume), then run hub/lit render.")
NOW = (f"Hub: {site_config.OWNER} clicked Search now: skip any remaining questions. Search with your best reading of the request and "
       f"what {site_config.OWNER} said, record each assumption with hub/lit assume, then render.")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def clean(text, limit):
    return " ".join(str(text or "").split())[:limit]


def resolve(ref):
    """'L009' or a full list id -> the full id of a list that exists."""
    ref = str(ref or "").strip()
    hits = sorted(glob.glob(os.path.join(LIT, ref[:4] + "-*", "list.json"))) if re.match(r"^L\d{3}\b", ref) else []
    if not hits:
        raise ValueError("No reading list {!r}.".format(ref))
    return os.path.basename(os.path.dirname(hits[0]))


def list_path(lid):
    return os.path.join(LIT, lid, "list.json")


def thread_path(lid):
    return os.path.join(LIT, lid, "thread.json")


def part_path(lid):
    return os.path.join(LIT, lid, "thread.part")


def load_list(lid):
    return board.load(list_path(lid), None) or {}


def save_list(lid, data):
    """Between turns only: while Hartree works, hub/lit writes list.json."""
    tmp = list_path(lid) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, list_path(lid))


def session_from_logs(lid):
    """A list from before the threads: the Claude session of the run that made it (the newest log naming it)."""
    for path in sorted(glob.glob(os.path.join(LOGS, "*-{}.jsonl".format(lid[:4]))), reverse=True):
        with open(path, errors="replace") as f:
            for _, line in zip(range(5), f):
                try:
                    sid = json.loads(line).get("session_id")
                except ValueError:
                    continue
                if sid:
                    return sid
    return None


def seed_thread(lid, d):
    """The thread of a list made before the threads: the user's (or Fock's) request and Hartree's closing note."""
    msgs = [dict({"who": "Fock" if d.get("order") else site_config.OWNER, "text": d.get("prompt") or "", "time": d.get("created"),
                  "kind": "request"}, **({"order": d["order"]} if d.get("order") else {}))]
    if d.get("reply"):
        msgs.append({"who": "Hartree", "text": d["reply"], "time": d.get("rendered") or d.get("created")})
    return {"list": lid, "created": d.get("created"), "updated": d.get("rendered") or d.get("created"),
            "session": session_from_logs(lid), "status": "idle", "messages": msgs, "pending": []}


def load_thread(lid):
    if not os.path.isfile(list_path(lid)):
        raise ValueError("No reading list {!r}.".format(lid))
    return board.load(thread_path(lid), None) or seed_thread(lid, load_list(lid))


def editing(lid):
    """Read-modify-write of a list's thread, under its lock; a list without a thread gets one first."""
    if not LIST_ID.match(lid or "") or not os.path.isfile(list_path(lid)):
        raise ValueError("No reading list {!r}.".format(lid))
    if not os.path.isfile(thread_path(lid)):
        with board.editing(thread_path(lid), {}) as t:
            if not t:
                t.update(seed_thread(lid, load_list(lid)))
    return board.editing(thread_path(lid), {})


# ---------- new lists, messages, the queue ----------

def new_list(text, who=site_config.OWNER, project=None, proposal=None, order=None, skip=False, hold=False):
    """A new reading list and its thread; Hartree's first turn waits in his queue. skip: no clarifying questions
    (the user's Search now; always for Fock's work orders and the lab master's suggested searches). hold: the caller runs
    the first turn itself (hub/hartree from a terminal), so the hub's queue leaves it alone. Returns the list id."""
    text = (text or "").strip()
    if len(text) < 10:
        raise ValueError("Describe the papers you're looking for in a sentence or two.")
    env = {k: v for k, v in os.environ.items() if k not in ("RCC_LIT_LIST", "RCC_PROJECT", "RCC_ORDER", "RCC_QUESTION")}
    if project:
        env["RCC_PROJECT"] = project
    if order:
        env.update(RCC_ORDER=order["id"], RCC_QUESTION=order["thread"])
    skip = skip or bool(order or proposal)
    out = subprocess.run([os.path.join(HERE, "hub", "lit"), "new", text] + ([] if skip else ["--clarify"]), cwd=HERE,
                         env=env, capture_output=True, text=True, timeout=60)
    lid = (out.stdout.strip().splitlines() or [""])[-1]
    if out.returncode or not LIST_ID.match(lid):
        raise ValueError("Couldn't start the list: {}".format(clean(out.stderr or out.stdout, 200)))
    if project:                                         # a project's search: the list is filed there
        try:
            projects.link(project, [lid])
        except ValueError:
            pass
    if proposal:
        projects.attach_list(proposal, lid)
    first = {"who": who, "text": order["request"] if order else text, "time": now(), "kind": "request"}
    if order:
        first.update(order=order["id"], why=order.get("why"), question=order.get("title"))
    if proposal:
        first["proposal"] = proposal
    mode = "order" if order else "proposal" if proposal else "now" if skip else "ask"
    with board.editing(thread_path(lid), {}) as t:
        t.update(list=lid, created=now(), updated=now(), session=None, status="replying" if hold else "queued", messages=[first],
                 pending=[{"kind": "request", "mode": mode, "text": text, "time": now()}])
    return lid


def add_message(lid, who, text, pending=False, **extra):
    """One message in the thread. pending: also queue it for Hartree's next turn."""
    with editing(lid) as t:
        mid = takeback.new_mid() if pending else None          # Edit can take it back until it's answered
        t.setdefault("messages", []).append(dict({"who": who, "text": text, "time": now()}, **(dict(extra, mid=mid) if mid else extra)))
        t["updated"] = now()
        if pending:
            t.setdefault("pending", []).append({"kind": "message", "text": text, "time": now(), "mid": mid})
            if t.get("status") != "replying":
                t["status"] = "queued"


def search_now(lid):
    """The user's Search now on a list Hartree is asking about: he skips the questions and searches."""
    if load_list(lid).get("status") != "clarifying":
        raise ValueError("Hartree isn't waiting for answers on this list.")
    with editing(lid) as t:
        pending = t.setdefault("pending", [])
        if any(p["kind"] == "now" or (p["kind"] == "request" and p.get("mode") != "ask") for p in pending):
            raise ValueError("Already asked; he searches next.")
        first = next((p for p in pending if p["kind"] == "request"), None)
        if first:                                       # he hasn't asked yet: his first turn searches straight away
            first["mode"] = "now"
        else:
            pending.append({"kind": "now", "time": now()})
        t["messages"].append({"who": "hub", "kind": "now", "time": now(),
                              "text": "Search now: Hartree skips the questions, searches with his best reading of the "
                                      "request, and lists what he assumed."})
        t["updated"] = now()
        if t.get("status") != "replying":
            t["status"] = "queued"


def next_pending():
    """(time, list) for the thread that has waited longest for Hartree, or None. Silent notes (a paper the user deleted)
    don't start a turn; they wait for the next one."""
    waiting = []
    for path in glob.glob(os.path.join(LIT, "L[0-9][0-9][0-9]-*", "thread.json")):
        t = board.load(path, {})
        due = [p["time"] for p in t.get("pending") or [] if not p.get("silent")]
        if due and t.get("status") != "replying" and t.get("list"):
            waiting.append((min(due), t["list"]))
    return min(waiting) if waiting else None


def brief(lid, d, mode, text):
    """A new list's first turn: who asks, what to do (ask first, or search), seeds, the project."""
    links = len(d.get("links") or [])
    seeds = " {owner} gave {} link{} as seeds: run hub/lit seeds first{}.".format(
        links, "" if links == 1 else "s", ", so your questions build on them" if mode == "ask" else "", owner=site_config.OWNER) if links else ""
    project = " " + projects.context_line(d["project"]) if d.get("project") else ""
    return "{} Reading list {} is created for it and selected. {}{}{} Today is {}.\n\n{}: {}".format(
        WHO[mode].format(order=d.get("order"), owner=site_config.OWNER), lid[:4], ASK if mode == "ask" else SEARCH, seeds, project,
        time.strftime("%Y-%m-%d"), f"{site_config.OWNER}'s request" if mode in ("ask", "now") else "The request", text)


def take_turn(lid):
    """The prompt for Hartree's next turn in this thread (everything waiting, in order). Marks him replying and
    notes where the list stood, so finish can tell what the turn changed."""
    d = load_list(lid)
    with editing(lid) as t:
        parts, search = [], False
        for p in t.get("pending") or []:
            if p["kind"] == "request":
                parts.append(brief(lid, d, p.get("mode", "ask"), p["text"]))
                search = search or p.get("mode") != "ask"
            elif p["kind"] == "now":
                parts.append(NOW)
                search = True
            elif p["kind"] == "message":
                parts.append(f"{site_config.OWNER}: " + p["text"])
            else:                                       # retry (the last turn's input again), or a hub note
                parts.append(p["text"])
        note = takeback.turn_note(t) if parts else ""   # after the user stopped the previous turn
        if note:
            parts.insert(0, note)
        t["pending"] = []
        prompt = "\n\n".join(parts)
        if not prompt:
            t["status"] = "idle"
            return ""
        before = d.get("status")                    # where the list stood (a stopped search goes back to it)
        if search and d.get("status") == "clarifying":
            d["status"] = "searching"
            save_list(lid, d)
        t.update(status="replying", last_prompt=prompt, turn={"status": d.get("status"), "rendered": d.get("rendered"),
                                                              "revs": len(d.get("revisions") or []), "before": before})
        return prompt


def recap(lid, msg, gone=False):
    """The prompt for a turn without a session to resume: msg alone for a new list, else a recap first (the
    request, the list as it stands, the last messages), as hub/questions.py does for Fock."""
    d, t = load_list(lid), load_thread(lid)
    said = [m for m in t.get("messages", []) if m["who"] in (site_config.OWNER, "Hartree", "Fock")]
    if not gone and not any(m["who"] == "Hartree" for m in said) and d.get("status") != "ready":
        return msg
    while len(said) > 1 and said[-1]["who"] == site_config.OWNER:  # what the user just sent is in msg
        said.pop()
    revs = d.get("revisions") or []
    papers = "\n".join("{}. [{}] {} {} · {} · {}".format(n, p["tag"], lit.ref(p)["first"], p.get("year") or "",
                                                       clean(p.get("title"), 90), p["id"])
                       for n, p in enumerate(lit.rendered_order(d.get("papers") or []), 1)) or "(no papers yet)"
    return ("Your earlier session for reading list {} is gone; pick it up from here. The list is selected: hub/lit show "
            "prints it, hub/lit log its revisions. Today is {}.\n\nThe request ({}): {}\n{}{}\nThe list now ({} papers, "
            "{}, rev {}):\n{}\n\nThe last messages:\n\n{}\n\nNow continue:\n\n{}").format(
        lid[:4], time.strftime("%Y-%m-%d"), "a work order from Fock" if d.get("order") else f"{site_config.OWNER}'s",
        (d.get("prompt") or "").strip()[:2000], "Scope now: {}\n".format(d["scope"]) if d.get("scope") else "",
        "".join("Assumed: {}\n".format(a) for a in d.get("assumptions") or []), len(d.get("papers") or []),
        d.get("status"), len(revs) or 1, papers, "\n\n".join("{}: {}".format(m["who"], m["text"][:1500]) for m in said[-8:]),
        msg)


# ---------- a turn's life (hub/hartree runs these) ----------

def begin(lid, pid):
    """The runner started: the office shows Hartree at work on this list."""
    d = load_list(lid)
    tmp = ACTIVITY + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"activity": "replying", "list": lid, "title": d.get("title") or "", "prompt": (d.get("prompt") or "")[:400],
                   "pid": int(pid), "since": now()}, f)
    os.replace(tmp, ACTIVITY)
    with editing(lid) as t:
        t["status"] = "replying"


def end(lid):
    """The runner stopped (always called): no partial reply, no activity, and the thread free again."""
    for path in (part_path(lid), ACTIVITY):
        if os.path.isfile(path) and (path != ACTIVITY or board.load(ACTIVITY, {}).get("list") == lid):
            os.remove(path)
    if os.path.isfile(thread_path(lid)):
        with editing(lid) as t:
            if t.get("status") == "replying":
                t["status"] = "queued" if any(not p.get("silent") for p in t.get("pending") or []) else "idle"


def activity():
    """What Hartree is doing, for the office: searching (building a list), replying (asking, explaining or revising),
    or idle. A file left by a run that was killed counts as idle."""
    act = board.load(ACTIVITY, None)
    try:
        os.kill(int(act["pid"]), 0)
    except (TypeError, KeyError, ValueError, OSError):
        return {"activity": "idle"}
    if act.get("paper"):                                # a library note (hub/hartree note): "reading", with the paper's title
        return act
    d = load_list(act["list"]) if act.get("list") and os.path.isfile(list_path(act["list"])) else {}
    act["activity"] = "searching" if d.get("status") == "searching" else "replying"
    act["title"] = d.get("title") or act.get("title") or ""
    return act


def stopped(lid):
    """The user stopped Hartree's turn (the hub ended the run): the thread is free, with a card saying so. A search the
    turn started goes back to where the list stood (a list that was searching from the start stays so; its work
    order fails when the hub sees the turn ended without a list)."""
    end(lid)
    with editing(lid) as t:
        before = (t.get("turn") or {}).get("before")
        takeback.stopped(t, "Hartree")
    d = load_list(lid)
    if d.get("status") == "searching" and before and before != "searching":
        d["status"] = before
        save_list(lid, d)


def take_back(lid, mid):
    """Edit: the user's unanswered message leaves the thread; its text goes back into their message box."""
    with editing(lid) as t:
        return takeback.take_back(t, mid, "Hartree")


def turn_ended(lid):
    """The hub's check after a turn's process exits: a turn that left no answer gets a Try again card."""
    if os.path.isfile(thread_path(lid)) and load_thread(lid).get("status") == "replying":
        add_message(lid, "hub", "Hartree stopped without an answer.", kind="error", retry=True)
        end(lid)


def tool_label(name, inp):
    """What Hartree is doing, from his hub/lit command (the window shows it while he works)."""
    try:
        words = shlex.split((inp or {}).get("command") or "")
    except ValueError:
        words = []
    sub = words[1] if len(words) > 1 and words[0] == "hub/lit" else ""
    if sub == "search":
        return "searching" + (": " + clean(words[2], 60) if len(words) > 2 else "")
    if sub == "related":
        return "following citations" if "--cited-by" in words or "--refs" in words else "looking for similar papers"
    return {"add": "checking a paper and adding it", "remove": "dropping a paper", "move": "reordering the list",
            "edit": "rewording a reason", "seeds": "identifying your links", "resolve": "identifying a link",
            "title": "naming the list", "scope": "noting the scope", "assume": "noting an assumption",
            "strategy": "noting how he searched", "revise": "logging the revision", "render": "rendering the list",
            "show": "reading the list", "log": "reading the change log", "suggest": "noting an idea for the lab"
            }.get(sub, "working")


def render(lid):
    """hub/lit render --final: logs changes Hartree didn't, renders only when something changed."""
    subprocess.run([os.path.join(HERE, "hub", "lit"), "render", "--final", "--list", lid], cwd=HERE,
                   env=dict(os.environ, RCC_LIT_LIST=lid), capture_output=True, timeout=300)


def finish(lid, log, err=""):
    """Hartree's answer into the thread, with its cost; his session id kept for the next turn. The list: a search that
    ended is rendered, a turn that only asked leaves it clarifying, changes he didn't log are logged, and his answer
    becomes the list's note when the turn changed the list. Cards for a list that's ready and for each revision; Fock
    hears about revisions of a work order's list (hub/questions.py revised).
    Exit code 3: the session to resume was gone (the runner then starts afresh with a recap)."""
    result, sid, errors, usage = questions.run_result(log, err)
    if result is None and "No conversation found" in errors:
        with editing(lid) as t:
            t["session"] = None
        return 3
    text = ((result or {}).get("result") or "").strip()
    ok = bool(text) and not (result or {}).get("is_error")
    before = load_thread(lid).get("turn") or {}
    d = load_list(lid)
    if d.get("status") == "searching" and not d.get("papers"):
        if ok and d.get("rendered") == before.get("rendered"):   # he asked instead of searching
            d["status"] = "clarifying"
            save_list(lid, d)
    elif d.get("status") in ("searching", "ready"):
        if d.get("status") == "searching" or d.get("rendered") != before.get("rendered") or \
                len(d.get("revisions") or []) != before.get("revs") or lit.changes(d):
            if ok:                                       # the turn changed the list: his answer is its note
                d["reply"] = text
                save_list(lid, d)
            render(lid)
    d = load_list(lid)
    new = [r for r in d.get("revisions") or [] if r["n"] > max(1, before.get("revs", 0))]
    if before.get("status") != "ready" and d.get("status") == "ready":
        papers = d.get("papers") or []
        peer, pre = sum(1 for p in papers if p.get("peer_reviewed")), sum(1 for p in papers if p.get("peer_reviewed") is False)
        add_message(lid, "hub", "Reading list {} is ready: {} paper{} ({} peer reviewed, {} preprint{}).".format(
            lid[:4], len(papers), "" if len(papers) == 1 else "s", peer, pre, "" if pre == 1 else "s"), kind="ready")
    for r in new:
        add_message(lid, "hub", lit.rev_line(r), kind="revision", rev=r["n"], details=lit.rev_details(r, md=True))
    if ok:
        add_message(lid, "Hartree", text, usage=usage)
    else:
        why = "He ran out of turns before answering." if (result or {}).get("subtype") == "error_max_turns" else \
              "He stopped without an answer." + (" " + clean(text or errors, 200) if (text or errors.strip()) else "")
        add_message(lid, "hub", why, kind="error", retry=True, usage=usage or None)
    with editing(lid) as t:
        t["session"] = (result or {}).get("session_id") or sid or t.get("session")
    if new and d.get("order") and d.get("question"):    # a work order's list changed: Fock hears about it
        questions.revised(d["question"], lid, d["order"], [lit.rev_line(r) for r in new],
                          any(r.get("added") or r.get("removed") or r.get("scope_changed") for r in new))
    return 0


def retry(lid):
    """Send the last turn's input again (after a turn that ended without an answer)."""
    with editing(lid) as t:
        if t.get("status") == "replying":
            raise ValueError("Hartree is already on it.")
        if not t.get("last_prompt") or not any(m.get("retry") for m in t.get("messages", [])):
            raise ValueError("Nothing to send again.")
        t.setdefault("pending", []).insert(0, {"kind": "retry", "text": t["last_prompt"], "time": now()})
        t["status"] = "queued"
        for m in t.get("messages", []):
            m.pop("retry", None)


# ---------- the user deletes (2026-12-03): a whole list, or one paper from it ----------

LAST_NUMBER = os.path.join(LIT, "last-number.txt")      # hub/lit new never reuses a deleted list's number


def working_on(lid):
    return (board.load(thread_path(lid), None) or {}).get("status") == "replying" or activity().get("list") == lid


def delete_list(lid):
    """A reading list deleted for good: its folder (list, thread, searches, READING-LIST.md), its notebook and page,
    Hartree's logs for it, and its place in a project. Not while Hartree works on it or Fock's work order waits for
    it. Papers already in the library stay; Fock's thread keeps its card, marked deleted."""
    lid = resolve(lid)
    if working_on(lid):
        raise ValueError("Hartree is working on this list; delete it when he's done.")
    d = load_list(lid)
    order = next((o for o in questions.load_orders() if d.get("order") and o.get("id") == d["order"]), None)
    if order and order.get("status") == "searching":
        raise ValueError("Fock's work order {} is waiting for this list; delete it once Hartree delivers it.".format(order["id"]))
    num = int(lid[1:4])
    try:
        last = int(open(LAST_NUMBER).read().strip() or 0)
    except (OSError, ValueError):
        last = 0
    with open(LAST_NUMBER, "w") as f:
        f.write("{}\n".format(max(num, last)))
    nb = os.environ.get("RCC_NOTEBOOKS_DIR") or os.path.join(HERE, "notebooks")
    for path in [os.path.join(nb, "literature", lid + ".ipynb"), os.path.join(nb, "html", "literature", lid + ".html")] + \
            glob.glob(os.path.join(LOGS, "*-{}.jsonl*".format(lid[:4]))):
        if os.path.isfile(path):
            os.remove(path)
    shutil.rmtree(os.path.join(LIT, lid))
    with board.editing(projects.INDEX, {"projects": {}}) as idx:
        for p in idx["projects"].values():
            if lid in p.get("lists", []):
                p["lists"].remove(lid)


def drop_paper(lid, pid):
    """The user deletes one paper from a finished list: a revision in their name, the list rendered again, a card in the
    thread, and a note that waits for Hartree's next turn (and Fock's, for a work order's list) without starting one."""
    lid = resolve(lid)
    if working_on(lid):
        raise ValueError("Hartree is working on this list; delete papers when he's done.")
    folder = os.path.join(LIT, lid)
    data = lit.load(folder, edit=True)
    if data.get("status") != "ready":
        raise ValueError("Hartree is still building this list; delete papers once it's ready.")
    p = next((x for x in data["papers"] if pid and pid in (x["id"], x.get("published_doi"), x.get("preprint"))), None)
    if not p:
        raise ValueError("That paper isn't in the list anymore.")
    r = lit.ref(p)
    name = "{} {}".format(r["first"], r.get("year") or "").strip()
    data["papers"] = [x for x in data["papers"] if x is not p]
    data.setdefault("dropped", {})[p["id"]] = dict(r, why=None)
    rev = lit.log_revision(data, lit.changes(data), "dropped " + name, f"{site_config.OWNER} deleted it")
    lit.save(folder, data)
    render(lid)
    line = lit.rev_line(rev)
    add_message(lid, "hub", line, kind="revision", rev=rev["n"], details=lit.rev_details(rev, md=True))
    with editing(lid) as t:
        t.setdefault("pending", []).append({"kind": "note", "silent": True, "time": now(), "text":
            "Hub: {owner} deleted {} ({}, {}) from the list themselves. {}".format(name, clean(p.get("title"), 120), p["id"], line, owner=site_config.OWNER)})
    q = data.get("question")
    if data.get("order") and q and os.path.isfile(questions.thread_path(q)):
        questions.add_message(q, "hub", "{owner} deleted a paper from {}. {}".format(lid[:4], line, owner=site_config.OWNER), kind="revision",
                              list=lid, order=data["order"])
        questions.queue(q, "note", "Hub: {owner} deleted a paper from reading list {} (your work order {}). {}".format(
            lid, data["order"], line, owner=site_config.OWNER), silent=True, list=lid)
    return "Deleted {} from {}.".format(name, lid[:4])


# ---------- what the Hartree window and the office show ----------

def shown(t, d):
    """The status the window and the office show: queued, replying, searching, clarifying or ready."""
    if t.get("status") == "replying":
        return "searching" if d.get("status") == "searching" else "replying"
    if t.get("status") == "queued":
        return "queued"
    return d.get("status") if d.get("status") in ("clarifying", "searching") else "ready"


def summary():
    """Every list with its thread, the most recently active first."""
    rows = []
    for path in glob.glob(os.path.join(LIT, "L[0-9][0-9][0-9]-*", "list.json")):
        d = board.load(path, None)
        if not isinstance(d, dict) or not d.get("id"):
            continue
        t = board.load(thread_path(d["id"]), None) or {}
        said = [m for m in t.get("messages", []) if m["who"] in (site_config.OWNER, "Hartree")]
        revs = d.get("revisions") or []
        rows.append({"id": d["id"], "title": d.get("title") or clean(lit.URL_RE.sub("", d.get("prompt") or ""), 90),
                     "status": shown(t, d), "list_status": d.get("status"), "count": len(d.get("papers") or []),
                     "rev": len(revs) or (1 if d.get("status") == "ready" else 0), "created": d.get("created"),
                     "updated": t.get("updated") or d.get("rendered") or d.get("created"), "order": d.get("order"),
                     "question": d.get("question"), "project": d.get("project"),
                     "replies": sum(1 for m in said if m["who"] == "Hartree") if t else int(bool(d.get("reply"))),
                     "last": {"who": said[-1]["who"], "text": said[-1]["text"][:140]} if said else None})
    return sorted(rows, key=lambda r: r.get("updated") or "", reverse=True)


PAPER_KEYS = ("id", "title", "authors", "n_authors", "year", "venue", "kind", "peer_reviewed", "preprint", "published_doi",
              "published_venue", "cited_by", "tag", "why", "retracted", "also_in")


def view(lid):
    """One list for the Hartree window: its thread (messages, the reply he's writing) and the list itself (papers in
    rendered order with his reasons, seeds, scope, assumptions, the change log)."""
    d, t = load_list(lid), dict(load_thread(lid))
    part = board.load(part_path(lid), None) if t.get("status") == "replying" else None
    revs = d.get("revisions") or []
    fresh = {x["id"] for x in revs[-1].get("added") or []} if len(revs) > 1 else set()
    papers = [dict({k: p.get(k) for k in PAPER_KEYS}, n=n, link=lit.link(p["id"]), new=p["id"] in fresh)
              for n, p in enumerate(lit.rendered_order(d.get("papers") or []), 1)]
    log = [{"n": r["n"], "line": lit.rev_line(r), "details": lit.rev_details(r, md=True)} for r in reversed(revs)]
    if not log and d.get("status") == "ready":
        log = [{"n": 1, "line": "Rev 1, {}: first list, {} papers.".format((d.get("rendered") or d.get("created") or "")[:10],
                                                                          len(papers)), "details": ""}]
    html = os.path.join(HERE, "notebooks", "html", "literature", lid + ".html")
    for k in ("last_prompt", "session", "turn"):
        t.pop(k, None)
    t["editable"] = takeback.editable(t, "Hartree")         # The user's messages Edit can take back
    t["pending"] = [{"kind": p["kind"], "time": p["time"], "mid": p.get("mid")} for p in t.get("pending") or []]
    return dict(t, id=lid, title=d.get("title") or "", prompt=d.get("prompt") or "", status=shown(t, d),
                list_status=d.get("status"), partial=part, project=d.get("project"), question=d.get("question"),
                order=next((o for o in questions.load_orders() if o.get("id") == d.get("order")), None) if d.get("order") else None,
                list={"papers": papers, "scope": d.get("scope"), "assumptions": d.get("assumptions") or [],
                      "strategy": d.get("strategy") or "", "log": log, "suggestions": d.get("suggestions") or [],
                      "seeds": [{k: s.get(k) for k in ("id", "title", "year", "url", "how", "query", "unresolved")} for s in d.get("seeds") or []],
                      "searches": len(d.get("searches") or []), "created": d.get("created"), "rendered": d.get("rendered"),
                      "html": "/notebooks/html/literature/{}.html".format(lid) if os.path.isfile(html) else None})


def window(lid=None):
    out = {"lists": summary(), "activity": activity()}
    try:
        out["thread"] = view(resolve(lid)) if lid else None
    except ValueError:
        out["thread"] = None
    return out


def office_state():
    """Hartree's desk in the office: what he's doing, and the newest 30 reading lists (with their threads)."""
    act, lists = activity(), []
    for path in sorted(glob.glob(os.path.join(LIT, "L[0-9][0-9][0-9]-*", "list.json")), reverse=True)[:30]:
        d = board.load(path, None)
        if not isinstance(d, dict) or not d.get("id"):
            continue
        t = board.load(thread_path(d["id"]), None) or {}
        html = os.path.join(HERE, "notebooks", "html", "literature", d["id"] + ".html")
        papers = d.get("papers", [])
        lists.append({"id": d["id"], "title": d.get("title") or "", "prompt": d.get("prompt", "")[:400], "count": len(papers),
                      "peer_reviewed": sum(1 for p in papers if p.get("peer_reviewed")),
                      "preprints": sum(1 for p in papers if p.get("peer_reviewed") is False),
                      "seeds": sum(1 for x in d.get("seeds", []) if x.get("id")),
                      "created": d.get("created"), "status": d.get("status"), "reply": (d.get("reply") or "")[:3000],
                      "html": "/notebooks/html/literature/{}.html".format(d["id"]) if os.path.isfile(html) else None,
                      "thread": shown(t, d), "rev": len(d.get("revisions") or []) or (1 if d.get("status") == "ready" else 0),
                      "replies": sum(1 for m in t.get("messages", []) if m["who"] == "Hartree") if t else int(bool(d.get("reply")))})
    return {**act, "lists": lists, "asking": [l["id"] for l in lists if l["thread"] == "clarifying"]}


# ---------- command line ----------

def main():
    ap = argparse.ArgumentParser(prog="hub/readinglists.py", description="Hartree's reading-list threads.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for name in ("show", "session", "take", "end", "stream"):
        sub.add_parser(name).add_argument("list")
    p = sub.add_parser("new")
    p.add_argument("text")
    p = sub.add_parser("recap")
    p.add_argument("list")
    p.add_argument("msg")
    p.add_argument("--gone", action="store_true")
    p = sub.add_parser("begin")
    p.add_argument("list")
    p.add_argument("pid")
    p = sub.add_parser("finish")
    p.add_argument("list")
    p.add_argument("log")
    p.add_argument("err", nargs="?", default="")
    a = ap.parse_args()
    try:
        lid = resolve(a.list) if getattr(a, "list", None) else None
        if a.cmd == "list":
            for r in summary():
                print("{} {:10s} {:3d} papers  rev {}  {}  {}".format(r["id"][:4], r["status"], r["count"], r["rev"],
                                                                     (r["updated"] or "")[:16], r["title"]))
        elif a.cmd == "show":
            for m in load_thread(lid).get("messages", []):
                print("[{}] {}: {}\n".format((m.get("time") or "")[5:16], m["who"], m["text"]))
        elif a.cmd == "session":
            print(load_thread(lid).get("session") or "")
        elif a.cmd == "new":                            # from a terminal (hub/hartree "<request>"): search now
            print(new_list(a.text, skip=True, hold=True))
        elif a.cmd == "take":
            print(take_turn(lid))
        elif a.cmd == "recap":
            print(recap(lid, a.msg, a.gone))
        elif a.cmd == "begin":
            begin(lid, a.pid)
        elif a.cmd == "end":
            end(lid)
        elif a.cmd == "stream":
            questions.stream(lid, part=part_path(lid), label=tool_label)
        elif a.cmd == "finish":
            sys.exit(finish(lid, a.log, a.err))
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
