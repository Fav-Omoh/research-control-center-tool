#!/usr/bin/env python3
"""The office's local server: serves the page, keeps ui/state.json fresh, and runs the actions
behind the side-panel buttons (approve, reply, create, review).

    python3 hub/server.py            # then open http://127.0.0.1:8765/ui/office.html

This file is the shell, and the only part of the hub that needs a restart after an edit: the HTTP
server, its three loops, the locks, and the registry of running agents (lab master, Hartree, Fock)
and click guards, so they outlive a reload. What the buttons do, the queues and the ticks live in
hub/actions.py, which is loaded again whenever it changes (checked on every request and tick). A
version that doesn't load is logged and announced, and the last good one keeps running.

Safety: it listens on 127.0.0.1 only. Actions need a per-run token that only this page can read
(browsers block other sites from reading it), must come from this origin, and are limited to
items actually on the user's desk. Every action is appended to hub/lab/actions.log.

A test hub: RCC_DRY_RUN=1 with RCC_PORT, RCC_STATE_FILE and RCC_LAB_DIR (and RCC_LIT_DIR, RCC_RESULTS_DIR)
pointing at copies, and a stub `claude` on PATH. hub/rcc commands are then reported, not run, nothing is
copied to the clusters, and no banners show.
"""
import http.server
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "hub"))
sys.modules.setdefault("server", sys.modules[__name__])   # hub/actions.py imports this shell as `server`
import board  # noqa: E402
import ui_state  # noqa: E402

