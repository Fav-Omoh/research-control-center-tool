#!/usr/bin/env python3
"""The builder chat (2026-12-07): Claude Code itself, in the office, so the owner needn't open a terminal. Each chat is
one Claude Code session started in the project folder with the owner's own settings and memory, the same as a
terminal session, plus hub/lab/builder/CHAT.md and chat-settings.json. A small host process (`host` below) keeps the
session alive; the hub starts it detached, so a hub restart doesn't end it. The host speaks Claude Code's stream-json
protocol: the owner's messages go in; replies, tool calls and background tasks come out; a tool call that needs the
owner's OK waits for Approve or Deny in the Builder window (ui/builder.js). Stop, the permission mode, the model and
the effort work as in the terminal. The builder works on the live code and commits its own changes (CHAT.md).
Send to builder on an open item starts a chat on that item. Files a reply names (a report, a plot; 2026-12-08) show
in the window as links, images as previews, and in its Files list, with Open and Show in Finder.

  python3 hub/builder.py host <chat>    the hub starts it when a message arrives; it ends after IDLE quiet seconds
                                        with nothing running, and the next message resumes the session
  python3 hub/builder.py others         for a chat's session (CHAT.md): the other chats at work in this folder and
                                        the files they changed and haven't committed (2026-12-08)

Records (gitignored), hub/builds/chats/<chat>/:
  meta.json   title, created, item                     (the hub)
  state.json  status, session, mode, model, effort, approvals waiting, background tasks, context, partial reply (the host)
  log.jsonl   the conversation, one entry per line     (the host)
  inbox/      the hub's requests: messages, Stop, answers, mode, model and effort changes, one file each (the hub)
  host.lock   held by the live host; prompt.md, claude.err, host.log
"""
import base64
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_config  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHATS = os.environ.get("RCC_BUILDER_CHATS") or os.path.join(HERE, "hub", "builds", "chats")
CLAUDE = os.environ.get("RCC_CLAUDE") or "claude"
ROLE = os.path.join(HERE, "hub", "lab", "builder", "CHAT.md")
SETTINGS = os.path.join(HERE, "hub", "lab", "builder", "chat-settings.json")
WRITING = os.path.join(HERE, "cluster", "config", "roles", "writing.md")
IDLE = int(os.environ.get("RCC_BUILDER_IDLE") or 1800)       # a quiet session sleeps after 30 minutes
MODES = ("default", "acceptEdits", "plan", "auto")              # bypassPermissions is never offered
EFFORTS = ("", "low", "medium", "high", "xhigh", "max")         # "": the owner's settings
CLIP = 6000                                                     # a tool's output, as kept for the window
IMAGE_LINE = re.compile(r"\[image: (hub/lab/uploads/[\w./-]+?\.(png|jpg|gif|webp))\]")
MEDIA = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
# Files a reply names that the window links (2026-12-08: reports, plots, their data and scripts): a path from the top
# folder, or a full one inside it. OPENABLE: what Open hands to the Mac's default app (never a script, which it could run).
IMAGES = ("png", "jpg", "jpeg", "gif", "svg", "webp")
TEXTS = ("tex", "bib", "csv", "dat", "txt", "json", "py", "md", "log", "sh", "html")
OPENABLE = IMAGES + ("pdf", "tex", "bib", "csv", "dat", "txt", "md", "json", "docx", "pptx", "xlsx", "key")
_EXT = "|".join(sorted(set(IMAGES + TEXTS + OPENABLE + ("zip",)), key=len, reverse=True))
FILE_REF = re.compile(r"(?P<abs>{top}[^\s`'\"()<>\[\]|*]+?\.(?:{ext}))(?![\w/-])|"
                      r"(?<![\w/.~-])(?P<rel>[\w][\w.+-]*(?:/[\w.+-]+)*\.(?:{ext}))(?![\w/-])"
                      .format(top=re.escape(HERE + "/"), ext=_EXT), re.I)


class BuilderError(Exception):
    pass


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def chat_dir(cid):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", cid or ""):
        raise BuilderError("No such chat.")
    return os.path.join(CHATS, cid)


def read_json(path, default=None):
    for _ in range(3):                      # a file being replaced: try again
        try:
            with open(path) as f:
                return json.load(f)
        except FileNotFoundError:
            return default
        except ValueError:
            time.sleep(0.05)
    return default


