#!/usr/bin/env python3
"""The nightly memory run (docs/lab-memory-design.md, How it grows): about 3 am while the app is open, otherwise at
the next launch (the hub checks every 10 s). Plain code lists the project page edits since the last run and builds
a digest of what's new; one Opus run with read-only tools (hub/lab/nightly/: role and settings) turns it into a
proposal; the hub checks each card and files it for the user. Nothing changes until the user approves a card in the Memory
window. Nights with nothing new skip the model. The first run also proposes the seed: NOTEBOOK.md's lab-wide facts
and preferences as facts, and the user's VASP and QE conventions as sections of STANDARDS.md.

  python3 hub/nightly.py due            exit 0 when a run is due (the last one started before the latest 3 am)
  python3 hub/nightly.py digest         print tonight's digest (what the model would read)
  python3 hub/nightly.py run [--force]  run now; the hub starts this (refused in an agent's run)

State: hub/lab/memory/nightly.json. Logs: hub/lab/memory/runs/. RCC_CLAUDE swaps in a stub for tests.
"""
import argparse
import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memory  # noqa: E402
import taskid as memory_taskid  # noqa: E402
import site_config  # noqa: E402

HERE = memory.HERE
LAB = memory.LAB
HOUR = int(os.environ.get("RCC_NIGHTLY_HOUR") or 3)
ROLE_DIR = os.path.join(HERE, "hub", "lab", "nightly")         # the run's role and settings (tool code, not lab data)
RUNS = os.path.join(memory.MEM, "runs")
CLAUDE = os.environ.get("RCC_CLAUDE") or "claude"
MODEL = "claude-opus-5-5"
SEED_SECTIONS = ("Preferences", "Lab-wide facts")             # NOTEBOOK.md sections the seed turns into facts
CONVENTIONS = f"{site_config.OWNER}'s conventions"                            # ... and the ones that become STANDARDS.md sections
FIRST_LOOKBACK = 7                                            # days of desk choices the first run looks at


def now_stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def latest_slot(now=None):
    now = now or datetime.datetime.now()
    slot = now.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    return slot if now >= slot else slot - datetime.timedelta(days=1)


def due(now=None):
    last = memory.nightly_state().get("last")
    return not last or last < latest_slot(now).strftime("%Y-%m-%dT%H:%M:%S")


def save_state(**changes):
    with memory.locked():
        state = memory.nightly_state()
        state.update(changes)
        memory.save_json(memory.NIGHTLY, state)
    return state


# ---------- the digest (plain code) ----------

def sections(text):
    """{title: body} for a markdown file's "## " sections."""
    out, title, lines = {}, None, []
    for line in (text or "").splitlines():
        if line.startswith("## "):
            if title:
                out[title] = "\n".join(lines).strip()
            title, lines = line[3:].strip(), []
        elif title:
            lines.append(line)
    if title:
        out[title] = "\n".join(lines).strip()
    return out


def seed_material():
    notebook = sections(memory.read_text(os.path.join(LAB, "NOTEBOOK.md")))
    return {t: b for t, b in notebook.items() if t in SEED_SECTIONS or t.startswith(CONVENTIONS)}


def desk_choices(since):
    floor = since or (datetime.datetime.now() - datetime.timedelta(days=FIRST_LOOKBACK)).strftime("%Y-%m-%dT%H:%M:%S")
    out = []
    for line in (memory.read_text(os.path.join(LAB, "decisions.jsonl")) or "").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("time", "") > floor:
            out.append(d)
    return out


def closed_items(since, facts):
    """Open items closed since the last run that a fact names ("until I086 is fixed"): [(item, [fact names])]."""
    floor = since or (datetime.datetime.now() - datetime.timedelta(days=FIRST_LOOKBACK)).strftime("%Y-%m-%dT%H:%M:%S")
    data = memory.load(os.path.join(LAB, "open-items.json"), {"items": []})
    items = data.get("items", []) if isinstance(data, dict) else data
    out = []
    for i in items:
        if i.get("status") != "done" or (i.get("closed") or "") <= floor:
            continue
        cite = re.compile(r"\b{}\b".format(re.escape(i.get("id", "?"))))
        names = [f["name"] for f in facts if cite.search(f["description"] + " " + f["body"])]
        if names:
            out.append((i, names))
    return out


