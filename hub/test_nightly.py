#!/usr/bin/env python3
"""Tests for hub/nightly.py (and the page changes and window in hub/memory.py) on a throwaway lab, with a stub
`claude`: python3 hub/test_nightly.py"""
import datetime
import importlib
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
os.environ["RCC_SITE_ENV"] = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                         "site.example.env")   # the example lab (bouchet, expanse), not this one
import site_config  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_MARKS = ("CLAUDECODE", "RCC_LABMASTER", "RCC_FOCK_THREAD", "RCC_LIT_LIST", "RCC_TASK_DIR")
NOTEBOOK = f"""## {site_config.OWNER}'s conventions (Bouchet, VASP)

- ENCUT 520 eV for oxides.

## {site_config.OWNER}'s conventions (Quantum ESPRESSO, from their Expanse runs)

- ecutwfc from SSSP precision.

## Preferences

- {site_config.OWNER} wants plain words first.

## Lab-wide facts

- 2026-10-16: A per-call timeout below the stop point kills VASP.

## Projects (results and decisions are on each page)

- see the pages
"""
SEED_REPLY = {
    "cards": [
        {"kind": "add", "fact": {"name": "plain-words-first", "description": f"{site_config.OWNER} wants plain words first",
                                 "body": "Lead with the result in plain words.", "for": ["labmaster", "fock"]},
         "why": f"{site_config.OWNER}'s stated preference", "sources": ["NOTEBOOK.md, Preferences"]},
        {"kind": "standards", "file": "STANDARDS.md", "section": f"## {site_config.OWNER}'s conventions (VASP)",
         "text": "- ENCUT 520 eV for oxides.", "summary": f"Adds {site_config.OWNER}'s VASP conventions", "why": "seed",
         "sources": ["NOTEBOOK.md"]},
        {"kind": "standards", "file": "STANDARDS.md", "section": f"{site_config.OWNER}'s conventions (QE)",
         "text": "- ecutwfc from SSSP precision.", "summary": f"Adds {site_config.OWNER}'s QE conventions", "why": "seed",
         "sources": ["NOTEBOOK.md"]},
        {"kind": "add", "fact": {"description": "No why on this card"}},
    ],
    "dismissed": [], "skipped": ["the Projects section: results"], "summary": "Seeded from the notebook.",
}


def read(path):
    with open(path) as f:
        return f.read()


def stub(path, reply_file):
    """A claude stand-in: keeps its arguments, prints a stream-json run whose result is the reply file's text."""
    with open(path, "w") as f:
        f.write("#!/usr/bin/env python3\nimport json, sys\n"
                "open(sys.argv[0] + '.args', 'w').write(json.dumps(sys.argv[1:]))\n"
                "text = open({!r}).read()\n"
                "print(json.dumps({{'type': 'system', 'subtype': 'init'}}))\n"
                "print(json.dumps({{'type': 'result', 'subtype': 'success', 'num_turns': 3, 'result': text}}))\n"
                .format(reply_file))
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


