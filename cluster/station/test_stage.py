#!/usr/bin/env python3
"""Self-test for how jobs end at their time limit: rcc-stage out copies the files that decide the result first,
each one atomically, skips what is already there and, with --since, older runs' files; rcc-stage in drops an earlier job's
stop requests; rcc-stop-before's timing, stop files, max_seconds and clean exit; the station's repair of a cut-off
stage-out (stage_back, through on_job_finished); the check's clean stops (VASP rcc-stop.txt, QE max_seconds and
.EXIT); continuations after clean stops, which use no triage round but stop at max_clean_stops in a row or when the
energy stops falling; and the approval card's "No stop timer" warning (plan.check_job). Everything runs on a throwaway
copy of the kit (bin/, station/) with its own scratch, so the station's tasks, ledger and events are never touched.
Run: python3 test_stage.py   (creates a throwaway folder under $TMPDIR; about 20 s). Python 3.6 compatible.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
ROOT = tempfile.mkdtemp(prefix="rcc-stage-test-")
KIT = os.path.join(ROOT, "kit")
SCRATCH = os.path.join(ROOT, "scratch")
for sub in ("bin", "station", "config", "run", "tasks"):
    os.makedirs(os.path.join(KIT, sub))
for name in ("rcc-stage", "rcc-stop-before"):
    shutil.copy2(os.path.join(SRC, "bin", name), os.path.join(KIT, "bin", name))
for name in os.listdir(HERE):
    if name.endswith(".py") and not name.startswith("test_"):
        shutil.copy2(os.path.join(HERE, name), os.path.join(KIT, "station", name))
with open(os.path.join(KIT, "config", "local.env"), "w") as f:
    f.write('RCC_SCRATCH_RUNS="{}"\n'.format(SCRATCH))
with open(os.path.join(KIT, "config", "resources.json"), "w") as f:
    json.dump({"default": "day", "unit": "core-hours", "partitions": {"day": {
        "cores_per_node": 48, "mem_per_node_gb": 300, "max_hours": 24, "charge": "per-core"}}}, f)
sys.path.insert(0, os.path.join(KIT, "station"))
import station  # noqa: E402  (the copy: its RCC_HOME, tasks, run/ and ledger are the throwaway kit's)
import plan as planner  # noqa: E402  (plan() below is rcc-stop-before --plan)
import vasp_check  # noqa: E402

STAGE = os.path.join(KIT, "bin", "rcc-stage")
STOP = os.path.join(KIT, "bin", "rcc-stop-before")
SHIM = os.path.join(ROOT, "shim")
CP_LOG = os.path.join(ROOT, "cp.log")
failures = []


def expect(label, cond, detail=""):
    print("{} {}{}".format("ok  " if cond else "FAIL", label, "" if cond else "  -> " + str(detail)[:300]))
    if not cond:
        failures.append(label)


def write(path, text, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def sh(args, cwd, env=None, timeout=60, log=None):
    """Run a kit script with the shims first on PATH. log: a file for stderr, for a script that leaves a watcher
    running (it keeps stderr open, as it keeps the job's log in a job)."""
    e = dict(os.environ, PATH=SHIM + os.pathsep + os.environ["PATH"], CP_LOG=CP_LOG)
    for k in ("SLURM_JOB_END_TIME", "SLURM_JOB_ID", "SLURM_ARRAY_JOB_ID", "SLURM_ARRAY_TASK_ID", "SLURM_SUBMIT_DIR"):
        e.pop(k, None)
    e.update(env or {})
    if log:
        with open(log, "a") as f:
            return subprocess.run(args, cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=f, universal_newlines=True, timeout=timeout)
    return subprocess.run(args, cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, timeout=timeout)


def copies():
    """Source names the cp shim saw, in order (then cleared)."""
    if not os.path.isfile(CP_LOG):
        return []
    names = open(CP_LOG).read().split()
    os.remove(CP_LOG)
    return names


# A cp that logs each source and, for the file named in KILL_ON, writes half of it and kills rcc-stage (a time-limit kill).
write(os.path.join(SHIM, "cp"), """#!/bin/bash
src=""; for a in "$@"; do case "$a" in -*) ;; *) [ -z "$src" ] && src="$a" ;; esac; done
dst="${@: -1}"
echo "${src##*/}" >> "$CP_LOG"
if [ -n "${KILL_ON:-}" ] && [ "${src##*/}" = "$KILL_ON" ]; then
  head -c $(( $(wc -c < "$src") / 2 )) "$src" > "$dst"
  kill -9 $PPID; exit 1
fi
exec /bin/cp "$@"
""")
os.chmod(os.path.join(SHIM, "cp"), 0o755)

# ---------- a task and its scratch copy ----------

TASK = os.path.join(KIT, "tasks", "T900-stage-test")
write(os.path.join(TASK, ".rcc", "task.json"), json.dumps({"id": "T900-stage-test", "status": "job_running", "steps": [],
                                                           "plan": {"on_failure": {"role": "triage", "instructions": "x"}}}))
INCAR = "SYSTEM = test\nNSW = 50\nIBRION = 2\nEDIFFG = -0.01\n"
write(os.path.join(TASK, "relax", "INCAR"), INCAR)
write(os.path.join(TASK, "relax", "POSCAR"), "test\n1.0\n")
RUNDIR = os.path.join(SCRATCH, "T900-stage-test", "relax")
OSZ = "".join("DAV:   1    -0.1E+03\nDAV:   2    -0.1E+03\n   {} F= -.80E+03 E0= -.80E+03  d E =-.2E-02\n".format(i)
              for i in (1, 2, 3))
OUTCAR = "x" * 200000 + "\n free  energy   TOTEN  =      -804.2 eV\n General timing and accounting informations for this job:\n"
big = {"CONTCAR": "c" * 3000, "OSZICAR": OSZ, "OUTCAR": OUTCAR, "XDATCAR": "x" * 1000, "vasprun.xml": "v" * 300000,
       "EIGENVAL": "e" * 5000, "WAVECAR": "w" * 100, "POTCAR": "p" * 100, "STOPCAR": "LSTOP = .TRUE.\n", "sto.EXIT": "",
       "rcc-stop.txt": "r\n", "done": ""}
for name, text in big.items():
    write(os.path.join(RUNDIR, name), text)
with open(os.path.join(RUNDIR, "huge.dat"), "wb") as f:      # 600 MB, sparse: over the 500 MB rule
    f.truncate(600 * 1024 * 1024)
ENV = {"SLURM_SUBMIT_DIR": TASK}

# ---------- rcc-stage out: essentials first, atomic, nothing excluded ----------

r = sh([STAGE, "out", "--list", "relax"], TASK, ENV)
order = copies()
first = sorted(["done", "rcc-stop.txt", "CONTCAR", "OSZICAR", "OUTCAR"], key=lambda n: (len(big[n]), n))  # smallest first
expect("out: exit 0", r.returncode == 0, r.stderr)
expect("out: the files the check reads come first, smallest first", order[:5] == first, order)
expect("out: then the rest, smallest first", order[5:] == ["XDATCAR", "EIGENVAL", "vasprun.xml"], order)
expect("out: --list names each copy relative to the task", r.stdout.split() == ["relax/" + n for n in order], r.stdout)
back = sorted(os.listdir(os.path.join(TASK, "relax")))
expect("out: restart data, POTCAR, stop requests and files over 500 MB stay in scratch",
       not {"WAVECAR", "POTCAR", "STOPCAR", "sto.EXIT", "huge.dat"} & set(back), back)
expect("out: copies are whole, with the scratch times", open(os.path.join(TASK, "relax", "OUTCAR")).read() == OUTCAR
       and int(os.path.getmtime(os.path.join(TASK, "relax", "OUTCAR"))) == int(os.path.getmtime(os.path.join(RUNDIR, "OUTCAR"))))
r = sh([STAGE, "out", "relax"], TASK, ENV)
expect("out again: files already there are skipped", copies() == [] and r.returncode == 0, r.stderr)

# A kill in the middle of OUTCAR: what came first is whole, OUTCAR is only a hidden partial, and the next out repairs it.
os.remove(os.path.join(TASK, "relax", "OUTCAR"))
os.remove(os.path.join(TASK, "relax", "XDATCAR"))
write(os.path.join(RUNDIR, "OSZICAR"), OSZ + "   4 F= -.81E+03 E0= -.81E+03  d E =-.1E-02\n")
r = sh([STAGE, "out", "relax"], TASK, dict(ENV, KILL_ON="OUTCAR"))
names = os.listdir(os.path.join(TASK, "relax"))
expect("killed out: OSZICAR (before OUTCAR) came back whole",
       open(os.path.join(TASK, "relax", "OSZICAR")).read().count(" F= ") == 4, r.stderr)
expect("killed out: no OUTCAR under its own name, only .OUTCAR.rcc-part",
       "OUTCAR" not in names and ".OUTCAR.rcc-part" in names, names)
copies()
r = sh([STAGE, "out", "relax"], TASK, ENV)
names = os.listdir(os.path.join(TASK, "relax"))
expect("next out: OUTCAR whole, the partial gone, XDATCAR back", open(os.path.join(TASK, "relax", "OUTCAR")).read() == OUTCAR
       and ".OUTCAR.rcc-part" not in names and "XDATCAR" in names, names)
expect("next out: copied only what was missing", copies() == ["OUTCAR", "XDATCAR"])

# --since: only files written after it (the job's own outputs)
old = time.time() - 7200
os.utime(os.path.join(RUNDIR, "EIGENVAL"), (old, old))
os.remove(os.path.join(TASK, "relax", "EIGENVAL"))
os.remove(os.path.join(TASK, "relax", "vasprun.xml"))
r = sh([STAGE, "out", "--since", str(int(time.time() - 3600)), "--list", "relax"], TASK, ENV)
expect("--since: an older file stays in scratch, a newer one comes back", r.stdout.split() == ["relax/vasprun.xml"], r.stdout)
copies()

# ---------- rcc-stage in: an earlier job's stop requests ----------

write(os.path.join(RUNDIR, "outdir", "sto.EXIT"), "")
write(os.path.join(TASK, "relax", "STOPCAR"), "LSTOP = .TRUE.\n")
write(os.path.join(TASK, "relax", ".OSZICAR.rcc-part"), "half")
r = sh([STAGE, "in", "relax"], TASK, ENV)
left = os.listdir(RUNDIR)
expect("in: prints the scratch root", r.stdout.strip() == os.path.join(SCRATCH, "T900-stage-test"), r.stdout)
expect("in: removes STOPCAR, rcc-stop.txt and .EXIT files an earlier job left in scratch",
       not {"STOPCAR", "rcc-stop.txt", "sto.EXIT"} & set(left) and not os.listdir(os.path.join(RUNDIR, "outdir")), left)
expect("in: never copies a stop request or a partial copy in", "STOPCAR" not in left and ".OSZICAR.rcc-part" not in left
       and "INCAR" in left, left)
os.remove(os.path.join(TASK, "relax", "STOPCAR"))
os.remove(os.path.join(TASK, "relax", ".OSZICAR.rcc-part"))
copies()

# ---------- rcc-stage in --node-local: the node's own disk ----------

NODE = os.path.join(ROOT, "node")                        # the job's node-local folder (RCC_NODE_SCRATCH)
NROOT = os.path.join(NODE, "T900-stage-test")
NL_ENV = dict(ENV, RCC_NODE_SCRATCH=NODE, SLURM_JOB_ID="4242", SLURM_JOB_NUM_NODES="1", RCC_STAGE_SYNC="1")
NLRUN = os.path.join(SCRATCH, "T900-stage-test", "nl")
write(os.path.join(TASK, "nl", "INCAR"), INCAR)
write(os.path.join(TASK, "nl", "POSCAR"), "test\n1.0\n")
write(os.path.join(NLRUN, "WAVECAR"), "old-wave")            # an earlier run's, same geometry: kept
write(os.path.join(NLRUN, "CONTCAR"), "test\n1.0\n")
write(os.path.join(NLRUN, ".OUTCAR.rcc-sync"), "half")         # a sync a kill cut short

r = sh([STAGE, "in", "--node-local", "nl"], TASK, ENV)
expect("node-local: not a Slurm job, so scratch", r.stdout.strip() == os.path.join(SCRATCH, "T900-stage-test")
       and "running in scratch" in r.stderr, r.stdout + r.stderr)
r = sh([STAGE, "in", "--node-local", "nl"], TASK, NL_ENV)
expect("node-local: no node disk there, so scratch", r.stdout.strip() == os.path.join(SCRATCH, "T900-stage-test")
       and "no node-local disk" in r.stderr, r.stdout + r.stderr)
os.makedirs(NODE)
r = sh([STAGE, "in", "--node-local", "nl"], TASK, dict(NL_ENV, SLURM_JOB_NUM_NODES="2"))
expect("node-local: two nodes, so scratch", r.stdout.strip() == os.path.join(SCRATCH, "T900-stage-test")
       and "2 nodes" in r.stderr and not os.path.exists(NROOT), r.stdout + r.stderr)
write(os.path.join(TASK, "qe", "scf.in"), "&control\n prefix = 'x'\n/\n")
r = sh([STAGE, "in", "--node-local", "nl", "qe"], TASK, NL_ENV)
expect("node-local: a QE folder, so scratch", r.stdout.strip() == os.path.join(SCRATCH, "T900-stage-test")
       and "QE inputs" in r.stderr and not os.path.exists(NROOT), r.stdout + r.stderr)

# A job: stage in on the node's disk, "VASP" writes there, the watcher copies small files to scratch, out copies back.
JOB = write(os.path.join(ROOT, "nl-job.sh"), """#!/bin/bash
RUN=$({stage} in --node-local nl) || exit 1
echo "$RUN" > {root}/nl-run.txt
cd "$RUN/nl"
printf 'a\\n' > OSZICAR; printf ' General timing\\n' > OUTCAR; printf 'test\\n1.1\\n' > CONTCAR
printf 'new-wave-2' > WAVECAR; printf 'LSTOP = .TRUE.\\n' > STOPCAR
sleep 3
ls -A {nlrun} > {root}/nl-mid.txt; cat {nlrun}/WAVECAR > {root}/nl-midwave.txt
cat {node}/T900-stage-test/.rcc-sync.pids > {root}/nl-pids.txt
{stage} out nl
""".format(stage=STAGE, root=ROOT, nlrun=NLRUN, node=NODE))
os.chmod(JOB, 0o755)
r = sh([JOB], TASK, NL_ENV, log=os.path.join(ROOT, "nl-job.err"))
err = open(os.path.join(ROOT, "nl-job.err")).read()
expect("node-local: in prints the node's copy", open(os.path.join(ROOT, "nl-run.txt")).read().strip() == NROOT, err)
node_files = os.listdir(os.path.join(NROOT, "nl"))
expect("node-local: in copies scratch's files there (inputs, kept restart data), not partial copies",
       {"INCAR", "POSCAR", "WAVECAR"} <= set(node_files) and ".OUTCAR.rcc-sync" not in node_files, node_files)
mid = open(os.path.join(ROOT, "nl-mid.txt")).read().split()
expect("node-local: while running, the watcher copies small files to scratch, not restart data or STOPCAR",
       {"OSZICAR", "OUTCAR", "CONTCAR"} <= set(mid) and "STOPCAR" not in mid
       and open(os.path.join(ROOT, "nl-midwave.txt")).read() == "old-wave", mid)
expect("node-local: the watcher clears a partial sync it finds", ".OUTCAR.rcc-sync" not in mid, mid)
expect("node-local: out copies results back to the task", r.returncode == 0
       and open(os.path.join(TASK, "nl", "OUTCAR")).read() == " General timing\n"
       and open(os.path.join(TASK, "nl", "CONTCAR")).read() == "test\n1.1\n"
       and not {"WAVECAR", "STOPCAR"} & set(os.listdir(os.path.join(TASK, "nl"))), err)
expect("node-local: out puts this run's restart data in scratch, never the node's STOPCAR",
       open(os.path.join(NLRUN, "WAVECAR")).read() == "new-wave-2" and not os.path.exists(os.path.join(NLRUN, "STOPCAR")),
       os.listdir(NLRUN))
pids = open(os.path.join(ROOT, "nl-pids.txt")).read().split()


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


expect("node-local: out stops the watcher", pids and not any(alive(p) for p in pids)
       and not os.path.exists(os.path.join(NROOT, ".rcc-sync.pids")), pids)

# The job script ends without out (a kill): the watcher ends with it.
shutil.rmtree(NROOT)
JOB2 = write(os.path.join(ROOT, "nl-job2.sh"), "#!/bin/bash\nRUN=$({} in --node-local nl) || exit 1\n"
             "cat {}/.rcc-sync.pids > {}/nl-pids2.txt\n".format(STAGE, NROOT, ROOT))
os.chmod(JOB2, 0o755)
sh([JOB2], TASK, NL_ENV, log=os.path.join(ROOT, "nl-job2.err"))
pids = open(os.path.join(ROOT, "nl-pids2.txt")).read().split()
settle_until = time.time() + 5
while time.time() < settle_until and any(alive(p) for p in pids):
    time.sleep(0.2)
expect("node-local: the watcher ends with the job script", pids and not any(alive(p) for p in pids), pids)
r = sh([STAGE, "out", "nl"], TASK, ENV)
expect("node-local: out outside the job (the station's repair) copies from scratch", r.returncode == 0, r.stderr)
shutil.rmtree(NODE)
shutil.rmtree(os.path.join(TASK, "nl"))
shutil.rmtree(os.path.join(TASK, "qe"))
copies()

# ---------- rcc-stop-before: timing ----------

def plan(minutes, env):
    r = sh([STOP, "--plan", str(minutes)], ROOT, env)
    w = r.stdout.split()
    return dict(zip(w[::2], [int(x) for x in w[1::2]])) if len(w) == 8 else r.stderr.strip()


p = plan(25, {"SLURM_JOB_END_TIME": str(int(time.time()) + 7200)})
expect("plan: 25 min margin of 2 h; LABORT at a third of it", isinstance(p, dict) and p["margin"] == 1500
       and p["soft"] == p["left"] - 1500 and p["hard"] == p["left"] - 500 and 7195 <= p["left"] <= 7200, p)
p = plan(10, {"SLURM_JOB_END_TIME": str(int(time.time()) + 7200)})
expect("plan: margins under 15 min become 15", isinstance(p, dict) and p["margin"] == 900, p)
p = plan(25, {"SLURM_JOB_END_TIME": str(int(time.time()) + 1200)})
expect("plan: a job shorter than twice the margin stops at half its time", isinstance(p, dict) and p["margin"] == p["left"] // 2, p)
write(os.path.join(SHIM, "squeue"), '#!/bin/bash\necho "$FAKE_LEFT"\n')
os.chmod(os.path.join(SHIM, "squeue"), 0o755)
for text, secs in (("1-02:03:04", 93784), ("08:09:07", 29347), ("45:00", 2700), ("59", 59)):
    p = plan(15, {"SLURM_JOB_ID": "1", "FAKE_LEFT": text})
    expect("plan: squeue's TIME_LEFT {} is {} s".format(text, secs), isinstance(p, dict) and p["left"] == secs, p)
for text in ("UNLIMITED", "INVALID"):
    p = plan(15, {"SLURM_JOB_ID": "1", "FAKE_LEFT": text})
    expect("plan: TIME_LEFT {!r} means no early stop".format(text), not isinstance(p, dict) and "no time limit" in p, p)
p = plan(15, {})
expect("plan: outside a Slurm job, nothing", not isinstance(p, dict) and "no time limit" in p, p)

# ---------- rcc-stop-before: the watcher ----------

W = os.path.join(ROOT, "watch")


def settle(check, wait=30):
    """Poll a file condition: on NFS (Alpha's project space) the watcher's writes show up seconds late."""
    end = time.time() + wait
    while True:
        try:
            if check():
                return True
        except OSError:
            pass
        if time.time() > end:
            return False
        time.sleep(0.2)


def listing():
    return sorted(os.listdir(os.path.join(W, "vasp"))) + sorted(os.listdir(os.path.join(W, "qe"))) + \
        os.listdir(os.path.join(W, "qe", "outdir"))


SCF_IN = ("&CONTROL\n   calculation = 'scf', prefix = 'sto', outdir = './outdir', pseudo_dir = './'\n"
          "   max_seconds = 41400, tprnfor = .true.\n/\n&SYSTEM\n   ibrav = 1, celldm(1) = 7.38, nat = 1, ntyp = 1\n"
          "   ecutwfc = 30\n/\n&ELECTRONS\n/\nATOMIC_SPECIES\nSr 87.62 Sr.UPF\nATOMIC_POSITIONS {crystal}\nSr 0.0 0.0 0.0\n"
          "K_POINTS {automatic}\n2 2 2 0 0 0\n")
write(os.path.join(W, "vasp", "INCAR"), INCAR)
write(os.path.join(W, "qe", "scf.in"), SCF_IN)
os.makedirs(os.path.join(W, "qe", "outdir"))
env = {"SLURM_JOB_ID": "4242", "SLURM_JOB_END_TIME": str(int(time.time()) + 9)}
LOG = os.path.join(ROOT, "watch.log")
r = sh([STOP, "15", os.path.join(W, "vasp"), os.path.join(W, "qe")], W, env, log=LOG)
pid = r.stdout.strip()
expect("watcher: returns at once with its process id", pid.isdigit(), r.stdout + open(LOG).read())
msec = [l for l in open(os.path.join(W, "qe", "scf.in")) if "max_seconds" in l]
expect("watcher: QE max_seconds set (scratch copy) to the seconds until the stop", msec and any(
    "max_seconds = {},".format(v) in msec[0] for v in (4, 5)) and "tprnfor" in msec[0], msec)
ok = settle(lambda: open(os.path.join(W, "vasp", "STOPCAR")).read().startswith("LSTOP = .TRUE.\n")
           and listing().count("sto.EXIT") == 2)
expect("watcher: at the margin, STOPCAR (LSTOP) in each folder, <prefix>.EXIT by the QE input and in outdir", ok, listing())
mark = open(os.path.join(W, "vasp", "rcc-stop.txt")).read()
expect("watcher: rcc-stop.txt names the job and the LSTOP time", "job 4242" in mark and "LSTOP at" in mark, mark)
os.remove(os.path.join(W, "vasp", "STOPCAR"))                  # VASP deletes it once read: the watcher puts it back
expect("watcher: a third of the margin before the limit, LABORT too, and the request is kept in place", settle(
    lambda: open(os.path.join(W, "vasp", "STOPCAR")).read() == "LSTOP = .TRUE.\nLABORT = .TRUE.\n"
    and "LABORT at" in open(os.path.join(W, "vasp", "rcc-stop.txt")).read()))
os.kill(int(pid), 15)
ok = settle(lambda: "STOPCAR" not in listing() and "sto.EXIT" not in listing() and "rcc-stop.txt" in listing())
expect("watcher: killed, it removes its stop requests and keeps rcc-stop.txt", ok, listing())
shutil.rmtree(W)
os.makedirs(os.path.join(W, "vasp"))
r = sh(["bash", "-c", '"$0" 15 "$1" >/dev/null; sleep 1', STOP, os.path.join(W, "vasp")], W,
       {"SLURM_JOB_ID": "4243", "SLURM_JOB_END_TIME": str(int(time.time()) + 8)}, log=LOG)
time.sleep(5)
expect("watcher: ends with the job script, before asking anything",
       settle(lambda: os.listdir(os.path.join(W, "vasp")) == [], wait=10), os.listdir(os.path.join(W, "vasp")))

# ---------- the check: clean stops ----------

def calc(name, files, mtimes=None):
    d = os.path.join(ROOT, "checks", name)
    for fname, text in files.items():
        write(os.path.join(d, fname), text, (mtimes or {}).get(fname))
    return d


now = int(time.time())
STOPPED = ("rcc-stop-before: job 777 (array 776_0) stopped the code before its time limit (margin 900 s, 7200 s left at x)\n"
           "asked  LSTOP at 2026-10-17 10:00:00 ({}), 900 s before the limit\n".format(now - 600))
OUT_STOPPED = OUTCAR.replace("x" * 200000, "x" * 10)
d = calc("vasp-stopped", {"INCAR": INCAR, "OSZICAR": OSZ, "OUTCAR": OUT_STOPPED, "rcc-stop.txt": STOPPED},
         {"OUTCAR": now - 300})
r = vasp_check.check_dir(d, jobs=["776"])
expect("VASP relax stopped by LSTOP: clean, unconverged, continue from CONTCAR", r["reasons"] and r["reasons"][0].startswith(
    "Stopped cleanly before the time limit after 3 ionic step(s) (rcc-stop-before, LSTOP)") and "CONTCAR" in r["reasons"][0]
       and not any("Relaxation did not reach" in x for x in r["reasons"]) and r.get("stopped_before_limit") == "LSTOP"
       and r.get("clean_stop") == "relax", r["reasons"])
r = vasp_check.check_dir(d, jobs=["999"])
expect("VASP: another job's rcc-stop.txt is ignored", r["reasons"] == ["Relaxation did not reach the required ionic accuracy (EDIFFG)"]
       and "stopped_before_limit" not in r, r["reasons"])
r = vasp_check.check_dir(d)
expect("VASP without job ids (rcc-context): the record still counts", r.get("stopped_before_limit") == "LSTOP", r["reasons"])
d = calc("vasp-ended-first", {"INCAR": INCAR, "OSZICAR": OSZ, "OUTCAR": OUT_STOPPED, "rcc-stop.txt": STOPPED},
         {"OUTCAR": now - 4000})
r = vasp_check.check_dir(d, jobs=["777"])
expect("VASP: a stop asked after the run ended isn't a clean stop", "stopped_before_limit" not in r, r["reasons"])
d = calc("vasp-labort-static", {"INCAR": "NSW = 0\n", "OSZICAR": OSZ, "OUTCAR": OUT_STOPPED,
                                "rcc-stop.txt": STOPPED + "asked  LABORT at x ({}), 300 s before the limit\n".format(now - 300)},
         {"OUTCAR": now - 280})
r = vasp_check.check_dir(d, jobs=["777"])
expect("VASP static cut by LABORT: clean stop during the SCF", r["reasons"] and "during the SCF" in r["reasons"][0]
       and "LSTOP, then LABORT" in r["reasons"][0] and not any("never reached EDIFF" in x for x in r["reasons"])
       and r.get("clean_stop") == "scf", r["reasons"])
d = calc("vasp-lstop-static", {"INCAR": "NSW = 0\n", "OSZICAR": OSZ, "OUTCAR": OUT_STOPPED, "rcc-stop.txt": STOPPED},
         {"OUTCAR": now - 300})
r = vasp_check.check_dir(d, jobs=["777"])
expect("VASP static with LSTOP only: its SCF wasn't cut, so its own reason stands (no clean stop)",
       r["reasons"] == ["Electronic loop never reached EDIFF"] and "clean_stop" not in r, r["reasons"])
d = calc("vasp-too-late", {"INCAR": INCAR, "OSZICAR": OSZ, "OUTCAR": "x\n", "rcc-stop.txt": STOPPED}, {"OUTCAR": now - 100})
r = vasp_check.check_dir(d, jobs=["777"])
expect("VASP killed after the stop request: says to raise the margin, not a clean stop",
       any("didn't stop in time" in x for x in r["reasons"]) and any("no final timing" in x for x in r["reasons"])
       and "clean_stop" not in r, r["reasons"])

QE_HEAD = "     Program PWSCF v.7.5 starts on 17Oct2026\n     iteration #  1     ecut=    30.00 Ry     beta= 0.70\n"
d = calc("qe-max-seconds", {"scf.in": SCF_IN, "scf.out": QE_HEAD + "\n     Maximum CPU time exceeded\n\n     max_seconds     ="
                            "      15.00\n     convergence NOT achieved: stopped by user\n\n     JOB DONE.\n"})
r = vasp_check.check_dir(d)
expect("QE max_seconds: restartable stop, not an SCF failure", any("stopped at max_seconds (restartable" in x for x in r["reasons"])
       and not any("SCF did not converge" in x for x in r["reasons"]) and r.get("stopped_before_limit") == "max_seconds"
       and r.get("clean_stop") == "scf", r["reasons"])
d = calc("qe-exit", {"scf.in": SCF_IN, "scf.out": QE_HEAD + "\n     Program stopped by user request\n"
                     "     convergence NOT achieved: stopped by user\n\n     JOB DONE.\n"})
r = vasp_check.check_dir(d)
expect("QE .EXIT: clean stop before the time limit", r["reasons"] and "stopped cleanly before the time limit" in r["reasons"][0]
       and r.get("stopped_before_limit") == ".EXIT", r["reasons"])
d = calc("qe-scf-bad", {"scf.in": SCF_IN, "scf.out": QE_HEAD + "\n     convergence NOT achieved after 100 iterations: stopping\n"
                        "\n     JOB DONE.\n"})
r = vasp_check.check_dir(d)
expect("QE: a real SCF failure is still one", any("SCF did not converge" in x for x in r["reasons"])
       and "stopped_before_limit" not in r, r["reasons"])
d = calc("qe-relax-bfgs", {"scf.in": SCF_IN.replace("'scf'", "'relax'"), "scf.out": QE_HEAD + "\n     bfgs failed after 3 scf "
                           "cycles and 2 bfgs steps\n\n     Maximum CPU time exceeded\n\n     JOB DONE.\n"})
r = vasp_check.check_dir(d)
expect("QE: a failed BFGS before the stop isn't a clean stop", r.get("stopped_before_limit") == "max_seconds"
       and "clean_stop" not in r, r["reasons"])
d = calc("qe-chain", {"scf.in": SCF_IN.replace("'scf'", "'relax'"), "nscf.in": SCF_IN.replace("'scf'", "'nscf'"),
                      "scf.out": QE_HEAD + "\n     convergence has been achieved in   8 iterations\n     Program stopped by user "
                      "request\n\n     JOB DONE.\n"})
r = vasp_check.check_dir(d)
expect("QE: a later step the stop never started doesn't spoil a clean stop", r.get("clean_stop") == "relax"
       and any("No nscf.out" in x for x in r["reasons"]), r["reasons"])

# ---------- the station: a cut-off stage-out repaired ----------

T = os.path.join(KIT, "tasks", "T901-cut-off")
sent = time.time() - 900
write(os.path.join(T, ".rcc", "task.json"), json.dumps({"id": "T901-cut-off", "status": "job_running", "steps": [],
                                                        "plan": {"on_failure": {"role": "triage", "instructions": "Fix it."}}}))
write(os.path.join(T, ".rcc", "jobs.tsv"), "5551\t{}\tsbatch job.sh (approved by test)\n".format(
    time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(sent))))
write(os.path.join(T, "job.sh"), "#!/bin/bash\n")
write(os.path.join(T, "int_s0", "INCAR"), INCAR, sent - 3600)
write(os.path.join(T, "int_s0", "POSCAR"), "p\n", sent - 3600)
write(os.path.join(T, "int_s0", "XDATCAR"), "x" * 500)                   # the only file T023's trap got back
write(os.path.join(T, "int_s0", "RUNNING"), "")
SR = os.path.join(SCRATCH, "T901-cut-off", "int_s0")
write(os.path.join(SR, "INCAR"), INCAR, sent - 3600)                       # copied in by rcc-stage in (cp -p)
write(os.path.join(SR, "POSCAR"), "p\n", sent - 3600)
write(os.path.join(SR, "XDATCAR"), "x" * 500, os.path.getmtime(os.path.join(T, "int_s0", "XDATCAR")))
write(os.path.join(SR, "OSZICAR"), OSZ)
write(os.path.join(SR, "CONTCAR"), "c\n")
write(os.path.join(SR, "OUTCAR"), "x\n", time.time() - 60)                 # killed mid-run: no timing block
write(os.path.join(SR, "IBZKPT"), "old run\n", sent - 7200)               # an older job's file: not this one's
state = {"jobs": {"5551": {"task": "T901-cut-off", "state": "TIMEOUT"}}, "queue": []}
cfg = dict(station.DEFAULTS)
station.usage.record = lambda *a, **k: None                                # no sacct, no ledger
meta = json.load(open(os.path.join(T, ".rcc", "task.json")))
station.on_job_finished(T, meta, "5551", {"state": "TIMEOUT", "exit": "0:0", "elapsed": "04:00:10"}, state, cfg)
chk = json.load(open(os.path.join(T, ".rcc", "checks", "5551.json")))
expect("repair: the station copied back what the job's stage-out missed",
       sorted(chk.get("recovered", {}).get("copied", [])) == ["int_s0/CONTCAR", "int_s0/OSZICAR", "int_s0/OUTCAR"], chk.get("recovered"))
expect("repair: an older run's file in scratch isn't copied", not os.path.exists(os.path.join(T, "int_s0", "IBZKPT")))
expect("repair: the stale RUNNING marker is gone", not os.path.exists(os.path.join(T, "int_s0", "RUNNING"))
       and chk["recovered"].get("running_removed") == ["int_s0"], chk.get("recovered"))
expect("repair: the check reads the recovered OUTCAR (not 'No OUTCAR')", not any("No OUTCAR" in x for x in chk["reasons"])
       and any("no final timing block" in x for x in chk["reasons"]), chk["reasons"])
events = [json.loads(l) for l in open(os.path.join(KIT, "run", "events.jsonl"))]
rep = [e for e in events if e["type"] == "stage_out_repaired"]
expect("repair: logged as stage_out_repaired", rep and "int_s0/OUTCAR" in rep[-1]["detail"] and "RUNNING" in rep[-1]["detail"], events)
brief = state["queue"][-1]["reason"] if state["queue"] else ""
expect("repair: the triage brief says what the station recovered", "copied back 3 file(s)" in brief and "stale RUNNING" in brief, brief)

write(os.path.join(T, "int_s0", "RUNNING"), "")
write(os.path.join(T, ".rcc", "jobs.tsv"), "5552\t{}\tsbatch job.sh (approved by test)\n".format(
    time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(sent))), )
