#!/usr/bin/env python3
"""Tests for hub/labprompt.py on a throwaway lab folder (never hub/lab): python3 hub/test_labprompt.py"""
import argparse
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
import site_config

HERE = os.path.dirname(os.path.abspath(__file__))
ROLE = """# Role: Lab Master

Intro.

## How the lab works
Lab text.

## Your tools (Bash)
Tools text.

## Planning a request
Plan text.

## Reviewing
Review text.

## Something new
New text.

## Boundaries
Boundary text.
"""


def args(**kw):
    base = dict(task="", tasks=[], project="", deck="", paper="", question="", state="")
    base.update(kw)
    return argparse.Namespace(**base)


class LabPromptTest(unittest.TestCase):
    def setUp(self):
        self.lab = tempfile.mkdtemp(prefix="rcc-labprompt-test-")
        self.results = os.path.join(self.lab, "results")
        os.makedirs(os.path.join(self.lab, "projects"))
        os.makedirs(os.path.join(self.results, "T041-dopant-444", ".rcc"))
        os.makedirs(os.path.join(self.lab, "memory", "facts"))
        files = {
            "ROLE.md": ROLE, "NOTEBOOK.md": "Notebook text.\n", "STANDARDS.md": "Standards text.\n",
            "projects/dopants-zno.md": "# Dopants in ZnO\nPage text.\n", "projects/si-surfaces.md": "# Si surfaces\nOther page.\n",
            "memory/facts/lab-wide-rule.md": "---\nname: lab-wide-rule\ndescription: A lab-wide rule\n---\n\nText.\n",
            "memory/facts/dopant-cell-rule.md": "---\nname: dopant-cell-rule\ndescription: A dopant rule\nproject: dopants-zno\n---\n\nText.\n",
            "memory/facts/si-rule.md": "---\nname: si-rule\ndescription: A Si rule\nproject: si-surfaces\n---\n\nText.\n",
        }
        for rel, text in files.items():
            with open(os.path.join(self.lab, rel), "w") as f:
                f.write(text)
        with open(os.path.join(self.results, "T041-dopant-444", ".rcc", "task.json"), "w") as f:
            json.dump({"project": "dopants-zno"}, f)
        self.saved = {k: os.environ.get(k) for k in ("RCC_LAB_DIR", "RCC_RESULTS_DIR")}
        os.environ.update(RCC_LAB_DIR=self.lab, RCC_RESULTS_DIR=self.results)
        sys.path.insert(0, HERE)
        import memory
        import labprompt
        importlib.reload(memory)
        self.p = importlib.reload(labprompt)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.lab)

    def test_role_sections_by_mode(self):
        review = self.p.build("review", args())
        self.assertIn("Review text.", review)
        self.assertNotIn("Plan text.", review)
        self.assertIn("New text.", review)                     # a section SECTIONS doesn't name loads everywhere
        self.assertIn("Left out of your role for this mode: Planning a request", review)
        deck = self.p.build("deck", args())
        for gone in ("Tools text.", "Plan text.", "Review text.", "Standards text."):
            self.assertNotIn(gone, deck)
        for kept in ("Intro.", "Lab text.", "Boundary text.", "Notebook text.", "The lab's memory"):
            self.assertIn(kept, deck)
        terminal = self.p.build("terminal", args())
        self.assertNotIn("Left out", terminal)
        self.assertIn("Standards text.", terminal)

    def test_projects_and_memory_by_run(self):
        card = self.p.build("card", args(task="T041"))
        self.assertIn("# Project dopants-zno", card)
        self.assertIn("dopant-cell-rule: A dopant rule", card)
        self.assertIn("lab-wide-rule: A lab-wide rule", card)
        self.assertNotIn("si-rule", card)
        self.assertNotIn("Other page.", card)
        talk = self.p.build("discuss-project", args(project="si-surfaces"))
        self.assertIn("si-rule", talk)
        self.assertNotIn("dopant-cell-rule", talk)
        plan = self.p.build("plan", args())
        self.assertNotIn("# Project ", plan)
        self.assertNotIn("dopant-cell-rule", plan)
        self.assertIn("lab-wide-rule", plan)
        self.assertEqual(self.p.projects_for("review", args(tasks=["T041-dopant-444", "T999-gone"])), ["dopants-zno"])
        self.assertEqual(self.p.projects_for("discuss-project", args(project="../etc")), [])

    def test_notebook_until_the_seed_is_reviewed(self):
        self.assertIn("Notebook text.", self.p.build("plan", args()))
        mem = self.p.memory
        mem.save_json(mem.NIGHTLY, {"seeded": "2026-12-03"})
        mem.save_json(mem.CARDS, {"next": 2, "cards": [{"id": "C0001", "kind": "add", "seed": True}]})
        self.assertIn("Notebook text.", self.p.build("plan", args()))   # seed cards still wait
        mem.save_json(mem.CARDS, {"next": 2, "cards": []})
        self.assertNotIn("Notebook text.", self.p.build("plan", args()))

    def test_approved_checks_reach_the_review(self):
        # 2026-12-07: MOF004's held-out test was approved in the question note and no review caught it missing.
        os.makedirs(os.path.join(self.lab, "questions"))
        with open(os.path.join(self.lab, "questions", "dopant.md"), "w") as f:
            f.write("---\ntitle: Twist\n---\n## Question\nq\n## Approved checks\n"
                    f"- [T041] Held-out test: refit with cells left out ({site_config.OWNER}, 2026-12-05)\n"
                    f"- [open] Residuals by distance ({site_config.OWNER}, 2026-12-05)\n"
                    f"- [T041] Fig. 4(a) reproduced ({site_config.OWNER}, 2026-12-05) · done: T041 step 5\n"
                    f"- [T040] Another task's check ({site_config.OWNER}, 2026-12-05)\n## Tools\nqe\n")
        with open(os.path.join(self.results, "T041-dopant-444", ".rcc", "task.json"), "w") as f:
            json.dump({"project": "dopants-zno", "question": "dopant"}, f)
        review = self.p.build("review", args(tasks=["T041-dopant-444"]))
        self.assertIn("T041 (hub/lab/questions/dopant.md):", review)
        self.assertIn("- [T041] Held-out test", review)
        self.assertIn("- [open] Residuals by distance", review)
        self.assertNotIn("Fig. 4(a) reproduced", review)               # done
        self.assertNotIn("Another task's check", review)               # T040's
        self.assertIn("Held-out test", self.p.build("card", args(task="T041")))
        self.assertNotIn("Approved checks", self.p.build("plan", args()))
        os.remove(os.path.join(self.lab, "questions", "dopant.md"))     # no note, or no section: nothing added
        self.assertNotIn(f"Checks {site_config.OWNER} approved", self.p.build("review", args(tasks=["T041-dopant-444"])))

    def test_only_lines(self):
        text = "I1 open T041 (setup) fix\nI2 open T040 (analysis) other\n"
        self.assertEqual(self.p.only_lines(text, ["T041"]), "I1 open T041 (setup) fix\n")
        self.assertEqual(self.p.only_lines(text, []), "None.\n")

    def test_state_file_and_run_record(self):
        prompt = self.p.build("review", args(state=os.path.join(self.lab, "state", "x.md")))
        self.assertIn("Your protocol state file for this run: " + os.path.join(self.lab, "state", "x.md"), prompt)
        self.assertIn("No runs recorded yet.", prompt)
        log = os.path.join(self.lab, "run.jsonl")
        events = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash",
                                                           "input": {"command": 'hub/rcc lab item add "x" --task T041'}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "Filed I130."}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "hub/rcc lab item done I121 ok"}},
                {"type": "tool_use", "id": "c", "name": "Bash",
                 "input": {"command": 'hub/rcc lab memory propose-page systems/zno.md "k" "w" --by labmaster'}},
                {"type": "tool_use", "id": "d", "name": "Write",
                 "input": {"file_path": os.path.join(self.p.HERE, "hub", "drafts", "dopant-555", "task.json")}},
                {"type": "tool_use", "id": "e", "name": "Edit",
                 "input": {"file_path": os.path.join(self.p.HERE, "results", "T040-qe-hse", "CARD.json")}},
                {"type": "tool_use", "id": "f", "name": "Write",
                 "input": {"file_path": os.path.join(self.p.HERE, "hub", "lab", "state", "x.md")}}]}},
            {"type": "result", "subtype": "error_max_turns", "num_turns": 40, "result": ""},
        ]
        with open(log, "w") as f:
            f.write("not json\n" + "".join(json.dumps(e) + "\n" for e in events))
        row = self.p.record(log, "review")
        self.assertEqual(row["tasks"], ["T040", "T041"])
        self.assertEqual((row["items_added"], row["items_closed"]), (["I130"], ["I121"]))
        self.assertEqual((row["drafts"], row["pages"], row["wrote"]), (["dopant-555"], ["systems/zno.md"], ["T040/CARD.json"]))
        note = self.p.runs_note()
        self.assertIn("review (40 turns, stopped: error_max_turns)", note)
        self.assertIn("filed I130; closed I121; drafted dopant-555; proposed systems/zno.md", note)
        self.assertNotIn("—", note)
        self.assertIn("Your last few runs", self.p.build("plan", args()))
        self.assertNotIn("Your last few runs", self.p.build("discuss", args(task="T041")))


if __name__ == "__main__":
    unittest.main(verbosity=1)