PORT = int(os.environ.get("RCC_PORT", "8765"))   # another port for a test instance
TOKEN = secrets.token_urlsafe(24)
ORIGINS = {"http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT}
# The API answers only requests addressed to this Mac by name: a web page can't reach it through a domain that
# points here (DNS rebinding). Since 2026-12-07 the hub drives the builder, a full Claude Code session.
HOSTS = {"127.0.0.1:%d" % PORT, "localhost:%d" % PORT}
DRY_RUN = os.environ.get("RCC_DRY_RUN") == "1"   # a test server: report hub/rcc commands instead of running them, no banners
FOCK, HARTREE, LABMASTER = ["hub/fock"], ["hub/hartree"], ["hub/labmaster"]   # the agents' launchers (a test server swaps in stubs)

# What must outlive a reload of hub/actions.py.
lock = threading.Lock()            # one state refresh at a time
refresh_now = threading.Event()
lab_lock = threading.RLock()       # the lab master's slot: checked and filled under it
fock_lock = threading.Lock()
fock_wake = threading.Event()
reviewing = {"proc": None}         # the lab master: one run at a time (plans, reviews, Make it work, decks, notes)
hartree = {"proc": None}           # the literature researcher: one search at a time
fock = {"proc": None, "thread": None}   # Fock, the thinking partner: one turn at a time, in a slot of his own
planning = set()                   # questions whose Make it work run this hub started and hasn't finished
approved = {}                      # task -> time of approval, so a second click can't submit twice
corrected = {}                     # task -> time the lab master's corrections were sent, for the same reason
seen = {}                          # what the user has already been notified about (filled on the first pass, so a restart is quiet)
deck_writes = {}                   # deck id -> when this server run started its narrative (the daily deck is written once)
note_tries = {}                    # library paper -> when this server run started its note (a failed note isn't retried at once)
station_restarts = {}              # cluster -> when the hub last tried to start its station again


def notify(title, text):
    """A macOS notification banner, so the user hears about results while working in other windows; it's also
    kept in the office's Notifications list until the user dismisses it."""
    if DRY_RUN:
        return
    try:
        board.add_notification(title, text)
    except Exception as exc:                            # a notification must never break the hub
        print("notification not kept:", exc)
    script = "display notification {} with title {}".format(json.dumps(text[:220], ensure_ascii=False),
                                                           json.dumps(title, ensure_ascii=False))
    subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- hub/actions.py, loaded again when it changes ----------

ACTIONS = os.path.join(HERE, "hub", "actions.py")
loaded = {"module": None, "stamp": None, "error": None}
load_lock = threading.Lock()


def actions():
    """hub/actions.py as it is on disk: loaded again when the file changed. Each version runs in a fresh module,
    so a failed load leaves the running one whole: it's logged and announced once, and the last good version keeps
    working (None only before any version has loaded). A file saved under 2 s ago that fails is tried again on the
    next call before anyone hears about it, in case it was caught mid-write."""
    try:
        st = os.stat(ACTIONS)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    if stamp == loaded["stamp"]:
        return loaded["module"]
    with load_lock:
        if stamp == loaded["stamp"]:
            return loaded["module"]
        try:
            spec = importlib.util.spec_from_file_location("actions", ACTIONS)
            module = importlib.util.module_from_spec(spec)
            with open(ACTIONS) as f:                    # compiled from the source read here, never a stale .pyc
                exec(compile(f.read(), ACTIONS, "exec"), module.__dict__)
        except (Exception, SystemExit) as exc:          # a syntax error, a failing import, even a sys.exit
            if stamp and time.time() - stamp[0] / 1e9 < 2:
                return loaded["module"]
            loaded.update(stamp=stamp, error="{}: {}".format(type(exc).__name__, exc))
            print(time.strftime("%Y-%m-%dT%H:%M:%S"), "hub/actions.py didn't load; the hub keeps",
                  "its previous version." if loaded["module"] else "no actions until it loads.", flush=True)
            traceback.print_exc()
            sys.stderr.flush()
            notify("Hub", "hub/actions.py has an error, so the hub keeps running its previous version: {}. "
                   "Fix the file; it loads within seconds.".format(loaded["error"])[:220])
            return loaded["module"]
        sys.modules["actions"] = module
        if loaded["module"]:
            print(time.strftime("%Y-%m-%dT%H:%M:%S"), "hub/actions.py loaded again.", flush=True)
        loaded.update(module=module, stamp=stamp, error=None)
        return module


# ---------- the loops: each pass calls the current hub/actions.py ----------

def loop(name, tick, every, wake=None):
    """Run actions().<tick>() forever, every `every` seconds (or when `wake` is set). A failing pass is logged;
    the loop keeps going."""
    while True:
        try:
            module = actions()
            if module:
                getattr(module, tick)()
        except Exception as exc:
            print("{} failed: {}".format(name, exc), flush=True)
        if wake:
            wake.wait(every)
            wake.clear()
        else:
            time.sleep(every)


class Handler(http.server.SimpleHTTPRequestHandler):
    # A report's LaTeX, data and scripts show as text in the app's viewer instead of downloading (2026-12-08).
    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map,
                          **{e: "text/plain; charset=utf-8" for e in (".tex", ".bib", ".csv", ".dat", ".py", ".md", ".log", ".sh")})

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=HERE, **kw)

    def end_headers(self):
        if self.path.startswith("/ui/") and self.path.split("?")[0].endswith((".js", ".html", ".css")):
            self.send_header("Cache-Control", "no-cache")    # always re-check, so a reload never runs old page code
        super().end_headers()

    def log_message(self, fmt, *args):
        pass

    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/") and self.headers.get("Host") not in HOSTS:
            return self.send_json(403, {"ok": False, "message": "forbidden"})
        if self.path == "/api/session":
            return self.send_json(200, {"token": TOKEN})
        if self.path.startswith("/api/"):                          # e.g. the Fock window polling its thread
            module = actions()
            data = module.get(self.path) if module else None
            if data is not None:
                return self.send_json(200, data)
        if self.path.startswith("/ui/state.json"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            with open(ui_state.OUT, "rb") as f:   # no lock: written atomically
                body = f.read()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        return super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] not in ("/api/action", "/api/upload"):
            return self.send_json(404, {"ok": False, "message": "not found"})
        origin = self.headers.get("Origin")
        if (origin and origin not in ORIGINS) or self.headers.get("X-RCC-Token") != TOKEN or self.headers.get("Host") not in HOSTS:
            return self.send_json(403, {"ok": False, "message": "forbidden"})
        module = actions()
        if not module:
            return self.send_json(200, {"ok": False, "message": "The hub's actions didn't load (hub/actions.py): {}".format(loaded["error"])})
        code, reply = module.post(self.path, self.headers, self.rfile)
        return self.send_json(code, reply)


def serve():
    """The loops and the HTTP server (until Ctrl-C)."""
    threading.Thread(target=loop, args=("state refresh", "refresh_tick", 60, refresh_now), daemon=True).start()
    threading.Thread(target=loop, args=("notification watch", "local_tick", 10), daemon=True).start()
    threading.Thread(target=loop, args=("Fock's queue", "fock_tick", 2, fock_wake), daemon=True).start()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("Research Control Center: http://127.0.0.1:%d/ui/office.html  (Ctrl-C to stop)" % PORT, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    if DRY_RUN and not (os.environ.get("RCC_STATE_FILE") and os.environ.get("RCC_LAB_DIR")):
        sys.exit("A test hub (RCC_DRY_RUN=1) needs RCC_STATE_FILE and RCC_LAB_DIR on copies, so it never writes the live lab.")
    if not actions():
        print("hub/actions.py didn't load; the office shows, and the buttons work once the file loads.", flush=True)
    serve()


if __name__ == "__main__":
    main()
