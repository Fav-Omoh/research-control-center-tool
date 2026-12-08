"""Claude usage limits in the hub (2026-12-04: "see claude usage limits without having to come back to the
terminal").

Two sources, both free of model calls:
- `claude -p /usage` prints what /usage shows in the terminal (no model call: $0, no turns). The hub runs it every
  CHECK_EVERY seconds, and when the user clicks Check now; the answer is kept in hub/lab/usage.json.
- Every agent run on this Mac (lab master, Fock, Hartree, the nightly memory run) logs a "rate_limit_event" with the
  five-hour window's use and reset. When one is newer than the last check, the hub uses its number.
The /usage text names each limit the account has ("Current session", and "Current week (...)" lines when the plan
has weekly limits); every one becomes a window here."""
import glob
import json
import os
import re
import subprocess
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB = os.environ.get("RCC_LAB_DIR") or os.path.join(HERE, "hub", "lab")
CACHE = os.path.join(LAB, "usage.json")
CLAUDE = os.environ.get("RCC_CLAUDE") or "claude"
CHECK_EVERY = 300
LOGS = [os.path.join(LAB, "logs", "*.jsonl"), os.path.join(LAB, "fock", "logs", "*.jsonl"),
        os.path.join(HERE, "hub", "literature", "logs", "*.jsonl"), os.path.join(LAB, "memory", "runs", "*.jsonl")]
LINE = re.compile(r"^(Current [^:\n]+):\s*(\d+(?:\.\d+)?)% used(?:\s*·\s*resets\s+(.+?))?\s*$", re.M)
RUNNING = CACHE + ".running"                            # a file, not a lock: the hub reloads this module


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def parse(text):
    """The /usage text: [{"label", "pct", "resets"}] for each "Current ...: N% used · resets ..." line."""
    out = []
    for label, pct, resets in LINE.findall(text or ""):
        out.append({"label": label.strip(), "pct": float(pct), "resets": re.sub(r"\s*\([^)]*\)\s*$", "", resets or "").strip() or None})
    return out


def checking():
    """A check is running (its marker is younger than two minutes)."""
    try:
        return time.time() - os.path.getmtime(RUNNING) < 120
    except OSError:
        return False


def _claim():
    try:
        os.close(os.open(RUNNING, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        if checking():
            return False
        os.remove(RUNNING)                              # left by a check that died
        return _claim()


def check(timeout=60):
    """Run `claude -p /usage` now and keep its answer. Returns the cached record."""
    if not _claim():
        return load()                                   # a check is already running
    try:
        rec = {"checked": _now()}
        try:
            p = subprocess.run([CLAUDE, "-p", "/usage", "--output-format", "json", "--no-session-persistence"],
                               capture_output=True, text=True, timeout=timeout, cwd=tempfile.gettempdir())
            out = p.stdout.strip()
            res = json.loads(out[out.index("{"):]) if "{" in out else {}
            text = str(res.get("result") or "").strip()
            if p.returncode or res.get("is_error") or not text:
                rec["error"] = (text or p.stderr.strip() or out or "claude -p /usage gave no answer")[-300:]
            else:
                rec["text"], rec["windows"] = text, parse(text)
                if not rec["windows"]:
                    rec["error"] = "The usage text had no limits in it."
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            rec["error"] = str(exc)[-300:]
        old = load()
        if rec.get("error") and old.get("windows"):     # keep the last good numbers; say the check failed
            rec = dict(old, error=rec["error"], failed=rec["checked"])
        tmp = CACHE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rec, f, indent=1)
        os.replace(tmp, CACHE)
        return rec
    finally:
        try:
            os.remove(RUNNING)
        except OSError:
            pass


def check_if_due():
    """Start a background check when the last one is older than CHECK_EVERY (the hub's 10-second tick calls this)."""
    rec = load()
    last = rec.get("failed") or rec.get("checked")
    try:
        age = time.time() - time.mktime(time.strptime(last, "%Y-%m-%dT%H:%M:%S")) if last else None
    except ValueError:
        age = None
    if (age is None or age >= CHECK_EVERY) and not checking():
        threading.Thread(target=check, daemon=True).start()


def load():
    try:
        with open(CACHE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _tail(path, size=262144):
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - size))
        return f.read().decode("utf-8", "replace")


def latest_event(newest=6):
    """The last five-hour reading an agent run logged: {"pct", "resets_at", "status", "at"} or None."""
    files = sorted((p for pat in LOGS for p in glob.glob(pat)), key=os.path.getmtime, reverse=True)[:newest]
    for path in files:
        for line in reversed(_tail(path).splitlines()):
            if '"rate_limit_event"' not in line:
                continue
            try:
                info = json.loads(line).get("rate_limit_info") or {}
            except ValueError:
                continue
            w = (info.get("unifiedWindows") or {}).get("five_hour") or info
            if w.get("utilization") is None and info.get("rateLimitType") != "five_hour":
                continue
            return {"pct": round(100 * float(w.get("utilization") or 0)), "resets_at": w.get("resetsAt") or info.get("resetsAt"),
                    "status": w.get("status") or info.get("status"),
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))}
    return None


def _clock(epoch):
    t = time.localtime(epoch)
    day = "" if time.strftime("%Y%m%d", t) == time.strftime("%Y%m%d") else time.strftime("%b %-d at ", t)
    return day + time.strftime("%-I:%M%p", t).lower().replace(":00", "")


def state():
    """For ui/state.json: the windows (label, pct, resets), when they were read, and the full /usage text."""
    rec = load()
    windows = [dict(w) for w in rec.get("windows") or []]
    for w in windows:                                   # "Dec 4 at 7:50pm" -> "7:50pm" on the day itself
        today = time.strftime("%b %-d at ")
        if w.get("resets", "") and w["resets"].startswith(today):
            w["resets"] = w["resets"][len(today):]
    as_of = rec.get("checked")
    ev = latest_event()
    if ev and (not as_of or ev["at"] > as_of):          # an agent run read it more recently than /usage did
        session = next((w for w in windows if w["label"].lower().startswith("current session")), None)
        if not session:
            session = {"label": "Current session"}
            windows.insert(0, session)
        session["pct"] = ev["pct"]
        if ev.get("resets_at"):
            session["resets"] = _clock(ev["resets_at"])
        session["from_run"] = ev["at"]
        if ev.get("status") == "rejected":
            session["limited"] = True
    return {"windows": windows, "checked": as_of, "error": rec.get("error"), "text": rec.get("text"),
            "checking": checking()}