class NightlyTest(unittest.TestCase):
    def setUp(self):
        self.lab = tempfile.mkdtemp(prefix="rcc-nightly-test-")
        os.makedirs(os.path.join(self.lab, "projects"))
        for rel, text in (("NOTEBOOK.md", NOTEBOOK), ("STANDARDS.md", "# Standards\n\n## Cutoffs\n\nConverge them.\n"),
                          ("projects/er-batio3.md", "# Er in BaTiO3\n\nNext: the 4x4x4 cell.\n")):
            with open(os.path.join(self.lab, rel), "w") as f:
                f.write(text)
        self.reply = os.path.join(self.lab, "reply.txt")
        self.claude = os.path.join(self.lab, "claude-stub")
        stub(self.claude, self.reply)
        self.saved = {k: os.environ.pop(k) for k in AGENT_MARKS if k in os.environ}
        self.env = {k: os.environ.get(k) for k in ("RCC_LAB_DIR", "RCC_CLAUDE", "RCC_RESULTS_DIR", "RCC_DRAFTS_DIR")}
        os.environ.update(RCC_LAB_DIR=self.lab, RCC_CLAUDE=self.claude, RCC_RESULTS_DIR=os.path.join(self.lab, "results"),
                          RCC_DRAFTS_DIR=os.path.join(self.lab, "drafts"))
        sys.path.insert(0, HERE)
        import memory
        import nightly
        self.m = importlib.reload(memory)
        self.n = importlib.reload(nightly)

    def tearDown(self):
        os.environ.update(self.saved)
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.lab)

    def answer(self, reply):
        with open(self.reply, "w") as f:
            f.write(reply if isinstance(reply, str) else "Here it is:\n```json\n" + json.dumps(reply) + "\n```\n")

    def test_due_after_each_3am(self):
        at = lambda h, d=3: datetime.datetime(2026, 12, d, h, 30)
        self.assertEqual(self.n.latest_slot(at(2)), datetime.datetime(2026, 12, 2, 3, 0))
        self.assertEqual(self.n.latest_slot(at(4)), datetime.datetime(2026, 12, 3, 3, 0))
        self.assertTrue(self.n.due(at(4)))                              # never ran
        self.m.save_json(self.m.NIGHTLY, {"last": "2026-12-03T01:00:00"})
        self.assertFalse(self.n.due(at(2)))
        self.assertTrue(self.n.due(at(4)))                              # 3 am passed since

    def test_seed_night_files_cards_and_sections(self):
        self.answer(SEED_REPLY)
        state = self.n.run()
        self.assertEqual(state["status"], "filed 3 card(s)")
        self.assertEqual(state["seeded"], state["night"])
        self.assertEqual(len(state["problems"]), 1)                     # the card without a why
        args = json.loads(read(self.claude + ".args"))
        self.assertIn("### Lab-wide facts", args[1])                    # the digest carries the seed sections
        self.assertNotIn("Projects (results", args[1])
        for flag in ("--system-prompt-file", "--settings"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--tools") + 1], "Read,Glob,Grep")
        cards = self.m.waiting()
        self.assertTrue(all(c.get("seed") for c in cards))
        self.assertFalse(self.m.seed_done())
        qe = next(c["id"] for c in cards if "QE" in c.get("summary", ""))
        vasp = next(c["id"] for c in cards if "VASP" in c.get("summary", ""))
        self.m.approve(qe)                                              # either order applies
        self.m.approve(vasp)
        text = read(os.path.join(self.lab, "STANDARDS.md"))
        self.assertTrue(text.index("## Cutoffs") < text.index(f"## {site_config.OWNER}'s conventions (QE)") < text.index(f"## {site_config.OWNER}'s conventions (VASP)"))
        self.m.reject(next(c["id"] for c in self.m.waiting()), "too obvious")
        self.assertTrue(self.m.seed_done())
        self.assertFalse(self.n.digest()["seed"])                       # the seed is proposed once

    def test_quiet_night_and_page_changes(self):
        self.m.save_json(self.m.NIGHTLY, {"seeded": "2026-12-01"})
        first = self.n.run(force=True)
        self.assertEqual((first["status"], first["pages"]), ("nothing new", []))   # the first scan takes snapshots
        page = os.path.join(self.lab, "projects", "er-batio3.md")
        with open(page, "w") as f:
            f.write("# Er in BaTiO3\n\nNext: the 5x5x5 cell.\n")
        second = self.n.run(force=True)
        self.assertEqual(second["pages"], ["P0001"])
        self.assertFalse(os.path.exists(self.claude + ".args"))         # nothing new: no model run
        w = self.m.window()
        self.assertEqual([p["id"] for p in w["pages"]], ["P0001"])
        self.assertIn({"t": "+", "line": "Next: the 5x5x5 cell."}, w["pages"][0]["diff"])
        json.dumps(w)
        self.m.page_undo("P0001")
        self.assertIn("4x4x4", read(page))
        self.assertEqual(self.n.run(force=True)["pages"], [])           # the undo isn't listed as a change
        with open(page, "w") as f:
            f.write("# Er in BaTiO3\n\nNext: 6x6x6.\n")
        pid = self.n.run(force=True)["pages"][0]
        with open(page, "a") as f:
            f.write("More.\n")
        with self.assertRaises(self.m.MemoryError_):                    # changed again since: no blind undo
            self.m.page_undo(pid)
        self.m.page_keep(pid)
        self.assertEqual(self.m.window()["pages"], [])

    def test_suggestions_are_used_or_dismissed(self):
        self.m.save_json(self.m.NIGHTLY, {"seeded": "2026-12-01", "last": "2026-12-01T03:00:00"})
        a = self.m.suggest("triage", "QE on Expanse needs mpirun", "T032 died", task="T032")
        b = self.m.suggest("fock", f"{site_config.OWNER} likes tables", "thread x")
        self.answer({"cards": [{"kind": "add", "fact": {"description": "QE on Expanse runs with mpirun, not srun",
                                                        "for": ["researchers"], "code": "qe", "cluster": "expanse"},
                                "why": "T032", "sources": [a], "suggestions": [a]}],
                     "dismissed": [{"id": b, "why": "a one-off"}], "summary": "One lesson."})
        state = self.n.run(force=True)
        self.assertEqual(state["filed"], ["C0001"])
        items = {s["id"]: s["status"] for s in self.m.load(self.m.SUGGESTIONS, {})["items"]}
        self.assertEqual(items, {a: "proposed", b: "dismissed"})
        self.assertNotIn("seed", self.m.waiting()[0])
        w = self.m.window()
        self.assertEqual(w["cards"][0]["fact"]["code"], "qe")
        self.assertEqual(w["suggestions"], [])

    def test_closed_items_that_facts_name(self):
        self.m.save_json(self.m.NIGHTLY, {"seeded": "2026-12-01", "last": "2026-12-01T03:00:00"})
        name, _ = self.m.remember("Launch QE with mpirun on Expanse until I086 is fixed")
        self.m.remember("Another fact about nothing in particular")
        items = {"items": [
            {"id": "I086", "status": "done", "closed": "2026-12-02T10:00:00", "text": "Expanse QE launch line", "note": "fixed in expanse.md"},
            {"id": "I090", "status": "done", "closed": "2026-12-02T10:00:00", "text": "unrelated", "note": ""},
            {"id": "I091", "status": "open", "text": "still open"}]}
        self.m.save_json(os.path.join(self.lab, "open-items.json"), items)
        d = self.n.digest()
        self.assertEqual([(i["id"], names) for i, names in d["closed"]],
                         [("I086", [name])])
        self.assertTrue(self.n.has_news(d))                             # wakes the model even with nothing else new
        self.assertIn("I086 (closed 2026-12-02)", self.n.render(d))
        self.m.save_json(self.m.NIGHTLY, {"seeded": "2026-12-01", "last": "2026-12-02T12:00:00"})
        self.assertFalse(self.n.has_news(self.n.digest()))              # closed before the last run: old news

    def test_failed_run_is_kept_and_not_retried(self):
        self.answer("I could not decide.")
        state = self.n.run()
        self.assertTrue(state["status"].startswith("failed: no JSON object"))
        self.assertFalse(self.n.due())
        self.assertEqual(self.m.waiting(), [])
        self.assertFalse(self.m.nightly_state().get("seeded"))          # the seed is tried again next night

    def test_agents_cannot_run_it(self):
        os.environ["CLAUDECODE"] = "1"
        try:
            with self.assertRaises(self.m.MemoryError_):
                self.n.run(force=True)
            with self.assertRaises(self.m.MemoryError_):
                self.m.page_keep("P0001")
        finally:
            del os.environ["CLAUDECODE"]


if __name__ == "__main__":
    unittest.main(verbosity=1)