def write_json(path, data):
    tmp = "{}.{}.tmp".format(path, os.getpid())
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def clip(text, n=CLIP):
    text = str(text or "")
    return text if len(text) <= n else text[:n] + "\n… ({} more characters)".format(len(text) - n)


# ---------- the hub's side: chats, requests to the host, what the window shows ----------

def project_file(rel):
    """A file inside the project folder, by its path from the top: the full path, or None (outside, missing, private)."""
    rel = (rel or "").strip()
    if rel.startswith(HERE + "/"):
        rel = rel[len(HERE) + 1:]
    if not rel or rel.startswith("/") or ".." in rel.split("/") or rel.endswith("board.json"):
        return None
    full = os.path.realpath(os.path.join(HERE, rel))
    if not full.startswith(os.path.realpath(HERE) + os.sep) or not os.path.isfile(full):
        return None
    return full


def file_refs(text):
    """The project files a reply names: [{"w": as written, "path": from the top folder}], each once."""
    out, seen = [], set()
    for m in FILE_REF.finditer(text or ""):
        written = m.group("abs") or m.group("rel")
        rel = written[len(HERE) + 1:] if m.group("abs") else written
        if rel in seen or not project_file(rel):
            continue
        seen.add(rel)
        out.append({"w": written, "path": rel})
        if len(out) >= 40:
            break
    return out


def file_kind(rel):
    ext = rel.rsplit(".", 1)[-1].lower()
    return "image" if ext in IMAGES else "pdf" if ext == "pdf" else "text" if ext in TEXTS else "file"


_FILES = {}                                  # chat -> [log bytes read, paths its replies named, newest last]


def listed(rel):
    """The Files list holds outputs: anything in reports/ or presentations/, and figures, documents, LaTeX and tables
    anywhere; code and the lab's records stay plain links in the reply."""
    return rel.startswith(("reports/", "presentations/")) or rel.rsplit(".", 1)[-1].lower() in OPENABLE + ("zip",) and \
        rel.rsplit(".", 1)[-1].lower() not in ("md", "json", "txt")


def chat_files(cid, d):
    """The outputs the chat's replies named (listed), newest mention last, with kind, size and time now (a redrawn
    plot shows its new version)."""
    path = os.path.join(d, "log.jsonl")
    done, paths = _FILES.get(cid) or [0, []]
    try:
        with open(path, "rb") as f:
            f.seek(done)
            chunk = f.read()
    except OSError:
        return []
    end = chunk.rfind(b"\n") + 1                # whole lines only: the host may be writing the last one
    for line in chunk[:end].splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("k") == "text":
            for ref in file_refs(e.get("text")):
                if ref["path"] in paths:
                    paths.remove(ref["path"])
                paths.append(ref["path"])
    _FILES[cid] = [done + end, paths]
    out = []
    for rel in paths:
        full = project_file(rel) if listed(rel) else None
        if full:
            st = os.stat(full)
            out.append({"path": rel, "kind": file_kind(rel), "size": st.st_size, "mtime": int(st.st_mtime)})
    return out


def open_file(rel, how="open"):
    """Open: the file in the Mac's default app (Preview for a PDF, the LaTeX editor for a .tex). Reveal: in Finder."""
    full = project_file(rel)
    if not full:
        raise BuilderError("That file isn't in the project folder any more.")
    if how == "reveal":
        cmd = ["open", "-R", full]
    elif rel.rsplit(".", 1)[-1].lower() in OPENABLE:
        cmd = ["open", full]
    else:
        raise BuilderError("Open is only for documents, images and data; use Show in Finder for this one.")
    subprocess.run(cmd, check=True, timeout=15, capture_output=True)

def new(text, item=None, title=None, model=None):
    """A chat whose first message is `text`; returns its id. The caller starts its host (ensure_host)."""
    cid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    d = chat_dir(cid)
    os.makedirs(os.path.join(d, "inbox"))
    first = re.sub(r"\s+", " ", IMAGE_LINE.sub("", text)).strip()
    write_json(os.path.join(d, "meta.json"), {"title": (title or first[:80] or "New chat").strip(), "created": now(),
                                              "item": item})
    if model:
        write_json(os.path.join(d, "state.json"), {"model": model, "status": "asleep"})
    send(cid, text)
    return cid