with open(os.path.join(T, ".rcc", "jobs.tsv"), "a") as f:
    f.write("5553\t{}\tsbatch job.sh (approved by test)\n".format(time.strftime("%Y-%m-%dT%H:%M:%S")))
state = {"jobs": {"5552": {"state": "COMPLETED"}, "5553": {"state": "RUNNING"}}, "queue": []}
station.on_job_finished(T, meta, "5552", {"state": "COMPLETED", "exit": "0:0", "elapsed": "01:00:00"}, state, cfg)
chk = json.load(open(os.path.join(T, ".rcc", "checks", "5552.json")))
expect("repair: nothing missing, nothing recorded; RUNNING kept while another job of the task runs",
       "recovered" not in chk and os.path.exists(os.path.join(T, "int_s0", "RUNNING")), chk.get("recovered"))

# ---------- continuations after clean stops (2026-10-17) ----------

L = os.path.join(KIT, "tasks", "T902-long-relax")
STAMP = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 600))


def long_task(jobs, checks):
    """jobs: [(id, submit folder)]; checks: {id: (clean, relax energy)} for the earlier jobs' station checks."""
    if os.path.isdir(L):
        shutil.rmtree(L)
    write(os.path.join(L, ".rcc", "task.json"), json.dumps({"id": "T902-long-relax", "status": "job_running", "steps": [],
                                                            "plan": {"on_failure": {"role": "triage", "instructions": "x"}}}))
    write(os.path.join(L, ".rcc", "jobs.tsv"), "".join("{}\t{}\tsbatch {}job.sh (approved by test)\n".format(
        j, STAMP, d + "/" if d else "") for j, d in jobs))
    subs = dict(jobs)
    for j, (clean, energy) in checks.items():
        c = {"job": j, "converged": False, "reasons": ["x"], "calcs": [{"dir": (subs[j] + "/" if subs[j] else "") + "relax",
             "energy_eV": energy, "clean_stop": "relax" if clean else None, "stopped_before_limit": "LSTOP" if clean else None,
             "reasons": ["x"]}]}
        if clean:
            c["clean_stop"] = True
        write(os.path.join(L, ".rcc", "checks", "{}.json".format(j)), json.dumps(c))
    return meta_of(L)


