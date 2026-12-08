#!/usr/bin/env python3
"""Tests for hub/lab/guard.py (the lab master's PreToolUse hook) and hub/rcc's own check: synthetic tool calls,
checked for block, ask or pass. No cluster is touched: hub/rcc runs with a stub ssh that always fails.

    python3 hub/lab/test_guard.py        (a throwaway sandbox under $TMPDIR)
"""
import json
import os
import subprocess
import sys
import tempfile

LAB = os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(os.path.dirname(LAB))
GUARD = os.path.join(LAB, "guard.py")
sandbox = tempfile.mkdtemp(prefix="rcc-labguard-test-")
for name, text in (("x.sh", "echo hi\nhub/rcc beta approve T014\n"), ("ok.sh", "hub/rcc beta status\n"),
                   ("x.py", "import os\nos.system('hub/rcc beta accept T022')\n"), ("ok.py", "print('approve')\n")):
    with open(os.path.join(sandbox, name), "w") as f:
        f.write(text)
os.symlink(os.path.join(HERE, "hub", "rcc"), os.path.join(sandbox, "r"))
X, OKSH, XPY, OKPY, LINK = (os.path.join(sandbox, n) for n in ("x.sh", "ok.sh", "x.py", "ok.py", "r"))

BLOCK = [
    # the lab's memory: the user decides in the Memory window
    "hub/rcc lab memory approve C0001",
    'hub/rcc lab memory reject C0002 "no"',
    'hub/rcc lab memory remember "a fact" "text"',
    "hub/rcc lab memory archive some-fact",
    "hub/rcc lab memory undo M0003",
    "hub/rcc lab memory file proposal.json",
    "hub/rcc lab memory page-undo P0001",
    "hub/rcc lab memory edit some-fact '{\"description\": \"x\"}'",
    "hub/rcc lab memory purge",
    "hub/rcc lab memory keep some-fact",
    "hub/rcc lab project code dopant-site-energies ERS",
    "hub/rcc lab memory $X C0001",
    "cat hub/lab/.agent-state.md | tail -30",                         # the diary stopped
    "cat >> \"hub/lab/.agent-state.md\" <<'EOF'\n## Pass 109\nEOF",
    "ls Talk", "ls ./Talk/seminar", "file \"{}/Talk/talk.pdf\"".format(HERE),   # The user's talks
    # plain, and with a short task id, a folder and the override
    "hub/rcc beta approve T014",
    "hub/rcc alpha approve T014-si-surface-lattice-scan triage-1",
    "hub/rcc beta approve T014 cont-1 --allow-untested",
    "hub/rcc beta rerun T023 cont-1",
    "hub/rcc beta accept T022",
    'hub/rcc beta cancel T023 "runs outside the standards"',
    "hub/rcc alpha allow-untested T012",
    "hub/rcc alpha new-task si-bulk-scaling",                     # headless: the user creates
    "hub/rcc beta new-task si-bulk-scaling --allow-untested",
    # other spellings of the path
    "./hub/rcc beta approve T014",
    '"{}/hub/rcc" beta approve T014'.format(HERE),
    "hub//rcc beta approve T014",
    "hub/./rcc beta approve T014",
    "cd hub && ./rcc beta approve T014",
    LINK + " beta approve T014",                                  # a symlink to hub/rcc
    "hub/rcc beta 'approve' T014",
    "hub/rcc beta ap''prove T014",
    "hub/rcc beta ap\\prove T014",
    "$'hub/rcc' beta approve T014",
    "$'\\x68ub/rcc' beta $'\\x61pprove' T014",
    # env prefixes and wrappers
    "FOO=1 hub/rcc beta approve T014",
    "env FOO=1 hub/rcc beta approve T014",
    "env -i PATH=/usr/bin:/bin hub/rcc beta status",
    "env -u RCC_LABMASTER hub/rcc beta approve T014",
    "RCC_LABMASTER= hub/rcc beta approve T014",
    "unset RCC_LABMASTER; hub/rcc beta status",
    'env -S "hub/rcc beta approve T014"',
    "nohup hub/rcc beta approve T014 &",
    "timeout 60 hub/rcc beta approve T014",
    "timeout -s KILL 60 hub/rcc beta approve T014",
    "command hub/rcc beta approve T014",
    "exec hub/rcc beta approve T014",
    "exec -c hub/rcc beta status",
    "time hub/rcc beta approve T014",
    "nice -n 5 hub/rcc beta accept T022",
    "caffeinate -i hub/rcc beta approve T014",
    # shells, eval, substitutions
    'bash -c "hub/rcc beta approve T014"',
    "sh -c 'hub/rcc beta approve T014'",
    "bash -lc \"cd '{}' && hub/rcc beta approve T014\"".format(HERE),
    "bash -euo pipefail -c 'hub/rcc beta cancel T023 x'",
    "zsh -c 'hub/rcc beta rerun T023'",
    "bash hub/rcc beta approve T014",
    "sh ./hub/rcc beta accept T022",
    "source hub/rcc beta approve T014",
    ". hub/rcc beta approve T014",
    'eval "hub/rcc beta approve T014"',
    "eval hub/rcc beta approve T014",
    "echo $(hub/rcc beta approve T014)",
    'echo "$(hub/rcc beta approve T014)"',
    "echo `hub/rcc beta approve T014`",
    "x=$(hub/rcc beta cancel T023 why)",
    "echo ${x:-$(hub/rcc beta approve T014)}",
    "diff <(hub/rcc beta approve T014) /dev/null",
    'bash -c "$(echo hub/rcc beta approve T014)"',
    # what runs comes from a variable, a glob or a split word
    "c=approve; hub/rcc beta $c T014",
    'hub/rcc beta "$C" T014',
    "R=hub/rcc; $R beta approve T014",
    '"$R" beta status',
    "hub/rcc $ARGS",
    "hub/rc? beta approve T014",
    "hub/rcc beta appr* T014",
    "hub/rcc {beta,approve} T014",
    # compound commands
    "true && hub/rcc beta approve T014",
    "false || hub/rcc beta approve T014",
    "hub/rcc beta approve T014 2>&1 | tail -5",
    "if true; then hub/rcc beta approve T014; fi",
    "for t in T014 T016; do hub/rcc beta approve $t; done",
    "while true; do hub/rcc beta accept T022; break; done",
    "! hub/rcc beta approve T014",
    "( hub/rcc beta approve T014 )",
    "{ hub/rcc beta approve T014; }",
    "f() { hub/rcc beta approve T014; }; f",
    "alias a='hub/rcc beta approve'\na T014",
    "ls\nhub/rcc beta approve T014",
    # stdin, pipes, heredocs and scripts fed to a shell or an interpreter
    "bash <<'EOF'\nhub/rcc beta approve T014\nEOF",
    "sh <<< 'hub/rcc beta approve T014'",
    "cat <<'EOF' | bash\nhub/rcc beta approve T014\nEOF",
    'echo "hub/rcc beta approve T014" | sh',
    "printf 'ls' | bash",
    "cat <<EOF\n$(hub/rcc beta approve T014)\nEOF",
    "cat > notes.md <<EOF\nRun `hub/rcc beta approve T014`\nEOF",     # unquoted: bash runs the backticks
    "bash " + X,
    "sh " + X,
    "source " + X,
    "python3 " + XPY,
    'python3 -c "import subprocess; subprocess.run([\'hub/rcc\', \'beta\', \'approve\', \'T014\'])"',
    "python3 - <<'EOF'\nimport os\nos.system('hub/rcc beta approve T014')\nEOF",
    "echo 'import os' | python3",
    "perl -e 'system(\"hub/rcc beta approve T014\")'",
    "osascript -e 'do shell script \"hub/rcc beta approve T014\"'",
    "osascript -l JavaScript -e 'Application(\"Terminal\").doScript(\"hub/rcc beta approve T014\")'",
    "awk 'BEGIN{system(\"hub/rcc beta approve T014\")}'",
    "ruby -e 'system(\"hub/rcc\", \"beta\", \"cancel\", \"T023\")'",
    # commands that run other commands
    "echo T014 | xargs hub/rcc beta approve",
    "echo 'hub/rcc beta approve T014' | xargs -I{} sh -c '{}'",
    "find hub -name rcc -exec {} beta approve T014 \\;",
    "find hub/drafts -name '*.sh' -exec bash {} \\;",
    "watch -n 60 'hub/rcc beta approve T014'",
    "open -a Terminal hub/rcc",
    # unreadable: fail closed
    'hub/rcc beta approve "T014',
    "echo $(hub/rcc beta status",
]