def request(cid, kind, **fields):
    """A request to the chat's host: a file in its inbox, taken in order."""
    d = chat_dir(cid)
    if not os.path.isdir(d):
        raise BuilderError("No such chat.")
    os.makedirs(os.path.join(d, "inbox"), exist_ok=True)
    name = "{:020d}-{}.json".format(time.time_ns(), uuid.uuid4().hex[:6])
    write_json(os.path.join(d, "inbox", name), dict(fields, type=kind, time=now()))
    return name


def send(cid, text):
    text = (text or "").strip()
    if not text:
        raise BuilderError("Write a message first.")
    return request(cid, "message", text=text)


def host_alive(cid):
    """Whether the chat's host runs: it holds host.lock for its whole life."""
    path = os.path.join(chat_dir(cid), "host.lock")
    if not os.path.exists(path):
        return False
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def ensure_host(cid):
    """Start the chat's host unless it runs. Detached: it outlives a hub restart."""
    if host_alive(cid):
        return False
    d = chat_dir(cid)
    with open(os.path.join(d, "host.log"), "a") as out:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "host", cid], cwd=HERE, stdin=subprocess.DEVNULL,
                         stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    return True


def status(cid, state=None):
    """working | waiting (an approval) | idle | starting | asleep | stopped (the host ended mid-turn)."""
    d = chat_dir(cid)
    state = read_json(os.path.join(d, "state.json"), {}) if state is None else state
    if host_alive(cid):
        if state.get("pending"):
            return "waiting"
        return state.get("status") or "starting"
    if os.listdir(os.path.join(d, "inbox")) if os.path.isdir(os.path.join(d, "inbox")) else []:
        return "starting"
    return "stopped" if state.get("status") in ("working", "starting") else "asleep"


def chats():
    """Every chat, newest activity first, as the window's list shows it."""
    out = []
    for cid in os.listdir(CHATS) if os.path.isdir(CHATS) else []:
        try:
            d = chat_dir(cid)
        except BuilderError:
            continue
        meta, state = read_json(os.path.join(d, "meta.json"), {}), read_json(os.path.join(d, "state.json"), {})
        out.append({"id": cid, "title": meta.get("title") or cid, "item": meta.get("item"), "created": meta.get("created"),
                    "updated": state.get("updated") or meta.get("created"), "status": status(cid, state),
                    "waiting": len(state.get("pending") or []), "tasks": len(state.get("tasks") or []),
                    "last": state.get("last") or "", "turn_started": state.get("turn_started"),
                    "pending": [{"id": p.get("id"), "summary": p.get("summary"), "time": p.get("time")}
                                for p in state.get("pending") or []]})
    return sorted(out, key=lambda c: c["updated"] or "", reverse=True)


def window(cid, since=0):
    """GET /api/builder: the list, and one chat's state with its log from entry `since` on."""
    listing = chats()
    out = {"chats": listing, "modes": MODES, "efforts": EFFORTS}
    if not cid:
        return out
    try:
        d = chat_dir(cid)
    except BuilderError:
        return out
    if not os.path.isdir(d):
        return out
    state = read_json(os.path.join(d, "state.json"), {})
    entries = []
    try:
        with open(os.path.join(d, "log.jsonl")) as f:
            for i, line in enumerate(f):
                if i >= since:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        e = {"k": "note", "text": "(an unreadable line)"}
                    if e.get("k") == "text":
                        e["files"] = file_refs(e.get("text"))
                    entries.append(e)
    except FileNotFoundError:
        pass
    out["chat"] = dict(read_json(os.path.join(d, "meta.json"), {}), id=cid, state=state, status=status(cid, state),
                       since=since, entries=entries, files=chat_files(cid, d),
                       log=os.path.relpath(os.path.join(d, "log.jsonl"), HERE))
    return out


def summary():
    """For the office's side panel and Open items: how many chats need the owner, and which item has a chat."""
    listing = chats()
    return {"waiting": sum(c["waiting"] for c in listing), "working": sum(c["status"] in ("working", "starting") for c in listing),
            "items": {c["item"]: c["id"] for c in reversed(listing) if c.get("item")}}