def meta_of(task):
    return json.load(open(os.path.join(task, ".rcc", "task.json")))


def stopped_run(job, sub, energy, stopped=True, finished=True):
    """A VASP relaxation in <sub>/relax that rcc-stop-before stopped (or that failed) in job <job>."""
    d = os.path.join(L, sub, "relax") if sub else os.path.join(L, "relax")
    t = int(time.time())
    files = {"INCAR": INCAR, "OSZICAR": OSZ,
             "OUTCAR": " free  energy   TOTEN  =    {} eV\n".format(energy) + (" General timing and accounting\n" if finished else "")}
    if stopped:
        files["rcc-stop.txt"] = ("rcc-stop-before: job {} stopped the code before its time limit (margin 900 s, 9000 s left at x)\n"
                                 "asked  LSTOP at x ({}), 900 s before the limit\n".format(job, t - 600))
    for name, text in files.items():
        write(os.path.join(d, name), text, t - 300)


def finish(job, state="COMPLETED"):
    st = {"jobs": {}, "queue": []}
    station.on_job_finished(L, meta_of(L), job, {"state": state, "exit": "0:0", "elapsed": "08:00:00"}, st, dict(station.DEFAULTS))
    chk = json.load(open(os.path.join(L, ".rcc", "checks", "{}.json".format(job))))
    esc = [e for e in (json.loads(x) for x in open(os.path.join(KIT, "run", "events.jsonl")))
           if e["type"] == "escalation" and e.get("task") == "T902-long-relax" and e.get("job") == job]
    return chk, st["queue"], meta_of(L)["status"], esc


