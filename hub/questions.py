#!/usr/bin/env python3
"""Fock's question threads, question notes and work orders for Hartree.

Fock (hub/fock, Opus) is the user's thinking partner: one thread per research question, talked through
before anything becomes work. The hub (hub/server.py) starts his turns, Hartree's searches for his
work orders and the lab master's "Make it work" runs; this file keeps the records:
    hub/lab/fock/threads/<slug>.json   messages, Claude session id, status, what waits for Fock
    hub/lab/fock/threads/<slug>.part   the reply he is writing (only while a turn runs)
    hub/lab/fock/orders.json           work orders for Hartree (W001, ...), started when his slot is free
    hub/lab/questions/<slug>.md        the question note: Markdown with YAML frontmatter, kept by Fock
Two links back from the lab master: a Make it work answer that says the question isn't ready returns it to
Fock for one turn, and tasks drafted from the question ("question": "<slug>" in task.json, linked by
hub/push_task.py) come back to him for one turn when the user closes them.

    hub/fock order "<what to find>" "<why>"      Fock files a work order (his thread: $RCC_FOCK_THREAD)
    python3 hub/questions.py list                threads, newest first
    python3 hub/questions.py show <slug>         one thread's messages
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "hub"))
import board  # noqa: E402
import takeback  # noqa: E402  (Stop and Edit: hub/takeback.py)
import site_config  # noqa: E402

LAB = board.LAB                                          # RCC_LAB_DIR moves it for a test server
FOCK = os.path.join(LAB, "fock")
THREADS = os.path.join(FOCK, "threads")
ORDERS = os.path.join(FOCK, "orders.json")
ACTIVITY = os.path.join(FOCK, "activity.json")
QUESTIONS = os.path.join(LAB, "questions")
LIT = os.environ.get("RCC_LIT_DIR") or os.path.join(HERE, "hub", "literature")   # override for a test server
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
STOP = set("a an and are as at be by can could do does for from how i if in into is it of on or our should "
           "that the this to we what when where whether which why will with would you".split())
SECTIONS = ["Question", "Why it matters", "What the lab already has", "What the papers say", "Open points",
            "What would decide it", "Approved checks", "Tools", "What the results say", "Ready for Make it work?"]
# Fock keeps title, status, project and the tools (codes: [vasp, qe]; programs: [pw.x, ph.x]; cluster); the hub keeps the rest.
FIELDS = ("title", "status", "project", "codes", "programs", "cluster", "created", "updated", "thread", "reading_lists",
          "handed_over", "plan", "tasks")
OPEN_ORDER = ("queued", "searching")
DRAFTS = os.path.join(HERE, "hub", "drafts")           # the lab master's drafts (the not-ready fallback looks here)
RESULTS = os.path.join(HERE, "results")                # results/<task>/CARD.json, the lab master's desk card
READY = re.compile(r"^(not ready|ready)\s*:\s*(.*)$", re.I)   # the first line of his Make it work answer


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def rel(path):
    """A path as agents and the user see it: relative to the project when it's inside it."""
    path = os.path.abspath(path)
    return os.path.relpath(path, HERE) if path.startswith(HERE + os.sep) else path


def thread_path(slug):
    return os.path.join(THREADS, slug + ".json")


def note_path(slug):
    return os.path.join(QUESTIONS, slug + ".md")


def part_path(slug):
    return os.path.join(THREADS, slug + ".part")


def load_thread(slug):
    if not SLUG.match(slug or "") or not os.path.isfile(thread_path(slug)):
        raise ValueError("No question thread {!r}.".format(slug))
    return board.load(thread_path(slug), None) or {}


def editing(slug):
    load_thread(slug)                                  # refuses unknown slugs before anything is written
    return board.editing(thread_path(slug), {})


def load_orders():
    return board.load(ORDERS, {"orders": []}).get("orders", [])


def clean(text, limit):
    return " ".join(str(text or "").split())[:limit]


def sentence(text):
    text = clean(text, 600)
    return text if not text or text.endswith((".", "!", "?")) else text + "."


def listed(items):
    return " and ".join(items) if len(items) < 3 else ", ".join(items[:-1]) + " and " + items[-1]


def slugify(text):
    words = [w for w in re.findall(r"[a-z0-9]+", re.sub(r"https?://\S+", " ", text or "").lower()) if w not in STOP][:6]
    base = "-".join(words)[:48].strip("-") or "question"
    slug, n = base, 2
    while os.path.exists(thread_path(slug)) or os.path.exists(note_path(slug)):
        slug, n = "{}-{}".format(base, n), n + 1
    return slug


# ---------- the question note (YAML frontmatter, then Markdown sections) ----------

def unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        try:
            return json.loads(v)
        except ValueError:
            return v[1:-1]
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def split_note(text):
    """(frontmatter dict, body) from a note; tolerant of hand edits (flow or block lists, quoted or plain)."""
    m = re.match(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", text or "", re.S)
    if not m:
        return {}, text or ""
    meta, key = {}, None
    for line in m.group(1).splitlines():
        if key and re.match(r"^\s*-\s+", line):                 # a block list item under the last key
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(unquote(line.split("-", 1)[1]))
            continue
        km = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if not km:
            continue
        key, v = km.group(1), km.group(2).strip()
        if v.startswith("[") and v.endswith("]"):
            meta[key] = [unquote(x) for x in v[1:-1].split(",") if x.strip()]
        elif v in ("", "null", "~"):
            meta[key] = None
        else:
            meta[key] = unquote(v)
    return meta, text[m.end():]


CHECK = re.compile(r"^\s*[-*]\s+\[([^\]]+)\]\s*(.+?)\s*$")
CHECK_CLOSED = re.compile(r"·\s*(done|dropped)\b", re.I)


def checks_in(text):
    """The note's Approved checks, as (tag, line) for each check still to do: tag is the task number that owns it
    (PRA004) or "open". Lines ending in "· done: ..." or "· dropped (...)" are left out. Fock keeps the section;
    the lab master's reviews get each task's lines (2026-12-07: PRA004's held-out test was approved in the
    note, never reached a brief, and no review caught it)."""
    m = re.search(r"^##\s+Approved checks[ \t]*$(.*?)(?=^##\s|\Z)", split_note(text)[1], re.M | re.S)
    out = []
    for line in m.group(1).splitlines() if m else []:
        c = CHECK.match(line)
        if c and not CHECK_CLOSED.search(c.group(2)):
            out.append((c.group(1).strip(), c.group(2)))
    return out


def yaml_value(v):
    if isinstance(v, list):
        return "[" + ", ".join(yaml_value(x) for x in v) + "]"
    v = str(v)
    plain = re.match(r"^[A-Za-z0-9][A-Za-z0-9 _./:+-]*$", v) and not re.match(r"^(true|false|yes|no|null|on|off|[0-9.]+)$", v, re.I) \
        and ": " not in v and not v.endswith(":")
    return v if plain else json.dumps(v, ensure_ascii=False)


def join_note(meta, body):
    keys = [k for k in FIELDS if k in meta] + [k for k in meta if k not in FIELDS]
    lines = ["{}: {}".format(k, yaml_value(meta[k])) for k in keys if meta[k] not in (None, "", [])]
    return "---\n" + "\n".join(lines) + "\n---\n" + body.lstrip("\n")


def new_note(slug, title, first, project):
    quoted = "\n".join("> " + l if l.strip() else ">" for l in first.strip().splitlines())
    fill = {"Question": quoted + f"\n\n({site_config.OWNER}'s first words; Fock sharpens this.)", "Ready for Make it work?": "Not yet.",
            "Tools": "Not settled: which code (VASP or Quantum ESPRESSO) and programs, and which cluster."}
    body = "\n".join("## {}\n\n{}\n".format(s, fill[s]) if s in fill else "## {}\n".format(s) for s in SECTIONS)
    meta = {"title": title, "status": "exploring", "project": project, "created": now(), "updated": now(), "thread": slug}
    os.makedirs(QUESTIONS, exist_ok=True)
    with open(note_path(slug), "w") as f:
        f.write(join_note(meta, body))


def note_hash(text):
    return hashlib.sha1(re.sub(r"(?m)^updated:.*\n", "", text or "").encode()).hexdigest()[:16]


def sync_note(slug):
    """Bring the note's frontmatter in line with the records the hub keeps (reading lists, hand-over, plan,
    a title the user renamed), stamp `updated` when its text changed, and take Fock's title and project back
    into the thread. Writes only when something differs."""
    path = note_path(slug)
    if not os.path.isfile(path):
        return
    with open(path, errors="replace") as f:
        text = f.read()
    meta, body = split_note(text)
    with editing(slug) as t:
        want = dict(meta)
        if t.get("renamed") or not meta.get("title"):
            want["title"] = t.get("title")
        want.setdefault("created", t.get("created"))
        want["thread"] = slug
        if not want.get("project") and t.get("project"):
            want["project"] = t["project"]
        lists = [o["list"] for o in load_orders() if o.get("thread") == slug and o.get("status") == "ready" and o.get("list")]
        if lists or meta.get("reading_lists"):
            want["reading_lists"] = sorted(set(list(meta.get("reading_lists") or []) + lists))
        if t.get("tasks") or meta.get("tasks"):               # tasks created from drafts that name this question
            want["tasks"] = sorted(set(list(meta.get("tasks") or []) + list(t.get("tasks") or [])))
        h = t.get("handover") or {}
        new_body = body
        if h.get("time"):                                     # the hand-over record, kept by the hub
            want["handed_over"] = h["time"][:16]
            if h.get("plan"):
                want["plan"] = h["plan"]
            record = "## Handed over\n\n{} to the lab master with Make it work. {}\n".format(h["time"][:16].replace("T", " "), {
                "queued": "It waits on his desk until he's free.", "planning": "He is planning it.",
                "planned": "His plan: {}.".format(h.get("plan")), "failed": "His run ended without a plan.",
                "returned": "He sent it back as not ready: {} His answer: {}.".format(sentence(h.get("why")), h.get("plan"))}.get(h.get("status"), ""))
            new_body = re.sub(r"(?ms)^## Handed over\n.*?(?=^## |\Z)", "", body).rstrip("\n") + "\n\n" + record
        if note_hash(text) != t.get("note_hash"):
            want["updated"] = now()
        out = join_note(want, new_body)
        if out != text:
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                f.write(out)
            os.replace(tmp, path)
        t["note_hash"] = note_hash(out)
        if not t.get("renamed") and want.get("title"):
            t["title"] = clean(want["title"], 120)
        if want.get("project"):
            t["project"] = want["project"]


# ---------- threads ----------

def new_thread(text, project=None):
    text = (text or "").strip()
    if len(text) < 10:
        raise ValueError("Say what you're wondering about in a sentence or two.")
    slug = slugify(text)
    first = text.splitlines()[0]
    title = clean(first if len(first) <= 90 else first[:87].rsplit(" ", 1)[0] + "…", 120)
    os.makedirs(THREADS, exist_ok=True)
    with board.editing(thread_path(slug), {}) as t:
        t.update(slug=slug, title=title, project=project or None, created=now(), updated=now(), session=None,
                 status="idle", messages=[], pending=[])
    new_note(slug, title, text, project or None)
    add_message(slug, site_config.OWNER, text, pending=True)
    sync_note(slug)
    return slug


def add_message(slug, who, text, pending=False, **extra):
    """One message in the thread. pending: also queue it for Fock's next turn."""
    with editing(slug) as t:
        mid = takeback.new_mid() if pending else None          # Edit can take it back until it's answered
        t.setdefault("messages", []).append(dict({"who": who, "text": text, "time": now()}, **(dict(extra, mid=mid) if mid else extra)))
        t["updated"] = now()
        if pending:
            t.setdefault("pending", []).append({"kind": "message", "text": text, "time": now(), "mid": mid})
            if t.get("status") != "replying":
                t["status"] = "queued"


def queue(slug, kind, text, silent=False, **extra):
    """Something for Fock's next turn: a reading list to read, or (silent) a note that waits for the user's next message."""
    with editing(slug) as t:
        t.setdefault("pending", []).append(dict({"kind": kind, "text": text, "time": now(), "silent": silent}, **extra))
        if not silent and t.get("status") != "replying":
            t["status"] = "queued"


def next_pending():
    """The thread that has waited longest for Fock (not counting silent notes)."""
    waiting = []
    for path in glob.glob(os.path.join(THREADS, "*.json")):
        t = board.load(path, {})
        due = [p["time"] for p in t.get("pending") or [] if not p.get("silent")]
        if due and t.get("status") != "replying":
            waiting.append((min(due), t["slug"]))
    return min(waiting)[1] if waiting else None


def take_turn(slug):
    """The prompt for Fock's next turn in this thread (everything waiting, in order); marks him replying."""
    with editing(slug) as t:
        parts = []
        for p in t.get("pending") or []:
            parts.append(f"{site_config.OWNER}: " + p["text"] if p["kind"] == "message" else p["text"])
        note = takeback.turn_note(t) if parts else ""       # after the user stopped the previous turn
        if note:
            parts.insert(0, note)
        t["pending"], t["status"] = [], "replying"
        prompt = "\n\n".join(parts)
        if prompt:
            t["last_prompt"] = prompt
        else:
            t["status"] = "idle"
        return prompt


def brief(slug):
    """The first turn's preamble: where the note is, the project, today's date."""
    t = load_thread(slug)
    p = t.get("project")
    return ("New question thread {}. Its note is {} (made from the template, with {owner}'s first words under "
            "Question): keep it current as you talk. {} Today is {}.").format(
        slug, rel(note_path(slug)),
        "{owner} filed it under project {0}; its page is hub/lab/projects/{0}.md.".format(p, owner=site_config.OWNER) if p else "No project yet.",
        time.strftime("%Y-%m-%d"), owner=site_config.OWNER)


def recap(slug, n=8):
    """For a thread whose Claude session is gone: the note and the last messages, so Fock can pick it up."""
    t = load_thread(slug)
    said = [m for m in t.get("messages", []) if m["who"] in (site_config.OWNER, "Fock")]
    while said and said[-1]["who"] == site_config.OWNER:                 # what the user just sent follows the recap
        said.pop()
    said = said[-n:]
    return ("Your earlier session for this thread is gone; pick it up from here. {} The last messages:\n\n{}\n\n"
            "Now continue:").format(brief(slug), "\n\n".join("{}: {}".format(m["who"], m["text"][:1500]) for m in said))


def begin(slug, pid):
    """The runner started: the office shows Fock thinking."""
    os.makedirs(FOCK, exist_ok=True)
    tmp = ACTIVITY + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"activity": "thinking", "thread": slug, "pid": int(pid), "since": now()}, f)
    os.replace(tmp, ACTIVITY)
    with editing(slug) as t:
        t["status"] = "replying"