def digest(state=None):
    state = memory.nightly_state() if state is None else state
    since = state.get("last") or ""
    decided = [e for e in memory.read_log() if e["at"] > since and not e.get("purged")]
    return {
        "night": time.strftime("%Y-%m-%d"),
        "since": since,
        "facts": memory.all_facts(),
        "archive": memory.all_facts(archived=True),
        "waiting": memory.waiting(),
        "suggestions": [s for s in memory.load(memory.SUGGESTIONS, {"items": []})["items"] if s["status"] == "new"],
        "choices": desk_choices(since),
        "closed": closed_items(since, memory.all_facts()),
        "decided": decided,
        "seed": seed_material() if not state.get("seeded") else {},
        "standards": [t for t in sections(memory.read_text(os.path.join(LAB, "STANDARDS.md")))],
    }


def has_news(d):
    return bool(d["suggestions"] or d["choices"] or d["seed"] or d.get("closed"))


def what(card):
    return (card.get("fact") or {}).get("description") or card.get("summary") or card.get("name") or \
        ", ".join(card.get("names") or [])


def render(d):
    out = ["Night: {}. Last run: {}.".format(d["night"], d["since"] or "never (this is the first)"), ""]
    out += ["## Facts in memory ({}; each is hub/lab/memory/facts/<name>.md)".format(len(d["facts"])), "",
            memory.index_lines(d["facts"], with_tags=True).strip() or "None yet.", ""]
    out += ["## Archived facts ({}; hub/lab/memory/archive/<name>.md)".format(len(d["archive"])), ""]
    out += ["- {}: {}".format(f["name"], f["description"]) for f in d["archive"]] or ["None."]
    out += ["", f"## Changes already waiting for {site_config.OWNER}", ""]
    out += ["- {} {}: {}".format(c["id"], c["kind"], what(c)) for c in d["waiting"]] or ["None."]
    out += ["", "## New suggestions ({})".format(len(d["suggestions"])), ""]
    for s in d["suggestions"]:
        where = ", ".join(x for x in ("by " + s["by"], s.get("task") and "task " + s["task"],
                                      s.get("project") and "project " + s["project"],
                                      s.get("thread") and "Fock's thread " + s["thread"],
                                      s.get("list") and "reading list " + s["list"]) if x)
        out.append("- {} ({}, {}): {}{}".format(s["id"], s["at"][:10], where, s["fact"],
                                               " Why: " + s["why"] if s.get("why") else ""))
    if not d["suggestions"]:
        out.append("None.")
    out += ["", f"## {site_config.OWNER}'s choices on desk cards since the last run", ""]
    out += ["- {} {}: {} -> {}".format(c.get("time", "")[:16].replace("T", " "), memory_taskid.short(c.get("task")),
                                       c.get("question", ""), c.get("choice", "")) for c in d["choices"]] or ["None."]
    out += ["", "## Open items closed since the last run that facts name", ""]
    for i, names in d.get("closed") or []:
        out.append("- {} (closed {}): {} Closing note: {} Named by: {}".format(
            i["id"], (i.get("closed") or "")[:10], " ".join(str(i.get("text") or "").split())[:300],
            " ".join(str(i.get("note") or "none").split())[:300], ", ".join(names)))
    if not d.get("closed"):
        out.append("None.")
    out += ["", f"## {site_config.OWNER}'s memory decisions since the last run", ""]
    for e in d["decided"]:
        card = e.get("card") or {}
        line = "- {} {}{}: {}".format(e["action"], card.get("id", ""), " (edited)" if e.get("edited") else "",
                                      what(card) or ", ".join(f["path"] for f in e.get("files", [])))
        out.append(line + (". Note: " + e["note"] if e.get("note") else ""))
    if not d["decided"]:
        out.append("None.")
    if d["seed"]:
        out += ["", "## Seed: the lab notebook (hub/lab/NOTEBOOK.md)", "",
                "The memory starts from these sections. Propose them as described under The seed in your role."]
        for title, body in d["seed"].items():
            out += ["", "### " + title, "", body]
        out += ["", "## STANDARDS.md's sections (read hub/lab/STANDARDS.md before proposing a convention)", ""]
        out += ["- " + t for t in d["standards"]]
    out += ["", "Write tonight's proposal as one JSON object (your role, Output)."]
    return "\n".join(out) + "\n"