long_task([("701", ""), ("702", "triage-1")], {"701": (True, -800.0)})
stopped_run("702", "triage-1", -800.5)
chk, queue, status, esc = finish("702")
expect("clean stop: the check marks the job clean_stop", chk.get("clean_stop") is True, chk.get("reasons"))
expect("clean stop: goes to triage for a continuation, using no triage round", queue and queue[0]["role"] == "triage"
       and "clean stop 2 in a row" in queue[0]["reason"] and "doesn't use one of the 2 triage rounds" in queue[0]["reason"]
       and status == "queued" and not esc, (status, queue))
expect("clean stop: the continuation it came from isn't a triage round", station.triage_rounds(L, "702") == 0)

long_task([("701", ""), ("702", "triage-1")], {"701": (True, -800.0)})
stopped_run("702", "triage-1", -800.0004)
chk, queue, status, esc = finish("702")
expect("no progress: a continuation that lowered the energy by under 1 meV waits for Ada", status == "waiting_owner"
       and not queue and esc and "didn't lower the energy by 1 meV" in esc[0]["detail"], (status, esc))

long_task([(str(700 + i), "triage-{}".format(i - 1) if i > 1 else "") for i in range(1, 7)],
          {str(700 + i): (True, -800.0 - i) for i in range(1, 6)})
