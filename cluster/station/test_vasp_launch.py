#!/usr/bin/env python3
"""Self-test for rcc-vasp, the VASP launcher that relaunches dead starts and mid-run crashes. A fake
`srun` plays one behaviour per launch from a plan: ok (OUTCAR with General timing), dead (no OUTCAR), hang (no OUTCAR,
runs on), crash (OUTCAR without General timing, OSZICAR, XDATCAR, a whole CONTCAR), crash-cut (the same with a cut-off
CONTCAR). Checks: --kill-on-bad-exit=1 added to srun unless the line sets it; mpirun left alone; dead starts relaunched;
the watchdog ends a hung launch and leaves a same-named process outside this launch alone (a shared node); a crash's
files moved to *.partN and the next launch started from its CONTCAR (POSCAR.partN keeps the old start); a cut-off
CONTCAR not used; the last launch's crash files left in place; no relaunch once STOPCAR is there; the exit status.
Run: python3 test_vasp_launch.py   (a throwaway folder under $TMPDIR; about 10 s). Python 3.6 compatible.
"""
import os
import shutil
import subprocess
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VASP = os.path.join(os.path.dirname(HERE), "bin", "rcc-vasp")
ROOT = tempfile.mkdtemp(prefix="rcc-vasp-test-")
SHIM = os.path.join(ROOT, "shim")
os.makedirs(SHIM)
os.symlink(shutil.which("sleep"), os.path.join(SHIM, "vasp_std"))    # a process named vasp_std that runs on
FAKE = r"""#!/usr/bin/env bash
echo "$(basename "$0") $*" >> launches.log
n=$(wc -l < launches.log | tr -d ' ')
case "$(sed -n "${n}p" plan)" in
  ok)    printf ' vasp.6.1.1\n General timing and accounting informations for this job:\n' > OUTCAR; exit 0 ;;
  dead)  : > OUTCAR; echo "Error reading item NCSHMEM from file INCAR." >&2; exit 1 ;;
  none)  echo "Error reading item NCORE from file INCAR." >&2; exit 0 ;;
  hang)  exec vasp_std 30 ;;
  crash) printf ' vasp.6.1.1\n' > OUTCAR; echo "   1 F= -.1E+03 E0= -.1E+03" > OSZICAR; echo frame > XDATCAR
         sed 's/^0.5 0.5 0.5$/0.5 0.5 0.52/' POSCAR > CONTCAR; printf '\n0 0 0\n0 0 0\n' >> CONTCAR
         echo "Cannot open file 'INCAR': Input/output error" >&2; exit 2 ;;
  crash-cut) printf ' vasp.6.1.1\n' > OUTCAR; : > OSZICAR; head -n 8 POSCAR > CONTCAR; exit 2 ;;
esac
"""
for name in ("srun", "mpirun"):
    with open(os.path.join(SHIM, name), "w") as f:
        f.write(FAKE)
    os.chmod(os.path.join(SHIM, name), 0o755)
POSCAR = "test\n1.0\n4 0 0\n0 4 0\n0 0 4\nBa Ti\n1 1\nDirect\n0 0 0\n0.5 0.5 0.5\n"
failures = []


def expect(label, cond, detail=""):
    print("{} {}{}".format("ok  " if cond else "FAIL", label, "" if cond else "  -> " + str(detail)[:400]))
    if not cond:
        failures.append(label)


