#!/usr/bin/env python3
"""Tests for two-step plans (hub/outlines.py) and the Make it work lock (hub/questions.py), on a throwaway lab:
python3 hub/test_outlines.py"""
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
import site_config

HERE = os.path.dirname(os.path.abspath(__file__))
ANSWER = """I understood: compare Er on the Ba and Ti sites. Two steps, the hosts first.

```json
{"outline": {"title": "Er site preference in BaTiO3", "goal": "Which site Er takes, and its charge state.",
 "steps": ["1. Relax the host", "2. Er on each site"],
 "decisions": [
  {"question": "Supercell size?", "options": [{"label": "3x3x3 (135 atoms)", "detail": "about 1.2k SU"}, {"label": "4x4x4", "detail": "about 6k SU"}],
   "recommend": 0, "why": "the 3x3x3 defect energies were converged to 0.05 eV"},
  {"question": "Charge states?", "options": ["neutral only", "neutral and -1"], "recommend": 9}],
 "settled": ["PBEsol, ENCUT 600 from the system page"], "cost": "about 1.5k SU on Expanse"}}
```
"""


class OutlineTest(unittest.TestCase):
    def setUp(self):
        self.lab = tempfile.mkdtemp(prefix="rcc-outline-test-")
        os.makedirs(os.path.join(self.lab, "questions"))
        self.saved = os.environ.get("RCC_LAB_DIR")
        os.environ["RCC_LAB_DIR"] = self.lab
        sys.path.insert(0, HERE)
        import board
        import outlines
        importlib.reload(board)
        self.o = importlib.reload(outlines)

    def tearDown(self):
        if self.saved is None:
            os.environ.pop("RCC_LAB_DIR", None)
        else:
            os.environ["RCC_LAB_DIR"] = self.saved
        shutil.rmtree(self.lab)

    def test_parse_create_decide_draft(self):
        out = self.o.parse(ANSWER)
        self.assertEqual(out["title"], "Er site preference in BaTiO3")
        self.assertEqual([d["id"] for d in out["decisions"]], ["d1", "d2"])
        self.assertEqual(out["decisions"][1]["options"][1]["label"], "neutral and -1")   # bare strings become options
        self.assertIsNone(out["decisions"][1]["recommend"])                              # an index out of range is dropped
        oid = self.o.create(out, "question", request="Question from Fock", slug="er-sites", project="dopant-site-energies")
        self.assertEqual(oid, "O001")
        self.assertEqual([x["id"] for x in self.o.waiting()], ["O001"])
        with self.assertRaises(self.o.OutlineError):                                     # every choice first
            self.o.decide(oid, {"d1": {"option": 0}})
        self.o.decide(oid, {"d1": {"option": 0}, "d2": {"other": "neutral, -1 and +1"}}, "keep it cheap")
        self.assertEqual(self.o.waiting(), [])
        text = self.o.draft_prompt(oid)
        for piece in ("Supercell size? -> 3x3x3 (135 atoms) (about 1.2k SU)", f"{site_config.OWNER}'s own answer: neutral, -1 and +1",
                      f"{site_config.OWNER}'s note: keep it cheap", '"question": "er-sites"', '"project": "dopant-site-energies"'):
            self.assertIn(piece, text)
        with self.assertRaises(self.o.OutlineError):                                     # decided once
            self.o.decide(oid, {"d1": {"option": 1}, "d2": {"option": 0}})
        self.assertEqual(self.o.create(out, "request"), "O002")

    def test_no_or_bad_outline(self):
        self.assertIsNone(self.o.parse("Not ready: the cell isn't settled."))
        with self.assertRaises(self.o.OutlineError):
            self.o.parse('```json\n{"outline": {"title": "x", "decisions": [{"question": "only one option?", "options": ["a"]}]}}\n```')

    def test_make_it_work_needs_a_ready_note(self):
        import questions
        q = importlib.reload(questions)
        slug = "er-sites"
        os.makedirs(q.THREADS, exist_ok=True)
        with open(q.thread_path(slug), "w") as f:
            json.dump({"slug": slug, "title": "Er sites", "messages": [], "status": "idle"}, f)
        note = q.note_path(slug)
        with open(note, "w") as f:
            f.write("---\ntitle: Er sites\nstatus: exploring\n---\n\n## Question\nWhich site?\n")
        with self.assertRaises(ValueError):
            q.handover_request(slug)
        with open(note, "w") as f:
            f.write("---\ntitle: Er sites\nstatus: ready\n---\n\n## Question\nWhich site?\n")
        q.handover_request(slug)
        self.assertEqual(q.load_thread(slug)["handover"]["status"], "queued")


if __name__ == "__main__":
    unittest.main(verbosity=1)