PASS = [
    "ls TalkNotes", "hub/rcc lab item add 'Talks with Fock went well'",   # not the Talk folder
    'hub/rcc lab memory suggest --by labmaster "Ada must approve tolerances before a system is converged" "T024"',
    'hub/rcc lab memory propose-page systems/zno.md "k-mesh accepted" "Ada approves or cancels" --by labmaster',
    "hub/rcc lab memory draft-page STANDARDS.md",
    "hub/rcc lab memory index --for labmaster --project all",
    "hub/rcc lab memory index --for all --project all",
    'hub/rcc lab project new vacancy-formation "Vacancies in silicon" "What a vacancy costs" --code SIL',
    "hub/rcc beta status",
    "hub/rcc alpha inbox",
    "hub/rcc beta inbox 2>&1 | head -40",
    "hub/rcc beta context T016-si-interface-sqrt3/int_s0",
    "hub/rcc beta fetch T023 2>&1 | tail -5",
    "hub/rcc alpha report T001 analysis",
    "hub/rcc beta put-review T023-si-interface-3x3-rerun && hub/rcc alpha put-review T012",
    'hub/rcc beta run T023 analysis "Item I061. Append to REPORT-analysis.md, never replace it."',
    "hub/rcc beta cod-search \"O2 Zr\" 2>&1 | head -60",
    "hub/rcc beta cif 9006864 zno-wurtzite-scf-beta ZnO.cif",
    "hub/rcc beta put-paper T016 P003",
    "hub/rcc",
    "hub/rcc beta",
    'for c in alpha beta; do hub/rcc "$c" inbox; done',
    # the commands as text: in an item, a follow-up's instructions, a review, an echo
    'hub/rcc lab item add --task T014 --kind decision "Approve the fix: hub/rcc beta approve T014 triage-1"',
    'hub/rcc lab item done I046 "Superseded; Ada ran hub/rcc beta accept T019"',
    "hub/rcc lab project map-check dopant-site-energies 2>&1 | tail -3",
    "hub/rcc lab library list",
    "hub/rcc beta run T012 analysis \"Don't submit; Ada approves with 'hub/rcc alpha approve T012 prec-accurate'.\"",
    "cat >> results/T012/REVIEW-labmaster.md <<'EOF'\n## Review\nFor Ada: `hub/rcc beta approve T014 triage-1`, then $(hub/rcc beta cancel T020)\nEOF",
    "cat > results/T014/notes.md << \"EOF\"\nrun `hub/rcc beta approve T014`\nEOF",
    'echo "hub/rcc beta approve T014"',
    "printf '%s\\n' 'hub/rcc beta rerun T023'",
    # reading hub/rcc itself
    'grep -nE "rerun|approve" hub/rcc',
    "sed -n 1,80p hub/rcc",
    "bash -n hub/rcc",
    "cat hub/rcc | head -20",
    "ls -la hub/rcc",
    # ordinary work
    "python3 -m json.tool results/T014-si-surface-lattice-scan/CARD.json",
    "python3 hub/systems.py list",
    "python3 " + OKPY,
    "python3 - <<'EOF'\nimport json\nprint('approve', 'accept')\nEOF",
    "bash " + OKSH,
    "bash -n " + X,
    "[ -f results/T014/CARD.json ] && echo yes",
    'R="{}"; ls "$R/results"'.format(HERE),
    "cat \"$R/hub/lab/NOTEBOOK.md\" | tail -30",
    "for f in results/*/CARD.json; do python3 -m json.tool \"$f\" > /dev/null || echo \"$f\"; done",
    "find results -name 'REVIEW-*.md' -newer hub/lab/NOTEBOOK.md",
    "date +%Y-%m-%dT%H:%M",
    "wc -w hub/lab/ROLE.md && head -5 hub/lab/ROLE.md",
    "echo $((3 + 4))",
    "grep -c . results/T023/REPORT-analysis.md 2>/dev/null; echo ---; tail -30 hub/lab/state/20261203-001908-4526.md",
    "",
]