stopped_run("706", "triage-5", -810.0)
chk, queue, status, esc = finish("706")
expect("safety stop: the 6th clean stop in a row waits for Ada", status == "waiting_owner" and esc
       and esc[0]["detail"].startswith("6 clean stops in a row"), (status, esc))

long_task([("701", ""), ("702", "triage-1")], {"701": (True, -800.0)})
stopped_run("702", "triage-1", -800.5)
chk, queue, status, esc = finish("702", state="TIMEOUT")
expect("a TIMEOUT isn't a clean stop, even with rcc-stop.txt", "clean_stop" not in chk and queue and status == "queued", chk)

jobs = [("701", ""), ("702", "triage-1"), ("703", "triage-2"), ("704", "triage-3"), ("705", "triage-4")]
long_task(jobs, {"701": (True, -800.0), "702": (True, -801.0), "703": (False, None), "704": (False, None)})
expect("rounds: continuations after clean stops don't count, fixes after real failures do",
       [station.triage_rounds(L, j) for j, _ in jobs] == [0, 0, 0, 1, 2], [station.triage_rounds(L, j) for j, _ in jobs])
stopped_run("705", "triage-4", -802.0, stopped=False, finished=False)
chk, queue, status, esc = finish("705", state="FAILED")
expect("rounds: the second failed fix in a row still waits for Ada", status == "waiting_owner" and esc
       and "2 triage fixes" in esc[0]["detail"], (status, esc))