# ---------- the model's proposal ----------

def parse(text):
    """The JSON object in the model's final message."""
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict) or not isinstance(data.get("cards", []), list):
        raise ValueError("the reply isn't a proposal (no cards list)")
    return data


def ask_model(d, log):
    """One headless Opus run over the digest; returns (final text, result event)."""
    prompt = os.path.join(RUNS, ".system-prompt.md")
    with open(prompt, "w") as f:
        for part in (os.path.join(ROLE_DIR, "ROLE.md"), os.path.join(HERE, "cluster", "config", "roles", "writing.md")):
            f.write(site_config.render(memory.read_text(part) or ""))   # {{OWNER}} and friends: site.env
            f.write("\n")
    env = dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", RCC_NIGHTLY="1")
    args = [CLAUDE, "-p", render(d), "--model", MODEL, "--effort", "high",
            "--settings", site_config.settings_file(os.path.join(ROLE_DIR, "settings.json"), os.path.join(RUNS, ".settings.json")),
            "--system-prompt-file", prompt,
            "--tools", "Read,Glob,Grep", "--strict-mcp-config", "--disable-slash-commands", "--max-turns", "30",
            "--output-format", "stream-json", "--verbose"]
    with open(log, "w") as out:
        subprocess.run(args, cwd=HERE, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                       timeout=3600)
    result = {}
    for line in (memory.read_text(log) or "").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "result":
            result = e
    return result.get("result") or "", result


# ---------- one run ----------

@contextlib.contextmanager
def one_at_a_time():
    os.makedirs(RUNS, exist_ok=True)
    with open(os.path.join(RUNS, ".lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise memory.MemoryError_("a nightly run is going already")
        yield


def run(force=False):
    memory.hub_only("The nightly memory run")
    if not force and not due():
        return memory.nightly_state()
    with one_at_a_time():
        started, night = now_stamp(), time.strftime("%Y-%m-%d")
        previous = memory.nightly_state()
        d = digest(previous)
        save_state(last=started, night=night, status="running", started=started)
        pages = memory.scan_pages(night)
        base = dict(night=night, pages=pages, filed=[], problems=[], summary="", skipped=[], finished=None, turns=None, log=None)
        if not has_news(d):
            return save_state(**dict(base, status="nothing new", finished=now_stamp()))
        log = os.path.join(RUNS, started.replace(":", "") + ".jsonl")
        try:
            text, result = ask_model(d, log)
            proposal = parse(text)
        except Exception as exc:
            return save_state(**dict(base, status="failed: {}".format(exc)[:300], log=os.path.relpath(log, HERE),
                                     finished=now_stamp()))
        cards = proposal.get("cards") or []
        if d["seed"]:
            for c in cards:
                if c.get("seed") is not True and c.get("kind") in ("add", "standards"):
                    c["seed"] = True
        filed, problems = memory.file_proposal({"night": night, "cards": cards, "dismissed": proposal.get("dismissed")})
        changes = dict(base, status="filed {} card(s)".format(len(filed)), filed=filed, problems=problems,
                       summary=str(proposal.get("summary") or "")[:600],
                       skipped=[str(x)[:300] for x in proposal.get("skipped") or []][:80],
                       log=os.path.relpath(log, HERE), turns=result.get("num_turns"), finished=now_stamp())
        if d["seed"]:
            changes["seeded"] = night
        return save_state(**changes)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("due")
    sub.add_parser("digest")
    sub.add_parser("run").add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.cmd == "due":
        sys.exit(0 if due() else 1)
    if a.cmd == "digest":
        sys.stdout.write(render(digest()))
        return
    try:
        state = run(a.force)
    except memory.MemoryError_ as exc:
        sys.exit("nightly: {}".format(exc))
    print("{}: {}".format(state.get("night"), state.get("status")))


if __name__ == "__main__":
    main()
