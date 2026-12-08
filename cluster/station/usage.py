"""Job resource ledger: what each finished control-center calculation used, plus the system
descriptors needed to scale that to another system, supercell or project (no model involved).

One JSON line per calculation folder (per pw.x output for QE) goes to run/usage.jsonl. The
ledger lives in the kit, not in a task, so it carries across projects on this cluster.

Per-calculation time and memory come from the code's own output (OUTCAR, pw.x .out); Slurm's
numbers (sacct) go alongside, per job or per array element. Scaling rules used by `like`:

- Plane waves  Npw ~ volume * ENCUT^1.5; bands Nb ~ atoms (same composition); k-points by mesh.
- Semilocal time per SCF step = c0 + c1 * Nk*Nb*Npw*log(Npw) * (1 + Nb/400) / ranks, fitted over
  the bucket: c0 is the fixed cost per step that dominates small cells, and the (1 + Nb/400)
  factor stands in for the Nb^2 subspace work that takes over in large cells. With too few
  records to fit, it scales the nearest record by whichever of Nk*Nb*Npw*log(Npw) and
  Nk*Nb^2*Npw grows faster (conservative).
- Hybrid (HSE/PBE0) time per SCF step ~ Nk*Nk_full*Nb^2*Npw*log(Npw).
- Memory per rank = baseline + wavefunctions, wavefunctions ~ Nk*Nb*Npw*ISPIN / ranks.
- SOC and hybrids are kept in their own buckets (SOC roughly doubles bands and spinor size).

Never reads POTCARs (OUTCAR's "POTCAR:" identity lines give the datasets).
Python 3.6 compatible, stdlib only.
"""
import glob
import itertools
import json
import math
import os
import re
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qe_io  # noqa: E402
import vasp_check  # noqa: E402

RCC_HOME = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TASKS = os.path.join(RCC_HOME, "tasks")
LEDGER = os.path.join(RCC_HOME, "run", "usage.jsonl")
BOHR3_A3 = 0.529177210903 ** 3
TERMINAL = {"COMPLETED", "FAILED", "TIMEOUT", "OUT_OF_MEMORY", "CANCELLED", "NODE_FAIL",
            "PREEMPTED", "BOOT_FAIL", "DEADLINE"}


# ---------- small helpers ----------

def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def cluster_name():
    if os.environ.get("RCC_CLUSTER"):
        return os.environ["RCC_CLUSTER"]
    env = os.path.join(RCC_HOME, "config", "local.env")
    if os.path.isfile(env):
        with open(env) as f:
            text = f.read()
        m = re.findall(r'^RCC_CLUSTER="([a-z0-9_-]+)"', text, re.M)        # written by hub/deploy.sh
        if m:
            return m[-1]
        m = re.match(r"#\s*(\w+)", text)                                  # older kits: the first line names it
        if m:
            return m.group(1).lower()
    return socket.getfqdn().split(".")[1] if "." in socket.getfqdn() else socket.gethostname()


def num(text, cast=float):
    try:
        return cast(text)
    except (TypeError, ValueError):
        return None


def kb(text):
    """sacct memory ('1496428K', '3.2G', '512M', '16G') -> kB."""
    m = re.match(r"^([\d.]+)([KMGT]?)", text or "")
    if not m:
        return None
    scale = {"": 1.0 / 1024, "K": 1, "M": 1024, "G": 1024 ** 2, "T": 1024 ** 3}[m.group(2)]
    return round(float(m.group(1)) * scale)


def qe_seconds(text):
    """pw.x clock ('4m57.46s', '1h 2m', '2d 3h') -> seconds."""
    total, seen = 0.0, False
    for value, unit in re.findall(r"([\d.]+)\s*([dhms])", text):
        total += float(value) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit]
        seen = True
    return round(total, 2) if seen else None


def hms(text):
    """Slurm '1-02:03:04' / '01:00:00' / '30:00' -> seconds."""
    if not text or text in ("UNLIMITED", "Partition_Limit"):
        return None
    days, _, rest = text.rpartition("-")
    parts = [int(p) for p in rest.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return (int(days) if days else 0) * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2]


def element_of(symbol):
    return re.match(r"[A-Z][a-z]?", symbol).group(0) if re.match(r"[A-Z]", symbol or "") else symbol


def formula(species):
    return "".join("{}{}".format(el, n if n != 1 else "") for el, n in species.items()) or None


# ---------- VASP ----------

def vasp_class(hybrid, soc):
    return ("hybrid-soc" if soc else "hybrid") if hybrid else ("soc" if soc else "semilocal")


def vasp_functional(incar, hybrid, hfscreen):
    if hybrid:
        if hfscreen and abs(hfscreen - 0.2) < 0.01:
            return "HSE06"
        if hfscreen and abs(hfscreen - 0.3) < 0.01:
            return "HSE03"
        return "PBE0" if not hfscreen else "hybrid"
    gga = incar.get("GGA", "").upper()
    if incar.get("METAGGA"):
        return incar["METAGGA"].upper()
    return {"PS": "PBEsol", "RP": "RPBE", "PE": "PBE", "": "PBE"}.get(gga, gga)


def scan_vasp(calc_dir):
    path = os.path.join(calc_dir, "OUTCAR")
    if not os.path.isfile(path):
        return None
    incar = vasp_check.read_incar(os.path.join(calc_dir, "INCAR"))
    d = {"code": "vasp", "version": None, "ranks": None, "nodes": None, "kpar": None, "ncore": None,
         "datasets": [], "counts": [], "natoms": None, "nelect": None, "nkpts": None,
         "nkpts_full": None, "nbands": None, "ispin": None, "encut": None, "nplwv": None,
         "npw": None, "volume": None, "hybrid": None, "hfscreen": None, "soc": None,
         "ionic_steps": 0, "scf_steps": 0, "elapsed_s": None, "cpu_s": None,
         "mem_rank_kb": None, "finished": False}
    with open(path, errors="replace") as f:
        for line in f:
            if d["version"] is None and line.startswith(" vasp."):
                d["version"] = line.split()[0][5:]
            elif "mpi-ranks, on" in line:              # VASP 6.2+: running  8 mpi-ranks, on  1 nodes
                m = re.search(r"running\s+(\d+)\s+mpi-ranks, on\s+(\d+) nodes", line)
                if m:
                    d["ranks"], d["nodes"] = int(m.group(1)), int(m.group(2))
            elif "total cores" in line and d["ranks"] is None:   # VASP 5.4 / 6.1: running on 24 total cores
                m = re.search(r"running on\s+(\d+) total cores", line)
                if m:
                    d["ranks"] = int(m.group(1))
            elif line.startswith(" distrk:"):
                m = re.search(r"(\d+) groups", line)
                d["kpar"] = int(m.group(1)) if m else d["kpar"]
            elif line.startswith(" distr:") and d["ncore"] is None:
                m = re.search(r"one band on(?: NCORE=)?\s*(\d+) cores", line)
                d["ncore"] = int(m.group(1)) if m else None
            elif line.startswith(" POTCAR:") and not d["counts"]:
                parts = line.split()
                if len(parts) >= 3:
                    d["datasets"].append(parts[2])
            elif "ions per type =" in line and not d["counts"]:
                d["counts"] = [int(x) for x in line.split("=")[1].split()]
            elif "NIONS =" in line and d["natoms"] is None:
                d["natoms"] = num(line.split("NIONS =")[1].split()[0], int)
            elif line.strip().startswith("NELECT =") and d["nelect"] is None:
                d["nelect"] = num(line.split("=")[1].split()[0])
            elif "NKPTS =" in line and d["nkpts"] is None:
                m = re.search(r"NKPTS =\s*(\d+).*NKDIM =\s*(\d+).*NBANDS=\s*(\d+)", line)
                if m:
                    d["nkpts"], d["nkpts_full"], d["nbands"] = (int(g) for g in m.groups())
            elif line.strip().startswith("ISPIN") and d["ispin"] is None:
                d["ispin"] = num(line.split("=")[1].split()[0], int)
            elif "ENCUT  =" in line and d["encut"] is None:
                d["encut"] = num(line.split("=")[1].split()[0])
            elif "NPLWV =" in line and d["nplwv"] is None:
                d["nplwv"] = num(line.split("NPLWV =")[1].split()[0], int)
            elif "maximum number of plane-waves:" in line and d["npw"] is None:
                d["npw"] = num(line.split(":")[1].split()[0], int)
            elif "volume of cell :" in line and d["volume"] is None:
                d["volume"] = num(line.split(":")[1].split()[0])
            elif line.strip().startswith("LHFCALC =") and "Hartree Fock" in line:
                d["hybrid"] = line.split("=")[1].split()[0].upper().startswith(("T", ".T"))
            elif line.strip().startswith("HFSCREEN=") and d["hfscreen"] is None:
                d["hfscreen"] = num(line.split("=")[1].split()[0])
            elif line.strip().startswith("LSORBIT =") and "spin-orbit" in line:
                d["soc"] = line.split("=")[1].split()[0].upper().startswith(("T", ".T"))
            elif "- Iteration" in line:
                m = re.search(r"Iteration\s+(\d+)\(\s*(\d+)\)", line)
                if m:
                    d["ionic_steps"] = max(d["ionic_steps"], int(m.group(1)))
                    d["scf_steps"] += 1
            elif "General timing and accounting" in line:
                d["finished"] = True
            elif "Total CPU time used (sec):" in line:
                d["cpu_s"] = num(line.split(":")[1].split()[0])
            elif "Elapsed time (sec):" in line:
                d["elapsed_s"] = num(line.split(":")[1].split()[0])
            elif "Maximum memory used (kb):" in line:
                d["mem_rank_kb"] = num(line.split(":")[1].split()[0].rstrip("."))
    n_types = len(d["counts"])
    names = d["datasets"][:n_types] if n_types else d["datasets"]
    species = {}
    for name, count in zip(names, d["counts"]):
        species[element_of(name)] = species.get(element_of(name), 0) + count
    hybrid = bool(d["hybrid"] if d["hybrid"] is not None else incar.get("LHFCALC", "").upper().startswith((".T", "T")))
    soc = bool(d["soc"] if d["soc"] is not None else incar.get("LSORBIT", "").upper().startswith((".T", "T")))
    calc = "non-scf" if vasp_check.as_int(incar.get("ICHARG"), 0) >= 10 else (
        "relax" if vasp_check.as_int(incar.get("NSW"), 0) > 0 and vasp_check.as_int(incar.get("IBRION"), 0) != -1
        else "static")
    return {"code": "vasp", "version": d["version"], "file": None, "calc": calc,
            "class": vasp_class(hybrid, soc), "functional": vasp_functional(incar, hybrid, d["hfscreen"]),
            "finished": d["finished"],
            "system": {"formula": formula(species), "species": species, "datasets": names,
                       "natoms": d["natoms"], "volume_A3": d["volume"], "nelect": d["nelect"],
                       "nbands": d["nbands"], "nkpts": d["nkpts"], "nkpts_full": d["nkpts_full"],
                       "kmesh_points": kmesh_points(calc_dir), "ispin": d["ispin"] or 1,
                       "encut_eV": d["encut"], "npw": d["npw"], "nplwv": d["nplwv"],
                       "vacuum_dirs": cell_vacuum("vasp", calc_dir)},
            "parallel": {"ranks": d["ranks"], "nodes": d["nodes"], "kpar": d["kpar"] or 1, "ncore": d["ncore"]},
            "run": {"elapsed_s": d["elapsed_s"], "cpu_s": d["cpu_s"], "ionic_steps": d["ionic_steps"],
                    "scf_steps": d["scf_steps"], "mem_rank_kb": d["mem_rank_kb"],
                    "mem_note": "VASP 'Maximum memory used' is per MPI rank (rank 0)"}}


