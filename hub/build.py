#!/usr/bin/env python3
"""The builder (2026-12-03): a hub-fix open item, sent with one click, becomes one Claude Code run on a separate
copy of the code (a git worktree on its own branch, hub/builds/<item>/). The hub commits the run's work on that
branch, runs the test suite there, and the item shows the change for the user to review: Merge applies the commit to
main and marks the item done; Discard throws it away. Nothing reaches the running hub, the clusters or GitHub before
Merge. One build at a time. Role and permissions: hub/lab/builder/.
Retired 2026-12-07: Send to builder starts a builder chat (hub/builder.py). Merge and Discard stay for a change
this builder left ready.

  python3 hub/build.py run <item>        the hub starts this (in the background)
  python3 hub/build.py diff <item>       the change, as a unified diff
  The user only (the office's buttons; refused in any agent's run):
  python3 hub/build.py merge <item> | discard <item>

State: hub/lab/builds.json (one entry per item: running, ready, no change, failed, merged, discarded).
"""
import contextlib
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
import memory  # noqa: E402
import site_config  # noqa: E402

HERE = board.HERE
LAB = board.LAB
STATE = os.path.join(LAB, "builds.json")
BUILDS = os.path.join(HERE, "hub", "builds")                   # the worktrees, logs and prompts (gitignored)
ROLE_DIR = os.path.join(HERE, "hub", "lab", "builder")
CLAUDE = os.environ.get("RCC_CLAUDE") or "claude"
MODEL = "claude-opus-5-5"
# Where the test scripts live, as (folder to run in, pattern there). tests() finds every one, so a new test file is
# run after each build and the builder may run it, with no list to update (2026-12-07: five hub test files,
# test_decide.py among them, were in neither list, and the builder couldn't run test_outlines.py).
TEST_GLOBS = [("", "hub/test_*.py"), ("", "hub/lab/test_*.py"), ("cluster", "hooks/test_*.py"),
              ("cluster", "station/test_*.py")]
TRAILER = "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"


class BuildError(Exception):
    pass


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def git(*args, cwd=HERE, check=True):
    p = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)
    if check and p.returncode:
        raise BuildError("git {} failed: {}".format(" ".join(args[:2]), (p.stderr or p.stdout).strip()[-400:]))
    return p.stdout


def load():
    return board.load(STATE, {})


def save(update):
    with board.editing(STATE, {}) as data:
        data.update(update)


def entry(item):
    return load().get(item) or {}


def find_item(item):
    for i in board.visible_items() + board.load(os.path.join(LAB, "open-items.json"), {"items": []}).get("items", []):
        if i.get("id") == item:
            return i
    raise BuildError("no open item {}".format(item))