ASK = [
    "hub/rcc alpha new-task si-bulk-scaling",                       # the terminal session: the user is asked
]

OTHER_TOOLS = [
    {"tool_name": "Read", "tool_input": {"file_path": os.path.join(HERE, "hub", "rcc")}},
    {"tool_name": "Write", "tool_input": {"file_path": os.path.join(HERE, "hub", "drafts", "x", "BRIEF.md"),
                                          "content": "hub/rcc beta approve T014"}},
    {"tool_name": "Grep", "tool_input": {"pattern": "approve", "path": HERE}},
]


def guard(call, mode="headless"):
    r = subprocess.run([sys.executable, GUARD], input=json.dumps(call), capture_output=True, text=True,
                       env=dict(os.environ, RCC_LABMASTER=mode))
    decision = (json.loads(r.stdout).get("hookSpecificOutput") or {}).get("permissionDecision") if r.stdout.strip() else None
    return "block" if r.returncode == 2 else decision or ("pass" if r.returncode == 0 else "error"), (r.stderr or r.stdout).strip()


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": HERE}


fails = 0
for want, cases, mode in (("block", BLOCK, "headless"), ("pass", PASS, "headless"), ("ask", ASK, "terminal"),
                          ("block", [c for c in BLOCK if "new-task" not in c], "terminal")):
    for cmd in cases:
        got, why = guard(bash(cmd), mode)
        if got != want:
            fails += 1
            print("FAIL ({} wanted {}, got {}): {!r}\n    {}".format(mode, want, got, cmd, why))