def end(slug):
    """The runner stopped (always called): no partial reply, no activity, and the thread free again."""
    for path in (part_path(slug), ACTIVITY):
        if os.path.isfile(path) and (path != ACTIVITY or (board.load(ACTIVITY, {}).get("thread") == slug)):
            os.remove(path)
    if os.path.isfile(thread_path(slug)):
        with editing(slug) as t:
            if t.get("status") == "replying":
                t["status"] = "queued" if any(not p.get("silent") for p in t.get("pending") or []) else "idle"


def activity():
    """What Fock is doing, for the office; a file left by a run that was killed counts as idle."""
    act = board.load(ACTIVITY, None)
    try:
        os.kill(int(act["pid"]), 0)
        return act
    except (TypeError, KeyError, ValueError, OSError):
        return {"activity": "idle"}


def turn_ended(slug):
    """The hub's check after a turn's process exits: a turn that left no answer gets a Try again card."""
    if not os.path.isfile(thread_path(slug)):
        return
    t = load_thread(slug)
    if t.get("status") == "replying":
        add_message(slug, "hub", "Fock stopped without an answer.", kind="error", retry=True)
        end(slug)


def stopped(slug):
    """The user stopped Fock's turn (the hub ended the run): the thread is free, with a card saying so."""
    end(slug)
    with editing(slug) as t:
        takeback.stopped(t, "Fock")


def take_back(slug, mid):
    """Edit: the user's unanswered message leaves the thread; its text goes back into their message box."""
    with editing(slug) as t:
        return takeback.take_back(t, mid, "Fock")


# ---------- one turn's output (hub/fock pipes Claude's stream-json through these) ----------

