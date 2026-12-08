#!/usr/bin/env python3
"""Self-test for the planner's SCF step counts: whether a cell holds vacuum (usage.vacuum_dirs), and the static
run's step count taken from ledger records of similar cells (usage.similar_static, through planned_steps and
rcc-usage plan's estimate). 2026-12-08: a 160-atom perovskite slab (part2/bare-4x4-g16) was sized on the
ledger's 15 SCF steps, mostly 5-atom bulk cells, got a 2 h cap and stopped after 36 of about 46.
Run: python3 test_steps.py   (creates a throwaway folder under $TMPDIR). Python 3.6 compatible.
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import usage  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="rcc-steps-test-")
failures = []


def folder(name, files):
    d = os.path.join(ROOT, name)
    os.makedirs(d, exist_ok=True)
    for fname, text in files.items():
        path = os.path.join(d, fname)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
    return d


def expect(label, cond, detail=""):
    print("{} {}{}".format("ok  " if cond else "FAIL", label, "" if cond else "  -> " + str(detail)[:300]))
    if not cond:
        failures.append(label)


BULK_IN = """&CONTROL
   calculation = 'scf', prefix = 'sto', outdir = './outdir', pseudo_dir = './'
/
&SYSTEM
   ibrav = 1, celldm(1) = 7.38, nat = 5, ntyp = 3, ecutwfc = 50, ecutrho = 400
/
&ELECTRONS
/
ATOMIC_SPECIES
Sr 87.62 Sr.UPF
Ti 47.867 Ti.UPF
O  15.999 O.UPF
ATOMIC_POSITIONS {crystal}
Sr 0.0 0.0 0.0
Ti 0.5 0.5 0.5
O  0.5 0.5 0.0
O  0.5 0.0 0.5
O  0.0 0.5 0.5
K_POINTS {automatic}
6 6 6 0 0 0
"""
# TiO2 / SrO / TiO2 1x1 slab, about 19 Å of vacuum along c
SLAB_IN = """&CONTROL
   calculation = 'scf', prefix = 'slab', outdir = './outdir', pseudo_dir = './'
/
&SYSTEM
   ibrav = 0, nat = 8, ntyp = 3, ecutwfc = 50, ecutrho = 400