long_task(jobs, {})
expect("rounds: with no clean stops, counted as before", [station.triage_rounds(L, j) for j, _ in jobs] == [0, 1, 2, 3, 4])

# ---------- the approval card: no stop timer ----------

def card(sub, script):
    t = os.path.join(KIT, "tasks", "T903-timer")
    write(os.path.join(t, ".rcc", "task.json"), json.dumps({"id": "T903-timer"}))
    write(os.path.join(t, sub, "job.sh"), "#!/bin/bash\n#SBATCH --partition=day\n#SBATCH -t 08:00:00\n" + script)
    return (planner.check_job(t, sub) or {}).get("flags", [])


timer = "STOP=$($BIN/rcc-stop-before 20 \"$RUN/relax\")\n"
f = card(".", 'cd "$RUN/relax" && srun vasp_std\n')
expect("card: VASP with no rcc-stop-before is flagged", any(x.startswith("No stop timer: at the time limit VASP is killed mid-step")
                                                              for x in f), f)
expect("card: with rcc-stop-before, no flag", not any("stop timer" in x for x in card(".", timer + "srun vasp_std\n")))
f = card("triage-1", "mpirun pw.x -nk 4 -in scf.in > scf.out 2>&1\n")
expect("card: a triage-1/ job.sh running pw.x is flagged", any("pw.x is killed" in x for x in f), f)
f = card("cont-1", "# rcc-stop-before 20 (todo)\nsrun vasp_std  # rcc-stop-before\n")
expect("card: rcc-stop-before only in comments still flags", any("No stop timer" in x for x in f), f)
expect("card: a script that runs no DFT code isn't flagged", card("post", "cp data.x copy.x\npython3 plot.py\n") == [])