def run(name, plan, args=("srun", "vasp_std"), opts=(), stopcar=False, outcar=None):
    d = os.path.join(ROOT, "task", name)
    os.makedirs(d)
    if outcar is not None:                                  # an earlier run's OUTCAR (a continuation)
        with open(os.path.join(d, "OUTCAR"), "w") as f:
            f.write(outcar)
        old = time.time() - 7200
        os.utime(os.path.join(d, "OUTCAR"), (old, old))
    with open(os.path.join(d, "POSCAR"), "w") as f:
        f.write(POSCAR)
    old = time.time() - 3600
    os.utime(os.path.join(d, "POSCAR"), (old, old))
    with open(os.path.join(d, "plan"), "w") as f:
        f.write("\n".join(plan) + "\n")
    if stopcar:
        with open(os.path.join(d, "STOPCAR"), "w") as f:
            f.write("LSTOP = .TRUE.\n")
    env = dict(os.environ, PATH=SHIM + os.pathsep + os.environ["PATH"], RCC_VASP_PAUSE="0")
    t = time.time()
    p = subprocess.run([VASP] + list(opts) + list(args), cwd=d, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
    log = open(os.path.join(d, "launches.log")).read().splitlines() if os.path.exists(os.path.join(d, "launches.log")) else []
    return d, p.returncode, log, p.stderr, time.time() - t


def read(d, name):
    p = os.path.join(d, name)
    return open(p).read() if os.path.exists(p) else None


try:
    d, rc, log, err, _ = run("ok", ["ok"])
    expect("a clean launch: exit 0, one launch", rc == 0 and len(log) == 1, (rc, log))
    expect("srun gets --kill-on-bad-exit=1", log[:1] == ["srun --kill-on-bad-exit=1 vasp_std"], log)
    expect("a clean launch prints nothing", "rcc-vasp" not in err, err)

    d, rc, log, err, _ = run("own-flag", ["ok"], args=("srun", "--kill-on-bad-exit=0", "-n", "8", "vasp_std"))
    expect("a line that sets --kill-on-bad-exit is left as is", log == ["srun --kill-on-bad-exit=0 -n 8 vasp_std"], log)
    d, rc, log, err, _ = run("mpirun", ["ok"], args=("mpirun", "vasp_std"))
    expect("mpirun is left as is", log == ["mpirun vasp_std"], log)

    d, rc, log, err, _ = run("dead", ["dead", "dead", "ok"])
    expect("two dead starts, then a finish: exit 0 after 3 launches", rc == 0 and len(log) == 3, (rc, log, err))
    expect("dead starts are named in the log", err.count("left no OUTCAR") == 2 and "launch 3 finished" in err, err)
    expect("dead starts leave no .part files", not [f for f in os.listdir(d) if ".part" in f], os.listdir(d))

    OLD = " vasp.6.1.1\n General timing and accounting informations for this job:\n"
    d, rc, log, err, _ = run("stale", ["none", "ok"], outcar=OLD)
    expect("an earlier run's finished OUTCAR doesn't pass for a dead start's: relaunched", rc == 0 and len(log) == 2
           and "left no OUTCAR (the one here is an earlier run's)" in err, (rc, log, err))
    d, rc, log, err, _ = run("stale-last", ["none"], opts=("--launches", "1"), outcar=OLD)
    expect("a dead last launch beside an earlier finished OUTCAR: exit 1", rc == 1 and read(d, "OUTCAR") == OLD, (rc, err))
    d, rc, log, err, _ = run("stale-crash", ["none", "ok"], outcar=" vasp.6.1.1\n")
    expect("an earlier run's unfinished OUTCAR isn't taken for a crash: no .part files, POSCAR kept", rc == 0
           and not [f for f in os.listdir(d) if ".part" in f] and read(d, "POSCAR") == POSCAR, (rc, os.listdir(d), err))
    d, rc, log, err, took = run("stale-hang", ["hang", "ok"], opts=("--watch", "2"), outcar=OLD)
    expect("the watchdog ends a hung launch beside an earlier run's OUTCAR", rc == 0 and len(log) == 2 and took < 15,
           (rc, log, took, err))

    decoy = subprocess.Popen([os.path.join(SHIM, "vasp_std"), "30"])       # another job's VASP on a shared node
    try:
        d, rc, log, err, took = run("hang", ["hang", "ok"], opts=("--watch", "2"))
        expect("the watchdog ends a hung launch, the next one finishes", rc == 0 and len(log) == 2 and took < 15,
               (rc, log, took, err))
        expect("the watchdog says so", "no OUTCAR after 2 s, ending it" in err, err)
        expect("a same-named process outside the launch is left alone", decoy.poll() is None)
    finally:
        decoy.kill()

    d, rc, log, err, _ = run("crash", ["crash", "ok"])
    expect("a crash mid-run, then a finish: exit 0 after 2 launches", rc == 0 and len(log) == 2, (rc, log, err))
    expect("the crash's OUTCAR, OSZICAR and XDATCAR become *.part1",
           all(os.path.exists(os.path.join(d, f + ".part1")) for f in ("OUTCAR", "OSZICAR", "XDATCAR"))
           and "General timing" not in read(d, "OUTCAR.part1"), os.listdir(d))
    expect("the final OUTCAR is the finished launch's", "General timing" in (read(d, "OUTCAR") or ""))
    expect("launch 2 starts from the crash's CONTCAR", "0.5 0.5 0.52" in read(d, "POSCAR") and read(d, "POSCAR.part1") == POSCAR,
           (read(d, "POSCAR"), read(d, "POSCAR.part1")))
    expect("the log shows the last OSZICAR line", "rcc-vasp:      1 F=" in err, err)

    d, rc, log, err, _ = run("crash-cut", ["crash-cut", "ok"])
    expect("a cut-off CONTCAR is not used", rc == 0 and read(d, "POSCAR") == POSCAR and read(d, "POSCAR.part1") is None,
           (rc, read(d, "POSCAR")))

    d, rc, log, err, _ = run("last", ["crash", "crash"], opts=("--launches", "2"))
    expect("crashes on every launch: exit 1 after the last", rc == 1 and len(log) == 2, (rc, log))
    expect("the last launch's crash files stay in place", read(d, "OUTCAR") is not None and read(d, "OSZICAR") is not None
           and read(d, "OUTCAR.part2") is None and read(d, "OUTCAR.part1") is not None, os.listdir(d))
    expect("no launches left is said", "launch 2 ended without General timing (exit 2); no launches left" in err, err)

    d, rc, log, err, _ = run("stopped", ["dead", "ok"], stopcar=True)
    expect("no relaunch once STOPCAR is there", rc == 1 and len(log) == 1 and "stop point has passed" in err, (rc, log, err))

    for bad in (["--launches", "x", "srun"], ["--watch", "0", "srun"], ["--launches"], []):
        p = subprocess.run([VASP] + bad, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        expect("refused: rcc-vasp {}".format(" ".join(bad)), p.returncode == 2)
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("\n{} failure(s)".format(len(failures)) if failures else "\nall passed")
raise SystemExit(1 if failures else 0)