def setting(cid, key, value):
    """The permission mode, the model or the effort: a live session takes it at once (the effort once it's quiet, as
    it's set at launch); an asleep one at its next start. Returns "now" or "next"."""
    if key == "mode" and value not in MODES or key == "effort" and value not in EFFORTS or key not in ("mode", "model", "effort"):
        raise BuilderError("Unknown {}.".format(key))
    if key == "model" and value and not re.fullmatch(r"[\w.\[\]-]{1,60}", value):
        raise BuilderError("Unknown model.")
    if host_alive(cid):
        request(cid, key, **{key: value})
        return "now"
    path = os.path.join(chat_dir(cid), "state.json")
    write_json(path, dict(read_json(path, {}), **{key: value}))
    return "next"


def rename(cid, title):
    title = re.sub(r"\s+", " ", title or "").strip()[:120]
    if not title:
        raise BuilderError("Give it a title.")
    path = os.path.join(chat_dir(cid), "meta.json")
    write_json(path, dict(read_json(path, {}), title=title))


def delete(cid):
    d = chat_dir(cid)
    if host_alive(cid):
        raise BuilderError("Its session is still running: click End session first, then Delete.")
    shutil.rmtree(d)


# ---------- the host: one live Claude Code session for one chat ----------

def summarize(name, inp):
    """One line for a tool call, as the terminal shows it."""
    inp = inp or {}
    if name == "Bash":
        return inp.get("description") or inp.get("command", "")[:160]
    if name in ("Read", "Edit", "Write", "NotebookEdit"):
        return os.path.relpath(inp.get("file_path") or inp.get("notebook_path") or "", HERE) if (inp.get("file_path") or "").startswith(HERE) else inp.get("file_path") or inp.get("notebook_path") or ""
    if name in ("Grep", "Glob"):
        return inp.get("pattern", "")
    if name in ("Agent", "Task"):
        return inp.get("description", "")
    if name == "WebSearch":
        return inp.get("query", "")
    if name == "WebFetch":
        return inp.get("url", "")
    if name == "ExitPlanMode":
        return "the plan is ready"
    for k in ("description", "command", "prompt", "query", "path"):
        if isinstance(inp.get(k), str):
            return inp[k][:160]
    return ""


def shown_input(name, inp):
    """What the window shows of a tool call's input (long fields cut)."""
    inp = inp or {}
    keep = {"Bash": ("command", "run_in_background", "timeout"), "Edit": ("file_path", "old_string", "new_string", "replace_all"),
            "Write": ("file_path", "content"), "Read": ("file_path", "offset", "limit"), "ExitPlanMode": ("plan",)}.get(name)
    out = {k: v for k, v in inp.items() if keep is None or k in keep}
    return {k: clip(v, 3000) if isinstance(v, str) else v for k, v in out.items()}


def result_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(b.get("text", ""))
        elif isinstance(b, dict) and b.get("type") == "image":
            parts.append("(an image)")
    return "\n".join(parts)


def denied_note(message, tool=None):
    """The window's line for a refused step: auto mode's safety check in a few words (2026-12-08: its whole message,
    advice to the model included, filled the window under a cluster deploy), else the settings' own message."""
    if "auto mode classifier" in message:
        m = re.search(r"Reason: \[?([^\].]+)", message)
        return ("Auto mode's safety check refused this step{}. In Auto it refuses without asking; to decide steps like it "
                "yourself, switch to Ask before acting.".format(" ({})".format(m.group(1).strip()) if m else ""))
    return "Not allowed by the settings: {}".format(message or tool or "a step")


def user_content(text):
    """The owner's message for Claude Code: attached images go along as images, as a paste does in the terminal."""
    blocks = [{"type": "text", "text": text}]
    for m in IMAGE_LINE.finditer(text):
        path = os.path.join(HERE, m.group(1))
        try:
            if os.path.getsize(path) <= 5 * 1024 * 1024:
                with open(path, "rb") as f:
                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": MEDIA[m.group(2)],
                                                               "data": base64.b64encode(f.read()).decode()}})
        except OSError:
            pass
    return blocks if len(blocks) > 1 else text


