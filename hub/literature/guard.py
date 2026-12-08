#!/usr/bin/env python3
"""PreToolUse hook for Hartree: the only allowed tool call is a single `hub/lit ...` command.

Hooks run before permission rules, so this is the real fence (exit 2 blocks, and the message goes
back to the agent). Anything unexpected is blocked: the guard fails closed.
"""
import json
import re
import shlex
import sys


def block(msg):
    sys.stderr.write("BLOCKED: " + msg + "\n")
    sys.exit(2)


try:
    call = json.load(sys.stdin)
except Exception:
    block("unreadable tool call")
import os  # noqa: E402
if call.get("tool_name") == "Read":                     # images and PDFs the user attached, and the library's PDFs and notes
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.realpath(os.path.join(here, str((call.get("tool_input") or {}).get("file_path") or "")))
    allowed = ((os.path.join("hub", "lab", "uploads"), (".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf")),
               (os.path.join("hub", "library", "papers"), (".pdf",)),          # The user, 2026-12-04
               (os.path.join("hub", "library", "notes"), (".md",)))
    for folder, exts in allowed:
        if path.startswith(os.path.realpath(os.path.join(here, folder)) + os.sep) and path.lower().endswith(exts):
            sys.exit(0)
    block("Read is only for attached files (hub/lab/uploads/) and the library's PDFs and notes (hub/lit library).")
if call.get("tool_name") == "Write":                    # note mode only (hub/hartree note <pid> sets RCC_NOTE_PAPER)
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    paper = os.environ.get("RCC_NOTE_PAPER") or ""
    target = os.path.join(here, "hub", "library", "notes", paper + ".md")
    path = os.path.join(here, str((call.get("tool_input") or {}).get("file_path") or ""))
    if paper and re.fullmatch(r"[A-Za-z0-9._-]+", paper) and os.path.realpath(path) == os.path.realpath(target) \
            and not os.path.islink(target):
        sys.exit(0)
    block("Write is only for the note the hub asked for: hub/library/notes/{}.md.".format(paper or "<pid>"))
if call.get("tool_name") != "Bash":
    block("Hartree only uses Bash with hub/lit, and Read for attached images and the library's PDFs and notes.")
cmd = (call.get("tool_input") or {}).get("command", "").strip()
try:
    words = shlex.split(cmd)
except ValueError:
    block("couldn't parse the command; quote the reason with double quotes.")
if not words or words[0] != "hub/lit":
    block("only hub/lit commands are allowed (search, related, add, remove, move, edit, revise, show, render, ...).")
if len(words) > 1 and words[1] == "new":
    block("lists are started by the hub; work on the list selected for this thread.")
# One command, no shell tricks: check the text outside quotes for operators and substitutions.
outside = re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", "", cmd)
if re.search(r"[;&|<>`\n]|\$\(", outside) or re.search(r"`|\$\(", cmd):
    block("run one hub/lit command at a time, without pipes, redirects or substitutions; put URLs and text in double quotes.")
if re.search(r"\$[A-Za-z_{]", cmd):          # "$VAR" would expand, even inside double quotes
    block("no shell variables; write the text out.")
sys.exit(0)
