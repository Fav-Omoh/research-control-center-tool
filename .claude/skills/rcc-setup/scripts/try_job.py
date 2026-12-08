#!/usr/bin/env python3
"""Try a cluster's job.sh pattern on this Mac before any allocation is spent: the fenced job.sh in
cluster/config/clusters/<id>.md runs in a throwaway copy of the kit (the real rcc-stage and rcc-stop-before), with
stand-ins for srun, mpirun and module, and a fake of each program you name. Then the station's own check judges it.

    python3 .claude/skills/rcc-setup/scripts/try_job.py <cluster id> --fake <program> [--fake <program>=<script>]
            [--set '<placeholder>=value'] [--code script|vasp|qe] [--keep]

--fake gmx_mpi     a stand-in gmx_mpi: writes gmx_mpi.log where it runs, then finishes (or, in the crash run, fails)
--fake x=my.sh     your own stand-in for x (it sees FAKE_MODE=ok or fail), to write the files the pattern checks for
--set '<args>=-s topol.tpr'   fill a per-job placeholder the pattern still has (<program>, <args>, <dir>, ...)

Runs: a job that finishes, one that crashes, and (when the pattern uses rcc-stop-before) one where Slurm reports no
time limit. Each must clear RUNNING and bring the program's log back; only the finished one may write done.
Cluster paths in the pattern (/scratch/..., /projects/...) are mapped to the throwaway folder. Nothing here touches
a cluster. Exit 1 on any FAIL.
"""
import argparse
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time

ROOT = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or os.getcwd()
if not os.path.isfile(os.path.join(ROOT, "cluster", "bin", "rcc-stage")):
    sys.exit("Run this inside the Research Control Center folder.")
sys.path.insert(0, os.path.join(ROOT, "cluster", "station"))

ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
ap.add_argument("cluster")
ap.add_argument("--fake", action="append", default=[], metavar="PROGRAM[=SCRIPT]")
ap.add_argument("--set", action="append", default=[], metavar="'<placeholder>=value'")
ap.add_argument("--code", default="script", choices=("script", "vasp", "qe"))
ap.add_argument("--keep", action="store_true", help="keep the throwaway folder to look inside")
args = ap.parse_args()

fails = 0


def say(kind, msg):
    global fails
    fails += kind == "FAIL"
    print("{:<5} {}".format(kind, msg))


md_path = os.path.join(ROOT, "cluster", "config", "clusters", args.cluster + ".md")
if not os.path.isfile(md_path):
    sys.exit("No {}: write the cluster's notes first (step 5b).".format(os.path.relpath(md_path, ROOT)))
blocks = [b for b in re.findall(r"```[a-z]*\n(.*?)```", open(md_path, encoding="utf-8").read(), re.S) if "rcc-stage in" in b]
if not blocks:
    sys.exit("{}.md has no fenced job.sh pattern with rcc-stage in it.".format(args.cluster))
pattern = textwrap.dedent(blocks[0])

TMP = tempfile.mkdtemp(prefix="rcc-tryjob-")
KIT, SHIM, FS = (os.path.join(TMP, d) for d in ("kit", "shim", "cluster-fs"))
fakes = {}
for f in args.fake:
    name, _, script = f.partition("=")
    fakes[name] = os.path.abspath(script) if script else None

# Fill in what a researcher fills per job, then the kit's bin folder and cluster paths.
fill = {"<task>": "T001-trial", "<name>": "trial", "<dir>": "run", "<args>": "", "<pools>": "1", "<datasets>": "",
        "<program>": next(iter(fakes), "true")}
for s in args.set:
    k, _, v = s.partition("=")
    fill[k if k.startswith("<") else "<{}>".format(k)] = v
for k, v in fill.items():
    pattern = pattern.replace(k, v)
left = sorted(set(re.findall(r"<[A-Za-z][^<>\n]*>", "\n".join(l for l in pattern.splitlines() if not l.lstrip().startswith("#")))))
if left:
    shutil.rmtree(TMP)
    sys.exit("The pattern still has {}: give each a value with --set '<...>=value'.".format(", ".join(left)))
pattern = re.sub(r"(?m)^(\s*)BIN=\S+", lambda m: '{}BIN="{}"'.format(m.group(1), os.path.join(KIT, "bin")), pattern)
SAFE = {"bin", "usr", "dev", "tmp", "etc", "opt", "var", "private", "Users", "Library", "System", "Applications", "sbin"}
mapped = {}