def tool_label(name, inp):
    path = inp.get("file_path") or inp.get("path") or ""
    if name == "Read":
        return "reading " + (rel(path) if path else "a file")
    if name in ("Glob", "Grep"):
        return "searching the lab" + (" for " + clean(inp.get("pattern"), 40) if inp.get("pattern") else "")
    if name in ("WebSearch", "web_search"):
        return "searching the web" + (": " + clean(inp.get("query"), 60) if inp.get("query") else "")
    if name in ("WebFetch", "web_fetch"):
        m = re.match(r"https?://([^/]+)", inp.get("url") or "")
        return "reading " + (m.group(1) if m else "a web page")
    if name in ("Edit", "Write", "MultiEdit"):
        return "updating the question note"
    if name == "Bash":                                    # his only command (the guard blocks any other)
        return "filing a work order for Hartree"
    return "working"


def stream(slug, part=None, label=None):
    """Pass Claude's stream-json through to the log (stdout) and keep <slug>.part current: the text of the
    message he's writing and what he's doing, at most every 0.4 s. Hartree's runner passes its own part file
    and tool labels (hub/readinglists.py)."""
    part, label = part or part_path(slug), label or tool_label
    os.makedirs(os.path.dirname(part), exist_ok=True)
    tmp = part + ".tmp"
    state, last = {"text": "", "doing": "thinking", "time": now()}, [0.0, None]

    def save(force=False):                             # a new activity shows at once; text at most every 0.4 s
        snap = (state["text"], state["doing"])
        if snap == last[1] or (not force and last[1] and snap[1] == last[1][1] and time.time() - last[0] < 0.4):
            return
        state["time"] = now()
        with open(tmp, "w") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, part)
        last[0], last[1] = time.time(), snap

    save(True)
    for line in sys.stdin:
        sys.stdout.write(line)
        sys.stdout.flush()
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "stream_event":
            ev = e.get("event") or {}
            kind = ev.get("type")
            if kind == "message_start":
                state["text"] = ""
            elif kind == "content_block_start":
                cb = ev.get("content_block") or {}
                if cb.get("type") in ("thinking", "redacted_thinking"):
                    state["doing"] = "thinking"
                elif cb.get("type") == "text":
                    state["doing"] = "writing"
                elif cb.get("type") in ("tool_use", "server_tool_use"):
                    state["doing"] = label(cb.get("name"), {})
            elif kind == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                state["text"] += ev["delta"].get("text", "")
        elif e.get("type") == "assistant":                  # a whole message: its tool calls, with their inputs
            for c in (e.get("message") or {}).get("content") or []:
                if c.get("type") in ("tool_use", "server_tool_use"):
                    state["doing"] = label(c.get("name"), c.get("input") or {})
            save(True)
        elif e.get("type") == "user":                       # a tool's result came back
            state["doing"] = "thinking"
        save()
    save(True)


def run_result(log, err=""):
    """One headless run's outcome from its stream-json log: (result event or None, session id, stderr, usage)."""
    result, sid = None, None
    for line in open(log, errors="replace") if os.path.isfile(log) else []:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            sid = e.get("session_id") or sid
        elif e.get("type") == "result":
            result = e
    errors = open(err, errors="replace").read() if err and os.path.isfile(err) else ""
    usage = {}
    if result:
        u = result.get("usage") or {}
        usage = {"input": u.get("input_tokens", 0), "cache_read": u.get("cache_read_input_tokens", 0),
                 "cache_write": u.get("cache_creation_input_tokens", 0), "output": u.get("output_tokens", 0),
                 "seconds": round((result.get("duration_ms") or 0) / 1000, 1), "turns": result.get("num_turns"),
                 "session_cost_usd": round(result.get("total_cost_usd") or 0, 4)}     # API-equivalent, whole session so far
    return result, sid, errors, usage


def finish(slug, log, err=""):
    """Fock's answer (the run's result) into the thread, with its cost; the session id kept for the next turn.
    Exit code 3: the session to resume was gone (the runner then starts afresh with a recap)."""
    result, sid, errors, usage = run_result(log, err)
    if result is None and "No conversation found" in errors:
        with editing(slug) as t:
            t["session"] = None
        return 3
    text = ((result or {}).get("result") or "").strip()
    if text and not (result or {}).get("is_error"):
        add_message(slug, "Fock", text, usage=usage)
    else:
        why = "He ran out of turns before answering." if (result or {}).get("subtype") == "error_max_turns" else \
              "He stopped without an answer." + (" " + clean(text or errors, 200) if (text or errors.strip()) else "")
        add_message(slug, "hub", why, kind="error", retry=True, usage=usage or None)
    with editing(slug) as t:
        t["session"] = (result or {}).get("session_id") or sid or t.get("session")
    sync_note(slug)
    return 0


# ---------- work orders for Hartree ----------

def file_order(slug, request, why):
    """Fock's work order: Hartree searches when his slot is free; the list comes back to this thread."""
    t = load_thread(slug)
    request, why = clean(request, 1200), clean(why, 600)
    if len(request) < 15:
        raise ValueError("Say what to find in a sentence or two: systems, properties, methods, the kind of evidence.")
    mine = [o for o in load_orders() if o.get("thread") == slug]
    open_ = [o for o in mine if o.get("status") in OPEN_ORDER]
    if open_:
        raise ValueError("This thread already has an open order ({}); wait for its list.".format(open_[0]["id"]))
    if sum(1 for o in mine if o.get("created", "")[:10] == time.strftime("%Y-%m-%d")) >= 3:
        raise ValueError(f"Three orders for this question today already; ask {site_config.OWNER} before filing more.")
    with board.editing(ORDERS, {"orders": []}) as d:
        oid = board.next_id(d, d["orders"], "W")
        d["orders"].append({"id": oid, "thread": slug, "title": t.get("title"), "project": t.get("project"),
                            "request": request, "why": why, "status": "queued", "created": now()})
    add_message(slug, "hub", request, kind="order", order=oid, why=why)
    return oid