def kmesh_points(calc_dir):
    """Points in the full k-mesh (automatic KPOINTS), or the listed/line-mode count."""
    path = os.path.join(calc_dir, "KPOINTS")
    if not os.path.isfile(path):
        return None
    lines = [l.strip() for l in open(path, errors="replace").read().splitlines()]
    if len(lines) < 3:
        return None
    n = num((lines[1].split() or ["x"])[0], int)
    mode = lines[2][:1].upper()
    if n == 0 and mode in ("G", "M") and len(lines) > 3:
        mesh = [num(x, int) for x in lines[3].split()[:3]]
        return mesh[0] * mesh[1] * mesh[2] if all(mesh) and len(mesh) == 3 else None
    if mode == "L" and n:                          # line mode: n points per segment
        segs = len([l for l in lines[4:] if l and not l.startswith("!")]) // 2
        return n * segs if segs else None
    return n or None


# ---------- Quantum ESPRESSO ----------

def qe_flag(text, key):
    m = re.search(r"\b{}\s*=\s*\.?(\w)".format(key), text, re.I)
    return bool(m) and m.group(1).lower() == "t"


def scan_qe(calc_dir, name):
    out = os.path.join(calc_dir, name[:-3] + ".out")
    if not os.path.isfile(out):
        return None
    text_in = open(os.path.join(calc_dir, name), errors="replace").read(200000)
    nspin = num((re.search(r"\bnspin\s*=\s*(\d)", text_in, re.I) or [None, "1"])[1], int)
    soc = qe_flag(text_in, "lspinorb") or qe_flag(text_in, "noncolin")
    dft = (re.search(r"input_dft\s*=\s*['\"]([\w-]+)", text_in, re.I) or [None, ""])[1].lower()
    calc = (re.search(r"calculation\s*=\s*['\"]([\w-]+)", text_in, re.I) or [None, "scf"])[1].lower()
    d = {"version": None, "ranks": None, "nodes": None, "npool": 1, "natoms": None, "nelect": None,
         "nbands": None, "nkpts": None, "ecutwfc": None, "ecutrho": None, "volume": None, "xc": None,
         "npw": None, "nplwv": None, "ionic_steps": 0, "scf_steps": 0, "elapsed_s": None, "cpu_s": None,
         "mem_rank_mb": None, "mem_total_mb": None, "finished": False, "exx": False}
    species, positions = {}, 0
    with open(out, errors="replace") as f:
        for line in f:
            s = line.strip()
            if s.startswith("Program PWSCF v."):
                d["version"] = s.split()[2][2:]
            elif "running on" in s and "processors" in s:
                d["ranks"] = num(re.search(r"running on\s+(\d+)", s).group(1), int)
            elif s.startswith("Number of MPI processes:"):
                d["ranks"] = num(s.split(":")[1].split()[0], int)
            elif s.startswith("MPI processes distributed on"):
                d["nodes"] = num(s.split("on")[1].split()[0], int)
            elif s.startswith("K-points division:"):
                d["npool"] = num(s.split("=")[1].split()[0], int) or 1
            elif s.startswith("number of atoms/cell") and d["natoms"] is None:
                d["natoms"] = num(s.split("=")[1].split()[0], int)
            elif s.startswith("number of electrons") and d["nelect"] is None:
                d["nelect"] = num(s.split("=")[1].split()[0])
            elif s.startswith("number of Kohn-Sham states") and d["nbands"] is None:
                d["nbands"] = num(s.split("=")[1].split()[0], int)
            elif s.startswith("kinetic-energy cutoff") and d["ecutwfc"] is None:
                d["ecutwfc"] = num(s.split("=")[1].split()[0])
            elif s.startswith("charge density cutoff") and d["ecutrho"] is None:
                d["ecutrho"] = num(s.split("=")[1].split()[0])
            elif s.startswith("number of k points=") and d["nkpts"] is None:
                d["nkpts"] = num(s.split("=")[1].split()[0], int)
            elif s.startswith("unit-cell volume") and d["volume"] is None:
                d["volume"] = round(num(s.split("=")[1].split()[0]) * BOHR3_A3, 4)
            elif s.startswith("Exchange-correlation=") and d["xc"] is None:
                d["xc"] = s.split("=", 1)[1].strip()
            elif "EXX" in s and ("fraction" in s or "self-consistency" in s):
                d["exx"] = True
            elif s.startswith("Sum") and d["npw"] is None:
                cols = s.split()
                if len(cols) >= 7:
                    d["npw"] = num(cols[6], int)
            elif "FFT dimensions:" in s and d["nplwv"] is None:
                m = re.search(r"\(\s*(\d+),\s*(\d+),\s*(\d+)\)", s)
                if m:
                    d["nplwv"] = int(m.group(1)) * int(m.group(2)) * int(m.group(3))
            elif "tau(" in s and d["natoms"] and positions < d["natoms"]:
                el = element_of(s.split()[1])
                species[el] = species.get(el, 0) + 1
                positions += 1
            elif s.startswith("iteration #"):
                d["scf_steps"] += 1
            elif s.startswith("!"):
                d["ionic_steps"] += 1
            elif s.startswith("Estimated max dynamical RAM per process"):
                d["mem_rank_mb"] = qe_mb(s)
            elif s.startswith("Estimated total dynamical RAM"):
                d["mem_total_mb"] = qe_mb(s)
            elif s.startswith("PWSCF") and "WALL" in s:
                m = re.search(r":\s*(.*)CPU\s*(.*)WALL", s)
                if m:
                    d["cpu_s"], d["elapsed_s"] = qe_seconds(m.group(1)), qe_seconds(m.group(2))
            elif "JOB DONE." in s:
                d["finished"] = True
    hybrid = d["exx"] or dft in HYBRIDS or bool(re.search(r"\bHSE|PBE0|B3LYP", d["xc"] or ""))
    nk_full = None
    mesh = re.search(r"K_POINTS\s*\{?\(?\s*automatic.*\n\s*(\d+)\s+(\d+)\s+(\d+)", text_in, re.I)
    if mesh:
        nk_full = int(mesh.group(1)) * int(mesh.group(2)) * int(mesh.group(3))
    pairs = exx_q_points(text_in) if hybrid else None    # EXX q-mesh (nqx1..3), the k-pair count hybrids pay for
    return {"code": "qe", "version": d["version"], "file": os.path.basename(out), "program": "pw.x",
            "calc": {"vc-relax": "relax", "bands": "non-scf", "nscf": "non-scf"}.get(calc, calc),
            "class": vasp_class(hybrid, soc), "functional": dft.upper() or qe_functional(d["xc"]),
            "finished": d["finished"],
            "system": {"formula": formula(species), "species": species, "datasets": None,
                       "natoms": d["natoms"], "volume_A3": d["volume"], "nelect": d["nelect"],
                       "nbands": d["nbands"], "nkpts": d["nkpts"] and d["nkpts"] // (2 if nspin == 2 else 1),
                       "nkpts_full": pairs or nk_full, "kmesh_points": nk_full, "ispin": nspin or 1, "encut_eV": round(d["ecutwfc"] * 13.605693, 1)
                       if d["ecutwfc"] else None, "ecutwfc_Ry": d["ecutwfc"], "ecutrho_Ry": d["ecutrho"],
                       "npw": d["npw"], "nplwv": d["nplwv"], "vacuum_dirs": cell_vacuum("qe", calc_dir, name)},
            "parallel": {"ranks": d["ranks"], "nodes": d["nodes"], "kpar": d["npool"], "ncore": None},
            "run": {"elapsed_s": d["elapsed_s"], "cpu_s": d["cpu_s"], "ionic_steps": d["ionic_steps"],
                    "scf_steps": d["scf_steps"], "mem_rank_kb": d["mem_rank_mb"] and round(d["mem_rank_mb"] * 1024),
                    "mem_note": "pw.x 'Estimated max dynamical RAM per process' (an estimate, before the run)"}}