class Host:
    def __init__(self, cid):
        self.cid, self.dir = cid, chat_dir(cid)
        self.state = read_json(os.path.join(self.dir, "state.json"), {})
        self.state.update(status="starting", pending=[], tasks=[], partial="", doing="", pid=os.getpid())
        self.out_lock, self.lock = threading.Lock(), threading.RLock()
        self.asks = {}               # request id -> Claude Code's permission request (its full input)
        self.ctl = {}                # request id -> what to do with Claude Code's answer
        self.outstanding = 0         # messages sent that haven't had their result yet
        self.unanswered = []         # messages sent since the session last said anything (resent if it couldn't resume)
        self.inited = False
        self.restart = False
        self.ending = False
        self.active = time.time()
        self.saved = 0.0
        self.dirty = False
        self.stopped = 0.0           # when Stop was sent: a turn that never reports its end is closed after a few seconds
        self.last_event = time.time()
        self.logged = set()          # tool calls and text blocks already in the log (Claude Code repeats a step it asked about)
        self.proc = None

    # records
    def save(self, force=True):
        with self.lock:
            if not force and time.time() - self.saved < 0.3:
                self.dirty = True
                return
            self.state["updated"] = now()
            write_json(os.path.join(self.dir, "state.json"), self.state)
            self.saved, self.dirty = time.time(), False

    def add(self, entry):
        with self.lock:
            entry.setdefault("time", now())
            with open(os.path.join(self.dir, "log.jsonl"), "a") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            if entry.get("k") == "text":
                self.state["last"] = entry["text"][:300]
        self.save()

    def note(self, text):
        self.add({"k": "note", "text": text})

    def busy(self, flag):
        with self.lock:
            was = self.state.get("status") == "working"
            self.state["status"] = "working" if flag else "idle"
            if flag and not was:
                self.state["turn_started"] = now()
            if not flag:
                self.state.update(partial="", doing="")
            self.active = time.time()
        self.save(force=not flag or not was)

    # Claude Code
    def write(self, obj):
        with self.out_lock:
            try:
                self.proc.stdin.write(json.dumps(obj) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, ValueError, OSError):
                pass

    def control(self, request, then=None):
        rid = "h-" + uuid.uuid4().hex[:10]
        if then:
            self.ctl[rid] = then
        self.write({"type": "control_request", "request_id": rid, "request": request})

    def settings(self):
        """chat-settings.json with its {{PRIVATE_DIR}} rules written out (site.env), in this chat's folder."""
        return site_config.settings_file(SETTINGS, os.path.join(self.dir, "settings.json"))

    def prompt(self):
        path = os.path.join(self.dir, "prompt.md")
        with open(path, "w") as f:
            for part in (ROLE, WRITING):
                try:
                    with open(part) as src:
                        f.write(site_config.render(src.read()) + "\n")
                except OSError:
                    pass
        return path

    def launch(self, resume=True):
        st = self.state
        cmd = [CLAUDE, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages", "--permission-prompt-tool", "stdio",
               "--permission-mode", st.get("mode") if st.get("mode") in MODES else "default",
               "--disallowedTools", "AskUserQuestion", "--settings", self.settings(), "--append-system-prompt-file", self.prompt()]
        if st.get("model"):
            cmd += ["--model", st["model"]]
        if st.get("effort") in EFFORTS[1:]:
            cmd += ["--effort", st["effort"]]
        if resume and st.get("session_id"):
            cmd += ["--resume", st["session_id"]]
        # The owner's own environment, as in their terminal: no agent markers, the auto memory on.
        env = {k: v for k, v in os.environ.items() if not k.startswith("RCC_") and k != "CLAUDE_CODE_DISABLE_AUTO_MEMORY"}
        env["RCC_BUILDER_CHAT"] = self.cid           # which chat it is, so `others` leaves it out (not an agent marker)
        self.inited, self.launched = False, time.time()
        self.proc = subprocess.Popen(cmd, cwd=HERE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=open(os.path.join(self.dir, "claude.err"), "a"), text=True, bufsize=1)
        threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()
        self.control({"subtype": "initialize"}, self.on_init)

    def on_init(self, r):
        models = ((r.get("response") or {}).get("models") or []) if r.get("subtype") == "success" else []
        with self.lock:
            self.state["models"] = [{"value": m.get("value"), "name": m.get("displayName") or m.get("value")}
                                    for m in models if isinstance(m, dict) and m.get("value")]
        self.save()

    def read(self, proc):
        for line in proc.stdout:
            self.last_event = time.time()
            try:
                e = json.loads(line)
            except ValueError:
                continue
            try:
                self.handle(e)
            except Exception as exc:                # an event this host doesn't know mustn't end the session
                self.note("The builder's host couldn't read an event ({}).".format(exc))

    def handle(self, e):
        t = e.get("type")
        if t == "control_request":
            return self.on_request(e)
        if t == "control_response":
            r = e.get("response") or {}
            then = self.ctl.pop(r.get("request_id"), None)
            return then(r) if then else None
        if t == "rate_limit_event":
            with self.lock:
                self.state["limit"] = e.get("rate_limit_info")
            return self.save(force=False)
        if t == "system":
            return self.on_system(e)
        if e.get("parent_tool_use_id"):             # a subagent's own steps: its Agent row stands for them
            return
        if t == "stream_event":
            return self.on_stream(e.get("event") or {})
        if t == "assistant":
            self.unanswered = []
            if self.state.get("status") != "working":
                self.busy(True)
            mid = (e.get("message") or {}).get("id") or ""
            for b in (e.get("message") or {}).get("content") or []:
                key = b.get("id") if b.get("type") == "tool_use" else (mid, b.get("text")) if mid and b.get("type") == "text" else None
                if key and key in self.logged:
                    continue
                if key:
                    self.logged.add(key)
                if b.get("type") == "text" and b.get("text", "").strip():
                    with self.lock:
                        self.state["partial"] = ""
                    self.add({"k": "text", "text": b["text"]})
                elif b.get("type") == "tool_use":
                    s = summarize(b.get("name"), b.get("input"))
                    with self.lock:
                        self.state["doing"] = "{}: {}".format(b.get("name"), s) if s else b.get("name")
                    self.add({"k": "tool", "id": b.get("id"), "name": b.get("name"), "summary": s,
                              "input": shown_input(b.get("name"), b.get("input"))})
            return
        if t == "user":
            content = (e.get("message") or {}).get("content")
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    self.add({"k": "result", "id": b.get("tool_use_id"), "error": bool(b.get("is_error")),
                              "text": clip(result_text(b.get("content")))})
            return
        if t == "result":                           # the turn ended; a message queued meanwhile starts the next one
            self.unanswered, self.outstanding, self.stopped = [], 0, 0.0
            if e.get("is_error") and e.get("subtype") != "error_during_execution":
                self.note("The turn ended with an error: {}".format(clip(e.get("result") or e.get("subtype"), 400)))
            self.add({"k": "turn", "seconds": round((e.get("duration_ms") or 0) / 1000), "steps": e.get("num_turns"),
                      "stop": e.get("subtype")})
            self.busy(False)
            self.control({"subtype": "get_context_usage"}, self.on_context)

    def on_system(self, e):
        st = e.get("subtype")
        if st == "init":
            self.inited = True
            with self.lock:
                self.state.update(session_id=e.get("session_id"), model_now=e.get("model"),
                                  mode=e.get("permissionMode") or self.state.get("mode") or "default")
            self.save()
        elif st == "background_tasks_changed":
            with self.lock:
                self.state["tasks"] = [{"id": x.get("task_id"), "type": x.get("task_type"), "description": x.get("description"),
                                        "start": x.get("start_time")} for x in e.get("tasks") or []]
            self.save()
        elif st == "task_notification":                       # a summary may be just the command's description
            summary = (e.get("summary") or "").strip()
            self.note(summary if re.search(r"\b(complet|fail|end|stopp|kill)", summary, re.I) else
                      "Finished in the background: " + summary if summary else "A background task ended.")
        elif st == "permission_denied":
            self.note(denied_note(e.get("message") or "", e.get("tool_name")))
        elif st == "compact_boundary":
            self.note("The conversation was compacted to fit the context.")
        elif st == "status":
            with self.lock:
                self.state["doing"] = e.get("status") or ""
            self.save(force=False)

    def on_stream(self, ev):
        kind = ev.get("type")
        with self.lock:
            if kind == "message_start" and self.state.get("status") != "working":
                self.busy(True)
            elif kind == "content_block_start":
                block = ev.get("content_block") or {}
                self.state["doing"] = {"text": "writing", "thinking": "thinking"}.get(block.get("type"), "using " + str(block.get("name") or "a tool"))
            elif kind == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                self.state["partial"] = self.state.get("partial", "") + ev["delta"].get("text", "")
        self.save(force=False)

    def on_context(self, r):
        c = r.get("response") or {}
        if r.get("subtype") == "success" and c.get("maxTokens"):
            with self.lock:
                self.state["context"] = {"tokens": c.get("totalTokens"), "max": c.get("maxTokens"), "pct": c.get("percentage")}
            self.save()

    def on_request(self, e):
        req, rid = e.get("request") or {}, e.get("request_id")
        if req.get("subtype") != "can_use_tool":
            return self.write({"type": "control_response", "response": {"subtype": "error", "request_id": rid,
                                                                         "error": "The office doesn't handle this."}})
        name = req.get("tool_name")
        ask = {"id": rid, "tool": name, "tool_use_id": req.get("tool_use_id"), "summary": summarize(name, req.get("input")),
               "input": shown_input(name, req.get("input")), "reason": req.get("decision_reason") or "",
               "always": bool(req.get("permission_suggestions")), "time": now()}
        with self.lock:
            self.asks[rid] = req
            self.state["pending"] = self.state.get("pending", []) + [ask]
        self.add(dict(ask, k="ask"))

    def answer(self, r):
        req = self.asks.pop(r.get("id"), None)
        if not req:
            return
        if r.get("allow"):
            response = {"behavior": "allow", "updatedInput": req.get("input") or {}}
            if r.get("always") and req.get("permission_suggestions"):
                response["updatedPermissions"] = [dict(s, destination="session") for s in req["permission_suggestions"]]
        else:
            note = (r.get("note") or "").strip()
            response = {"behavior": "deny", "message": "{} declined this.{}".format(site_config.OWNER,
                        " They said: " + note if note else "")}
        self.write({"type": "control_response", "response": {"subtype": "success", "request_id": r["id"], "response": response}})
        with self.lock:
            self.state["pending"] = [p for p in self.state.get("pending", []) if p.get("id") != r.get("id")]
        self.add({"k": "answer", "id": r.get("id"), "tool_use_id": req.get("tool_use_id"), "allow": bool(r.get("allow")),
                  "always": bool(r.get("always") and r.get("allow")), "note": (r.get("note") or "").strip()})
        if r.get("allow") and req.get("tool_name") == "ExitPlanMode":     # as the terminal's "Yes, approve edits": out of plan mode
            self.set_mode("default")

    def set_mode(self, mode):
        def done(resp):
            if resp.get("subtype") == "success":
                with self.lock:
                    self.state["mode"] = mode
                self.save()
        self.control({"subtype": "set_permission_mode", "mode": mode}, done)

    # the hub's requests
    def take(self, r):
        kind = r.get("type")
        if kind == "message":
            text = r.get("text") or ""
            self.add({"k": "user", "text": text})
            msg = {"type": "user", "message": {"role": "user", "content": user_content(text)}, "parent_tool_use_id": None,
                   "session_id": self.state.get("session_id") or ""}
            self.unanswered.append(msg)
            self.outstanding += 1
            self.write(msg)
            self.busy(True)
        elif kind == "interrupt":
            for rid in list(self.asks):             # what waited for an answer is declined with the stop
                self.answer({"id": rid, "allow": False, "note": "Stop."})
            self.control({"subtype": "interrupt"})
            self.stopped = time.time()
            self.note("Stopped.")
        elif kind == "answer":
            self.answer(r)
        elif kind == "mode" and r.get("mode") in MODES:
            self.set_mode(r["mode"])
        elif kind == "model":
            model = r.get("model") or None
            def done(resp):
                if resp.get("subtype") == "success":
                    with self.lock:
                        self.state["model"] = model or ""
                    self.save()
            self.control({"subtype": "set_model", "model": model or "default"}, done)
        elif kind == "effort" and r.get("effort") in EFFORTS:
            with self.lock:
                self.state["effort"] = r["effort"]
            self.restart = True                     # effort is set at launch: the session restarts once it's quiet
            self.save()
        elif kind == "stop_task":
            self.control({"subtype": "stop_task", "task_id": r.get("task")})
        elif kind == "end":
            self.ending = True

    def inbox(self):
        folder = os.path.join(self.dir, "inbox")
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if not name.endswith(".json"):
                continue
            path = os.path.join(folder, name)
            r = read_json(path)
            os.remove(path)
            if isinstance(r, dict):
                self.take(r)

    def quiet(self, for_s=0):
        return (self.state.get("status") != "working" and not self.state.get("pending") and not self.state.get("tasks")
                and time.time() - self.active >= for_s)

    def stop_claude(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(30)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def run(self):
        lock = open(os.path.join(self.dir, "host.lock"), "a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return                                   # another host has this chat
        self.save()
        self.launch()
        retried = False
        while True:
            self.inbox()
            if self.proc.poll() is not None:
                if not self.inited and self.state.get("session_id") and not retried and time.time() - self.launched < 60:
                    retried, lost = True, self.unanswered
                    self.note("The earlier session couldn't be resumed, so this is a new one. The chat so far is in {}.".format(
                        os.path.relpath(os.path.join(self.dir, "log.jsonl"), HERE)))
                    self.state["session_id"] = None
                    self.outstanding, self.unanswered = 0, []
                    self.launch(resume=False)
                    for msg in lost:                 # the messages the old session never saw
                        self.outstanding += 1
                        self.unanswered.append(msg)
                        self.write(msg)
                    continue
                if self.state.get("status") == "working" or self.state.get("pending"):
                    self.note("Claude Code stopped unexpectedly (exit code {}). Your next message starts it again.".format(
                        self.proc.returncode))
                break
            if self.ending and self.quiet():
                self.stop_claude()
                break
            if self.stopped and self.state.get("status") == "working" and time.time() - max(self.stopped, self.last_event) > 8:
                self.stopped = 0.0
                self.busy(False)
            if self.restart and self.quiet(3):
                self.restart = False
                self.stop_claude()
                self.note("Restarted the session for the new effort ({}).".format(self.state.get("effort") or "your default"))
                self.launch()
                continue
            if self.quiet(IDLE):
                self.stop_claude()
                break
            if getattr(self, "dirty", False):
                self.save()
            time.sleep(0.2)
        with self.lock:
            self.state.update(status="asleep", pending=[], tasks=[], partial="", doing="", pid=None)
        self.save()


def edited_files(cid):
    """The project files a chat's Edit and Write calls changed (from its log; shell edits don't show)."""
    out = []
    try:
        with open(os.path.join(chat_dir(cid), "log.jsonl")) as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("k") == "tool" and e.get("name") in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    p = str((e.get("input") or {}).get("file_path") or (e.get("input") or {}).get("notebook_path") or "")
                    p = p[len(HERE) + 1:] if p.startswith(HERE + "/") else p
                    if p and p not in out:
                        out.append(p)
    except (OSError, BuilderError):
        pass
    return out


def uncommitted():
    """Paths with changes git hasn't committed (modified, added, untracked), from the top folder."""
    p = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=HERE, capture_output=True, text=True)
    return {line[3:].split(" -> ")[-1].strip('"') for line in p.stdout.splitlines() if len(line) > 3}


def others(me=None, dirty=None):
    """The other chats that are live or left changes behind: [{id, title, status, files}], files = what each changed
    and hasn't committed. Chats share one working folder, so a commit, a deploy or a test run sees their edits too."""
    dirty = uncommitted() if dirty is None else dirty
    out = []
    for c in chats():
        if c["id"] == me:
            continue
        files = [p for p in edited_files(c["id"]) if p in dirty]
        if files or c["status"] in ("working", "waiting", "starting"):
            out.append({"id": c["id"], "title": c["title"], "status": c["status"], "files": files})
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "host":
        Host(sys.argv[2]).run()
    elif len(sys.argv) == 2 and sys.argv[1] == "others":
        found = others(os.environ.get("RCC_BUILDER_CHAT"))
        if not found:
            print("No other builder chat is at work or has uncommitted edits.")
        for c in found:
            print("{:8} {}  ({})".format(c["status"], c["title"][:90], c["id"]))
            print("         uncommitted: {}".format(", ".join(c["files"]) if c["files"] else "none of its edits so far"))
        if found:
            kit = sorted({p for c in found for p in c["files"] if p.startswith("cluster/")})
            print("\nIn the cluster kit (a deploy copies them as they are): {}".format(", ".join(kit) if kit else "none"))
            print("Shell edits (sed, scripts) don't show here; `git status` lists every uncommitted change.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
