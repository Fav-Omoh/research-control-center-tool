#!/usr/bin/env python3
"""Tests for task names (hub/taskid.py) and project codes (hub/projects.py): python3 hub/test_taskid.py"""
import importlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import taskid  # noqa: E402


class TaskIdTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(taskid.short("SIL001-vacancy-formation"), "SIL001")
        self.assertEqual(taskid.short("LAB012-zno-qe-phonons-222"), "LAB012")
        self.assertTrue(taskid.FULL.match("SIL001-vacancy-formation"))
        self.assertTrue(taskid.FULL.match("T041-zno-pbesol-dopant-444"))          # older names still read
        self.assertFalse(taskid.FULL.match("sil001-x"))
        self.assertEqual(taskid.TASK_ID.findall("SIL001 and LAB003 but not I086 or L013"), ["SIL001", "LAB003"])

    def test_next_id_counts_per_code(self):
        known = ["LAB001-a", "LAB015-b", "SIL002-c", "T041-old"]
        self.assertEqual(taskid.next_id("LAB", known), "LAB016")
        self.assertEqual(taskid.next_id("SIL", known), "SIL003")
        self.assertEqual(taskid.next_id("ZSI", known), "ZSI001")

    def test_codes(self):
        self.assertEqual(taskid.check_code("sil"), "SIL")
        for bad in ("B", "TOOLONG", "B2O", "LAB", ""):
            with self.assertRaises(ValueError):
                taskid.check_code(bad)


class ProjectCodeTest(unittest.TestCase):
    def setUp(self):
        self.lab = tempfile.mkdtemp(prefix="rcc-taskid-test-")
        os.makedirs(os.path.join(self.lab, "projects"))
        self.saved = os.environ.get("RCC_LAB_DIR")
        os.environ["RCC_LAB_DIR"] = self.lab
        import board
        import projects
        importlib.reload(board)
        self.p = importlib.reload(projects)

    def tearDown(self):
        if self.saved is None:
            os.environ.pop("RCC_LAB_DIR", None)
        else:
            os.environ["RCC_LAB_DIR"] = self.saved
        shutil.rmtree(self.lab)

    def test_code_rules(self):
        self.p.new_project("si-defects", "Defects in silicon", "What a vacancy costs", "sil")
        self.assertEqual(self.p.code_of("si-defects"), "SIL")
        self.assertEqual(self.p.code_of(None), "LAB")
        with self.assertRaises(ValueError):                                       # codes are unique
            self.p.new_project("other", "Other", "x", "SIL")
        self.assertEqual(self.p.set_code("si-defects", "sid"), "SID")              # editable before the first task
        with self.p.board.editing(self.p.INDEX, {"projects": {}}) as idx:
            idx["projects"]["si-defects"]["tasks"].append("SID001-first")
        with self.assertRaises(ValueError):                                       # fixed once a task exists
            self.p.set_code("si-defects", "SIL")


if __name__ == "__main__":
    unittest.main(verbosity=1)
