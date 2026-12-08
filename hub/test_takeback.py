"""Tests for Stop and Edit (hub/takeback.py, and actions.stop_tree on a real process tree).
Run: python3 hub/test_takeback.py"""
import os
import subprocess
import sys
import tempfile
import time
import unittest

import takeback
import site_config


def thread(*msgs, pending=(), status="idle"):
    return {"messages": [dict(m) for m in msgs], "pending": [dict(p) for p in pending], "status": status}


class TakeBackTest(unittest.TestCase):
    def test_editable_is_after_the_last_answer(self):
        t = thread({"who": site_config.OWNER, "text": "old", "mid": "a"}, {"who": "Fock", "text": "answer"},
                   {"who": site_config.OWNER, "text": "one", "mid": "b"}, {"who": "hub", "kind": "order", "text": "x"},
                   {"who": site_config.OWNER, "text": "two", "mid": "c"}, {"who": site_config.OWNER, "text": "no id"})
        self.assertEqual(takeback.editable(t, "Fock"), ["b", "c"])

    def test_queued_message_comes_back(self):
        t = thread({"who": "Fock", "text": "answer"}, {"who": site_config.OWNER, "text": "typo", "mid": "m1"},
                   pending=[{"kind": "message", "text": "typo", "mid": "m1"}], status="queued")
        self.assertEqual(takeback.take_back(t, "m1", "Fock"), "typo")
        self.assertEqual((t["messages"][-1]["who"], t["pending"], t["status"]), ("Fock", [], "idle"))
        self.assertNotIn("took_back", t)                    # he never saw it: nothing to tell him

    def test_answered_or_running_is_refused(self):
        t = thread({"who": site_config.OWNER, "text": "q", "mid": "m1"}, {"who": "Fock", "text": "answer"})
        with self.assertRaisesRegex(ValueError, "already answered"):
            takeback.take_back(t, "m1", "Fock")
        t = thread({"who": site_config.OWNER, "text": "q", "mid": "m2"}, status="replying")
        with self.assertRaisesRegex(ValueError, "stop him first"):
            takeback.take_back(t, "m2", "Fock")

    def test_stop_then_edit_tells_the_next_turn(self):
        t = thread({"who": site_config.OWNER, "text": "q", "mid": "m1"}, status="idle")
        takeback.stopped(t, "Fock")
        self.assertEqual(t["messages"][-1]["kind"], "stopped")
        self.assertEqual(takeback.editable(t, "Fock"), ["m1"])   # the card after it doesn't count as an answer
        self.assertEqual(takeback.take_back(t, "m1", "Fock"), "q")
        note = takeback.turn_note(t)
        self.assertIn("stopped your previous turn", note)
        self.assertIn("took back", note)
        self.assertEqual(takeback.turn_note(t), "")              # said once

    def test_stop_without_edit(self):
        t = thread()
        takeback.stopped(t, "Hartree")
        self.assertNotIn("took back", takeback.turn_note(t))


class StopTreeTest(unittest.TestCase):
    """A runner like hub/fock: a bash script with an EXIT trap, running a pipeline of children."""

    def test_stops_the_tree_and_runs_the_trap(self):
        sys.modules.setdefault("server", type(sys)("server"))   # actions imports the hub shell; only stop_tree is used
        import importlib.util
        here = os.path.dirname(os.path.abspath(__file__))
        src = open(os.path.join(here, "actions.py")).read()
        start, end = src.index("def stop_tree("), src.index("class PidProc")
        ns = {"os": os, "signal": __import__("signal"), "subprocess": subprocess, "time": time}
        exec(src[start:end], ns)
        with tempfile.TemporaryDirectory() as tmp:
            out, script = os.path.join(tmp, "trap.out"), os.path.join(tmp, "runner.sh")
            with open(script, "w") as f:
                f.write("#!/usr/bin/env bash\ntrap 'echo freed > \"{}\"' EXIT\nsleep 60 | cat\n".format(out))
            os.chmod(script, 0o755)
            proc = subprocess.Popen([script])
            time.sleep(0.8)
            kids = subprocess.run(["pgrep", "-P", str(proc.pid)], capture_output=True, text=True).stdout.split()
            self.assertTrue(kids)
            t0 = time.time()
            self.assertTrue(ns["stop_tree"](proc))
            self.assertLess(time.time() - t0, 8)
            self.assertTrue(proc.rcc_stopped)
            self.assertEqual(open(out).read().strip(), "freed")   # the launcher's cleanup ran
            for k in kids:
                with self.assertRaises(OSError):
                    os.kill(int(k), 0)


if __name__ == "__main__":
    unittest.main()