def set_order(oid, **changes):
    with board.editing(ORDERS, {"orders": []}) as d:
        for o in d["orders"]:
            if o["id"] == oid:
                o.update(changes)
                return o


def next_order():
    return next((o for o in load_orders() if o.get("status") == "queued"), None)


def order_text(o):
    """What Hartree gets (and what the reading list shows as the request)."""
    return "{}\n\nWhy: {}\nFor the question: {}".format(o["request"], o.get("why") or "(not given)", o.get("title") or o["thread"])


def find_list(oid):
    """The reading list Hartree made for this order (hub/lit new records the order id)."""
    for path in sorted(glob.glob(os.path.join(LIT, "L[0-9][0-9][0-9]-*", "list.json")), reverse=True)[:40]:
        d = board.load(path, {})
        if d.get("order") == oid:
            return d
    return None


def lit_running():
    """Hartree is searching (his launcher writes literature/activity.json with its pid)."""
    act = board.load(os.path.join(LIT, "activity.json"), None)
    try:
        os.kill(int(act["pid"]), 0)
        return True
    except (TypeError, KeyError, ValueError, OSError):
        return False


def list_info(lid):
    if not os.path.isfile(os.path.join(LIT, lid, "list.json")):     # The user deleted it (hub/readinglists.py)
        return {"id": lid, "title": "", "count": 0, "html": None, "deleted": True}
    d = board.load(os.path.join(LIT, lid, "list.json"), {})
    html = os.path.join(HERE, "notebooks", "html", "literature", lid + ".html")
    return {"id": lid, "title": d.get("title") or clean(d.get("prompt"), 90), "count": len(d.get("papers") or []),
            "html": "/notebooks/html/literature/{}.html".format(lid) if os.path.isfile(html) else None}


def deliver(o, lst):
    """A finished list goes to Fock: a card in the thread and one turn to read it and tell the user."""
    info = list_info(lst["id"])
    set_order(o["id"], status="ready", list=lst["id"], count=info["count"], finished=now())
    if not os.path.isfile(thread_path(o["thread"])):              # the thread was deleted meanwhile
        return
    add_message(o["thread"], "hub", "Hartree's reading list {} is ready: {} paper{}.".format(
        lst["id"][:4], info["count"], "" if info["count"] == 1 else "s"), kind="list", order=o["id"], list=lst["id"])
    queue(o["thread"], "list", ("Hub: Hartree's reading list {} for your work order {} is ready ({} papers): {}/READING-LIST.md "
                                f"(list.json has the details). Read it, update the note's What the papers say, and tell {site_config.OWNER} in a "
                                "few sentences what came back and what it changes for the question.").format(
        lst["id"], o["id"], info["count"], rel(os.path.join(LIT, lst["id"]))), order=o["id"], list=lst["id"])
    if load_thread(o["thread"]).get("status") != "replying":
        sync_note(o["thread"])


REVISED = ("Hub: {owner} had Hartree revise reading list {lid}, from your work order {oid}. {lines} The change log is in "
           "{path}/READING-LIST.md (Changes) and list.json (revisions). Look at the papers it added or dropped, update the "
           f"note's What the papers say if it changes anything, and tell {site_config.OWNER} in a sentence or two what it changes for the "
           "question, or that it changes nothing.")


def revised(slug, lid, oid, lines, matters):
    """The user refined a list Hartree made for Fock's work order (hub/readinglists.py): a card in the thread for each
    revision. One that added or dropped papers or changed the scope matters for the question, so Fock gets one turn
    (merged with a revision turn of the same list still waiting); a reorder, retag or reworded reason only waits, as
    a silent note, for the user's next message. lines: each revision in one line ("Rev 2, 2026-10-17: ...")."""
    if not os.path.isfile(thread_path(slug)):
        return None
    for line in lines:
        add_message(slug, "hub", "Hartree revised {}. {}".format(lid[:4], line), kind="revision", list=lid, order=oid)
    if not matters:
        queue(slug, "note", "Hub: {owner} had Hartree revise reading list {} (no paper added or dropped). {}".format(
            lid, " ".join(lines), owner=site_config.OWNER), silent=True, list=lid)
        return "silent"
    with editing(slug) as t:
        waiting = next((p for p in t.get("pending") or [] if p.get("kind") == "revision" and p.get("list") == lid), None)
        if waiting:
            waiting["lines"] = waiting.get("lines", []) + lines
        else:
            waiting = {"kind": "revision", "time": now(), "silent": False, "list": lid, "lines": lines}
            t.setdefault("pending", []).append(waiting)
        waiting["text"] = REVISED.format(lid=lid, oid=oid, lines=" ".join(waiting["lines"]), path=rel(os.path.join(LIT, lid)),
                                         owner=site_config.OWNER)
        if t.get("status") != "replying":
            t["status"] = "queued"
    return "pending"


def order_failed(o, why="Hartree's search ended without a reading list."):
    set_order(o["id"], status="failed", finished=now())
    if os.path.isfile(thread_path(o["thread"])):
        add_message(o["thread"], "hub", why, kind="error", order=o["id"])


# ---------- Make it work: the note goes to the lab master ----------

