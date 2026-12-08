#!/usr/bin/env python3
"""PreToolUse hook for Fock, the user's thinking partner: he reads and searches (never secrets or the user's board),
writes only question notes (hub/lab/questions/<slug>.md), and runs two shell commands:
    hub/fock order "<what to find>" "<why>"
    hub/fock remember "<fact>" "<why>"       (a suggestion for the lab's memory; the user decides)

Hooks run before permission rules, so this is the real fence (exit 2 blocks, and the message goes back to
Fock). Anything unexpected is blocked: the guard fails closed. Calls it checks fully (a note, the order
command) are approved here, which also lets a test lab outside the project (RCC_LAB_DIR) work.
"""
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LAB = os.path.realpath(os.environ.get("RCC_LAB_DIR") or os.path.join(HERE, "hub", "lab"))
NOTES = os.path.join(LAB, "questions")
sys.path.insert(0, os.path.join(HERE, "hub"))
try:
    import site_config                                  # RCC_PRIVATE_DIRS: folders on this Mac no agent reads
    PRIVATE_DIRS = list(site_config.PRIVATE_DIRS)
except Exception:
    PRIVATE_DIRS = []
SECRETS = [os.path.realpath(os.path.expanduser(p)) for p in
           ["~/.ssh", "~/.claude/.credentials.json", "~/.claude.json", "~/.aws", "~/.netrc"] + PRIVATE_DIRS]
PRIVATE = [os.path.join(LAB, "board.json"), os.path.realpath(os.path.join(HERE, "hub", "lab", "board.json"))]


def block(msg):
    sys.stderr.write("BLOCKED: " + msg + "\n")
    sys.exit(2)


def approve(why):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "permissionDecisionReason": why}}))
    sys.exit(0)


try:
    call = json.load(sys.stdin)
except Exception:
    block("unreadable tool call")
tool, inp = call.get("tool_name"), call.get("tool_input") or {}
cwd = call.get("cwd") or HERE


def real(path):
    return os.path.realpath(os.path.join(cwd, os.path.expanduser(str(path))))


def secret(path):
    rp = real(path)
    return "POTCAR" in os.path.basename(rp).upper() or rp in PRIVATE or \
        any(rp == s or rp.startswith(s + os.sep) for s in SECRETS)


if tool == "Read":
    if secret(inp.get("file_path") or ""):
        block("POTCARs, credentials, ~/.ssh and the owner's private board are off limits.")
    sys.exit(0)
if tool in ("Glob", "Grep"):
    rp = real(inp.get("path") or cwd)
    if secret(rp) or any(s.startswith(rp + os.sep) for s in SECRETS):   # inside a secret, or a folder that holds one
        block("search inside the project (or a folder without credentials) instead.")
    if "POTCAR" in str(inp.get("pattern", "")) + str(inp.get("glob", "")):
        block("POTCARs are off limits.")
    sys.exit(0)
if tool in ("WebSearch", "WebFetch"):
    sys.exit(0)
if tool in ("Write", "Edit", "MultiEdit"):
    rp = real(inp.get("file_path") or "")
    if os.path.dirname(rp) == NOTES and rp.endswith(".md") and not os.path.islink(rp):
        approve("a question note")
    block("you write only question notes: hub/lab/questions/<slug>.md.")
if tool == "Bash":
    cmd = (inp.get("command") or "").strip()
    try:
        words = shlex.split(cmd)
    except ValueError:
        block("couldn't parse the command; put each argument in double quotes.")
    if words[:1] not in (["hub/fock"], ["./hub/fock"], [os.path.join(HERE, "hub", "fock")]) or words[1:2] not in (["order"], ["remember"]):
        block('Bash runs only hub/fock order "<what to find>" "<why>" and hub/fock remember "<fact>" "<why>". '
              'Look at files with Read, Glob and Grep.')
    # One command, no shell tricks: check the text outside quotes for operators and substitutions.
    outside = re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", "", cmd)
    if re.search(r"[;&|<>`\n]|\$\(", outside) or re.search(r"`|\$\(|\$[A-Za-z_{]", cmd):
        block("run the command alone, without pipes, redirects, variables or substitutions.")
    if len(words) != 4:
        block('give it two arguments in double quotes: hub/fock {} "<{}>" "<why>".'.format(
            words[1], "what to find" if words[1] == "order" else "fact"))
    approve("a work order for Hartree" if words[1] == "order" else "a suggestion for the lab's memory")
block("that tool isn't available to Fock.")