@contextlib.contextmanager
def one_at_a_time():
    os.makedirs(BUILDS, exist_ok=True)
    with open(os.path.join(BUILDS, ".lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise BuildError("the builder is busy with another fix; send this one when it's done")
        yield


def remove_worktree(e):
    wt = os.path.join(HERE, e.get("worktree") or "")
    if e.get("worktree") and os.path.isdir(wt):
        git("worktree", "remove", "--force", wt, check=False)
    git("worktree", "prune", check=False)
    if e.get("branch"):
        git("branch", "-D", e["branch"], check=False)


def after_note(summary):
    m = re.search(r"^## After merging\s*\n(.+?)(?:\n## |\Z)", summary or "", re.S | re.M)
    return " ".join(m.group(1).split()) if m else ""


def tests(root):
    """Every test script under root, as (folder to run in, script path from there)."""
    out = []
    for sub, pattern in TEST_GLOBS:
        base = os.path.join(root, sub)
        out += [(sub, os.path.relpath(path, base)) for path in sorted(glob.glob(os.path.join(base, pattern)))]
    return out


def run_settings(wt, path):
    """The builder's settings for this run: hub/lab/builder/settings.json, plus an exact allow rule for each test
    script in the worktree (python3 <script>, from the worktree's top). Written to path."""
    role = os.path.join(ROLE_DIR, "settings.json")
    s = site_config.settings(role) if os.path.isfile(role) else {}            # {{PRIVATE_DIR}} rules: site.env
    allow = s.setdefault("permissions", {}).setdefault("allow", [])
    for sub, script in tests(wt):
        rule = "Bash(python3 {})".format(os.path.join(sub, script))
        if rule not in allow:
            allow.append(rule)
    with open(path, "w") as f:
        json.dump(s, f, indent=2)
    return path


def run_tests(wt):
    out = []
    env = dict(os.environ, TMPDIR=os.path.join(BUILDS, ".tmp"))
    os.makedirs(env["TMPDIR"], exist_ok=True)
    for sub, script in tests(wt):
        cwd = os.path.join(wt, sub)
        if not os.path.isfile(os.path.join(cwd, script)):
            continue
        p = subprocess.run(["python3", script], cwd=cwd, capture_output=True, text=True, env=env, timeout=600)
        tail = ((p.stdout or "") + (p.stderr or "")).strip().splitlines()[-1:] or [""]
        out.append({"test": os.path.join(sub, script), "ok": p.returncode == 0, "tail": tail[0][-200:]})
    bad = []
    for d in ("ui",):
        for f in sorted(os.listdir(os.path.join(wt, d))):
            if f.endswith(".js"):
                if subprocess.run(["node", "--check", os.path.join(wt, d, f)], capture_output=True).returncode:
                    bad.append(f)
    out.append({"test": "node --check ui/*.js", "ok": not bad, "tail": ", ".join(bad) or "all parse"})
    return out


def run(item):
    """One builder run for one hub-fix item."""
    memory.hub_only("Starting the builder")
    i = find_item(item)
    if i.get("kind") != "hub" or i.get("status") not in ("open", "sent"):
        raise BuildError("{} isn't an open hub fix".format(item))
    with one_at_a_time():
        old = entry(item)
        if old.get("status") in ("ready", "running"):
            remove_worktree(old)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        branch, wt = "build/{}-{}".format(item, stamp), os.path.join(BUILDS, item)
        base = git("rev-parse", "HEAD").strip()
        git("worktree", "add", "-q", "-b", branch, wt, base)
        log = os.path.join(BUILDS, "{}-{}.jsonl".format(item, stamp))
        save({item: {"status": "running", "branch": branch, "worktree": os.path.relpath(wt, HERE), "base": base,
                     "started": now(), "log": os.path.relpath(log, HERE)}})
        prompt = os.path.join(BUILDS, "{}.prompt.md".format(item))
        with open(prompt, "w") as f:
            for part in (os.path.join(ROLE_DIR, "ROLE.md"), os.path.join(HERE, "cluster", "config", "roles", "writing.md")):
                f.write(site_config.render(memory.read_text(part) or ""))   # {{OWNER}} and friends, from site.env
                f.write("\n")
        ask = "Hub fix {} (filed {} by {}{}):\n\n{}\n\nFix it as your role says, then write BUILD.md.".format(
            item, (i.get("created") or "")[:10], i.get("by") or "the lab master",
            ", about task " + i["task"] if i.get("task") else "", i.get("text") or "")
        env = dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", RCC_BUILD=item)
        result = {}
        try:
            with open(log, "w") as out:
                settings = run_settings(wt, os.path.join(BUILDS, "{}.settings.json".format(item)))
                subprocess.run([CLAUDE, "-p", ask, "--model", MODEL, "--effort", "high",
                                "--settings", settings, "--append-system-prompt-file", prompt,
                                "--tools", "Read,Glob,Grep,Edit,Write,Bash", "--strict-mcp-config", "--disable-slash-commands",
                                "--max-turns", "60", "--output-format", "stream-json", "--verbose"],
                               cwd=wt, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, timeout=3600)
            for line in (memory.read_text(log) or "").splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "result":
                    result = e
        except Exception as exc:
            save({item: dict(entry(item), status="failed", why="the run didn't finish: {}".format(exc)[:300], finished=now())})
            return entry(item)
        summary = memory.read_text(os.path.join(wt, "BUILD.md")) or ""
        if os.path.exists(os.path.join(wt, "BUILD.md")):
            os.remove(os.path.join(wt, "BUILD.md"))
        git("add", "-A", cwd=wt)
        changed = [l for l in git("diff", "--cached", "--name-only", cwd=wt).splitlines() if l]
        base_info = dict(entry(item), summary=summary[:6000], after=after_note(summary), turns=result.get("num_turns"),
                         finished=now())
        if not changed:
            save({item: dict(base_info, status="no change",
                             why=(summary.splitlines() or ["the builder changed nothing"])[0].lstrip("# ")[:300])})
            remove_worktree(entry(item))
            return entry(item)
        title = (summary.splitlines() or ["Fix " + item])[0].lstrip("# ").strip() or "Fix " + item
        git("-c", "user.name=Research Control Center builder", "commit", "-q", "-m",
            "Builder: {} {}{}".format(item, title, TRAILER), cwd=wt)
        commit = git("rev-parse", "HEAD", cwd=wt).strip()
        stat = git("diff", "--stat", base, commit, cwd=wt).strip().splitlines()
        save({item: dict(base_info, status="ready", commit=commit, files=changed, stat=stat[-1] if stat else "",
                         tests=run_tests(wt), title=title)})
        return entry(item)


def diff(item):
    e = entry(item)
    if not e.get("commit"):
        raise BuildError("no change from the builder for {}".format(item))
    return git("diff", e["base"], e["commit"])[:300000]


def merge(item):
    """The user merges the builder's change: its commit goes onto main, and the item is done."""
    memory.owner_only("Merging a builder's change", "Open items in the office")
    e = entry(item)
    if e.get("status") != "ready":
        raise BuildError("no change ready for {}".format(item))
    p = subprocess.run(["git", "cherry-pick", e["commit"]], cwd=HERE, capture_output=True, text=True)
    if p.returncode:
        git("cherry-pick", "--abort", check=False)
        raise BuildError("the change doesn't apply to the code as it is now ({}). Discard it and send the fix again."
                         .format((p.stderr or p.stdout).strip().splitlines()[-1][:200] if (p.stderr or p.stdout).strip() else "conflict"))
    merged = git("rev-parse", "--short", "HEAD").strip()
    board.set_item(item, "done", "built by the builder and merged by {owner} ({})".format(merged, owner=site_config.OWNER))
    remove_worktree(e)
    save({item: dict(e, status="merged", merged=merged, decided=now())})
    return merged, e.get("after") or ""


def discard(item):
    memory.owner_only("Discarding a builder's change", "Open items in the office")
    e = entry(item)
    if e.get("status") not in ("ready", "no change", "failed"):
        raise BuildError("nothing to discard for {}".format(item))
    remove_worktree(e)
    save({item: dict(e, status="discarded", decided=now())})


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("run", "diff", "merge", "discard"):
        sys.exit(__doc__.strip())
    cmd, item = sys.argv[1], sys.argv[2]
    try:
        if cmd == "run":
            print(item, run(item).get("status"))
        elif cmd == "diff":
            sys.stdout.write(diff(item))
        elif cmd == "merge":
            merged, after = merge(item)
            print("Merged as {}. {}".format(merged, after))
        else:
            discard(item)
            print("Discarded.")
    except (BuildError, memory.MemoryError_) as exc:
        sys.exit("build: {}".format(exc))


if __name__ == "__main__":
    main()