/
&ELECTRONS
/
ATOMIC_SPECIES
Sr 87.62 Sr.UPF
Ti 47.867 Ti.UPF
O  15.999 O.UPF
CELL_PARAMETERS {angstrom}
3.905 0.0 0.0
0.0 3.905 0.0
0.0 0.0 22.81
ATOMIC_POSITIONS {angstrom}
Ti 0.0    0.0    0.0
O  1.9525 0.0    0.0
O  0.0    1.9525 0.0
Sr 1.9525 1.9525 1.9525
O  0.0    0.0    1.9525
Ti 0.0    0.0    3.905
O  1.9525 0.0    3.905
O  0.0    1.9525 3.905
K_POINTS {automatic}
6 6 1 0 0 0
"""
SLAB_POSCAR = """ABO3 slab
1.0
3.905 0.0 0.0
0.0 3.905 0.0
0.0 0.0 22.81
Ti O Sr
2 5 1
Cartesian
0.0 0.0 0.0
0.0 0.0 3.905
1.9525 0.0 0.0
0.0 1.9525 0.0
0.0 0.0 1.9525
1.9525 0.0 3.905
0.0 1.9525 3.905
1.9525 1.9525 1.9525
"""

# ---------- vacuum ----------

cube = lambda a: [[a, 0.0, 0.0], [0.0, a, 0.0], [0.0, 0.0, a]]
expect("vacuum: a bulk perovskite has none", usage.cell_vacuum("qe", folder("bulk", {"scf.in": BULK_IN}), "scf.in") == 0)
expect("vacuum: a slab with ~19 Å along c has one direction", usage.cell_vacuum("qe", folder("slab", {"scf.in": SLAB_IN}), "scf.in") == 1)
expect("vacuum: a VASP slab (POSCAR) has one direction", usage.cell_vacuum("vasp", folder("slab-vasp", {"POSCAR": SLAB_POSCAR})) == 1)
expect("vacuum: H2 in a 10 Å box has three", usage.vacuum_dirs(cube(10.0), [[0, 0, 0], [0, 0, 0.074]]) == 3)
hexa = [[2.46, 0.0, 0.0], [-1.23, 2.1304, 0.0], [0.0, 0.0, 6.7]]           # AB graphite: 3.35 Å between sheets
expect("vacuum: graphite's 3.35 Å between sheets isn't vacuum",
       usage.vacuum_dirs(hexa, [[0, 0, 0.25], [1 / 3.0, 2 / 3.0, 0.25], [0, 0, 0.75], [2 / 3.0, 1 / 3.0, 0.75]]) == 0)
expect("vacuum: a one-atom cell in a 4 Å cube isn't vacuum", usage.vacuum_dirs(cube(4.0), [[0.5, 0.5, 0.5]]) == 0)
expect("vacuum: no positions, no answer", usage.vacuum_dirs(cube(4.0), []) is None and usage.cell_vacuum("qe", ROOT, "none.in") is None)
pq = usage.planned_qe(os.path.join(ROOT, "slab"), "scf.in")
expect("plan: a pw.x slab input is planned with vacuum", pq["vacuum_dirs"] == 1 and pq["natoms"] == 8, pq.get("vacuum_dirs"))
pv = usage.planned_vasp(folder("slab-vasp-plan", {"POSCAR": SLAB_POSCAR, "INCAR": "ENCUT = 500\n"}))
expect("plan: a VASP slab is planned with vacuum", pv["vacuum_dirs"] == 1, pv.get("vacuum_dirs"))

# A record from before vacuum_dirs was recorded: read from the input in its task folder.
tasks = os.path.join(ROOT, "tasks")
folder("tasks/SLB004-slab/part2/g16", {"g16.in": SLAB_IN})
real_tasks, usage.TASKS = usage.TASKS, tasks
old = {"task": "SLB004-slab", "dir": "part2/g16", "file": "g16.out", "code": "qe", "system": {"natoms": 8}}
expect("record: an old pw.x record's vacuum read from its input", usage.record_vacuum(old) == 1)
gone = {"task": "SLB004-slab", "dir": "part2/g99", "file": "g99.out", "code": "qe", "system": {}}
expect("record: an old record whose folder is gone is unknown", usage.record_vacuum(gone) is None)
expect("record: a new record carries its own", usage.record_vacuum({"system": {"vacuum_dirs": 3}}) == 3)
usage.TASKS = real_tasks

# ---------- SCF steps from similar cells ----------

STO = {"Sr": 1, "Ti": 1, "O": 3}


def rec(task, natoms, species, vac, scf, ionic=1, calc="scf", code="qe"):
    return {"task": task, "dir": ".", "file": "scf.out", "code": code, "calc": calc,
            "system": {"natoms": natoms, "species": species, "vacuum_dirs": vac}, "run": {"scf_steps": scf, "ionic_steps": ionic}}


bulk = [rec("LAB006", 5, STO, 0, n) for n in (14, 14, 15, 15, 14)]                 # a bulk perovskite, 5 atoms
molecules = [rec("LIGA001", 92, {"C": 1, "H": 1, "N": 1, "O": 1}, 3, n) for n in (40, 43, 45, 48, 51, 58)]
sheet = [rec("SHT007", 364, {"C": 1}, 1, 19)]                                         # a large carbon sheet, converges fast
small = [rec("SLB004", 10, STO, 1, n) for n in (35, 38, 35)]                         # 1x1 slab
stopped = rec("SLB004", 160, STO, 1, 35, ionic=0)                                  # the 4x4 slab cut at its 2 h cap
big = rec("SLB004", 200, STO, 1, 48)                                               # the converged 5x4 slab
slab160 = {"calc": "scf", "code": "qe", "natoms": 160, "species": STO, "vacuum_dirs": 1, "nelm": 100, "nsw": 0}

steps, how = usage.planned_steps(slab160, bulk + molecules + sheet + small + [stopped])
expect("steps: a 160-atom slab sized from cells with vacuum of comparable size, not the bulk 15",
       steps == 45 and "7 records with vacuum (comparable size)" in how, (steps, how))
steps, how = usage.planned_steps(slab160, bulk + molecules + sheet + small + [stopped, big])
expect("steps: a converged slab of the same elements and size takes precedence", steps == 48 and "same elements, comparable size" in how,
       (steps, how))
steps, how = usage.planned_steps(slab160, bulk + [stopped])
expect("steps: a run stopped short doesn't count; no records with vacuum: 45 assumed",
       steps == usage.VACUUM_SCF_STEPS and "assumed" in how, (steps, how))
steps, how = usage.planned_steps(slab160, bulk + small)
expect("steps: the same slab 16x smaller (35) is raised to the vacuum floor", steps == usage.VACUUM_SCF_STEPS
       and "gave 35" in how and "assumed" in how, (steps, how))
steps, how = usage.planned_steps(dict(slab160, natoms=10), bulk + small + molecules)
expect("steps: a 1x1 slab from its own kind of cell (35), no floor", steps == 35 and "same elements, comparable size" in how, (steps, how))
steps, how = usage.planned_steps(dict(slab160, natoms=5, vacuum_dirs=0), bulk + molecules + small + [big])
expect("steps: a bulk perovskite from bulk records only", steps == 14 and "bulk records" in how, (steps, how))
steps, how = usage.planned_steps(dict(slab160, natoms=2, species={"C": 1}), bulk + [rec("SHT001", 2, {"C": 1}, 1, 13)] * 3)
expect("steps: a carbon sheet from other carbon sheets (13), no floor", steps == 13, (steps, how))
steps, how = usage.planned_steps(dict(slab160, vacuum_dirs=None), bulk + molecules)
expect("steps: a cell that couldn't be read keeps the old rule (every scf record)", how == "as in similar records" and steps == 40,
       (steps, how))
steps, how = usage.planned_steps(dict(slab160, nelm=8), bulk + molecules)
expect("steps: a fixed step count (scaling test) still wins", steps == 8 and how == "NELM = 8", (steps, how))
relax = dict(slab160, calc="relax", nsw=50)
steps, how = usage.planned_steps(relax, bulk + molecules + sheet + [rec("X", 160, STO, 1, 1287, ionic=70, calc="relax")])
expect("steps: a slab relaxation's first ionic step from the similar cells",
       "first 45, as 7 records with vacuum" in how and steps > 45 + 19 * 6, (steps, how))
vbulk = [rec("T00{}".format(i), 5, STO, 0, 16, calc="static", code="vasp") for i in range(3)]
steps, how = usage.planned_steps(dict(slab160, code="vasp", calc="static", nelm=60), vbulk)
expect("steps: a VASP slab with only bulk statics: 45 assumed", steps == usage.VACUUM_SCF_STEPS and "assumed" in how, (steps, how))

# Through rcc-usage plan's estimate: a slab's steps (and the walltime) from the slab records.
import plan  # noqa: E402


def full(task, natoms, vac, scf, ionic=1):
    r = rec(task, natoms, STO, vac, scf, ionic)
    r["system"].update({"volume_A3": 59.56 * natoms / 5.0 * (4 if vac else 1), "encut_eV": 680.3, "npw": 900 * natoms,
                        "nbands": 4 * natoms, "nkpts": 20, "kmesh_points": 216, "ispin": 1, "nkpts_full": 216})
    r.update({"class": "semilocal", "job": "1", "slurm": {}, "parallel": {"ranks": 48, "kpar": 2},
              "norm": {"s_per_scf": 2.0 * natoms / 5.0}})
    r["run"].update({"elapsed_s": 2.0 * natoms / 5.0 * scf, "mem_rank_kb": 400000})
    return r


ledger = [full("LAB006", 5, 0, n) for n in (14, 14, 15)] + [full("SLB004", 10, 1, n) for n in (35, 37, 38)]
est = plan.estimate(os.path.join(ROOT, "slab"), ledger)[0]
expect("rcc-usage plan: the 8-atom slab takes the slabs' 37 SCF steps", est.get("steps") == 37 and "with vacuum" in est.get("steps_how", ""),
       {k: est.get(k) for k in ("steps", "steps_how", "why")})
est = plan.estimate(os.path.join(ROOT, "bulk"), ledger)[0]
expect("rcc-usage plan: the bulk perovskite keeps the bulk 14", est.get("steps") == 14 and "bulk" in est.get("steps_how", ""),
       {k: est.get(k) for k in ("steps", "steps_how", "why")})

shutil.rmtree(ROOT)
print("\n{} failure(s), python {}".format(len(failures), sys.version.split()[0]))
sys.exit(1 if failures else 0)