HYBRIDS = ("hse", "pbe0", "b3lyp", "gaupbe", "hf", "x3lyp", "b3lyp-v1r", "sx")


def exx_q_points(text_in):
    """Points in the EXX q-mesh (nqx1 * nqx2 * nqx3), or None when it defaults to the k-mesh."""
    n = [num((re.search(r"\bnqx{}\s*=\s*(\d+)".format(i), text_in, re.I) or [None, None])[1], int) for i in (1, 2, 3)]
    return n[0] * n[1] * n[2] if all(n) else None


def qe_functional(xc):
    """'SLA  PW   PBE  PBE' or 'SLA PW PBX PBC' -> 'PBE' (pw.x names the parts of the functional)."""
    return qe_io.functional_name((xc or "").split("(")[0]) or None


# Timing line of each program ("PHONON       :   1m 2.3s CPU   1m 5.1s WALL"), for programs other than pw.x.
QE_CLOCK = {"ph": "PHONON", "hp": "HP", "neb": "NEB", "projwfc": "PROJWFC", "dos": "DOS", "bands": "BANDS",
            "pp": "POST-PROC", "pw2wannier90": "PW2WANNIER", "q2r": "Q2R", "matdyn": "MATDYN", "dynmat": "DYNMAT",
            "epw": "EPW", "turbo": "TURBO", "xspectra": "XSPECTRA", "gipaw": "GIPAW", "cp": "CP", "pwcond": "PWCOND"}


def scan_qe_program(calc_dir, name, prog, calc):
    """Ledger record for a QE program other than pw.x: wall time, ranks and pools, and the work it did
    (ph.x and hp.x: perturbations and linear-response iterations), so later runs can be sized from it.
    System fields the program doesn't print (bands, plane waves) are filled from the folder's pw.x record."""
    out = os.path.join(calc_dir, vasp_check.qe_output(calc_dir, name, prog))
    if not os.path.isfile(out):
        return None
    label = QE_CLOCK.get(prog, prog.upper())
    d = {"version": None, "ranks": None, "nodes": None, "npool": 1, "nimage": 1, "natoms": None, "nkpts": None,
         "ecutwfc": None, "ecutrho": None, "volume": None, "npw": None, "elapsed_s": None, "cpu_s": None,
         "iterations": 0, "perturbations": 0, "finished": False, "nq": None}
    seen = set()
    with open(out, errors="replace") as f:
        for line in f:
            s = line.strip()
            m = re.match(r"^Program (\S+) v\.(\S+)", s)
            if m and d["version"] is None:
                d["version"] = m.group(2)
            elif "running on" in s and "processors" in s and d["ranks"] is None:
                d["ranks"] = num(re.search(r"running on\s+(\d+)", s).group(1), int)
            elif s.startswith("Number of MPI processes:"):
                d["ranks"] = num(s.split(":")[1].split()[0], int)
            elif s.startswith("MPI processes distributed on"):
                d["nodes"] = num(s.split("on")[1].split()[0], int)
            elif s.startswith("K-points division:"):
                d["npool"] = num(s.split("=")[1].split()[0], int) or 1
            elif s.startswith("path-images division:") or s.startswith("pool-images division"):
                d["nimage"] = num(s.split("=")[1].split()[0], int) or 1
            elif s.startswith("number of atoms/cell") and d["natoms"] is None:
                d["natoms"] = num(s.split("=")[1].split()[0], int)
            elif s.startswith("unit-cell volume") and d["volume"] is None:
                d["volume"] = round(num(s.split("=")[1].split()[0]) * BOHR3_A3, 4)
            elif s.startswith("kinetic-energy cut") and d["ecutwfc"] is None:
                d["ecutwfc"] = num(s.split("=")[1].split()[0])
            elif s.startswith("charge density cut") and d["ecutrho"] is None:
                d["ecutrho"] = num(s.split("=")[1].split()[0])
            elif s.startswith("number of k points=") and d["nkpts"] is None:
                d["nkpts"] = num(s.split("=")[1].split()[0], int)
            elif s.startswith("Sum") and d["npw"] is None and len(s.split()) >= 7:
                d["npw"] = num(s.split()[6], int)
            elif re.match(r"^iter #\s*\d+", s):
                d["iterations"] += 1
            elif re.match(r"^Representation #\s*\d+\s+modes? #", s):          # ph.x: one irrep being solved
                d["perturbations"] += len(s.split("#")[2].split())
            elif re.match(r"^atom #\s*\d+\s+q point #\s*\d+\s+iter #", s):    # hp.x
                d["iterations"] += 1
                seen.add(tuple(re.findall(r"\d+", s)[:2]))
            elif re.match(r"^\(\s*\d+\s*q-points\s*\)?\s*:?", s) and d["nq"] is None:
                d["nq"] = num(re.findall(r"\d+", s)[0], int)
            elif s.startswith(label) and "WALL" in s:
                m = re.search(r":\s*(.*)CPU\s*(.*)WALL", s)
                if m:
                    d["cpu_s"], d["elapsed_s"] = qe_seconds(m.group(1)), qe_seconds(m.group(2))
            elif s.startswith("Total Execution Time"):                             # wannier90
                d["elapsed_s"] = num(s.split()[3]) if len(s.split()) > 3 else None
            if "JOB DONE." in s or s.startswith(("All done: wannier90", "Please consider citing")):
                d["finished"] = True
    if prog == "hp":
        d["perturbations"] = len(seen)
    system = {"formula": None, "species": {}, "datasets": None, "natoms": d["natoms"], "volume_A3": d["volume"],
              "nelect": None, "nbands": None, "nkpts": d["nkpts"], "nkpts_full": None, "kmesh_points": None, "ispin": 1,
              "encut_eV": round(d["ecutwfc"] * 13.605693, 1) if d["ecutwfc"] else None, "ecutwfc_Ry": d["ecutwfc"],
              "ecutrho_Ry": d["ecutrho"], "npw": d["npw"], "nplwv": None,
              "nq": d["nq"], "perturbations": d["perturbations"] or None}
    return {"code": "qe", "version": d["version"], "file": os.path.basename(out), "program": qe_io.EXECUTABLE.get(prog, prog),
            "calc": calc, "class": prog, "functional": None, "finished": d["finished"], "system": system,
            "parallel": {"ranks": d["ranks"], "nodes": d["nodes"], "kpar": d["npool"], "ncore": None, "nimage": d["nimage"]},
            "run": {"elapsed_s": d["elapsed_s"], "cpu_s": d["cpu_s"], "ionic_steps": 0, "scf_steps": d["iterations"] or None,
                    "mem_rank_kb": None, "mem_note": "{} prints no memory estimate".format(qe_io.EXECUTABLE.get(prog, prog))}}


def qe_mb(line):
    m = re.search(r">\s*([\d.]+)\s*(KB|MB|GB)", line, re.I)
    if not m:
        return None
    return round(float(m.group(1)) * {"KB": 1.0 / 1024, "MB": 1, "GB": 1024}[m.group(2).upper()], 2)


def scan_dir(calc_dir):
    """All records for one calculation folder: one for VASP, one per QE program output (pw.x, ph.x,
    hp.x, ... and post-processing, whose time is listed but not used for sizing)."""
    if os.path.isfile(os.path.join(calc_dir, "INCAR")):
        rec = scan_vasp(calc_dir)
        return [rec] if rec else []
    recs = []
    for name, prog, calc in vasp_check.qe_inputs(calc_dir):
        rec = scan_qe(calc_dir, name) if prog == "pw" else scan_qe_program(calc_dir, name, prog, calc)
        if rec:
            recs.append(rec)
    pw = [r for r in recs if r.get("program") == "pw.x" and r["system"].get("nbands")]
    for r in recs:                                 # ph.x and hp.x don't print bands or species: take the pw.x run's
        if r.get("program") != "pw.x" and pw:
            for key in ("nbands", "nelect", "formula", "species", "ispin", "npw", "kmesh_points"):
                if not r["system"].get(key):
                    r["system"][key] = pw[-1]["system"].get(key)
            r["functional"] = pw[-1].get("functional")
    return recs


# ---------- normalized cost ----------

def work_units(system, cls):
    """Per-SCF-step work, for scaling: (linear, quadratic) in bands; hybrids add a k-point pair factor."""
    nk, nb, npw = system.get("nkpts"), system.get("nbands"), system.get("npw")
    if not (nk and nb and npw):
        return None, None
    spin = system.get("ispin") or 1
    lin = nk * spin * nb * npw * math.log(npw)
    quad = nk * spin * nb * nb * npw
    if cls.startswith("hybrid"):
        pairs = system.get("nkpts_full") or nk
        lin, quad = lin * pairs * nb, quad * pairs * math.log(npw)
    return lin, quad


def normalize(rec):
    s, run, par = rec["system"], rec["run"], rec["parallel"]
    out = {}
    if run.get("elapsed_s") and run.get("scf_steps"):
        out["s_per_scf"] = round(run["elapsed_s"] / run["scf_steps"], 4)
        lin, quad = work_units(s, rec["class"])
        if lin and par.get("ranks"):
            out["core_ns_per_unit_lin"] = round(1e9 * out["s_per_scf"] * par["ranks"] / lin, 5)
            out["core_ns_per_unit_quad"] = round(1e9 * out["s_per_scf"] * par["ranks"] / quad, 5)
    if run.get("mem_rank_kb") and par.get("ranks") and s.get("nkpts") and s.get("nbands") and s.get("npw"):
        wf = s["nkpts"] * (s.get("ispin") or 1) * s["nbands"] * s["npw"] * 16 / 1024.0  # kB, complex double
        out["wavefunction_kb_per_rank"] = round(wf / par["ranks"])
        out["mem_total_kb_est"] = round(run["mem_rank_kb"] * par["ranks"])
    return out


