#!/usr/bin/env python3
"""Publish the tool (code, agent instructions, docs, the office's 3D models and sounds) to its public GitHub repo,
so other labs can run their own; this lab's knowledge, accounts and names stay here.

    python3 hub/tool_backup.py --dry-run    list what would leave this Mac
    python3 hub/tool_backup.py              copy it to the tool repo, commit, and push

Only committed files leave (this project's git HEAD, never uncommitted edits), and only tool paths:
the app, hub code, the office UI, the cluster kit and the agents' roles, settings and guards. Everything
else stays: standards, notebook, system pages, projects, questions, threads, history, decks, results,
reading lists, drafts, the library, the owner's board, the lab notes the roles include (hub/lab/notes/), the
roadmap and guide (full of the lab's own work), and the lab's owner, accounts and places (site.env,
cluster/config/clusters/<c>.env and .md; the <c>.example.* templates go). A new file in a tool folder goes along; a new
file in the lab's folders doesn't.

assets/ isn't in git (third-party, large): the kits the office loads (ui/office.js KIT and SOUND), their
licenses, the music credits and MUSIC_SAMPLES are copied from disk. All CC0 or public domain.

The setup guide (setup/GUIDE.md, with its scripts) is for any AI coding agent or a person; AGENTS.md points agents to
it. Its Claude Code skill, a short pointer (setup/rcc-setup/), is published as .claude/skills/rcc-setup/, where Claude
Code finds it in a fresh clone. Here it stays out of .claude/, so the lab's own agents (all run from this folder)
don't see it.

Nothing leaves that holds a key or token, one of site.env's RCC_PRIVATE strings, the owner's name (RCC_OWNER)
or this Mac's home folder: the run stops and names the files instead.

The tool repo is a separate folder (RCC_TOOL_REPO, default ~/research-control-center-tool), so the
lab's history is never in a repo that has a remote. Its remote is set once:
    gh repo create research-control-center-tool --public --source ~/research-control-center-tool --remote origin
Commit there under a GitHub noreply address (git -C ~/research-control-center-tool config user.email ...).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

import site_config

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.environ.get("RCC_TOOL_REPO") or os.path.expanduser("~/research-control-center-tool")

TOOL_DIRS = ("app/", "ui/", "cluster/", "setup/", "hpc-dft/", "opus/", ".claude/skills/rcc-setup/")
SKILL = ("setup/rcc-setup", ".claude/skills/rcc-setup")         # where the setup skill lives here, and where it's published
TOOL_FILES = {".gitignore", "LICENSE", "README.md", "ARCHITECTURE.md", "BOUNDARIES.md", "AGENTS.md", "site.example.env",
              "hub/lab/builder/ROLE.md", "hub/lab/builder/settings.json", "hub/lab/builder/CHAT.md",
              "hub/lab/builder/chat-settings.json",
              "hub/lab/ROLE.md", "hub/lab/settings.json", "hub/lab/guard.py", "hub/lab/test_guard.py",
              "hub/lab/fock/ROLE.md", "hub/lab/fock/settings.json", "hub/lab/fock/guard.py",
              "hub/literature/ROLE.md", "hub/literature/settings.json", "hub/literature/guard.py",
              "hub/lab/nightly/ROLE.md", "hub/lab/nightly/settings.json", "hub/lab/notes/README.md"}
NEVER = re.compile(r"^(results/|cluster/tasks/|hub/drafts/|hub/library/|site\.env$)|"
                   r"^cluster/config/clusters/(?!cluster\.example\.)|board\.json$|\.pdf$|^ui/local\.js$|^setup/rcc-setup/evals/")
MUSIC_SAMPLES = ("holizna-tokyo-sunset.m4a", "bach-goldberg-aria.mp3")   # two tracks to start with (CREDITS.md: the rest)
ASSET_DOCS = ("assets/music/CREDITS.md", "assets/sfx/CREDITS.md")
BINARY = (".glb", ".gltf", ".bin", ".png", ".jpg", ".mp3", ".m4a", ".wav", ".ogg")

PRIVATE = [t for t in site_config.SITE.get("RCC_PRIVATE", "").split("|") if t and not t.startswith("your-")]
if site_config.SITE.get("RCC_OWNER") and site_config.OWNER not in ("Your Name", "PI"):
    PRIVATE.append(site_config.OWNER)                    # the owner's name: the shared tool says "the user" or {{OWNER}}
PRIVATE.append(os.path.expanduser("~"))                  # /Users/<you>
PERSONAL = re.compile("|".join(re.escape(t) for t in PRIVATE), re.I)
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-ant-[A-Za-z0-9_-]{20}|gh[pousr]_[A-Za-z0-9]{30}|"
                    r"github_pat_[A-Za-z0-9_]{30}|AKIA[0-9A-Z]{16}")


def git(*args, cwd=HERE):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout


def is_tool(path):
    if NEVER.search(path):
        return False
    if path in TOOL_FILES or path.startswith(TOOL_DIRS):
        return True
    return path.startswith("hub/") and path.count("/") == 1          # hub's own scripts, not its data folders


def tool_files():
    return [p for p in git("ls-tree", "-r", "--name-only", "HEAD").splitlines() if is_tool(p)]


def asset_files():
    """assets/ files to publish, from disk: the kits ui/office.js loads with their licenses, the sounds, the credits
    and the sample tracks."""
    office = open(os.path.join(HERE, "ui", "office.js")).read()
    kits = re.search(r"const KIT = \{(.*?)\};", office, re.S).group(1)
    folders = re.findall(r'"/(assets/[^"]+?)/?"', kits) + re.findall(r'const SOUND = "/(assets/[^"]+?)/?"', office)
    out = []
    for folder in folders:
        root = os.path.join(HERE, folder)
        for dirpath, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            out += [os.path.relpath(os.path.join(dirpath, n), HERE) for n in names if not n.startswith(".")]
        kit = folder.split("/Models/")[0]
        if kit != folder and os.path.isfile(os.path.join(HERE, kit, "License.txt")):
            out.append(kit + "/License.txt")
    out += [d for d in ASSET_DOCS if os.path.isfile(os.path.join(HERE, d))]
    out += ["assets/music/" + n for n in MUSIC_SAMPLES if os.path.isfile(os.path.join(HERE, "assets", "music", n))]
    return sorted(set(out))


def export(files, assets):
    """The committed tool files and the assets, checked for secrets and this lab's names, in a temporary folder."""
    tmp = tempfile.mkdtemp(prefix="rcc-tool-")
    archive = os.path.join(tmp, "tool.tar")
    with open(archive, "wb") as f:
        subprocess.run(["git", "archive", "--format=tar", "HEAD", "--"] + files, cwd=HERE, check=True, stdout=f)
    out = os.path.join(tmp, "tree")
    with tarfile.open(archive) as t:
        t.extractall(out)
    if os.path.isdir(os.path.join(out, SKILL[0])) and not os.path.exists(os.path.join(out, SKILL[1])):
        os.makedirs(os.path.dirname(os.path.join(out, SKILL[1])), exist_ok=True)
        shutil.move(os.path.join(out, SKILL[0]), os.path.join(out, SKILL[1]))
    for a in assets:
        os.makedirs(os.path.dirname(os.path.join(out, a)), exist_ok=True)
        shutil.copy2(os.path.join(HERE, a), os.path.join(out, a))
    found = []
    for root, _, names in os.walk(out):
        for n in names:
            path = os.path.join(root, n)
            with open(path, "rb") as f:
                data = f.read()
            if n.lower().endswith(BINARY) or b"\0" in data[:8192]:
                continue                                         # models, textures and audio: from the allowlisted kits
            text = data.decode("utf-8", "replace")
            if SECRET.search(text) or PERSONAL.search(text):
                found.append(os.path.relpath(path, out))
    if found:
        shutil.rmtree(tmp)
        sys.exit("Not published: these hold a key, a token, the owner's name or the lab's accounts (move them to "
                 "site.env, or write {{OWNER}} / \"the user\"): " + ", ".join(sorted(found)))
    return tmp, out


