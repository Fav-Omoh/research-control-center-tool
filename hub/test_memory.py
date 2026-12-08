#!/usr/bin/env python3
"""Tests for hub/memory.py on a throwaway lab folder (never hub/lab): python3 hub/test_memory.py"""
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
os.environ["RCC_SITE_ENV"] = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                         "site.example.env")   # the example lab (bouchet, expanse), not this one
import site_config  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_MARKS = ("CLAUDECODE", "RCC_LABMASTER", "RCC_FOCK_THREAD", "RCC_LIT_LIST", "RCC_TASK_DIR")


def fact(desc, **kw):
    return dict({"description": desc, "body": desc + " Longer text."}, **kw)


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.lab = tempfile.mkdtemp(prefix="rcc-memory-test-")
        os.makedirs(os.path.join(self.lab, "systems"))
        with open(os.path.join(self.lab, "STANDARDS.md"), "w") as f:
            f.write("# Standards\n\n## Cutoffs\n\nENCUT 520 eV.\n")
        with open(os.path.join(self.lab, "systems", "srtio3.md"), "w") as f:
            f.write("# srtio3\n\nk-mesh 8x8x8.\n")
        self.saved = {k: os.environ.pop(k) for k in AGENT_MARKS if k in os.environ}   # decisions run as the user here
        os.environ["RCC_LAB_DIR"] = self.lab
        os.environ["RCC_DRAFTS_DIR"] = os.path.join(self.lab, "drafts-pages")
        os.environ["RCC_RESULTS_DIR"] = os.path.join(self.lab, "results")
        sys.path.insert(0, HERE)
        import memory
        self.m = importlib.reload(memory)

    def tearDown(self):
        os.environ.update(self.saved)
        shutil.rmtree(self.lab)

    def cli(self, *args, agent=False):
        env = {k: v for k, v in os.environ.items() if k not in AGENT_MARKS}
        env.update(RCC_LAB_DIR=self.lab, RCC_DRAFTS_DIR=os.path.join(self.lab, "drafts-pages"),
                   RCC_RESULTS_DIR=os.path.join(self.lab, "results"))
        if agent:
            env["CLAUDECODE"] = "1"
        return subprocess.run([sys.executable, os.path.join(HERE, "memory.py")] + list(args),
                              capture_output=True, text=True, env=env)

    def file(self, *cards, dismissed=()):
        filed, problems = self.m.file_proposal({"night": "2026-12-03", "cards": list(cards), "dismissed": list(dismissed)})
        return filed, problems

    def add(self, desc, **kw):
        (cid,), _ = self.file({"kind": "add", "fact": fact(desc, **kw), "why": "test"})
        self.m.approve(cid)
        return self.m.slugify(desc) if "name" not in kw else kw["name"]

    # suggestions and filing

    def test_suggest_changes_nothing_but_the_inbox(self):
        sid = self.m.suggest("triage", "QE 7.5 on Expanse needs mpirun, not srun", "T032 died in MPI_Init", task="T032")
        self.assertEqual(sid, "S0001")
        self.assertEqual(self.m.all_facts(), [])
        item = self.m.load(self.m.SUGGESTIONS, {})["items"][0]
        self.assertEqual((item["by"], item["status"], item["task"]), ("triage", "new", "T032"))
        with self.assertRaises(self.m.MemoryError_):
            self.m.suggest("somebody", "x")

    def test_file_checks_each_card(self):
        filed, problems = self.file(
            {"kind": "add", "fact": fact("A per-call timeout below the stop point kills VASP"), "why": "T037", "suggestions": ["S0001"]},
            {"kind": "add", "fact": fact("No why given")},
            {"kind": "add", "fact": fact("Bad reader", **{"for": ["dog"]}), "why": "x"},
            {"kind": "archive", "name": "not-there", "why": "x"},
            {"kind": "standards", "file": "../site.env", "base": "new", "text": "x", "why": "x"})
        self.assertEqual(filed, ["C0001"])
        self.assertEqual(len(problems), 4)
        _, again = self.file({"kind": "add", "fact": fact("A per-call timeout below the stop point kills VASP"), "why": "T037"})
        self.assertIn("already waiting", again[0])

    def test_dismissed_suggestions(self):
        sid = self.m.suggest("fock", "Something already in the standards")
        self.file(dismissed=[{"id": sid, "why": "STANDARDS.md says it"}])
        item = self.m.load(self.m.SUGGESTIONS, {})["items"][0]
        self.assertEqual((item["status"], item["note"]), ("dismissed", "STANDARDS.md says it"))

    # approving and rejecting

    def test_approve_add_writes_fact_index_log(self):
        sid = self.m.suggest("labmaster", "timeouts")
        (cid,), _ = self.file({"kind": "add", "fact": fact("A per-call timeout below the stop point kills VASP", code="vasp",
                                                           **{"for": ["labmaster", "researchers"]}),
                               "why": "T037 lost its clean stop", "sources": ["T037 review"], "suggestions": [sid]})
        lid = self.m.approve(cid)
        f = self.m.read_fact("a-per-call-timeout-below-the-stop-point-kills-vasp")
        self.assertEqual((f["code"], f["for"], f["source"]), ("vasp", ["labmaster", "researchers"], "T037 review"))
        self.assertEqual(self.m.waiting(), [])
        self.assertIn("kills VASP", self.m.read_text(self.m.INDEX))
        self.assertEqual(self.m.read_log()[-1]["id"], lid)
        self.assertEqual(self.m.load(self.m.SUGGESTIONS, {})["items"][0]["status"], "approved")

    def test_approve_with_edit(self):
        (cid,), _ = self.file({"kind": "add", "fact": fact("Old wording"), "why": "x"})
        self.m.approve(cid, {"fact": {"description": f"{site_config.OWNER}'s wording", "name": "owners-wording"}})
        self.assertEqual(self.m.read_fact("owners-wording")["description"], f"{site_config.OWNER}'s wording")
        self.assertTrue(self.m.read_log()[-1]["edited"])

    def test_reject_is_never_filed_again(self):
        card = {"kind": "add", "fact": fact(f"Something {site_config.OWNER} disagrees with"), "why": "x"}
        (cid,), _ = self.file(card)
        self.m.reject(cid, "wrong")
        self.assertEqual(self.m.all_facts(), [])
        filed, problems = self.file(card)
        self.assertEqual(filed, [])
        self.assertIn("rejected", problems[0])

    def test_cards_never_expire(self):
        self.file({"kind": "add", "fact": fact(f"Waits for {site_config.OWNER}"), "why": "x"})
        self.file({"kind": "add", "fact": fact("Next night's card"), "why": "x"})
        self.assertEqual([c["id"] for c in self.m.waiting()], ["C0001", "C0002"])

    # kinds of change

    def test_merge_keeps_old_texts_in_archive(self):
        a = self.add("VASP statics ignore LSTOP")
        b = self.add("After LABORT a big static needs 20 minutes")
        (cid,), _ = self.file({"kind": "merge", "names": [a, b], "why": "same lesson",
                               "fact": fact("Statics stop only on LABORT; size their margin from it", name="statics-stop-on-labort")})
        self.m.approve(cid)
        self.assertEqual([f["name"] for f in self.m.all_facts()], ["statics-stop-on-labort"])
        self.assertEqual(sorted(f["name"] for f in self.m.all_facts(archived=True)), sorted([a, b]))

    def test_rewrite_keeps_name_and_created(self):
        n = self.add("First wording")
        created = self.m.read_fact(n)["created"]
        (cid,), _ = self.file({"kind": "rewrite", "name": n, "fact": {"description": "Better wording"}, "why": "clearer"})
        self.m.approve(cid)
        f = self.m.read_fact(n)
        self.assertEqual((f["description"], f["created"]), ("Better wording", created))

    def test_archive_restore_delete(self):
        n = self.add("Old lesson")
        (cid,), _ = self.file({"kind": "archive", "name": n, "why": "unread 45 days"})
        self.m.approve(cid)
        self.assertEqual(self.m.select("all"), [])
        self.assertNotIn("Old lesson", self.m.read_text(self.m.INDEX).split("archived.")[1])
        self.m.direct("restore", n)
        self.assertEqual(len(self.m.select("all")), 1)
        with self.assertRaises(self.m.MemoryError_):
            self.m.direct("delete", n)                    # only archived facts can be deleted
        self.m.direct("archive", n)
        self.m.direct("delete", n)
        self.assertIsNone(self.m.read_fact(n, True))

    def test_page_draft_propose_approve(self):
        std = os.path.join(self.lab, "STANDARDS.md")
        draft, origin = self.m.draft_page("STANDARDS.md")
        self.assertEqual(origin, "the page as it is")
        with open(draft, "a") as f:
            f.write("\n## Conventions (QE)\n\nInputs <calc>.in.\n")
        cid = self.m.propose_page("STANDARDS.md", "QE conventions from the notebook", f"{site_config.OWNER}'s choice (option 3)", "labmaster")
        self.assertFalse(os.path.exists(draft))                  # the draft became the card
        self.assertNotIn("Conventions (QE)", self.m.read_text(std))   # nothing changes before the user approves
        # a second change to the same page starts from the waiting one and replaces its card
        draft, origin = self.m.draft_page("STANDARDS.md")
        self.assertIn(cid, origin)
        with open(draft, "a") as f:
            f.write("Outputs <calc>.out.\n")
        cid2 = self.m.propose_page("STANDARDS.md", "QE conventions, both lines", "same", "labmaster")
        self.assertEqual([c["id"] for c in self.m.waiting()], [cid2])
        self.m.approve(cid2)
        text = self.m.read_text(std)
        self.assertIn("Inputs <calc>.in.", text)
        self.assertIn("Outputs <calc>.out.", text)
        self.assertEqual(self.m.read_log()[-1]["files"][0]["path"], "STANDARDS.md")

    def test_page_stale_and_new(self):
        draft, _ = self.m.draft_page("systems/srtio3.md")
        with open(draft, "w") as f:
            f.write("# srtio3\n\nk-mesh 10x10x10.\n")
        cid = self.m.propose_page("systems/srtio3.md", "k-mesh from T025", "converged", "labmaster")
        with open(os.path.join(self.lab, "systems", "srtio3.md"), "a") as f:   # the page changes before approval
            f.write("edited\n")
        with self.assertRaises(self.m.MemoryError_):
            self.m.approve(cid)
        self.assertEqual([c["id"] for c in self.m.waiting()], [cid])   # stays waiting, marked by the error
        new = os.path.join(self.m.DRAFTS, "systems", "zro2-si.md")
        self.m.write_text(new, "# zro2-si\n\nStatus: untested\n")
        cid = self.m.propose_page("systems/zro2-si.md", "new system", "first task on it", "labmaster")
        self.m.approve(cid)
        self.assertIn("untested", self.m.read_text(os.path.join(self.lab, "systems", "zro2-si.md")))
        with self.assertRaises(self.m.MemoryError_):
            self.m.draft_page("../site.env")

    def test_ingest_researchers_lessons_once(self):
        d = os.path.join(self.lab, "results", "T032-srtio3-qe-cross-cluster-expanse")
        os.makedirs(d)
        with open(os.path.join(d, "SUMMARY-triage.json"), "w") as f:
            json.dump({"title": "x", "lessons": ["QE 7.5 on Expanse needs mpirun, not srun",
                                                 {"lesson": "srun aborts in MPI_Init", "why": "job 55089548"}, 7]}, f)
        self.assertEqual(len(self.m.ingest()), 2)
        self.assertEqual(self.m.ingest(), [])                     # each lesson once
        items = self.m.load(self.m.SUGGESTIONS, {})["items"]
        self.assertEqual([(i["by"], i["task"]) for i in items], [("triage", "T032")] * 2)
        self.assertEqual(items[1]["why"], "job 55089548")
        d2 = os.path.join(self.lab, "results", "PRD001-batio3-qe-pbe-convergence")   # project-coded names too
        os.makedirs(d2)
        with open(os.path.join(d2, "SUMMARY-setup.json"), "w") as f:
            json.dump({"lessons": ["Ba in SSSP 1.3.0 is a Dojo NC file in both sets"]}, f)
        os.makedirs(os.path.join(self.lab, "results", "notes"))
        with open(os.path.join(self.lab, "results", "notes", "SUMMARY-setup.json"), "w") as f:
            json.dump({"lessons": ["not a task folder"]}, f)
        self.assertEqual(len(self.m.ingest()), 1)
        self.assertEqual(self.m.load(self.m.SUGGESTIONS, {})["items"][-1]["task"], "PRD001")

    def test_daily_cap(self):
        for i in range(self.m.DAILY_SUGGESTIONS):
            self.m.suggest("fock", "fact number {}".format(i))
        with self.assertRaises(self.m.MemoryError_):
            self.m.suggest("fock", "one too many")
        self.m.suggest("hartree", "another agent still can")

    def test_undo(self):
        n = self.add("To be undone")
        lid = self.m.read_log()[-1]["id"]
        self.m.undo(lid)
        self.assertIsNone(self.m.read_fact(n))
        n2 = self.add("Edited after")
        lid2 = self.m.read_log()[-1]["id"]
        with open(self.m.fact_path(n2), "a") as f:
            f.write("changed by hand\n")
        with self.assertRaises(self.m.MemoryError_):
            self.m.undo(lid2)

    def test_remember_applies_at_once(self):
        name, _ = self.m.remember("I prefer the cheaper rerun when results agree", f"{site_config.OWNER}, 2026-12-02", project="er-batio3")
        f = self.m.read_fact(name)
        self.assertEqual((f["project"], f["source"]), ("er-batio3", f"{site_config.OWNER} (Remember this)"))

    # who sees what

    def test_index_filters(self):
        self.add("Lab-wide for everyone")
        self.add("Only for Fock", **{"for": ["fock"]})
        self.add("Researchers on QE", code="qe", **{"for": ["researchers"]})
        self.add("Triage on Expanse", cluster="expanse", **{"for": ["triage"]})
        self.add("Project fact", project="er-batio3", **{"for": ["labmaster", "fock"]})
        names = lambda **kw: [f["description"] for f in self.m.select(**kw)]
        self.assertEqual(names(agent="hartree"), [])                  # Hartree reads only facts that name him
        self.add("Prefer review articles first", **{"for": ["hartree"]})
        self.assertEqual(names(agent="hartree"), ["Prefer review articles first"])
        self.m.direct("archive", "prefer-review-articles-first")
        self.assertEqual(sorted(names(agent="fock", project="er-batio3")), ["Lab-wide for everyone", "Only for Fock", "Project fact"])
        self.assertNotIn("Project fact", names(agent="fock"))
        self.assertEqual(sorted(names(agent="setup", code="vasp")), ["Lab-wide for everyone"])
        self.assertEqual(sorted(names(agent="triage", code="qe", cluster="expanse")),
                         ["Lab-wide for everyone", "Researchers on QE", "Triage on Expanse"])
        self.assertNotIn("Triage on Expanse", names(agent="triage", cluster="bouchet"))
        self.assertEqual(len(names(agent="researchers")), 3)          # the cluster copy keeps every role's facts
        self.assertEqual(len(names(agent="all", project="all")), 5)
        text = self.m.index_lines(self.m.select("labmaster", project="all"), True)
        self.assertIn("## Project er-batio3", text)
        self.assertNotIn("—", text)                               # no em dashes in what agents read

    def test_cluster_copy_and_station_filter(self):
        self.add("Lab-wide for everyone")
        fock = self.add("Only for Fock", **{"for": ["fock"]})
        self.add("Researchers on QE", code="qe", **{"for": ["researchers"]})
        self.add("Triage on Expanse", cluster="expanse", **{"for": ["triage"]})
        self.add("Er cells stay neutral", project="er-batio3", **{"for": ["researchers"]})
        copy = self.m.CLUSTER_COPY
        self.assertEqual(sorted(os.listdir(copy)), sorted(
            ["index.json", "lab-wide-for-everyone.md", "researchers-on-qe.md", "triage-on-expanse.md",
             "er-cells-stay-neutral.md"]))                              # Fock's fact stays on the Mac
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "cluster", "station"))
        import lab_memory
        names = lambda *a: [f["name"] for f in lab_memory.facts_for(*a, mem=copy)]
        self.assertEqual(names("triage", "qe", "expanse", ""), ["lab-wide-for-everyone", "researchers-on-qe", "triage-on-expanse"])
        self.assertEqual(names("setup", "vasp", "bouchet", "er-batio3"), ["er-cells-stay-neutral", "lab-wide-for-everyone"])
        text = lab_memory.section("analysis", "vasp", "bouchet", "", mem=copy)
        self.assertIn("- lab-wide-for-everyone: Lab-wide for everyone", text)
        self.assertNotIn("Fock", text)
        self.assertEqual(lab_memory.section("analysis", "vasp", "bouchet", "", mem=os.path.join(self.lab, "none")), "")
        self.m.direct("archive", "researchers-on-qe")                  # an archived fact leaves the copy
        self.assertNotIn("researchers-on-qe.md", os.listdir(copy))
        self.assertNotIn(fock + ".md", os.listdir(copy))

    def test_edit_facts_in_memory_and_archive(self):
        n = self.add("Edit me later", code="vasp")
        lid = self.m.edit_fact(n, {"description": f"Edited by {site_config.OWNER}", "for": ["fock"], "code": None})
        f = self.m.read_fact(n)
        self.assertEqual((f["description"], f["for"], f.get("code")), (f"Edited by {site_config.OWNER}", ["fock"], None))
        with self.assertRaises(self.m.MemoryError_):
            self.m.edit_fact(n, {"description": f"Edited by {site_config.OWNER}", "for": ["fock"]})   # nothing changed
        self.m.undo(lid)
        self.assertEqual(self.m.read_fact(n)["description"], "Edit me later")
        self.m.direct("archive", n)
        self.m.edit_fact(n, {"body": "Kept on the shelf."}, archived=True)
        self.assertEqual(self.m.read_fact(n, True)["body"], "Kept on the shelf.")
        self.assertEqual(self.m.window()["history"][0]["action"], "edit")

    def test_use_tracking_and_archive_question(self):
        n = self.add("Fock checks the thread's project page first", **{"for": ["fock", "triage"]})
        f = lambda: self.m.read_fact(n)
        self.assertFalse(self.m.usage(f())["stale"])                    # too new to ask about
        path = self.m.fact_path(n)
        with open(path) as fh:
            text = fh.read()
        self.m.write_text(path, text.replace("created: " + f()["created"], "created: 2026-01-01"))
        self.assertTrue(self.m.usage(f())["stale"])                     # old and never used
        self.assertEqual(self.m.mark_seen("fock"), [n])
        u = self.m.usage(f())
        self.assertEqual((u["stale"], u["seen"]["count"], u["seen"]["by"]), (False, 1, {"fock": 1}))
        data = self.m.load_reads()
        data[n]["seen"]["last"] = "2026-01-02T00:00:00"
        self.m.save_json(self.m.READS, data)
        self.assertTrue(self.m.usage(f())["stale"])                     # listed, but not in 60 days
        log = os.path.join(self.lab, "run.jsonl")
        with open(log, "w") as fh:
            fh.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Read", "input": {"file_path": "/x/hub/lab/memory/facts/{}.md".format(n)}},
                {"type": "tool_use", "name": "Bash", "input": {"command": "hub/rcc lab memory show " + n}},
                {"type": "tool_use", "name": "Read", "input": {"file_path": "/x/hub/lab/memory/facts/not-a-fact.md"}}]}}) + "\n")
        self.assertEqual(self.m.opened_from_log("labmaster", log), [n, n])
        u = self.m.usage(f())
        self.assertEqual((u["stale"], u["opened"]["count"], u["opened"]["by"]), (False, 2, "labmaster"))
        tsv = os.path.join(self.lab, "results", "T050-x", ".rcc", "memory.tsv")
        os.makedirs(os.path.dirname(tsv))
        with open(tsv, "w") as fh:
            fh.write("2026-12-03T10:00:00\tlisted\ttriage\t{0}\n2026-12-03T10:05:00\topened\ttriage\t{0}\nbad line\n".format(n))
        self.assertEqual(self.m.ingest_reads(), 2)
        self.assertEqual(self.m.ingest_reads(), 0)                      # each line counted once
        with open(tsv, "a") as fh:
            fh.write("2026-12-04T10:00:00\tlisted\tsetup\t{}\n".format(n))
        self.assertEqual(self.m.ingest_reads(), 1)
        self.assertEqual(self.m.usage(f())["seen"]["by"], {"fock": 1, "triage": 1, "setup": 1})
        data = self.m.load_reads()                                      # all of it long ago: asked again
        data[n]["seen"]["last"] = data[n]["opened"]["last"] = "2026-01-02T00:00:00"
        self.m.save_json(self.m.READS, data)
        self.assertTrue(self.m.window()["facts"][0]["use"]["stale"])
        self.m.keep_fact(n)
        self.assertFalse(self.m.usage(f())["stale"])
        self.assertEqual(self.m.window()["history"][0]["action"], "keep")

    def test_purge_rejected_keeps_only_a_fingerprint(self):
        card = {"kind": "add", "fact": fact(f"A lesson {site_config.OWNER} doesn't want"), "why": "test"}
        (cid,), _ = self.file(card)
        self.m.reject(cid, "not useful")
        (keep,), _ = self.file({"kind": "add", "fact": fact("Another one"), "why": "test"})
        self.m.reject(keep, "maybe later")
        self.assertEqual(len(self.m.window()["rejected"]), 2)
        first = next(e["id"] for e in self.m.read_log() if e.get("card", {}).get("id") == cid)
        self.assertEqual(self.m.purge_rejected([first]), 1)
        self.assertEqual([r["what"] for r in self.m.window()["rejected"]], ["Another one"])
        with open(self.m.LOG) as f:
            text = f.read()
        self.assertNotIn("doesn't want", text)
        self.assertNotIn("not useful", text)
        _, problems = self.file(card)                                  # still never proposed again
        self.assertIn("rejected this exact change", problems[0])
        self.assertEqual(self.m.purge_rejected(), 1)
        self.assertEqual(self.m.window()["rejected"], [])
        self.assertEqual(len(self.m.read_log()), 2)                    # log ids stay stable

    # the fence

    def test_agents_cannot_decide(self):
        (cid,), _ = self.file({"kind": "add", "fact": fact("Agent tries to approve this"), "why": "x"})
        for mark in AGENT_MARKS:
            os.environ[mark] = "1"
            with self.assertRaises(self.m.MemoryError_):
                self.m.approve(cid)
            with self.assertRaises(self.m.MemoryError_):
                self.m.remember("sneaky")
            with self.assertRaises(self.m.MemoryError_):
                self.m.purge_rejected()
            with self.assertRaises(self.m.MemoryError_):
                self.m.keep_fact("anything")
            with self.assertRaises(self.m.MemoryError_):
                self.m.edit_fact("anything", {"description": "sneaky"})
            del os.environ[mark]
        r = self.cli("approve", cid, agent=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"{site_config.OWNER}'s decision", r.stderr)
        self.assertEqual(self.m.all_facts(), [])
        r = self.cli("suggest", "--by", "labmaster", "Agents may suggest", "why", agent=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        for mark in ("RCC_LABMASTER", "RCC_FOCK_THREAD", "RCC_LIT_LIST", "RCC_TASK_DIR", "RCC_NIGHTLY"):
            os.environ.update({"CLAUDECODE": "1", mark: "1"})
            with self.assertRaises(self.m.MemoryError_):          # filing cards: the hub's and the builder's, no lab agent's
                self.m.file_proposal({"cards": [{"kind": "add", "fact": fact("Filed by an agent"), "why": "x"}]})
            del os.environ[mark]
        (cid,), _ = self.m.file_proposal({"cards": [{"kind": "add", "fact": fact("Filed by the builder"), "why": "x"}]})
        self.assertEqual(self.m.waiting()[-1]["by"], "builder")      # Claude Code with no lab agent's mark
        with self.assertRaises(self.m.MemoryError_):
            self.m.approve(cid)                                      # ... which still can't decide
        del os.environ["CLAUDECODE"]

    def test_cli_read_commands(self):
        n = self.add("Shown in full", code="vasp")
        self.assertIn(n, self.cli("index", "--for", "labmaster", "--tags").stdout)
        self.assertIn("VASP", self.cli("list").stdout)
        self.assertIn("Longer text", self.cli("show", n).stdout)
        self.assertNotEqual(self.cli("show", "missing").returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