def remap(m):
    path = m.group(0)
    if path.split("/")[1] in SAFE or path.startswith(TMP):
        return path
    mapped[path] = FS + path
    return FS + path


pattern = re.sub(r"(?<![\w$.}/-])/[A-Za-z0-9_.@+-]+(?:/[A-Za-z0-9_.@+-]+)*", remap, pattern)
if not pattern.startswith("#!"):
    pattern = "#!/bin/bash\n" + pattern
stage_dirs = sorted({d for m in re.findall(r"rcc-stage in((?:\s+[^\s|;)&]+)+)", pattern) for d in m.split()
                     if not d.startswith("-") and d != "."})
uses_timer = "rcc-stop-before" in pattern
writes_done = bool(re.search(r'touch "?\$TASK/done', pattern))

# The kit: its bin/ and a local.env pointing scratch at the throwaway folder.
shutil.copytree(os.path.join(ROOT, "cluster", "bin"), os.path.join(KIT, "bin"))
os.makedirs(os.path.join(KIT, "config"))
with open(os.path.join(KIT, "config", "local.env"), "w") as f:
    f.write('RCC_SCRATCH_RUNS="{}"\n'.format(os.path.join(TMP, "scratch")))

# Stand-ins: srun and mpirun drop their options and run the program here; module and conda do nothing.
LAUNCH = r'''#!/bin/bash
# a stand-in launcher: skip the options (and the values of those that take one), run the rest here
while [ $# -gt 0 ]; do
  case "$1" in
    --*=*|-[a-zA-Z]) case "$1" in -n|-N|-c|-p|-t|-A|-J|-o|-e|-w|-x|-np) shift 2 ;; *) shift ;; esac ;;
    --ntasks|--nodes|--cpus-per-task|--mem|--gres|--gpus|--gpus-per-node|--gpus-per-task|--ntasks-per-node|--partition|\
--time|--account|--mpi|--distribution|--cpu-bind|--export|-np|--np|-ppn|--map-by|--bind-to|-hosts|--hostfile) shift 2 ;;
    -*) shift ;;
    *) break ;;
  esac
done
exec "$@"
'''
FAKE = r'''#!/bin/bash
# a stand-in program: a log where it runs; FAKE_MODE=fail crashes the way a real run might
n=$(basename "$0")
{ echo "$n $* (stand-in)"; echo "step 1 of 2"; } >> "$n.log"
if [ "${FAKE_MODE:-ok}" = fail ]; then
  echo "Fatal error: out of memory (stand-in crash)" >> "$n.log"; echo "Fatal error: out of memory" >&2; exit 1
fi
{ echo "step 2 of 2"; echo "finished"; } >> "$n.log"; echo result > "$n.out"
'''
os.makedirs(SHIM)
for name, text in [("srun", LAUNCH), ("mpirun", LAUNCH), ("mpiexec", LAUNCH), ("module", "#!/bin/bash\nexit 0\n"),
                   ("ml", "#!/bin/bash\nexit 0\n"), ("conda", "#!/bin/bash\nexit 0\n"), ("squeue", "#!/bin/bash\nexit 1\n")]:
    with open(os.path.join(SHIM, name), "w") as f:
        f.write(text)
for name, script in fakes.items():
    if script:
        shutil.copy(script, os.path.join(SHIM, name))
    else:
        with open(os.path.join(SHIM, name), "w") as f:
            f.write(FAKE)
for p in glob.glob(os.path.join(SHIM, "*")):
    os.chmod(p, 0o755)

print("== {}.md's job.sh pattern, run on this Mac".format(args.cluster))
for path, new in sorted(mapped.items()):
    print("      {} -> the throwaway folder".format(path))


def hint(limit):
    if not limit and re.search(r"(?m)^\s*kill \$STOP(?!.*\|\| *true)", pattern):
        print("      likely cause: `kill $STOP` with no timer to kill fails (and stops a job under set -e); write "
              "`kill $STOP 2>/dev/null || true`")