def handover_request(slug):
    """The user clicked Make it work. Refuses while Fock is still writing or the note is already with the lab master."""
    t = load_thread(slug)
    if t.get("status") == "replying":
        raise ValueError("Fock is still writing; hand it over when he's done.")
    h = t.get("handover") or {}
    if h.get("status") in ("queued", "planning"):
        raise ValueError("The lab master already has this question.")
    if not os.path.isfile(note_path(slug)):
        raise ValueError("This question has no note.")
    with open(note_path(slug)) as f:                       # Fock's readiness opens Make it work (2026-12-03)
        meta, _ = split_note(f.read())
    if str(meta.get("status") or "") != "ready":
        raise ValueError("Make it work opens once Fock marks the note ready; its 'Ready for Make it work?' section "
                         "says what's still missing.")
    with editing(slug) as t:
        t["handover"] = {"status": "queued", "time": now(), "count": h.get("count", 0) + 1}
    add_message(slug, "hub", "Make it work: Fock takes the note to the lab master.", kind="handover")
    sync_note(slug)


def next_handover():
    waiting = [(t["handover"]["time"], t["slug"]) for t in (board.load(p, {}) for p in glob.glob(os.path.join(THREADS, "*.json")))
               if (t.get("handover") or {}).get("status") == "queued"]
    return min(waiting)[1] if waiting else None


def drafted(slug, since):
    """Drafts naming this question written since his run started (hub/drafts/<name>/task.json)."""
    out = []
    for path in glob.glob(os.path.join(DRAFTS, "*", "task.json")):
        if os.path.getmtime(path) >= since - 2 and board.load(path, {}).get("question") == slug:
            out.append(os.path.basename(os.path.dirname(path)))
    return out


def verdict(slug, plan, since=0):
    """Is the question ready, by the lab master's Make it work answer? He starts it with `Ready: yes` or
    `Not ready: <what's missing>` (hub/labmaster question). Without that line it counts as ready when he
    drafted a task for this question during the run. Also the answer's first line after the Ready line."""
    path = plan if os.path.isabs(plan) else os.path.join(HERE, plan)
    lines = [l.replace("**", "").replace("`", "").strip().lstrip("#>*- ").strip()
             for l in (open(path, errors="replace") if os.path.isfile(path) else [])]
    lines = [l for l in lines if l and not l.startswith("(log: ")]
    for i, line in enumerate(lines[:5]):
        m = READY.match(line)
        if m:
            ready = m.group(1).lower() == "ready" and not re.match(r"(?i)not?\b", m.group(2))
            why = "" if ready else m.group(2).strip() or "no reason on his Ready line; see his answer."
            return {"ready": ready, "why": clean(why, 600), "headline": clean(lines[i + 1] if i + 1 < len(lines) else "", 140)}
    ready = bool(drafted(slug, since))
    return {"ready": ready, "why": "" if ready else "no Ready line and no drafts for it; see his answer.",
            "headline": clean(lines[0] if lines else "", 140)}


RETURNED = ("Hub: {owner} clicked Make it work and the lab master sent the question back as not ready. His reason: {why} "
            "His whole answer: {plan}. Read it, and only what it points to that you need. Update the note where you can "
            f"(Open points, Ready for Make it work?, status), and tell {site_config.OWNER} in a few sentences what is still needed from "
            f"them. {site_config.OWNER} clicks Make it work again when it's ready.")


