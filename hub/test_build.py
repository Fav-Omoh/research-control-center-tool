#!/usr/bin/env python3
"""Tests for the builder's test discovery and per-run settings (hub/build.py): python3 hub/test_build.py"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "hub"))
import build  # noqa: E402


class TestsFound(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for rel in ("hub/test_decide.py", "hub/test_usage.py", "hub/build.py", "hub/lab/test_guard.py",
                    "cluster/hooks/test_guard.py", "cluster/station/test_qe.py", "cluster/station/station.py"):
            path = os.path.join(self.tmp.name, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_test_file(self):
        # 2026-12-07: five hub test files were in neither the hub's list nor the builder's allowed commands.
        self.assertEqual(build.tests(self.tmp.name), [
            ("", "hub/test_decide.py"), ("", "hub/test_usage.py"), ("", "hub/lab/test_guard.py"),
            ("cluster", "hooks/test_guard.py"), ("cluster", "station/test_qe.py")])

    def test_settings_allow_each_one(self):
        path = build.run_settings(self.tmp.name, os.path.join(self.tmp.name, "run.settings.json"))
        s = json.load(open(path))
        allow = s["permissions"]["allow"]
        for rule in ("Bash(python3 hub/test_decide.py)", "Bash(python3 hub/lab/test_guard.py)",
                     "Bash(python3 cluster/station/test_qe.py)", "Bash(node --check:*)"):
            self.assertIn(rule, allow)
        self.assertNotIn("Bash(python3 hub/build.py)", allow)
        self.assertIn("Bash(git push:*)", s["permissions"]["deny"])     # the role's denials stay

    def test_this_repo(self):
        found = build.tests(HERE)
        for t in (("", "hub/test_build.py"), ("", "hub/test_decide.py"), ("", "hub/test_outlines.py"),
                  ("cluster", "station/test_stage.py")):
            self.assertIn(t, found)


if __name__ == "__main__":
    unittest.main()