# ---------- Try again after a failed run: the step's reason goes with its job ----------

t = os.path.join(KIT, "tasks", "T904-retry")
why3 = "Jobs 801 ended (COMPLETED). Station check: 4 cells failed; use the converged triage-1/<cell> reruns."
write(os.path.join(t, ".rcc", "steps", "03-analysis.md"),
      "# T904-retry, step 3: analysis\n\n## Why you were started\n{}\n\n## Your job\nWrite the report.\n".format(why3))
write(os.path.join(t, ".rcc", "steps", "04-analysis.md"),
      "# T904-retry, step 4: analysis\n\n## Why you were started\nFollow-up requested by Ada.\n\n## Your job\nRedo it.\n")
err = {"text": "Not logged in", "sign_in": True, "turns": 1}
b = station.retry_brief(t, [({"n": 3, "brief": ".rcc/steps/03-analysis.md", "reason": why3}, err)])
expect("retry: the failed step's reason is copied with its job", why3 in b and "Write the report." in b, b)
b = station.retry_brief(t, [({"n": 3, "brief": ".rcc/steps/03-analysis.md"}, err)])
expect("retry: with no reason in task.json, it comes from the brief", "triage-1/<cell>" in b, b)
b = station.retry_brief(t, [({"n": 4, "brief": ".rcc/steps/04-analysis.md", "reason": "Follow-up requested by Ada."}, err)])
expect("retry: a bare follow-up reason isn't repeated", "Follow-up" not in b and "Step 4: Redo it." in b, b)

shutil.rmtree(ROOT)
print("\n{} failure(s), python {}".format(len(failures), sys.version.split()[0]))
sys.exit(1 if failures else 0)
