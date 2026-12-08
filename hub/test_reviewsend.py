"""Tests for hub/reviewsend.py: reviews he finished but didn't upload, how a run ended, and the one retry.
Run: python3 hub/test_reviewsend.py"""
import json
import os
import tempfile
import time
import unittest

import reviewsend

REPORT = "# REPORT: X, analysis\nStatus: READY\n"


class UnsentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (reviewsend.RESULTS, reviewsend.RUNS)
        reviewsend.RESULTS = self.tmp.name
        reviewsend.RUNS = os.path.join(self.tmp.name, "runs.jsonl")

    def tearDown(self):
        reviewsend.RESULTS, reviewsend.RUNS = self.saved
        self.tmp.cleanup()

    def task(self, tid, report=REPORT, review=None, card=None, t0=1_000_000):
        """A results folder: the report fetched at t0, the review and card saved `review`/`card` seconds later."""
        d = os.path.join(self.tmp.name, tid)
        os.makedirs(d)
        for name, text, dt in (("REPORT-analysis.md", report, 0), ("REVIEW-labmaster.md", "# REVIEW", review),
                               ("CARD.json", "{}", card)):
            if dt is None:
                continue
            path = os.path.join(d, name)
            with open(path, "w") as f:
                f.write(text)
            os.utime(path, (t0 + dt, t0 + dt))

    @staticmethod
    def state(*tasks, cluster="alpha"):
        return {"floors": {cluster: {"tasks": [dict({"needs_review": True, "report_file": "REPORT-analysis.md",
                                                     "report_text": REPORT}, **t) for t in tasks]}}}

    def test_finished_review_not_uploaded(self):
        self.task("PRQ004-x", review=60, card=61)
        self.assertEqual(reviewsend.unsent(self.state({"id": "PRQ004-x"})), [("alpha", "PRQ004-x")])

    def test_not_finished_or_not_waiting(self):
        self.task("LAB023-old-review", review=-3000, card=-3000)       # the setup review, before this report
        self.task("LAB022-no-card", review=60, card=-100)               # cut off between review and card
        self.task("LAB024-reviewed", review=60, card=61)
        self.task("LAB025-none")
        todo = reviewsend.unsent(self.state({"id": "LAB023-old-review"}, {"id": "LAB022-no-card"},
                                            {"id": "LAB024-reviewed", "needs_review": False}, {"id": "LAB025-none"}))
        self.assertEqual(todo, [])

    def test_newer_report_on_the_cluster(self):
        self.task("PRQ003-x", review=60, card=61)                      # reviewed, then a new report arrived there
        st = self.state({"id": "PRQ003-x", "report_text": REPORT + "\n## Housekeeping\nnew pass\n"})
        self.assertEqual(reviewsend.unsent(st), [])

    def test_send(self):
        calls = []

        class R:
            def __init__(self, code):
                self.returncode = code

        def run(args, **kw):
            calls.append(args)
            return R({"B": 1, "D": reviewsend.reviewhold.REFUSED}.get(args[3], 0))
        todo = [("alpha", "A"), ("beta", "B"), ("beta", "C"), ("beta", "D")]
        self.assertEqual(reviewsend.send(todo, run=run, is_held=lambda t: t == "C"),   # C's researcher is running
                         (["A"], ["B"], ["C"], ["D"]))                 # D: a report there he hasn't fetched
        self.assertEqual(calls[0], ["hub/rcc", "alpha", "put-review", "A"])

    def test_run_end(self):
        t0 = time.time()
        stamp = lambda dt: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0 + dt))
        self.assertIsNone(reviewsend.run_end(t0))                      # no file yet
        with open(reviewsend.RUNS, "w") as f:
            f.write(json.dumps({"at": stamp(-600), "end": "success"}) + "\n")
        self.assertIsNone(reviewsend.run_end(t0))                      # the newest record is an older run's
        with open(reviewsend.RUNS, "a") as f:
            f.write(json.dumps({"at": stamp(300), "end": "error_max_turns"}) + "\n")
        self.assertEqual(reviewsend.run_end(t0), "error_max_turns")


class RetryTest(unittest.TestCase):
    def test_one_retry_for_what_still_waits(self):
        a, t = {}, 1000.0
        reviewsend.start(a)
        self.assertIn("once more", reviewsend.plan_retry(a, ["LAB023", "PRQ004"], t))
        waiting = {"LAB023": "s1"}                                      # PRQ004's review went up
        self.assertIsNone(reviewsend.retry_due(a, waiting, t + 10))    # not yet: the refreshes catch up first
        self.assertEqual(reviewsend.retry_due(a, waiting, t + reviewsend.RETRY_DELAY), ["LAB023"])
        reviewsend.start(a)                                             # the retry starts
        self.assertNotIn("retry", a)
        self.assertIn("second try", reviewsend.plan_retry(a, ["LAB023"], t + 500))
        self.assertNotIn("retry", a)                                    # no third
        reviewsend.start(a)                                             # a later review is a first try again
        self.assertIn("once more", reviewsend.plan_retry(a, ["LAB023"], t + 900))

    def test_nothing_left(self):
        a = {}
        reviewsend.plan_retry(a, ["PRQ004"], 0)
        self.assertIsNone(reviewsend.retry_due(a, {}, 10_000))
        self.assertNotIn("retry", a)


if __name__ == "__main__":
    unittest.main()
