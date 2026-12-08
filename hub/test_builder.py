#!/usr/bin/env python3
"""Tests for the builder chat's host (hub/builder.py), with a fake Claude Code that speaks the stream-json protocol:
a reply, an approval (allowed, allowed for the session, denied with a note), a background task, Stop, resuming the
session and starting a new one when it can't be resumed, and a session that dies mid-turn.

  python3 hub/test_builder.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HUB = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HUB)

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
log = os.environ["FAKE_LOG"]
def rec(kind, data):
    with open(log, "a") as f:
        f.write(json.dumps({"k": kind, "d": data}) + "\n")
rec("argv", sys.argv[1:])
if "--resume" in sys.argv and sys.argv[sys.argv.index("--resume") + 1] == "bad":
    sys.exit(1)                                   # a session that can't be resumed
def out(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
sid, inited, waiting = "sess-1", False, None
def result(sub="success"):
    out({"type": "result", "subtype": sub, "duration_ms": 1200, "num_turns": 1, "is_error": sub != "success"})
def say(text):
    out({"type": "stream_event", "event": {"type": "message_start"}})
    out({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "text"}}})
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text[:3]}}})
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})
for line in sys.stdin:
    e = json.loads(line)
    if e["type"] == "control_request":
        sub = e["request"]["subtype"]
        rec("control", e["request"])
        resp = {"interrupt": {"still_queued": []}, "initialize": {"models": [{"value": "opus", "displayName": "Opus"}]},
                "get_context_usage": {"totalTokens": 5000, "maxTokens": 1000000, "percentage": 1}}.get(sub, {})
        out({"type": "control_response", "response": {"subtype": "success", "request_id": e["request_id"], "response": resp}})
        if sub == "interrupt" and waiting:
            waiting = None; result("error_during_execution")
        continue
    if e["type"] == "control_response":
        r = e["response"]["response"]; rec("answer", r)
        if waiting and e["response"]["request_id"] == waiting:
            waiting = None
            ok = r["behavior"] == "allow"
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "tu1", "is_error": not ok,
                                                          "content": "made" if ok else r.get("message", "")}]}})
            say("ran it" if ok else "didn't run")
            result()
        continue
    content = e["message"]["content"]
    text = content if isinstance(content, str) else content[0]["text"]
    rec("user", {"text": text, "images": 0 if isinstance(content, str) else len(content) - 1})
    if not inited:
        inited = True
        out({"type": "system", "subtype": "init", "session_id": sid, "model": "fake-model", "permissionMode": "default"})
    if "die" in text:
        sys.exit(3)
    if "tool" in text or "slow" in text:
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "tu1", "name": "Bash",
                                                            "input": {"command": "mkdir made", "description": "Make a folder"}}]}})
        waiting = "perm-1"
        out({"type": "control_request", "request_id": waiting, "request": {"subtype": "can_use_tool", "tool_name": "Bash",
             "input": {"command": "mkdir made", "description": "Make a folder"}, "tool_use_id": "tu1",
             "permission_suggestions": [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "mkdir:*"}],
                                         "behavior": "allow", "destination": "localSettings"}]}})
        continue
    if "bg" in text:
        out({"type": "system", "subtype": "background_tasks_changed", "tasks": [{"task_id": "t1", "task_type": "local_bash",
             "description": "Sleep a bit", "start_time": 1}]})
        say("started"); result()
        time.sleep(1.5)
        out({"type": "system", "subtype": "task_notification", "task_id": "t1", "summary": "Background command \"Sleep a bit\" completed"})
        out({"type": "system", "subtype": "background_tasks_changed", "tasks": []})
        say("bg done"); result()
        continue
    say("echo: " + text); result()
'''


class BuilderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake_bin = os.path.join(self.tmp.name, "fake-claude")
        with open(self.fake_bin, "w") as f:
            f.write(FAKE)
        os.chmod(self.fake_bin, 0o755)
        self.fake_log = os.path.join(self.tmp.name, "fake.jsonl")
        os.environ.update(RCC_CLAUDE=self.fake_bin, RCC_BUILDER_CHATS=os.path.join(self.tmp.name, "chats"), RCC_BUILDER_IDLE="2",
                          FAKE_LOG=self.fake_log)
        import builder
        import importlib
        self.b = importlib.reload(builder)          # picks up the paths above

    def tearDown(self):
        for cid in os.listdir(self.b.CHATS) if os.path.isdir(self.b.CHATS) else []:
            self.wait(lambda: not self.b.host_alive(cid), 20)
        self.tmp.cleanup()

    def wait(self, check, secs=15):
        end = time.time() + secs
        while time.time() < end:
            v = check()
            if v:
                return v
            time.sleep(0.1)
        self.fail("timed out")

    def entries(self, cid):
        return self.b.window(cid)["chat"]["entries"]

    def fake(self, kind):
        try:
            with open(self.fake_log) as f:
                return [json.loads(l)["d"] for l in f if json.loads(l)["k"] == kind]
        except FileNotFoundError:
            return []

    def start(self, text, **kw):
        cid = self.b.new(text, **kw)
        self.b.ensure_host(cid)
        return cid

    def test_reply_then_sleep_then_resume(self):
        cid = self.start("hello there")
        self.wait(lambda: any(e.get("text") == "echo: hello there" for e in self.entries(cid)))
        st = self.wait(lambda: self.b.window(cid)["chat"]["state"].get("context") and self.b.window(cid)["chat"]["state"])
        self.assertEqual(st["session_id"], "sess-1")
        self.assertEqual(st["context"]["pct"], 1)
        self.assertEqual(st["models"], [{"value": "opus", "name": "Opus"}])
        self.assertEqual(self.b.chats()[0]["title"], "hello there")
        self.wait(lambda: self.b.status(cid) == "asleep")            # quiet for RCC_BUILDER_IDLE: the session sleeps
        argv = self.fake("argv")[0]
        self.assertIn("stdio", argv)
        self.assertEqual(argv[argv.index("--disallowedTools") + 1], "AskUserQuestion")
        self.assertNotIn("--resume", argv)
        self.b.send(cid, "again")
        self.b.ensure_host(cid)
        self.wait(lambda: any(e.get("text") == "echo: again" for e in self.entries(cid)))
        argv = self.fake("argv")[1]
        self.assertEqual(argv[argv.index("--resume") + 1], "sess-1")    # the next message resumes the same session
        kinds = [e["k"] for e in self.entries(cid)]
        self.assertEqual(kinds.count("user"), 2)
        self.assertEqual(kinds.count("turn"), 2)

    def test_approval_allowed_for_the_session(self):
        cid = self.start("use a tool")
        self.wait(lambda: self.b.status(cid) == "waiting")
        ask = self.b.chats()[0]["pending"][0]
        self.assertEqual(ask["summary"], "Make a folder")
        self.b.request(cid, "answer", id=ask["id"], allow=True, always=True)
        self.wait(lambda: any(e.get("text") == "ran it" for e in self.entries(cid)))
        r = self.fake("answer")[0]
        self.assertEqual(r["behavior"], "allow")
        self.assertEqual(r["updatedInput"]["command"], "mkdir made")
        self.assertEqual(r["updatedPermissions"][0]["destination"], "session")   # never written to their settings
        res = [e for e in self.entries(cid) if e["k"] == "result"][0]
        self.assertFalse(res["error"])
        self.assertEqual(self.b.window(cid)["chat"]["state"]["pending"], [])

    def test_denied_with_a_note(self):
        cid = self.start("use a tool")
        self.wait(lambda: self.b.status(cid) == "waiting")
        ask = self.b.chats()[0]["pending"][0]
        self.b.request(cid, "answer", id=ask["id"], allow=False, note="use the scratch folder")
        self.wait(lambda: any(e.get("text") == "didn't run" for e in self.entries(cid)))
        r = self.fake("answer")[0]
        self.assertEqual(r["behavior"], "deny")
        self.assertIn("use the scratch folder", r["message"])

    def test_stop_declines_what_waits(self):
        cid = self.start("slow tool")
        self.wait(lambda: self.b.status(cid) == "waiting")
        self.b.request(cid, "interrupt")
        self.wait(lambda: self.b.window(cid)["chat"]["state"].get("status") == "idle")
        self.assertEqual(self.fake("answer")[0]["behavior"], "deny")
        self.assertIn({"subtype": "interrupt"}, self.fake("control"))
        self.assertIn("Stopped.", [e.get("text") for e in self.entries(cid)])

    def test_background_task_shows_then_ends(self):
        cid = self.start("bg job")
        self.wait(lambda: self.b.window(cid)["chat"]["state"].get("tasks"))
        self.assertEqual(self.b.chats()[0]["tasks"], 1)
        self.wait(lambda: any(e.get("text") == "bg done" for e in self.entries(cid)))
        self.assertTrue(any("completed" in (e.get("text") or "") for e in self.entries(cid) if e["k"] == "note"))
        self.assertEqual(self.b.window(cid)["chat"]["state"]["tasks"], [])

    def test_new_session_when_it_cant_resume(self):
        cid = self.start("hello")
        self.wait(lambda: self.b.status(cid) == "asleep")
        path = os.path.join(self.b.chat_dir(cid), "state.json")
        with open(path) as f:
            st = json.load(f)
        st["session_id"] = "bad"
        with open(path, "w") as f:
            json.dump(st, f)
        self.b.send(cid, "still there?")
        self.b.ensure_host(cid)
        self.wait(lambda: any(e.get("text") == "echo: still there?" for e in self.entries(cid)))
        self.assertTrue(any("couldn't be resumed" in (e.get("text") or "") for e in self.entries(cid)))

    def test_dies_mid_turn(self):
        cid = self.start("please die")
        self.wait(lambda: self.b.status(cid) == "asleep")
        self.assertTrue(any("stopped unexpectedly" in (e.get("text") or "") for e in self.entries(cid)))

    def test_images_go_along(self):
        up = os.path.join(self.b.HERE, "hub", "lab", "uploads", "builder", "general")
        os.makedirs(up, exist_ok=True)
        img = os.path.join(up, "test-builder-image.png")
        with open(img, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
        try:
            cid = self.start("look [image: hub/lab/uploads/builder/general/test-builder-image.png]")
            self.wait(lambda: self.fake("user"))
            self.assertEqual(self.fake("user")[0]["images"], 1)
            self.assertEqual(self.b.chats()[0]["title"], "look")
        finally:
            os.remove(img)
            for d in (up, os.path.dirname(up)):          # the folders, if this test made them
                if not os.listdir(d):
                    os.rmdir(d)

    def test_settings_item_and_delete(self):
        cid = self.start("hello", item="I999", model="claude-haiku-5-5")
        self.wait(lambda: self.b.status(cid) == "asleep")
        self.assertEqual(self.fake("argv")[0][self.fake("argv")[0].index("--model") + 1], "claude-haiku-5-5")
        self.assertEqual(self.b.setting(cid, "mode", "plan"), "next")
        self.assertEqual(self.b.window(cid)["chat"]["state"]["mode"], "plan")
        with self.assertRaises(self.b.BuilderError):
            self.b.setting(cid, "mode", "bypassPermissions")
        self.assertEqual(self.b.summary()["items"], {"I999": cid})
        self.b.rename(cid, "  A  new   title ")
        self.assertEqual(self.b.chats()[0]["title"], "A new title")
        self.b.delete(cid)
        self.assertEqual(self.b.chats(), [])
        with self.assertRaises(self.b.BuilderError):
            self.b.chat_dir("../x")

    def test_other_chats_and_their_edits(self):
        # three chats written by hand (no hosts): this one, another with uncommitted edits, one whose edits are committed
        for cid, title, edits in (("20261208-100000-aaaa", "Mine", ["hub/rcc"]),
                                  ("20261208-100000-bbbb", "Other", ["hub/rcc", "cluster/station/station.py", "README.md"]),
                                  ("20261208-100000-cccc", "Done long ago", ["hub/builder.py"])):
            d = os.path.join(self.b.CHATS, cid)
            os.makedirs(d)
            self.b.write_json(os.path.join(d, "meta.json"), {"title": title, "created": self.b.now()})
            with open(os.path.join(d, "log.jsonl"), "w") as f:
                for p in edits:
                    f.write(json.dumps({"k": "tool", "name": "Edit", "input": {"file_path": os.path.join(self.b.HERE, p)}}) + "\n")
        self.assertEqual(self.b.edited_files("20261208-100000-bbbb"), ["hub/rcc", "cluster/station/station.py", "README.md"])
        found = self.b.others("20261208-100000-aaaa", dirty={"hub/rcc", "cluster/station/station.py"})
        self.assertEqual([(c["title"], c["files"]) for c in found], [("Other", ["hub/rcc", "cluster/station/station.py"])])

    def test_refused_step_note(self):
        auto = ("Permission for this action was denied by the Claude Code auto mode classifier. Reason: [Destructive or "
                "Unwanted Actions]. If you have other tasks that don't depend on this action, continue working on those.")
        self.assertEqual(self.b.denied_note(auto), "Auto mode's safety check refused this step (Destructive or Unwanted "
                         "Actions). In Auto it refuses without asking; to decide steps like it yourself, switch to Ask before acting.")
        self.assertEqual(self.b.denied_note("", "Bash"), "Not allowed by the settings: Bash")

    def test_files_a_reply_names(self):
        cid, top = "20261208-120000-abcd", self.b.HERE         # project files (opened in a fake); the results here are made
        made = "hub/builds/test-files-{}".format(os.getpid())          # under a git-ignored folder, so any copy has them
        os.makedirs(os.path.join(top, made, "analysis", "pdos"))
        self.addCleanup(shutil.rmtree, os.path.join(top, made), True)
        for name in ("edges.png", "edges.pdf", "pdos/zno_pdos.csv"):
            with open(os.path.join(top, made, "analysis", name), "w") as f:
                f.write("x\n")
        d = os.path.join(self.b.CHATS, cid)
        os.makedirs(d)
        log = os.path.join(d, "log.jsonl")
        png, pdf = made + "/analysis/edges.png", made + "/analysis/edges.pdf"
        lines = [{"k": "text", "text": "See `README.md` and [the figure]({}); not reports/none.pdf, ../x.png or hub/lab/board.json.".format(png)},
                 {"k": "user", "text": "hub/server.py"},
                 {"k": "text", "text": "Full path: {}/{}; {} again, and hub/builder.py:12.".format(top, pdf, png)}]
        with open(log, "w") as f:
            f.write("".join(json.dumps(x) + "\n" for x in lines))
        w = self.b.window(cid)["chat"]
        self.assertEqual([r["path"] for r in w["entries"][0]["files"]], ["README.md", png])
        self.assertEqual(w["entries"][2]["files"][0], {"w": "{}/{}".format(top, pdf), "path": pdf})
        self.assertEqual([r["path"] for r in w["entries"][2]["files"]], [pdf, png, "hub/builder.py"])
        self.assertNotIn("files", w["entries"][1])
        self.assertEqual([(f["path"], f["kind"]) for f in w["files"]], [(pdf, "pdf"), (png, "image")])   # outputs, newest mention last
        csv = made + "/analysis/pdos/zno_pdos.csv"
        with open(log, "a") as f:                                  # a line the host is still writing waits
            f.write(json.dumps({"k": "text", "text": csv}))
        self.assertNotIn(csv, [f["path"] for f in self.b.window(cid)["chat"]["files"]])
        with open(log, "a") as f:
            f.write("\n")
        self.assertEqual(self.b.window(cid)["chat"]["files"][-1], dict(path=csv, kind="text", size=os.path.getsize(os.path.join(top, csv)),
                                                                        mtime=int(os.path.getmtime(os.path.join(top, csv)))))
        calls, real = [], self.b.subprocess.run                    # Open: documents only; Finder: any file; nothing outside
        self.b.subprocess.run = lambda cmd, **kw: calls.append(cmd)
        try:
            self.b.open_file("README.md")
            self.b.open_file("hub/builder.py", "reveal")
            for bad in (("hub/builder.py", "open"), ("../etc/hosts", "reveal"), ("/etc/hosts", "reveal"), ("hub/lab/board.json", "reveal")):
                with self.assertRaises(self.b.BuilderError):
                    self.b.open_file(*bad)
        finally:
            self.b.subprocess.run = real
        self.assertEqual(calls, [["open", os.path.realpath(top) + "/README.md"], ["open", "-R", os.path.realpath(top) + "/hub/builder.py"]])


if __name__ == "__main__":
    import warnings
    warnings.simplefilter("ignore", ResourceWarning)    # the hosts are detached on purpose; they end on their own
    unittest.main(verbosity=1)
