#!/usr/bin/env python3
"""Tests for a card's followup choice (hub/actions.py followup_run): python3 hub/test_decide.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import actions  # noqa: E402
import site_config  # noqa: E402

STATE = {"floors": {"alpha": {"tasks": [{"id": "MOF004-linker-scan"},
                                          {"id": "MOF005-linker-study"}]},
                    "beta": {"tasks": [{"id": "ZEO002-dopant-pbesol-333"}]}}}
ITEM = {"cluster": "alpha"}
WHY = f"{site_config.OWNER} decided on MOF004's card: Which fit is MOF005's 'ours' set? -> Both."


class FollowupTest(unittest.TestCase):
    def test_on_this_task(self):
        args, error = actions.followup_run(STATE, ITEM, "MOF004-linker-scan",
                                           {"type": "followup", "role": "analysis", "text": "Fix the plot."}, WHY)
        self.assertIsNone(error)
        self.assertEqual(args[:5], ["hub/rcc", "alpha", "run", "MOF004-linker-scan", "analysis"])
        self.assertTrue(args[5].startswith(WHY + " Fix the plot."))
        self.assertIn("Append to your existing REPORT-analysis.md", args[5])

    def test_on_another_task(self):
        # 2026-12-07: the user chose MOF004's fit for MOF005; the choice was only recorded and MOF005 sat blocked.
        args, error = actions.followup_run(STATE, ITEM, "MOF004-linker-scan",
                                           {"type": "followup", "role": "setup", "task": "MOF005",
                                            "text": "Rerun setup with both fits."}, WHY)
        self.assertIsNone(error)
        self.assertEqual(args[:5], ["hub/rcc", "alpha", "run", "MOF005-linker-study", "setup"])
        self.assertIn("Rerun setup with both fits.", args[5])
        self.assertIn("REPORT-setup.md", args[5])

    def test_another_cluster_and_full_names(self):
        args, _ = actions.followup_run(STATE, ITEM, "MOF004-linker-scan",
                                       {"type": "followup", "task": "ZEO002-dopant-pbesol-333", "cluster": "beta"}, WHY)
        self.assertEqual(args[1:5], ["beta", "run", "ZEO002-dopant-pbesol-333", "analysis"])

    def test_unknown_task_or_role(self):
        args, error = actions.followup_run(STATE, ITEM, "MOF004-linker-scan",
                                           {"type": "followup", "task": "MOF009", "role": "setup"}, WHY)
        self.assertIsNone(args)
        self.assertIn("MOF009 isn't a task on Alpha", error)
        args, _ = actions.followup_run(STATE, ITEM, "MOF004-linker-scan",
                                       {"type": "followup", "role": "labmaster"}, WHY)
        self.assertEqual(args[4], "analysis")                      # only researcher roles; analysis otherwise


if __name__ == "__main__":
    unittest.main()