# ---------- Slurm ----------

def sacct_rows(job_id):
    """One non -X sacct call. Returns {element or None: {...}} with the job/element row and the
    largest step MaxRSS (MaxRSS is per task; a batch step running mpirun has 1 task for all ranks)."""
    out = subprocess.run(["sacct", "-n", "-P", "-j", str(job_id), "-o",
                          "JobID,State,ElapsedRaw,MaxRSS,ReqMem,NNodes,NCPUS,NTasks,Timelimit,Partition,End"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    rows = {}
    for line in out.stdout.splitlines():
        f = line.split("|")
        if len(f) != 11:
            continue
        jid, step = f[0].split(".", 1) if "." in f[0] else (f[0], None)
        base, _, element = jid.partition("_")
        if base != str(job_id) or element.startswith("["):
            continue
        r = rows.setdefault(element or None, {"element": element or None, "step_mem_total_kb": None})
        if step is None:
            r.update({"state": f[1].split()[0] if f[1] else None, "elapsed_s": num(f[2], int),
                      "req_mem": f[4] or None, "nodes": num(f[5], int), "ncpus": num(f[6], int),
                      "timelimit_s": hms(f[8]), "partition": f[9] or None, "end": f[10] or None})
        elif f[3]:
            ntasks = num(f[7], int) or 1
            total = (kb(f[3]) or 0) * ntasks        # per-task maximum times tasks: an upper bound
            if total > (r["step_mem_total_kb"] or 0):
                r["step_mem_total_kb"], r["step_maxrss_kb"], r["step_ntasks"] = total, kb(f[3]), ntasks
    return rows


def job_script(task_dir, job_id):
    """The job.sh a job was submitted from, per .rcc/jobs.tsv ('sbatch <path> (approved by ...)')."""
    path = os.path.join(task_dir, ".rcc", "jobs.tsv")
    if os.path.isfile(path):
        for line in open(path):
            f = line.rstrip("\n").split("\t")
            if f[0].strip() == str(job_id) and len(f) > 2:
                m = re.match(r"sbatch (\S+)", f[2])
                if m:
                    return os.path.join(task_dir, m.group(1))
    return os.path.join(task_dir, "job.sh")


def element_dirs(task_dir, job_id, dirs, rows):
    """Map array elements to calc folders: a bash array of folder names in job.sh indexed by
    SLURM_ARRAY_TASK_ID, else the element whose end time is nearest the folder's OUTCAR mtime."""
    elements = [e for e in rows if e is not None]
    if not elements:
        return {}
    script = job_script(task_dir, job_id)
    if os.path.isfile(script):
        text = open(script, errors="replace").read()
        # The script's folder names are relative to its own folder (vac2/job.sh lists g12, g14, ...), the check's to
        # the task (vac2/g12): 2026-12-06, PRC001 to 003's vacuum series never reached the ledger, so the planner
        # sized PRC002's 18 Å re-relax from another molecule.
        here = os.path.relpath(os.path.dirname(os.path.realpath(script)), os.path.realpath(task_dir))
        under = lambda x: os.path.normpath(os.path.join(here, x)) if here != "." else x
        for name, body in re.findall(r"^\s*(\w+)=\(([^)]*)\)", text, re.M):
            items = [under(x.strip("'\"")) for x in body.split()]
            index = r"\$\{{?{}\[\s*\$\{{?SLURM_ARRAY_TASK_ID\}}?\s*\]".format(name)
            if items and set(items) <= set(dirs) and re.search(index, text):
                return {str(i): d for i, d in enumerate(items) if str(i) in rows}
    mapping = {}
    for d in dirs:
        folder = os.path.join(task_dir, d)              # VASP's OUTCAR, else the newest QE output (*.out, not Slurm's)
        outs = [os.path.join(folder, "OUTCAR")] if os.path.isfile(os.path.join(folder, "OUTCAR")) else \
            [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".out") and not f.startswith("slurm-")] \
            if os.path.isdir(folder) else []
        if not outs:
            continue
        mtime = max(os.path.getmtime(o) for o in outs)
        best = None
        for e in elements:
            end = rows[e].get("end")
            try:
                gap = abs(time.mktime(time.strptime(end, "%Y-%m-%dT%H:%M:%S")) - mtime)
            except (TypeError, ValueError):
                continue
            if gap < 300 and (best is None or gap < best[0]):
                best = (gap, e)
        if best and best[1] not in mapping:
            mapping[best[1]] = d
    return mapping


# ---------- the ledger ----------

def ledger():
    recs = []
    if os.path.isfile(LEDGER):
        for line in open(LEDGER):
            try:
                recs.append(json.loads(line))
            except ValueError:
                pass
    return recs


def record(task_dir, job_id, check_result=None, rows=None):
    """Append usage records for a finished job; returns how many were new. Safe to call twice."""
    task_dir = os.path.realpath(task_dir)
    calcs = (check_result or {}).get("calcs")
    dirs = [c["dir"] for c in calcs] if calcs else [os.path.relpath(d, task_dir) for d in vasp_check.calc_dirs(task_dir)]
    done = {(r.get("job"), r.get("dir"), r.get("file")) for r in ledger()}
    rows = sacct_rows(job_id) if rows is None else rows
    by_element = {v: k for k, v in element_dirs(task_dir, job_id, dirs, rows).items()}
    meta = load_json(os.path.join(task_dir, ".rcc", "task.json"))
    new = []
    for d in dirs:
        for rec in scan_dir(os.path.join(task_dir, d)):
            if (str(job_id), d, rec["file"]) in done:
                continue
            element = by_element.get(d)
            slurm = dict(rows.get(element) or rows.get(None) or {})
            slurm.pop("end", None)
            if element is None and len(dirs) > 1 and None in rows:
                slurm["covers"] = dirs              # one job ran these folders in sequence
            if element is None and None not in rows and rows:
                slurm = {"elements": len(rows), "note": "array element for this folder unknown"}
            overhead = None
            if slurm.get("elapsed_s") and rec["run"].get("elapsed_s") and element is not None:
                overhead = round(slurm["elapsed_s"] - rec["run"]["elapsed_s"], 1)
            rec.update({"cluster": cluster_name(), "task": meta.get("id") or os.path.basename(task_dir),
                        "job": str(job_id), "element": element, "dir": d, "recorded": stamp(),
                        "slurm": slurm, "norm": normalize(rec)})
            if overhead is not None:
                rec["norm"]["startup_s"] = overhead
            new.append(rec)
    if new:
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        with open(LEDGER, "a") as f:
            for rec in new:
                f.write(json.dumps(rec, sort_keys=True) + "\n")
    return len(new)


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def backfill():
    """Record every finished job of every task. Reruns overwrite outputs, so only the last
    finished job of a task is matched to its folders."""
    total = 0
    for jobs in sorted(glob.glob(os.path.join(TASKS, "*", ".rcc", "jobs.tsv"))):
        task_dir = os.path.dirname(os.path.dirname(jobs))
        ids = []
        for line in open(jobs):
            first = line.split("\t", 1)[0].strip()
            if first.isdigit() and first not in ids:
                ids.append(first)
        for jid in reversed(ids):
            rows = sacct_rows(jid)
            states = [r.get("state") for r in rows.values()]
            if states and all(s in TERMINAL for s in states):
                n = record(task_dir, jid, rows=rows)
                total += n
                print("{:40} job {:10} {} record(s)".format(os.path.basename(task_dir), jid, n))
                break
    return total


# ---------- commands ----------

def fmt_mem(kb_value):
    if not kb_value:
        return "-"
    return "{:.1f}G".format(kb_value / 1024.0 ** 2) if kb_value >= 1024 ** 2 else "{:.0f}M".format(kb_value / 1024.0)


def fmt_s(seconds):
    if seconds is None:
        return "-"
    seconds = int(round(seconds))
    return "{}:{:02d}:{:02d}".format(seconds // 3600, seconds % 3600 // 60, seconds % 60)


def cmd_list(args):
    recs = ledger()[-args.n:]
    print("{:5} {:24} {:11} {:4} {:10} {:>4} {:>4} {:>5} {:>6} {:>5} {:>4} {:>8} {:>7} {:>8} {:>8}".format(
        "task", "dir", "code", "cls", "calc", "atom", "nk", "nb", "npw", "ranks", "scf", "elapsed", "s/scf",
        "mem/rank", "slurm"))
    for r in recs:
        s, run, par, sl = r["system"], r["run"], r["parallel"], r.get("slurm") or {}
        print("{:5} {:24} {:11} {:4} {:10} {:>4} {:>4} {:>5} {:>6} {:>5} {:>4} {:>8} {:>7} {:>8} {:>8}".format(
            r["task"].split("-")[0], (r["dir"] + ("/" + r["file"] if r.get("file") else ""))[:24],
            "{} {}".format(r["code"], r.get("version") or "")[:11], r["class"][:4], r["calc"][:10],
            s.get("natoms") or "-", s.get("nkpts") or "-", s.get("nbands") or "-", s.get("npw") or "-",
            par.get("ranks") or "-", run.get("scf_steps") or "-", fmt_s(run.get("elapsed_s")),
            r["norm"].get("s_per_scf", "-"), fmt_mem(run.get("mem_rank_kb")),
            "{}/{}".format(fmt_s(sl.get("elapsed_s")), fmt_mem(sl.get("step_mem_total_kb"))) if sl.get("elapsed_s") else "-"))
    print("{} record(s) in {}".format(len(ledger()), LEDGER))


def cmd_backfill(args):
    if os.environ.get("RCC_TASK_DIR"):
        sys.exit("backfill writes the lab ledger; only the station or the lab's owner runs it.")
    print("{} new record(s).".format(backfill()))


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    lst = sub.add_parser("list", help="recent records (default)")
    lst.add_argument("-n", type=int, default=40)
    sub.add_parser("backfill", help="record every finished job of every task")
    like = sub.add_parser("like", help="estimate time and memory for planned calculation folder(s)")
    like.add_argument("dirs", nargs="+")
    like.add_argument("--ranks", type=int, help="MPI ranks you plan to use (default: from job.sh)")
    like.add_argument("--skip", action="append", default=[], metavar="TASK",
                      help="ignore records from a task (e.g. to test the estimate against it)")
    pl = sub.add_parser("plan", help="choose partition, nodes, ranks, NCORE/KPAR and walltime for planned folder(s)")
    pl.add_argument("dirs", nargs="+")
    pl.add_argument("--within", type=float, default=12.0, metavar="HOURS", help="finish within this many hours (default 12)")
    pl.add_argument("--partition", help="consider only this partition")
    pl.add_argument("--skip", action="append", default=[], metavar="TASK")
    sc = sub.add_parser("scaling", help="seconds per SCF step for a scaling test's run folders")
    sc.add_argument("dirs", nargs="+")
    args = parser.parse_args(sys.argv[1:] or ["list"])
    if args.command in ("plan", "scaling"):
        import plan
        return {"plan": plan.cmd_plan, "scaling": plan.cmd_scaling}[args.command](args)
    {"list": cmd_list, "backfill": cmd_backfill, "like": cmd_like}[args.command](args)


# ---------- sizing a planned calculation ----------

def det3(m):
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


VACUUM_A = 6.0          # an atom-free stretch wider than this across the cell is vacuum (a van der Waals gap is ~3.5 Å)


def vacuum_dirs(lattice, frac):
    """How many cell directions hold vacuum (a slab 1, a wire 2, a molecule in a box 3): along each, the widest
    stretch with no atom in it, measured between lattice planes, against VACUUM_A. None without positions."""
    vol = abs(det3(lattice)) if lattice else 0
    if not vol or not frac:
        return None
    count = 0
    for i in range(3):
        a, b = lattice[(i + 1) % 3], lattice[(i + 2) % 3]
        area = math.sqrt(sum((a[(k + 1) % 3] * b[(k + 2) % 3] - a[(k + 2) % 3] * b[(k + 1) % 3]) ** 2 for k in range(3)))
        xs = sorted(f[i] % 1.0 for f in frac)
        gap = max([y - x for x, y in zip(xs, xs[1:])] + [xs[0] + 1.0 - xs[-1]])
        count += gap * vol / area > VACUUM_A
    return count


def cell_vacuum(code, calc_dir, name=None):
    """vacuum_dirs of the cell a calculation folder starts from (VASP's POSCAR, pw.x's input), or None."""
    try:
        if code == "vasp":
            s = read_poscar(calc_dir)
            return vacuum_dirs(s[0], s[1]) if s else None
        path = os.path.join(calc_dir, name or "")
        s = qe_io.structure_from_input(path) if name and os.path.isfile(path) else None
        return vacuum_dirs(s["lattice"], s["frac"]) if s else None
    except (OSError, ValueError, KeyError, IndexError, TypeError, ZeroDivisionError):
        return None


_VACUUM = {}


def record_vacuum(r):
    """vacuum_dirs of a ledger record's cell: recorded since 2026-12-08; for older records, read from the input
    still in its task folder (None when that's gone)."""
    s = r.get("system") or {}
    if "vacuum_dirs" in s:
        return s["vacuum_dirs"]
    key = (r.get("task"), r.get("dir"), r.get("file"))
    if key not in _VACUUM:
        d = os.path.join(TASKS, r.get("task") or "", r.get("dir") or "")
        f = r.get("file") or ""
        _VACUUM[key] = cell_vacuum(r.get("code"), d, f[:-4] + ".in" if f.endswith(".out") else None)
    return _VACUUM[key]


def symmetry_ops(lattice, frac, types, tol=1e-3):
    """Rotations (fractional, integer) of the crystal: lattice point-group operations that map
    every atom onto one of its own species for some translation. Enough to reduce a k-mesh."""
    metric = [[sum(lattice[i][k] * lattice[j][k] for k in range(3)) for j in range(3)] for i in range(3)]
    scale = max(abs(x) for row in metric for x in row)
    ops = []
    for e in itertools.product((-1, 0, 1), repeat=9):
        r = [e[0:3], e[3:6], e[6:9]]
        if abs(det3(r)) != 1:
            continue
        if any(abs(sum(r[k][i] * metric[k][l] * r[l][j] for k in range(3) for l in range(3)) - metric[i][j]) > tol * scale
               for i in range(3) for j in range(3)):
            continue
        ops.append(r)
    rare = min(set(types), key=types.count)
    first = types.index(rare)
    moved = lambda r, x: [sum(r[i][j] * x[j] for j in range(3)) for i in range(3)]
    close = lambda a, b: all(abs((u - v) - round(u - v)) < 1e-3 for u, v in zip(a, b))
    found = []
    for r in ops:
        start = moved(r, frac[first])
        for j, x in enumerate(frac):
            if types[j] != rare:
                continue
            t = [x[i] - start[i] for i in range(3)]
            if all(any(types[k] == types[i] and close([a + b for a, b in zip(moved(r, frac[i]), t)], frac[k])
                       for k in range(len(frac))) for i in range(len(frac))):
                found.append(r)
                break
    return found


def irreducible_kpoints(ops, mesh, shift, time_reversal=True):
    """Irreducible points of a k-mesh under the crystal rotations plus time reversal (k ~ -k), unless
    time_reversal is False (QE noinv)."""
    grid = lambda k: tuple(int(round(2 * n * v)) % (2 * n) for n, v in zip(mesh, k))
    points = [[(i + shift[0]) / float(mesh[0]), (j + shift[1]) / float(mesh[1]), (l + shift[2]) / float(mesh[2])]
              for i in range(mesh[0]) for j in range(mesh[1]) for l in range(mesh[2])]
    seen, count = set(), 0
    for k in points:
        key = grid(k)
        if key in seen:
            continue
        count += 1
        for r in ops:                               # k transforms with the transpose
            kr = [sum(r[j][i] * k[j] for j in range(3)) for i in range(3)]
            for sign in ((1, -1) if time_reversal else (1,)):
                img = [sign * v for v in kr]
                if all(abs(2 * n * v - round(2 * n * v)) < 1e-6 for n, v in zip(mesh, img)):
                    seen.add(grid(img))
    return count


def read_poscar(calc_dir):
    """(lattice rows in A, fractional positions, species per atom) from POSCAR, or None."""
    path = os.path.join(calc_dir, "POSCAR")
    if not os.path.isfile(path):
        return None
    lines = open(path, errors="replace").read().splitlines()
    try:
        scale = float(lines[1].split()[0])
        lattice = [[float(x) for x in lines[i].split()[:3]] for i in (2, 3, 4)]
        if scale < 0:
            scale = (-scale / abs(det3(lattice))) ** (1 / 3.0)
        lattice = [[scale * x for x in row] for row in lattice]
        names = lines[5].split() if re.match(r"^\s*[A-Za-z]", lines[5]) else None
        at = 6 if names else 5
        counts = [int(x) for x in lines[at].split()]
        names = [element_of(n.split("/")[0].split("_")[0]) for n in names] if names else \
            ["X{}".format(i) for i in range(len(counts))]
        at += 1
        if lines[at].strip()[:1].upper() == "S":
            at += 1
        cart = lines[at].strip()[:1].upper() in ("C", "K")
        types, frac = [], []
        inv = invert3(lattice)
        for name, count in zip(names, counts):
            types.extend([name] * count)
        for line in lines[at + 1: at + 1 + len(types)]:
            v = [float(x) for x in line.split()[:3]]
            if cart:                                  # Cartesian positions are scaled too
                v = [sum(scale * v[j] * inv[j][i] for j in range(3)) for i in range(3)]
            frac.append([x % 1.0 for x in v])
        return lattice, frac, types
    except (IndexError, ValueError, ZeroDivisionError):
        return None


def invert3(m):
    d = det3(m)
    return [[(m[(j + 1) % 3][(i + 1) % 3] * m[(j + 2) % 3][(i + 2) % 3]
              - m[(j + 1) % 3][(i + 2) % 3] * m[(j + 2) % 3][(i + 1) % 3]) / d for j in range(3)] for i in range(3)]


def kpoints_mesh(calc_dir):
    """(mesh, shift) for an automatic Gamma/Monkhorst KPOINTS, else None."""
    path = os.path.join(calc_dir, "KPOINTS")
    if not os.path.isfile(path):
        return None
    lines = [l.strip() for l in open(path, errors="replace").read().splitlines()] + ["", "", "", ""]
    if num((lines[1].split() or ["x"])[0], int) != 0 or lines[2][:1].upper() not in ("G", "M"):
        return None
    try:
        mesh = [int(x) for x in lines[3].split()[:3]]
    except ValueError:
        return None
    extra = [num(x) or 0.0 for x in lines[4].split()[:3]] if lines[4] else [0.0, 0.0, 0.0]
    mp = lines[2][:1].upper() == "M"
    return mesh, [(0.5 if mp and n % 2 == 0 else 0.0) + x for n, x in zip(mesh, extra + [0.0] * 3)]


def magmom_labels(incar, n):
    """Per-atom MAGMOM values ('2*1.0 3*0') so magnetic order lowers the symmetry, or None."""
    vals = []
    for token in incar.get("MAGMOM", "").split():
        count, _, value = token.rpartition("*")
        vals.extend([value] * (num(count, int) or 1) if count else [value])
    return vals if len(vals) == n else None


def irreducible_for(structure, mesh_shift, spin_labels=None, nosym=False, time_reversal=True):
    """Irreducible k-points for an automatic mesh, or None (no structure, or too many atoms). nosym counts with
    time reversal only (the identity), which needs no structure; time_reversal False drops k ~ -k (QE noinv)."""
    if mesh_shift and nosym:
        return irreducible_kpoints([[[1, 0, 0], [0, 1, 0], [0, 0, 1]]], mesh_shift[0], mesh_shift[1], time_reversal)
    if not structure or not mesh_shift or len(structure[2]) > 300:
        return None
    lattice, frac, types = structure
    if spin_labels:
        types = ["{}@{}".format(t, m) for t, m in zip(types, spin_labels)]
    return irreducible_kpoints(symmetry_ops(lattice, frac, types), mesh_shift[0], mesh_shift[1], time_reversal)


def planned_vasp(calc_dir):
    incar = vasp_check.read_incar(os.path.join(calc_dir, "INCAR"))
    structure = read_poscar(calc_dir)
    species, volume = {}, None
    if structure:
        for t in structure[2]:
            species[t] = species.get(t, 0) + 1
        volume = abs(det3(structure[0]))
    hybrid = incar.get("LHFCALC", "").upper().startswith((".T", "T"))
    soc = incar.get("LSORBIT", "").upper().startswith((".T", "T"))
    nsw, ibrion = vasp_check.as_int(incar.get("NSW"), 0), vasp_check.as_int(incar.get("IBRION"), 0)
    calc = "non-scf" if vasp_check.as_int(incar.get("ICHARG"), 0) >= 10 else (
        "relax" if nsw > 0 and ibrion != -1 else "static")
    ispin = vasp_check.as_int(incar.get("ISPIN"), 1)
    mesh_shift = kpoints_mesh(calc_dir)
    nk_irr = None
    if mesh_shift and vasp_check.as_int(incar.get("ISYM"), 1) != 0 and not soc:
        nk_irr = irreducible_for(structure, mesh_shift,
                                 magmom_labels(incar, len(structure[2])) if structure and ispin == 2 else None)
    return {"code": "vasp", "calc": calc, "class": vasp_class(hybrid, soc), "species": species,
            "natoms": sum(species.values()) or None, "volume": volume, "encut": num(incar.get("ENCUT")),
            "kmesh": kmesh_points(calc_dir), "kmesh_explicit": not mesh_shift and bool(kmesh_points(calc_dir)),
            "nk_irr": nk_irr, "ispin": ispin, "nbands": vasp_check.as_int(incar.get("NBANDS"), 0) or None, "nsw": nsw,
            "nelm": vasp_check.as_int(incar.get("NELM"), 60),
            "vacuum_dirs": vacuum_dirs(structure[0], structure[1]) if structure else None}


def planned_qe(calc_dir, name):
    """Planned descriptors for a pw.x input (any ibrav; qe_io reads the cell and positions)."""
    path = os.path.join(calc_dir, name)
    text = open(path, errors="replace").read(200000)
    inp = qe_io.read_input(path)
    system = inp["namelists"].get("system", {})
    control = inp["namelists"].get("control", {})
    structure = qe_io.structure_from_input(inp)
    species = {}
    for el in (structure or {}).get("elements", []):
        species[el] = species.get(el, 0) + 1
    if not species:                                          # no readable cell: count species from the positions card
        for line in (inp["cards"].get("ATOMIC_POSITIONS") or {}).get("lines", [])[:int(system.get("nat", 0) or 0)]:
            el = qe_io.element_of(line.split()[0])
            species[el] = species.get(el, 0) + 1
    volume = abs(det3(structure["lattice"])) if structure else None
    calc = str(control.get("calculation", "scf")).lower()
    dft = str(system.get("input_dft", "")).lower()
    hybrid = dft in HYBRIDS
    kp = inp["cards"].get("K_POINTS") or {"option": "tpiba", "lines": []}
    mesh, kmesh_n, nk_irr = None, None, None
    if kp["option"].startswith("automatic") and kp["lines"]:
        w = (kp["lines"][0].split() + ["0", "0", "0"])[:6]
        mesh = [int(x) for x in w[:3]]
        kmesh_n = mesh[0] * mesh[1] * mesh[2]
        # pw.x with nosym still folds k ~ -k (260 of a Gamma 8x8x8); noinv drops that too. Counting them here keeps
        # scale_from off a symmetric record's reduction ratio (a rhombohedral rho-nosym run was once sized as 105 k).
        nk_irr = irreducible_for((structure["lattice"], structure["frac"], structure["elements"]) if structure else None,
                                 (mesh, [0.5 * (num(x, int) or 0) for x in w[3:6]]),
                                 nosym=system.get("nosym") is True, time_reversal=system.get("noinv") is not True)
    elif kp["option"].startswith("gamma"):
        kmesh_n, nk_irr = 1, 1
    elif kp["lines"]:
        kmesh_n = num(kp["lines"][0].split()[0], int)
    pairs = exx_q_points(text) if hybrid else None
    return {"code": "qe", "calc": {"vc-relax": "relax", "bands": "non-scf", "nscf": "non-scf"}.get(calc, calc),
            "class": vasp_class(hybrid, bool(system.get("lspinorb") or system.get("noncolin"))),
            "species": species, "natoms": int(system.get("nat", 0) or 0) or None, "volume": volume,
            "encut": float(system["ecutwfc"]) * 13.605693 if isinstance(system.get("ecutwfc"), (int, float)) else None,
            "kmesh": kmesh_n, "kmesh_explicit": not mesh and kmesh_n not in (None, 1), "nk_irr": nk_irr,
            "ispin": int(system.get("nspin", 1) or 1), "nbands": num(system.get("nbnd"), int),
            "nsw": int(control.get("nstep", 50) or 50) if calc in ("relax", "vc-relax") else 0,
            "nelm": int(inp["namelists"].get("electrons", {}).get("electron_maxstep", 100) or 100),
            "pairs": pairs, "file": name, "structure": structure,
            "vacuum_dirs": vacuum_dirs(structure["lattice"], structure["frac"]) if structure else None,
            "symmetry": "none" if system.get("nosym") is True and system.get("noinv") is True else "time reversal only"
            if system.get("nosym") is True else "no time reversal" if system.get("noinv") is True else None}


# Linear response and paths, sized from the pw.x run they build on. Rules of thumb used until the ledger has
# records of the program on this cluster: each perturbation (ph.x: 3 x atoms per irreducible q, plus 3 electric
# fields with epsil; hp.x: one per Hubbard atom per irreducible q) is a self-consistent linear-response run of
# about 12 iterations on the k-points of the small group of q, with k and k+q (about 3x the scf's irreducible
# points): about 36 pw.x SCF steps each. neb.x: images x path steps (nstep_path, at most 40 counted) x 10 SCF
# steps per image (each restarts from the last wavefunctions).
LR_STEPS_PER_PERTURBATION = 36
NEB_STEPS_PER_IMAGE = 10


def planned_lr(calc_dir, name, prog):
    """Planned descriptors for a ph.x, hp.x or neb.x input: the pw.x plan it builds on (same prefix in the
    folder; neb.x: its engine input), with "class" the program and "perturbations" (or images x path steps)."""
    path = os.path.join(calc_dir, name)
    inp = qe_io.read_input(path)
    if prog == "neb":
        base = planned_qe(calc_dir, name)
        nl = inp["namelists"].get("path", {})
        images, steps = int(nl.get("num_of_images", 0) or 0), int(nl.get("nstep_path", 1) or 1)
        return dict(base, **{"class": "neb", "calc": "neb", "file": name, "perturbations": None,
                             "neb_steps": max(1, images) * min(40, steps) * NEB_STEPS_PER_IMAGE,
                             "how": "{} images x {} path steps".format(images, min(40, steps))})
    nl = inp["namelists"].get("inputph" if prog == "ph" else "inputhp", {})
    prefix = str(nl.get("prefix", "pwscf"))
    base = None
    for other, kind, calc in vasp_check.qe_inputs(calc_dir):
        if kind == "pw" and calc in ("scf", "relax", "vc-relax"):
            cand = qe_io.read_input(os.path.join(calc_dir, other))["namelists"].get("control", {})
            if str(cand.get("prefix", "pwscf")) == prefix or base is None:
                base = planned_qe(calc_dir, other)
    if not base:
        return None
    s = base.get("structure")
    nq = [int(nl.get("nq{}".format(i), 1) or 1) for i in (1, 2, 3)]
    if prog == "ph" and not nl.get("ldisp"):
        nq_irr = 1
    else:
        nq_irr = irreducible_for((s["lattice"], s["frac"], s["elements"]) if s else None, (nq, [0.0, 0.0, 0.0])) \
            or nq[0] * nq[1] * nq[2]
    if prog == "ph":
        pert = 3 * (base["natoms"] or 0) * nq_irr + (3 if nl.get("epsil") else 0)
        how = "{} irreducible q x 3 x {} atoms{}".format(nq_irr, base["natoms"], " + 3 E-fields" if nl.get("epsil") else "")
    else:
        hub = set()
        for line in (base and qe_io.read_input(os.path.join(calc_dir, base["file"]))["cards"].get("HUBBARD") or {}).get("lines", []):
            w = line.split()
            if len(w) >= 3 and w[0].upper() == "U":
                hub.add(w[1].split("-")[0])
        labels = (s or {}).get("labels") or []
        atoms = sum(1 for l in labels if l in hub) or len(hub) or 1
        pert = atoms * nq_irr
        how = "{} Hubbard atoms (upper bound; hp.x skips equivalent ones) x {} irreducible q".format(atoms, nq_irr)
    return dict(base, **{"class": prog, "calc": "phonon" if prog == "ph" else "hp", "file": name,
                         "perturbations": pert, "how": how})


def plan_for(calc_dir, name, prog):
    """The planned descriptors for one QE input the planner can size (pw.x, ph.x, hp.x, neb.x), else None."""
    if prog == "pw":
        return planned_qe(calc_dir, name)
    if prog in ("ph", "hp", "neb"):
        return planned_lr(calc_dir, name, prog)
    return None


def bucket_for(p, recs):
    """(records to scale from, steps override or None, how): a program's own records when the ledger has them;
    for ph.x, hp.x and neb.x without records, the pw.x records and the rule of thumb above."""
    own = [r for r in recs if r["code"] == p["code"] and r["class"] == p["class"]]
    if p["class"] in ("ph", "hp") and own:
        per = median([r["run"]["scf_steps"] / float(r["system"]["perturbations"]) for r in own
                      if r["run"].get("scf_steps") and r["system"].get("perturbations")]) or 12
        return own, int(round(per * p["perturbations"])), "{:.0f} iterations x {} perturbations ({})".format(
            per, p["perturbations"], p["how"])
    if p["class"] in ("ph", "hp", "neb"):
        pw = [r for r in recs if r["code"] == "qe" and r["class"] == "semilocal"]
        if p["class"] == "neb":
            return pw, p["neb_steps"], "rough rule: {} x {} SCF steps per image".format(p["how"], NEB_STEPS_PER_IMAGE)
        return pw, p["perturbations"] * LR_STEPS_PER_PERTURBATION, "rough rule, no {} records yet: {} perturbations ({}) x {} " \
            "pw.x SCF steps".format(qe_io.EXECUTABLE[p["class"]], p["perturbations"], p["how"], LR_STEPS_PER_PERTURBATION)
    return own, None, None


def planned_ranks(calc_dir):
    """MPI ranks from the job.sh in the folder or the task folder above it."""
    for d in (calc_dir, os.path.dirname(calc_dir)):
        path = os.path.join(d, "job.sh")
        if os.path.isfile(path):
            text = open(path, errors="replace").read()
            grab = lambda pat: num((re.search(pat, text, re.M) or [None, None])[1], int)
            nodes = grab(r"^#SBATCH\s+(?:-N\s*|--nodes[= ])(\d+)") or 1
            per_node = grab(r"^#SBATCH\s+--ntasks-per-node[= ](\d+)")
            total = grab(r"^#SBATCH\s+(?:-n\s*|--ntasks[= ])(\d+)")
            return (per_node * nodes if per_node else total), path, bool(re.search(r"^#SBATCH\s+--array", text, re.M))
    return None, None, False


def median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2.0


def startup_by_job(recs):
    """Slurm wall time not spent inside the code (module load, mpirun start, file copies)."""
    groups = {}
    for r in recs:
        sl = r.get("slurm") or {}
        if sl.get("elapsed_s") and r["run"].get("elapsed_s"):
            key = (r["job"], r.get("element"))
            g = groups.setdefault(key, [sl["elapsed_s"], 0.0, set(sl.get("covers") or [r["dir"]])])
            g[1] += r["run"]["elapsed_s"]
    return [max(0.0, total - inside) for total, inside, _ in groups.values()]


def fit_memory(recs, hybrid):
    """mem per rank = a + b * wavefunction kB per rank, least squares over one bucket."""
    pts = []
    for r in recs:
        s, run, par = r["system"], r["run"], r["parallel"]
        if run.get("mem_rank_kb") and par.get("ranks") and s.get("nbands") and s.get("npw") and s.get("nkpts"):
            nk = (s.get("nkpts_full") or s["nkpts"]) if hybrid else s["nkpts"]
            pts.append((nk * (s.get("ispin") or 1) * s["nbands"] * s["npw"] * 16 / 1024.0 / par["ranks"], run["mem_rank_kb"]))
    if len(pts) < 3:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0 or max(xs) < 3 * min(xs):
        return None
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    if b <= 0:
        return None
    a = my - b * mx
    resid = max(y - (a + b * x) for x, y in zip(xs, ys))
    return a + max(0.0, resid), b, len(pts)          # shift a up so every record is covered


def fit_work(system, cls):
    """Work per SCF step for the fitted time model (see the module docstring)."""
    lin, _ = work_units(system, cls)
    return lin * (1 + system["nbands"] / 400.0) if lin else None


def fit_time(recs):
    """s_per_scf = c0 + c1 * work / ranks by least squares, then scaled so the median record is
    matched. None when the records don't span enough work to separate the two terms."""
    pts = []
    for r in recs:
        w = fit_work(r["system"], r["class"])
        if w and r["parallel"].get("ranks"):
            pts.append((w / r["parallel"]["ranks"], r["norm"]["s_per_scf"]))
    if len(pts) < 4 or max(p[0] for p in pts) < 3 * min(p[0] for p in pts):
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    c1 = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    c0 = my - c1 * mx
    if c1 <= 0:
        return None
    if c0 < 0:                                       # refit through the origin
        c0, c1 = 0.0, sum(x * y for x, y in zip(xs, ys)) / sum(x * x for x in xs)
    bias = max(1.0, median([y / (c0 + c1 * x) for x, y in zip(xs, ys)]))
    return c0 * bias, c1 * bias, len(pts)


def scale_from(p, r, ranks):
    """Planned descriptors and cost, scaled from one record r."""
    s, run = r["system"], r["run"]
    atoms = (p["natoms"] or s["natoms"]) / float(s["natoms"])
    vol = (p["volume"] / s["volume_A3"]) if p["volume"] and s.get("volume_A3") else atoms
    enc = (p["encut"] / s["encut_eV"]) if p["encut"] and s.get("encut_eV") else 1.0
    npw = s["npw"] * vol * enc ** 1.5
    nb = p["nbands"] or s["nbands"] * atoms
    if p.get("nk_irr"):
        nk = float(p["nk_irr"])                      # reduced from the planned structure
    elif p["kmesh"] and p["kmesh_explicit"]:
        nk = p["kmesh"]                              # listed k-points: no symmetry reduction
    elif p["kmesh"] and s.get("kmesh_points"):
        nk = max(1.0, s["nkpts"] * p["kmesh"] / float(s["kmesh_points"]))
    else:
        nk = s["nkpts"] * (1.0 / atoms if not p["kmesh"] else 1.0)
    nk_full = p.get("pairs") or p["kmesh"] or (s.get("nkpts_full") or s["nkpts"]) * nk / s["nkpts"]
    planned = {"nkpts": nk, "nkpts_full": nk_full, "nbands": nb, "npw": npw, "ispin": p["ispin"]}
    lin_p, quad_p = work_units(planned, p["class"])
    lin_r, quad_r = work_units(s, r["class"])
    growth = max(lin_p / lin_r, quad_p / quad_r)     # conservative: whichever scaling grows faster
    s_scf = r["norm"]["s_per_scf"] * growth * r["parallel"]["ranks"] / float(ranks)
    same_species = set(p["species"]) == set(s.get("species") or {})
    dist = abs(math.log(npw / s["npw"])) + abs(math.log(nb / s["nbands"])) + abs(math.log(nk / s["nkpts"])) \
        + (0 if same_species else 1.0) + (0 if p["calc"] == r["calc"] else 0.5)
    return {"rec": r, "dist": dist, "s_scf": s_scf, "growth": growth, "planned": planned}


def static_scf_steps(recs):
    """SCF steps of a static run (and of a relaxation's first ionic step): from records, or 20."""
    return median([r["run"]["scf_steps"] for r in recs if r["calc"] == "static" and r["run"].get("scf_steps")]) or 20


def scf_per_ionic(recs):
    """SCF steps per ionic step after a relaxation's first: from relaxation records, or 8 (at least 6)."""
    static = static_scf_steps(recs)
    rel = [r for r in recs if r["calc"] == "relax" and r["run"].get("ionic_steps")]
    return max(6, median([(r["run"]["scf_steps"] - static) / max(1, r["run"]["ionic_steps"] - 1) for r in rel]) or 8)


# A cell with vacuum (slab, wire, molecule in a box) and no records like it: 2026-12-08's ledger had molecules in boxes
# and oxide slabs at 25 to 58 SCF steps (median ~43) against bulk crystals' 13 to 17, and a 160-atom perovskite slab,
# sized on the bulk 15, stopped at its 2 h cap after 36 of ~46.
VACUUM_SCF_STEPS = 45


def converged_static(r):
    """A static run (VASP static, pw.x scf) whose SCF step count is the one it needed: pw.x printed its energy ("!"); a
    run stopped by its time limit counts only the steps it got to."""
    run = r.get("run") or {}
    return r.get("calc") in ("static", "scf") and bool(run.get("scf_steps")) and (r.get("code") != "qe" or bool(run.get("ionic_steps")))


def similar_static(p, recs):
    """(SCF steps, how) for a static run in p's cell, and a relaxation's first ionic step: the median of static records
    with vacuum when p's cell has vacuum, or without when it hasn't; of those, the same elements and comparable size
    (atoms within 3x) first, then comparable size, then the same elements, then any. A cell with vacuum sized from
    records of other sizes takes at least VACUUM_SCF_STEPS, and VACUUM_SCF_STEPS when there are none. None when p's
    cell couldn't be read, or it's bulk and the ledger has no bulk static records."""
    vac = p.get("vacuum_dirs")
    if vac is None:
        return None
    pool = [r for r in recs if converged_static(r) and record_vacuum(r) is not None and (record_vacuum(r) > 0) == (vac > 0)]
    n, elements = p.get("natoms"), set(p.get("species") or {})
    near = [r for r in pool if n and (r.get("system") or {}).get("natoms") and 1 / 3.0 <= n / float(r["system"]["natoms"]) <= 3]
    same = lambda rs: [r for r in rs if set((r.get("system") or {}).get("species") or {}) == elements]
    for group, what, close in ((same(near), "same elements, comparable size", True), (near, "comparable size", True),
                               (same(pool), "same elements, other sizes", False), (pool, "other elements and sizes", False)):
        if group:
            steps = int(round(median([r["run"]["scf_steps"] for r in group])))
            many = "s" if len(group) > 1 else ""
            how = "as {} {} ({})".format(len(group), "record{} with vacuum".format(many) if vac else "bulk record" + many, what)
            if vac and not close and steps < VACUUM_SCF_STEPS:
                return VACUUM_SCF_STEPS, how + " gave {}; at least {} assumed with vacuum".format(steps, VACUUM_SCF_STEPS)
            return steps, how
    if vac:
        return VACUUM_SCF_STEPS, "assumed for a cell with vacuum: no such records yet"
    return None


def planned_steps(p, recs, family=()):
    """SCF steps to expect: from records of the same calc kind, or rule of thumb. A static run's steps (and a
    relaxation's first ionic step's) come from records of similar cells when the planned cell could be read (see
    similar_static). For a relaxation, the ionic steps come from the same system's relaxations (family) when it has
    any, else from the ledger's, at least 20; capped by the input's NSW or nstep (QE's default 50)."""
    first = similar_static(p, recs) if p.get("calc") in ("static", "scf", "relax") else None
    static = first[0] if first else static_scf_steps(recs)
    note = "; first {}, {}".format(first[0], first[1]) if first else ""
    if p["calc"] == "relax":
        cap = p["nsw"] or (50 if p["code"] == "qe" else 30)
        own = [r for r in family if r["calc"] == "relax" and r["run"].get("ionic_steps")]
        if own:
            ionic = min(cap, int(round(median([r["run"]["ionic_steps"] for r in own]))))
            later = scf_per_ionic(list(family)) if len(own) else scf_per_ionic(recs)
            return int(round(static + (ionic - 1) * later)), "{} ionic steps (as this system's relaxations) x ~{:.0f} SCF{}".format(
                ionic, later, note)
        rel = [r for r in recs if r["calc"] == "relax" and r["run"].get("ionic_steps")]
        ionic = min(cap, max(20, median([r["run"]["ionic_steps"] for r in rel]) or 0))
        later = scf_per_ionic(recs)
        return int(round(static + (ionic - 1) * later)), "{} ionic steps (assumed) x ~{:.0f} SCF{}".format(ionic, later, note)
    if first:
        same, how = first
    else:
        same, how = median([r["run"]["scf_steps"] for r in recs if r["calc"] == p["calc"] and r["run"].get("scf_steps")]), \
            "as in similar records"
    if p.get("nelm") and p["nelm"] < (same or static):             # a fixed step count (a scaling test's NELM 8)
        return p["nelm"], "NELM = {}".format(p["nelm"])
    return int(same or static), how


def cmd_like(args):
    recs = [r for r in ledger() if not any(r["task"].startswith(t) for t in args.skip)
            and r.get("finished") and r["norm"].get("s_per_scf") and r["system"].get("npw")
            and r["system"].get("nkpts") and r["system"].get("nbands") and r["parallel"].get("ranks")]
    estimates, array_job = [], False
    for d in args.dirs:
        calc_dir = os.path.realpath(d)
        if os.path.isfile(os.path.join(calc_dir, "INCAR")):
            plans = [planned_vasp(calc_dir)]
        else:
            plans = [p for name, prog, _ in vasp_check.qe_inputs(calc_dir) for p in [plan_for(calc_dir, name, prog)] if p]
        if not plans:
            print("{}: no INCAR, or QE input the planner sizes (pw.x, ph.x, hp.x, neb.x), found.".format(d))
            continue
        ranks, script, is_array = planned_ranks(calc_dir)
        array_job = array_job or is_array
        ranks = args.ranks or ranks
        for p in plans:
            bucket, lr_steps, lr_how = bucket_for(p, recs)
            label = d + ("/" + p["file"] if p.get("file") else "")
            print("{}: {} {} {}, {} atoms {}, V {} A^3, cutoff {} eV, k {}{}, ranks {}".format(
                label, p["code"], p["class"], p["calc"], p["natoms"] or "?", formula(p["species"]) or "",
                "{:.1f}".format(p["volume"]) if p["volume"] else "?", "{:.0f}".format(p["encut"]) if p["encut"] else "?",
                p["kmesh"] or "?", " listed" if p["kmesh_explicit"] else " mesh" + (" -> {} irreducible".format(p["nk_irr"]) if p.get("nk_irr") else ""),
                "{} ({})".format(ranks, os.path.relpath(script)) if ranks and script else (ranks or "? (assumed as in the record)")))
            if not bucket:
                print("  No {} {} records on this cluster yet: size it from the template and flag it.".format(p["code"], p["class"]))
                continue
            if not p["natoms"]:
                print("  Couldn't read the structure; no estimate.")
                continue
            scaled = sorted((scale_from(p, r, ranks or r["parallel"]["ranks"]) for r in bucket), key=lambda x: x["dist"])[:3]
            steps, how = (lr_steps, lr_how) if lr_steps else planned_steps(p, bucket)
            tfit = fit_time(bucket) if p["class"] == "semilocal" else None
            startup = median(startup_by_job(bucket)) or 30.0
            fit = fit_memory(bucket, p["class"].startswith("hybrid"))
            rows = []
            for x in scaled:
                r, pl = x["rec"], x["planned"]
                n_ranks = ranks or r["parallel"]["ranks"]
                nk = pl["nkpts_full"] if p["class"].startswith("hybrid") else pl["nkpts"]
                wf = nk * (p["ispin"] or 1) * pl["nbands"] * pl["npw"] * 16 / 1024.0 / n_ranks
                if fit:
                    mem_rank = fit[0] + fit[1] * wf
                else:
                    wf_r = ((r["system"].get("nkpts_full") or r["system"]["nkpts"]) if p["class"].startswith("hybrid")
                            else r["system"]["nkpts"]) * (r["system"].get("ispin") or 1) * r["system"]["nbands"] \
                        * r["system"]["npw"] * 16 / 1024.0 / r["parallel"]["ranks"]
                    mem_rank = r["run"]["mem_rank_kb"] + 3.0 * max(0.0, wf - wf_r)
                rows.append({"x": x, "time": x["s_scf"] * steps, "mem_rank": mem_rank, "ranks": n_ranks})
                print("  from {} {:14} d={:.2f}: nk {:.0f} nb {:.0f} npw {:.0f}, x{:.2f} work{}".format(
                    r["task"].split("-")[0], r["dir"][:14], x["dist"], pl["nkpts"], pl["nbands"], pl["npw"], x["growth"],
                    "" if tfit else " -> {:.2f} s/SCF".format(x["s_scf"])))
            close = [row for row in rows if row["x"]["dist"] <= rows[0]["x"]["dist"] + 0.3]
            t = max(row["time"] for row in close)
            m = max(row["mem_rank"] for row in close)
            n_ranks = rows[0]["ranks"]
            if tfit:
                work = fit_work(dict(rows[0]["x"]["planned"], nbands=rows[0]["x"]["planned"]["nbands"]), p["class"])
                t = (tfit[0] + tfit[1] * work / n_ranks) * steps
                print("  time model fitted over {} records: {:.2f} s + {:.3g} s per unit of work/rank per SCF step".format(
                    tfit[2], tfit[0], tfit[1]))
            far = scaled[0]["growth"] > 8 or scaled[0]["growth"] < 1 / 8.0
            print("  estimate: {} SCF steps ({}) x {:.2f} s = {}; memory {} per rank x {} = {}{}".format(
                steps, how, t / steps, fmt_s(t), fmt_mem(m), n_ranks, fmt_mem(m * n_ranks),
                " (memory fit over {} records)".format(fit[2]) if fit else ""))
            if far:
                print("  far from every record (x{:.0f} the work of the nearest): treat as rough; a short probe run "
                      "(e.g. NELM = 3) gives a real number.".format(scaled[0]["growth"]))
            estimates.append({"label": label, "time": t, "mem": m * n_ranks, "startup": startup})
    if not estimates:
        return
    wall = (max(e["time"] for e in estimates) if array_job else sum(e["time"] for e in estimates)) + estimates[0]["startup"]
    mem = max(e["mem"] for e in estimates)
    req_t = max(15 * 60, int(math.ceil(2 * wall / 900.0)) * 900)
    req_m = max(2, int(math.ceil(1.5 * mem / 1024.0 ** 2)))
    print("{}: {} + startup {} = {} wall, {} memory".format(
        "longest array element" if array_job else ("chained job" if len(estimates) > 1 else "job"),
        fmt_s(wall - estimates[0]["startup"]), fmt_s(estimates[0]["startup"]), fmt_s(wall), fmt_mem(mem)))
    print("request (x2 time, x1.5 memory): #SBATCH -t {}  --mem={}G".format(fmt_s(req_t)[:-3] + ":00", req_m))
    print("caveat: scaled from small-cell records on this cluster (same code and functional class); parallel "
          "efficiency, NCORE/KPAR changes and SCF difficulty are not modelled. A partition that bills memory bills it here too.")


if __name__ == "__main__":
    main()