def handover_status(slug, status, plan=None, note=None):
    """planning (his run started), planned (his plan is in History: linked in the note), returned (his answer
    says it isn't ready: his reason goes in the thread and Fock gets one turn to answer it), failed. A plan is
    read for its Ready line here, so a planned run that isn't ready becomes returned."""
    if not os.path.isfile(thread_path(slug)):
        return
    h = load_thread(slug).get("handover") or {}
    v = None
    if plan and status == "planned":
        try:
            since = time.mktime(time.strptime(h.get("started") or h.get("time") or "", "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            since = 0
        v = verdict(slug, plan, since)
        status = "planned" if v["ready"] else "returned"
        note = "The lab master's plan: " + v["headline"] if v["ready"] else v["why"]
    with editing(slug) as t:
        h = t.setdefault("handover", {})
        h["status"] = status
        if status == "planning":
            h["started"] = now()
        if plan:
            h["plan"] = plan
        if status == "returned":
            h.update(why=v["why"], returned=now())
    if note:
        add_message(slug, "hub", note, kind=("plan" if status == "planned" else status) if plan else "handover",
                    **({"file": plan} if plan else {}))
    if status == "returned":                                  # one turn for Fock to answer his objections
        queue(slug, "returned", RETURNED.format(why=sentence(v["why"]), plan=plan, owner=site_config.OWNER), plan=plan)
    elif plan:                                                # Fock hears about it with the user's next message
        queue(slug, "note", "Hub: {owner} handed this question to the lab master with Make it work; his plan is {}.".format(plan, owner=site_config.OWNER), silent=True)
    if load_thread(slug).get("status") != "replying":
        sync_note(slug)


# ---------- Results: tasks drafted from the question come back to Fock ----------

def link_task(slug, task, cluster=None):
    """A draft naming this question became a task (hub/push_task.py): kept in the thread and the note's
    frontmatter, so its result comes back to Fock when the user closes it."""
    with editing(slug) as t:
        if task in (t.get("tasks") or []):
            return
        t.setdefault("tasks", []).append(task)
    add_message(slug, "hub", "{} created from this question{}.".format(task, " on " + cluster.title() if cluster else ""),
                kind="task", task=task)
    queue(slug, "note", "Hub: task {} was created from this question's plan.".format(task), silent=True)
    if load_thread(slug).get("status") != "replying":
        sync_note(slug)


def closed(task, desk):
    """The user is done with this task's result: done, reviewed, a lab master card for its last step, and nothing
    left on the desk (Accept clicked, or every choice on the card made). An analysis that ends READY is done
    before anyone reads it, so done alone isn't enough."""
    if not task or task.get("status") != "done" or task.get("needs_review") or task.get("id") in desk:
        return False
    card = board.load(os.path.join(RESULTS, task["id"], "CARD.json"), None)
    return isinstance(card, dict) and card.get("step", task.get("last_role")) == task.get("last_role")


def results_prompt(tasks):
    one = len(tasks) == 1
    return ("Hub: {} from this question {} closed; {owner} is done with {}. Card{}: {}. Read {}, and only what else you "
            "truly need. Add what {} to the note under What the results say, say there whether the question is answered, "
            f"partly answered or needs more work, and tell {site_config.OWNER} in 2 to 4 sentences.").format(
        "Task " + tasks[0] if one else "Tasks " + listed(tasks), "is" if one else "are", "it" if one else "them",
        "" if one else "s", ", ".join("results/{}/CARD.json".format(x) for x in tasks), "it" if one else "them",
        "it settles" if one else "they settle", owner=site_config.OWNER)


def results_due(state):
    """The hub's check after each refresh (ui/state.json's floors and desk): linked tasks the user has closed go
    to Fock, one turn per thread however many closed together. Each is reported once (the thread's
    `reported`, so a hub restart doesn't repeat it). Returns the threads that got one."""
    tasks = {t.get("id"): t for d in (state.get("floors") or {}).values() for t in d.get("tasks") or []}
    desk = {i.get("task") for i in state.get("inbox") or []}
    out = []
    for path in glob.glob(os.path.join(THREADS, "*.json")):
        t = board.load(path, {})
        due = [x for x in t.get("tasks") or [] if x not in (t.get("reported") or {}) and closed(tasks.get(x), desk)]
        if due and t.get("slug"):
            report_results(t["slug"], due)
            out.append(t["slug"])
    return out


def report_results(slug, due):
    """Marks the tasks reported and gives Fock one turn for them (merged into a results turn still waiting)."""
    with editing(slug) as t:
        done = t.setdefault("reported", {})
        due = [x for x in due if x not in done]
        for x in due:
            done[x] = now()
        waiting = next((p for p in t.get("pending") or [] if p.get("kind") == "results"), None)
        if waiting:                                           # still waiting for him: one turn for all of them
            waiting["tasks"] = waiting.get("tasks", []) + due
            waiting["text"] = results_prompt(waiting["tasks"])
        elif due:
            t.setdefault("pending", []).append({"kind": "results", "text": results_prompt(due), "time": now(), "silent": False, "tasks": due})
        if due and t.get("status") != "replying":
            t["status"] = "queued"
    if due:
        add_message(slug, "hub", "{} {} closed: Fock reads {} card{} and notes what {} for the question.".format(
            listed([x.split("-")[0] for x in due]), "is" if len(due) == 1 else "are", "its" if len(due) == 1 else "their",
            "" if len(due) == 1 else "s", "it settles" if len(due) == 1 else "they settle"), kind="results", tasks=due)


# ---------- the user's edits ----------

def rename(slug, title):
    title = clean(title, 120)
    if len(title) < 3:
        raise ValueError("Give it a title of a few words.")
    with editing(slug) as t:
        t["title"], t["renamed"] = title, True
    if load_thread(slug).get("status") != "replying":
        sync_note(slug)


def delete(slug):
    t = load_thread(slug)
    if t.get("status") == "replying":
        raise ValueError("Fock is writing in this thread; delete it when he's done.")
    if (t.get("handover") or {}).get("status") in ("queued", "planning"):
        raise ValueError("The lab master has this question right now; delete it after his plan is in.")
    if any(o.get("thread") == slug and o.get("status") == "searching" for o in load_orders()):
        raise ValueError("Hartree is searching for this question; delete it when his list is in.")
    with board.editing(ORDERS, {"orders": []}) as d:
        for o in d["orders"]:
            if o.get("thread") == slug and o.get("status") == "queued":
                o["status"] = "cancelled"
    for path in (thread_path(slug), part_path(slug), note_path(slug), thread_path(slug) + ".lock"):
        if os.path.isfile(path):
            os.remove(path)


def retry(slug):
    """Send the last turn's input again (after a turn that ended without an answer)."""
    with editing(slug) as t:
        if t.get("status") == "replying":
            raise ValueError("Fock is already on it.")
        if not t.get("last_prompt") or not any(m.get("retry") for m in t.get("messages", [])):
            raise ValueError("Nothing to send again.")
        t.setdefault("pending", []).insert(0, {"kind": "retry", "text": t["last_prompt"], "time": now()})
        t["status"] = "queued"
        for m in t.get("messages", []):
            m.pop("retry", None)


# ---------- what the office and the Fock window show ----------

def summary():
    """Every thread, newest first, with what the thread list shows."""
    rows, orders = [], load_orders()
    for path in glob.glob(os.path.join(THREADS, "*.json")):
        t = board.load(path, {})
        if not t.get("slug"):
            continue
        meta = split_note(open(note_path(t["slug"]), errors="replace").read())[0] if os.path.isfile(note_path(t["slug"])) else {}
        said = [m for m in t.get("messages", []) if m["who"] in (site_config.OWNER, "Fock")]
        rows.append({"slug": t["slug"], "title": t.get("title"), "project": t.get("project"), "status": t.get("status", "idle"),
                     "created": t.get("created"), "updated": t.get("updated"), "note_status": meta.get("status"),
                     "replies": sum(1 for m in said if m["who"] == "Fock"),
                     "last": {"who": said[-1]["who"], "text": said[-1]["text"][:140]} if said else None,
                     "handover": (t.get("handover") or {}).get("status"),
                     "orders": sum(1 for o in orders if o.get("thread") == t["slug"] and o.get("status") in OPEN_ORDER)})
    return sorted(rows, key=lambda r: r.get("updated") or "", reverse=True)


def view(slug):
    """One thread for the Fock window: messages, the reply he's writing, its orders and lists, the note."""
    t = load_thread(slug)
    part = board.load(part_path(slug), None) if t.get("status") == "replying" else None
    lists = {m["list"]: list_info(m["list"]) for m in t.get("messages", []) if m.get("list")}
    note = open(note_path(slug), errors="replace").read() if os.path.isfile(note_path(slug)) else ""
    for k in ("last_prompt", "note_hash", "session"):
        t.pop(k, None)
    for m in t.get("messages", []):                         # the lab master's plan, readable in the thread
        if m.get("kind") in ("plan", "returned") and m.get("file"):
            path = m["file"] if os.path.isabs(m["file"]) else os.path.join(HERE, m["file"])
            m["plan_text"] = open(path, errors="replace").read()[-12000:] if os.path.isfile(path) else ""
        if m.get("kind") == "results":                      # each closed task's card, in one line
            m["cards"] = []
            for task in m.get("tasks") or []:
                c = board.load(os.path.join(RESULTS, task, "CARD.json"), {})
                html = os.path.join(HERE, "notebooks", "html", "tasks", task + ".html")
                m["cards"].append({"task": task, "title": c.get("title"), "result": c.get("result"),
                                   "verdict": (c.get("verdict") or {}).get("text") if isinstance(c.get("verdict"), dict) else None,
                                   "html": "/notebooks/html/tasks/{}.html".format(task) if os.path.isfile(html) else None})
    t["editable"] = takeback.editable(t, "Fock")            # The user's messages Edit can take back
    t["pending"] = [p for p in t.get("pending") or [] if not p.get("silent")]
    return dict(t, partial=part, orders=[o for o in load_orders() if o.get("thread") == slug], lists=lists, note=note,
                note_path=rel(note_path(slug)))


def window(slug=None):
    out = {"threads": summary(), "activity": activity()}
    if slug and SLUG.match(slug) and os.path.isfile(thread_path(slug)):
        out["thread"] = view(slug)
    return out


def office_state():
    """Fock's corner in the office: what he's doing, his threads, open orders, and the latest hand-overs (and
    notes sent back) and list deliveries (the office plays a walk for each new one)."""
    threads, orders = summary(), load_orders()
    recent = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 2 * 86400))
    hand = []
    for path in glob.glob(os.path.join(THREADS, "*.json")):
        t = board.load(path, {})
        h = t.get("handover") or {}
        if h.get("time"):                                    # returned: when the lab master sent it back
            hand.append({"thread": t.get("slug"), "title": t.get("title"), "time": h["time"], "status": h.get("status"),
                         "returned": h.get("returned")})
    return {**activity(), "threads": threads[:40],
            "orders": [o for o in orders if o.get("status") in OPEN_ORDER or (o.get("finished") or "") >= recent][-20:],
            "handovers": sorted(hand, key=lambda h: h["time"])[-5:],
            "deliveries": sorted(({"order": o["id"], "thread": o["thread"], "list": o.get("list"), "time": o["finished"]}
                                  for o in orders if o.get("status") == "ready" and o.get("finished")), key=lambda d: d["time"])[-5:]}