for call in OTHER_TOOLS:
    got, why = guard(dict(call, cwd=HERE))
    if got != "pass":
        fails += 1
        print("FAIL (other tool wanted pass, got {}): {}\n    {}".format(got, call["tool_name"], why))
for raw in ("not json", ""):                                        # fails closed
    r = subprocess.run([sys.executable, GUARD], input=raw, capture_output=True, text=True)
    if r.returncode != 2:
        fails += 1
        print("FAIL (unreadable input wanted block): {!r}".format(raw))

# hub/rcc's own check, behind the guard. A stub ssh that always fails keeps every case off the clusters.
stub = os.path.join(sandbox, "bin")
os.makedirs(stub)
with open(os.path.join(stub, "ssh"), "w") as f:
    f.write("#!/bin/sh\nexit 255\n")
os.chmod(os.path.join(stub, "ssh"), 0o755)
env = dict(os.environ, PATH=stub + os.pathsep + os.environ["PATH"])
for mode, args, refused in (("headless", ["beta", "approve", "T014"], True), ("headless", ["alpha", "rerun", "T023"], True),
                            ("headless", ["beta", "accept", "T022"], True), ("terminal", ["beta", "cancel", "T023", "x"], True),
                            ("terminal", ["alpha", "allow-untested", "T012"], True), ("headless", ["beta", "new-task", "x"], True),
                            ("terminal", ["nosuch", "new-task", "x"], False), ("headless", ["nosuch", "status"], False),
                            ("", ["nosuch", "approve", "T014"], False)):
    r = subprocess.run([os.path.join(HERE, "hub", "rcc")] + args, capture_output=True, text=True,
                       env=dict(env, RCC_LABMASTER=mode) if mode else {k: v for k, v in env.items() if k != "RCC_LABMASTER"})
    said = r.stderr + r.stdout
    if ("Not for the lab master" in said) != refused or (refused and r.returncode == 0):
        fails += 1
        print("FAIL (hub/rcc {} with RCC_LABMASTER={!r}: wanted {}): {}".format(" ".join(args), mode,
                                                                            "refused" if refused else "not refused", said.strip()))

total = len(BLOCK) + len(PASS) + len(ASK) + len([c for c in BLOCK if "new-task" not in c]) + len(OTHER_TOOLS) + 2 + 9
print("{} of {} checks passed{}".format(total - fails, total, "" if fails else ": OK"))
sys.exit(1 if fails else 0)
