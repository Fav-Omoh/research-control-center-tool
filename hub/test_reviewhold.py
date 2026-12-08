"""Tests for hub/reviewhold.py: put-review holds a review while its task's researcher runs, the hub sends it
when the run ends, it refuses a review that would mark a report he hasn't fetched as reviewed, and fetch's note
about a kept review.
Run: python3 hub/test_reviewhold.py"""
import contextlib
import io
import json
import os
import tempfile
import time
import unittest

import reviewhold

TASK = "CAT002-dopant-pbesol-333"


class R:
    def __init__(self, code=0, out=""):
        self.returncode, self.stdout = code, out


def station(*tasks, reports=None):
    """A fake subprocess.run: the ssh call answers with the station's json for these tasks, then the task's
    {report name: mtime} (none by default); scp succeeds. Records the calls."""
    calls = []

    def run(args, **kw):
        calls.append(args)
        if args[0] == "ssh":
            lines = "".join("{:.6f} {}\n".format(m, n) for n, m in (reports or {}).items())
            return R(0, json.dumps({"tasks": list(tasks)}) + "\n" + reviewhold.SEP + "\n" + lines)
        return R(0)
    run.calls = calls
    return run


class HoldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (reviewhold.RESULTS, reviewhold.HOLD)
        reviewhold.RESULTS = self.tmp.name
        reviewhold.HOLD = os.path.join(self.tmp.name, "review-hold.json")
        os.makedirs(os.path.join(self.tmp.name, TASK))
        self.write(reviewhold.NAME, "# Pass 2\n")

    def write(self, name, text, mtime=None):
        path = os.path.join(self.tmp.name, TASK, name)
        with open(path, "w") as f:
            f.write(text)
        if mtime is not None:
            os.utime(path, (mtime, mtime))

    def tearDown(self):
        reviewhold.RESULTS, reviewhold.HOLD = self.saved
        self.tmp.cleanup()

    def put(self, run):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = reviewhold.put("beta", "/kit", TASK, run=run)
        return code, out.getvalue()

    def test_held_while_running_then_sent(self):
        run = station({"id": TASK, "researcher_active": True, "status": "working", "last_role": "analysis", "step": 8})
        code, out = self.put(run)
        self.assertEqual(code, 0)                                   # a chain of put-reviews goes on
        self.assertIn("Held, not uploaded", out)
        self.assertIn("step 8", out)
        self.assertNotIn("scp", [c[0] for c in run.calls])         # nothing went up
        self.assertTrue(reviewhold.held(TASK))
        self.assertIn("held since", reviewhold.kept("beta", TASK))

        state = {"floors": {"beta": {"online": True, "tasks": [{"id": TASK, "researcher_active": True}]}}}
        self.assertEqual(reviewhold.due(state, now=1000), [])       # still running
        state["floors"]["beta"]["tasks"][0]["researcher_active"] = False
        self.assertEqual(reviewhold.due(state, now=2000), [("beta", TASK)])
        self.assertEqual(reviewhold.due(state, now=2000 + 60), [])  # sending: not twice
        self.assertEqual(reviewhold.due(state, now=2000 + reviewhold.RETRY), [("beta", TASK)])   # a failed try again

        run = station({"id": TASK, "researcher_active": False, "status": "waiting_owner"})
        code, out = self.put(run)                                   # what the hub's send does
        self.assertEqual((code, out.strip()), (0, "Review uploaded to {}.".format(TASK)))
        scp = run.calls[-1]
        self.assertEqual(scp[:3], ["scp", "-q", "-p"])              # keeps the review's own time (see the module)
        self.assertEqual(scp[-1], "beta:/kit/tasks/{}/{}".format(TASK, reviewhold.NAME))
        self.assertFalse(reviewhold.held(TASK))
        self.assertIn("not uploaded", reviewhold.kept("beta", TASK))

    def test_idle_uploads_now(self):
        code, out = self.put(station({"id": TASK, "researcher_active": False, "status": "done"}))
        self.assertEqual(code, 0)
        self.assertIn("uploaded", out)
        self.assertFalse(reviewhold.held(TASK))

    def test_one_ssh_call_lists_the_reports(self):
        run = station({"id": TASK, "researcher_active": False}, reports={"REPORT-setup.md": 100.5})
        self.assertEqual(reviewhold.ask("beta", "/kit", TASK, run=run),
                         ([{"id": TASK, "researcher_active": False}], {"REPORT-setup.md": 100.5}))
        self.assertIn("find /kit/tasks/{} -maxdepth 1 -name 'REPORT-*.md'".format(TASK), run.calls[0][2])

    def test_unfetched_report_refused(self):
        """The review was written after a report landed there that the last fetch didn't copy."""
        t = int(time.time()) - 3600        # whole seconds, as a fetch leaves them
        self.write("REPORT-triage.md", "triage 1", t)                          # fetched: the cluster's time
        self.write(reviewhold.NAME, "# Pass 1\n", t + 1200)                    # written after analysis finished
        reviewhold.hold(TASK, "beta", "x")
        run = station({"id": TASK, "researcher_active": False, "status": "waiting_owner"},
                      reports={"REPORT-triage.md": t + 0.4, "REPORT-analysis.md": t + 600.2})
        code, out = self.put(run)
        self.assertEqual(code, reviewhold.REFUSED)
        self.assertIn("Not uploaded: REPORT-analysis.md (", out)
        self.assertNotIn("REPORT-triage.md", out)
        self.assertIn("hub/rcc beta fetch " + TASK, out)
        self.assertNotIn("scp", [c[0] for c in run.calls])
        self.assertFalse(reviewhold.held(TASK))                                # the hub doesn't send it either

        self.write("REPORT-triage.md", "triage 1\ntriage 2", t + 900)          # a later step appended there
        self.write("REPORT-analysis.md", "analysis", t + 600)                   # the fetch: whole seconds
        run = station({"id": TASK, "researcher_active": False},
                      reports={"REPORT-triage.md": t + 900.7, "REPORT-analysis.md": t + 600.2})
        self.assertEqual(self.put(run)[0], 0)                                  # all fetched: it goes up

    def test_rewritten_report_refused(self):
        t = int(time.time()) - 3600
        self.write("REPORT-triage.md", "triage 1", t)
        self.write(reviewhold.NAME, "# Pass 1\n", t + 1200)
        code, out = self.put(station({"id": TASK}, reports={"REPORT-triage.md": t + 900}))   # triage 2 there
        self.assertEqual(code, reviewhold.REFUSED)
        self.assertIn("REPORT-triage.md", out)

    def test_held_review_older_than_the_new_report_goes(self):
        """A review held during a run is older than the run's report: the station keeps that report waiting."""
        t = int(time.time()) - 3600
        self.write("REPORT-triage.md", "triage 1", t)
        self.write(reviewhold.NAME, "# Pass 1\n", t + 300)
        run = station({"id": TASK, "researcher_active": False},
                      reports={"REPORT-triage.md": t, "REPORT-analysis.md": t + 600})
        self.assertEqual(self.put(run)[0], 0)
        self.assertEqual(run.calls[-1][0], "scp")

    def test_reports_not_listed_holds(self):
        run = lambda args, **kw: R(1, json.dumps({"tasks": [{"id": TASK}]}) + "\n" + reviewhold.SEP + "\n")
        code, out = self.put(run)                                              # find failed: can't tell
        self.assertEqual(code, 0)
        self.assertIn("didn't list", out)
        self.assertTrue(reviewhold.held(TASK))

    def test_silent_station_holds(self):
        code, out = self.put(lambda args, **kw: R(255, ""))
        self.assertEqual(code, 0)
        self.assertIn("didn't say", out)
        self.assertTrue(reviewhold.held(TASK))

    def test_no_review(self):
        os.remove(os.path.join(self.tmp.name, TASK, reviewhold.NAME))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(reviewhold.put("beta", "/kit", TASK, run=station()), 1)

    def test_due_skips_offline_and_drops_gone(self):
        reviewhold.hold(TASK, "beta", "x")
        reviewhold.hold("LAB001-gone", "beta", "x")
        self.assertEqual(reviewhold.due({"floors": {"beta": {"online": False}}}, now=1), [])
        slow = {"online": True, "slow": "slow to answer since 10:00", "tasks": [{"id": TASK}]}
        self.assertEqual(reviewhold.due({"floors": {"beta": slow}}, now=1), [])     # its answer may be old
        self.assertEqual(reviewhold.due({"floors": {"beta": {"online": True, "tasks": [{"id": TASK}]}}}, now=1),
                         [("beta", TASK)])
        self.assertFalse(reviewhold.held("LAB001-gone"))            # the task left the cluster


if __name__ == "__main__":
    unittest.main()