# ---------- command line ----------

def main():
    ap = argparse.ArgumentParser(prog="hub/questions.py", description="Fock's question threads and work orders.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("order", help="file a work order for Hartree (Fock, during a turn)")
    p.add_argument("request")
    p.add_argument("why")
    sub.add_parser("list")
    for name in ("show", "session", "brief", "recap", "end", "stream"):
        sub.add_parser(name).add_argument("slug")
    p = sub.add_parser("begin")
    p.add_argument("slug")
    p.add_argument("pid")
    p = sub.add_parser("finish")
    p.add_argument("slug")
    p.add_argument("log")
    p.add_argument("err", nargs="?", default="")
    a = ap.parse_args()
    try:
        if a.cmd == "order":
            oid = file_order(os.environ.get("RCC_FOCK_THREAD", ""), a.request, a.why)
            print("Work order {} filed. The hub starts Hartree when he's free; a list takes him a few minutes. "
                  "It comes back to this thread as a message.".format(oid))
        elif a.cmd == "list":
            for r in summary():
                print("{:10s} {:9s} {}  {}".format(r["slug"][:10], r["status"], (r["updated"] or "")[:16], r["title"]))
        elif a.cmd == "show":
            for m in load_thread(a.slug).get("messages", []):
                print("[{}] {}: {}\n".format(m["time"][11:16], m["who"], m["text"]))
        elif a.cmd == "session":
            print(load_thread(a.slug).get("session") or "")
        elif a.cmd == "brief":
            print(brief(a.slug))
        elif a.cmd == "recap":
            print(recap(a.slug))
        elif a.cmd == "begin":
            begin(a.slug, a.pid)
        elif a.cmd == "end":
            end(a.slug)
        elif a.cmd == "stream":
            stream(a.slug)
        elif a.cmd == "finish":
            sys.exit(finish(a.slug, a.log, a.err))
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
