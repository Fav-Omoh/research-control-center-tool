"""Tests for hub/usage.py (Claude usage limits in the side panel). Run: python3 hub/test_usage.py"""
import json
import os
import stat
import tempfile
import time
import unittest

import usage

TEXT = """You are currently using your subscription to power your Claude Code usage

Current session: 10% used · resets Dec 4 at 7:50pm (America/New_York)
Current week (all models): 34% used · resets Dec 9 at 10am (America/New_York)

What's contributing to your usage?
Last 24h · 1425 requests · 42 sessions"""


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (usage.CACHE, usage.RUNNING, usage.LOGS, usage.CLAUDE)
        usage.CACHE = os.path.join(self.tmp.name, "usage.json")
        usage.RUNNING = usage.CACHE + ".running"
        usage.LOGS = [os.path.join(self.tmp.name, "logs", "*.jsonl")]
        os.makedirs(os.path.join(self.tmp.name, "logs"))

    def tearDown(self):
        usage.CACHE, usage.RUNNING, usage.LOGS, usage.CLAUDE = self.saved
        self.tmp.cleanup()

    def stub(self, out, code=0):
        path = os.path.join(self.tmp.name, "claude")
        with open(path, "w") as f:
            f.write("#!/bin/sh\ncat <<'XEOF'\n{}\nXEOF\nexit {}\n".format(out, code))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        usage.CLAUDE = path

    def test_parse(self):
        self.assertEqual(usage.parse(TEXT), [
            {"label": "Current session", "pct": 10.0, "resets": "Dec 4 at 7:50pm"},
            {"label": "Current week (all models)", "pct": 34.0, "resets": "Dec 9 at 10am"}])
        self.assertEqual(usage.parse("nothing here"), [])

    def test_check_keeps_answer(self):
        self.stub(json.dumps({"type": "result", "result": TEXT, "is_error": False}))
        rec = usage.check()
        self.assertEqual(len(rec["windows"]), 2)
        self.assertNotIn("error", rec)
        self.assertFalse(os.path.exists(usage.RUNNING))
        self.assertEqual(usage.load()["text"], TEXT)

    def test_failed_check_keeps_last_numbers(self):
        self.stub(json.dumps({"type": "result", "result": TEXT, "is_error": False}))
        usage.check()
        self.stub("Not logged in", code=1)
        rec = usage.check()
        self.assertEqual(rec["windows"][0]["pct"], 10.0)
        self.assertIn("Not logged in", rec["error"])

    def test_one_check_at_a_time(self):
        open(usage.RUNNING, "w").close()
        self.stub(json.dumps({"type": "result", "result": TEXT}))
        self.assertEqual(usage.check(), {})                  # the other check owns it
        os.utime(usage.RUNNING, (time.time() - 600, time.time() - 600))
        self.assertEqual(len(usage.check()["windows"]), 2)   # a stale marker is cleared

    def test_newer_agent_run_wins(self):
        with open(usage.CACHE, "w") as f:
            json.dump({"checked": "2026-12-04T10:00:00", "text": TEXT, "windows": usage.parse(TEXT)}, f)
        log = os.path.join(self.tmp.name, "logs", "run.jsonl")
        resets = int(time.time()) + 3600
        with open(log, "w") as f:
            f.write(json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour",
                    "unifiedWindows": {"five_hour": {"utilization": 0.42, "resetsAt": resets, "status": "allowed"}}}}) + "\n")
        st = usage.state()
        self.assertEqual(st["windows"][0]["pct"], 42)
        self.assertIn("from_run", st["windows"][0])
        self.assertEqual(st["windows"][1]["pct"], 34.0)      # weekly stays from /usage
        os.utime(log, (time.time() - 10 ** 7, time.time() - 10 ** 7))
        self.assertEqual(usage.state()["windows"][0]["pct"], 10.0)   # an older run doesn't override /usage


if __name__ == "__main__":
    unittest.main()