def sync(src, dest):
    """Make dest's files exactly src's (its .git untouched)."""
    for root, dirs, names in os.walk(dest, topdown=True):
        dirs[:] = [d for d in dirs if not (root == dest and d == ".git")]
        for n in names:
            rel = os.path.relpath(os.path.join(root, n), dest)
            if not os.path.exists(os.path.join(src, rel)):
                os.remove(os.path.join(root, n))
    for root, _, names in os.walk(src):
        for n in names:
            rel = os.path.relpath(os.path.join(root, n), src)
            os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
            shutil.copy2(os.path.join(root, n), os.path.join(dest, rel))
    for root, dirs, _ in os.walk(dest, topdown=False):                 # folders left empty
        if ".git" not in root.split(os.sep) and root != dest and not os.listdir(root):
            os.rmdir(root)


def main():
    ap = argparse.ArgumentParser(prog="hub/tool_backup.py", description="Back up the tool, not the lab, to GitHub.")
    ap.add_argument("--dry-run", action="store_true", help="list what would leave this Mac, change nothing")
    args = ap.parse_args()
    files, assets = tool_files(), asset_files()
    if args.dry_run:
        print("\n".join(files + assets))
        print("{} files and {} assets would be published from {} ({}).".format(
            len(files), len(assets), git("rev-parse", "--short", "HEAD").strip(), DEST))
        return
    tmp, tree = export(files, assets)
    try:
        if not os.path.isdir(os.path.join(DEST, ".git")):
            os.makedirs(DEST, exist_ok=True)
            git("init", "-q", "-b", "main", cwd=DEST)
        sync(tree, DEST)
    finally:
        shutil.rmtree(tmp)
    git("add", "-A", cwd=DEST)
    if os.path.isdir(os.path.join(DEST, "assets")):
        git("add", "-A", "-f", "assets", cwd=DEST)             # .gitignore keeps a lab's own assets/ out; these go
    if not git("status", "--porcelain", cwd=DEST).strip():
        print("Nothing new to back up.")
    else:
        head = git("log", "-1", "--format=%h %s").strip()
        git("commit", "-q", "-m", "Tool update from {}".format(head.split()[0]), cwd=DEST)
        print("Committed {} files and {} assets in {}.".format(len(files), len(assets), DEST))
    if "origin" in git("remote", cwd=DEST).split():
        git("push", "-q", "origin", "main", cwd=DEST)
        print("Pushed to GitHub.")
    else:
        print("No GitHub remote yet; see this file's docstring.")


if __name__ == "__main__":
    main()