def run(n, label, mode, limit):
    task = os.path.join(KIT, "tasks", "T00{}-trial".format(n))
    os.makedirs(os.path.join(task, ".rcc"))
    with open(os.path.join(task, ".rcc", "task.json"), "w") as f:
        json.dump({"id": "T00{}".format(n), "code": args.code, "cluster": args.cluster}, f)
    for d in stage_dirs:
        os.makedirs(os.path.join(task, d), exist_ok=True)
        with open(os.path.join(task, d, "input.txt"), "w") as f:
            f.write("an input\n")
    with open(os.path.join(task, "job.sh"), "w") as f:
        f.write(pattern)
    env = dict(os.environ, PATH=SHIM + os.pathsep + os.environ["PATH"], FAKE_MODE=mode, SLURM_SUBMIT_DIR=task,
               SLURM_JOB_ID="99000{}".format(n), SLURM_NTASKS="2", SLURM_CPUS_PER_TASK="2", SLURM_NNODES="1",
               SLURM_JOB_NUM_NODES="1", SLURM_JOB_NODELIST="localhost", SLURM_GPUS_ON_NODE="1")
    env.pop("SLURM_JOB_END_TIME", None)
    if limit:
        env["SLURM_JOB_END_TIME"] = str(int(time.time()) + 7200)
    log = os.path.join(TMP, "job{}.out".format(n))         # a file, not a pipe: the stop timer would hold a pipe open
    with open(log, "wb") as f:
        p = subprocess.Popen(["bash", "job.sh"], cwd=task, env=env, stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, start_new_session=True)
        try:
            p.wait(timeout=120)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    try:
        os.killpg(p.pid, signal.SIGTERM)                 # the stop timer and anything else the job left behind
    except OSError:
        pass
    out = open(log, encoding="utf-8", errors="replace").read()
    print("-- {}".format(label))
    missing = sorted(set(re.findall(r"(?:line \d+: |: )(?:exec: )?([\w.+-]+): (?:command not found|not found|No such file or directory)", out)))
    for m in missing:
        say("FAIL", "the job ran {!r}, which this Mac doesn't have: add --fake {} (or fix the line)".format(m, m))
    ok_exit = p.returncode == 0
    done = os.path.isfile(os.path.join(task, "done"))
    logs = [os.path.relpath(x, task) for x in glob.glob(os.path.join(task, "**", "*.log"), recursive=True)]
    say("ok" if not os.path.exists(os.path.join(task, "RUNNING")) else "FAIL", "RUNNING cleared at the end")
    if fakes:
        say("ok" if logs else "FAIL", "the program's log came back: " + (", ".join(logs) if logs else "none in the task folder"))
    if mode == "ok" and not writes_done:
        say("ok" if ok_exit else "FAIL", "job.sh exited {}{} (the pattern writes no done: the code's own notes say "
                                         "when)".format(p.returncode, "" if ok_exit else ", so Slurm would call the job FAILED"))
        if not ok_exit:
            print("      its last lines: " + " | ".join(l for l in out.strip().splitlines()[-4:]))
            hint(limit)
    elif mode == "ok":
        say("ok" if ok_exit and done else "FAIL", "job.sh exited {} and {} done".format(
            p.returncode, "wrote" if done else "did NOT write"))
        if not (ok_exit and done):
            print("      its last lines: " + " | ".join(l for l in out.strip().splitlines()[-4:]))
            hint(limit)
    else:
        say("ok" if not done else "FAIL", "a crashed run leaves no done marker (job.sh exited {})".format(p.returncode))
    if args.code == "script":
        import vasp_check
        state, code = ("COMPLETED", "0:0") if ok_exit else ("FAILED", "{}:0".format(p.returncode))
        r = vasp_check.check(task, "99000{}".format(n), state, code, code="script")
        want = mode == "ok"
        say("ok" if r["converged"] == want else "FAIL", "the station's check: {}".format(
            "finished" if r["converged"] else "not finished: " + "; ".join(r["reasons"])[:220]))


if not fakes:
    say("note", "no --fake given: the program lines run as written (name each program with --fake to see it run)")
run(1, "a run that finishes", "ok", True)
run(2, "a run that crashes", "fail", True)
if uses_timer:
    run(3, "a run where Slurm reports no time limit (rcc-stop-before starts no timer)", "ok", False)
if args.code != "script":
    say("note", "code {}: the station judges VASP and QE by their real outputs, so only the plumbing was tried "
                "here (staging, RUNNING, the stop timer, done)".format(args.code))

if args.keep:
    print("\nThe throwaway kit, tasks and scratch: " + TMP)
else:
    shutil.rmtree(TMP, ignore_errors=True)
print("\n{} problem(s)".format(fails))
sys.exit(1 if fails else 0)
