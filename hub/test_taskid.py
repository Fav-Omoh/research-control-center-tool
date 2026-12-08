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
        self.assertEqual(taskid.short("BTO001-dopant-site-energies"), "BTO001")
        self.assertEqual(taskid.short("LAB012-srtio3-qe-phonons-222"), "LAB012")
        self.assertTrue(taskid.FULL.match("BTO001-dopant-site-energies"))
        self.assertTrue(taskid.FULL.match("T041-batio3-pbesol-er-ti-444"))          # older names still read
        self.assertFalse(taskid.FULL.match("bto001-x"))
        self.assertEqual(taskid.TASK_ID.findall("BTO001 and LAB003 but not I086 or L013"), ["BTO001", "LAB003"])

    def test_next_id_counts_per_code(self):
        known = ["LAB001-a", "LAB015-b", "BTO002-c", "T041-old"]
        self.assertEqual(taskid.next_id("LAB", known), "LAB016")
        self.assertEqual(taskid.next_id("BTO", known), "BTO003")
        self.assertEqual(taskid.next_id("ZSI", known), "ZSI001")

    def test_codes(self):
        self.assertEqual(taskid.check_code("bto"), "BTO")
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
        self.p.new_project("er-sites", "Er sites in BaTiO3", "Which site Er prefers", "bto")
        self.assertEqual(self.p.code_of("er-sites"), "BTO")
        self.assertEqual(self.p.code_of(None), "LAB")
        with self.assertRaises(ValueError):                                       # codes are unique
            self.p.new_project("other", "Other", "x", "BTO")
        self.assertEqual(self.p.set_code("er-sites", "ers"), "ERS")              # editable before the first task
        with self.p.board.editing(self.p.INDEX, {"projects": {}}) as idx:
            idx["projects"]["er-sites"]["tasks"].append("ERS001-first")
        with self.assertRaises(ValueError):                                       # fixed once a task exists
            self.p.set_code("er-sites", "BTO")


if __name__ == "__main__":
    unittest.main(verbosity=1)
