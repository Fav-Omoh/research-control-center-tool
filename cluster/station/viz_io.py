#!/usr/bin/env python3
"""Exports for the desk-card structure viewer (ui/structure.js), from VASP and Quantum ESPRESSO files, read with
plain code (no model): the structure as a POSCAR, a relaxation trajectory with energy and max force per ionic step,
magnetic moments per atom, and charge, spin or difference densities reduced to a small grid.

    rcc-structure  ->  viz_io.py structure <file>... [-o analysis/<name>.vasp] [--trajectory [F]] [--moments [F]]
                                          [--density [F]] [--spin F] [--minus F...] [--max-points N] [--step N]
                                          [--kspacing X] [--cards]

What it reads (by name, then by content):
    VASP   POSCAR/CONTCAR/*.vasp, OUTCAR (positions, cells, forces, energies, "magnetization (x/y/z)"), XDATCAR (with
           OSZICAR next to it for energies), vasprun.xml, OSZICAR or VASP's stdout (energies only), CHGCAR/CHG/AECCAR*/
           PARCHG* (density; the magnetization block of ISPIN 2 is the spin channel).
    QE     pw.x inputs and outputs (qe_io), pp.x output as a Gaussian cube (output_format = 6) or a filplot file.

What the viewer reads, next to the structure analysis/<name>.vasp:
    <name>.view.json      manifest: which of the files below exist, plus every ionic step's energy and max force
    <name>.xdatcar        trajectory (XDATCAR, the cell written per frame so vc-relax and ISIF 3 work; VESTA, OVITO
                          and ASE read it too)
    <name>.moments.json   moments per atom, in the POSCAR's atom order ("poscar_index", 1-based)
    <name>.density.bin    "RCCDENS1", a uint32 header length, a JSON header (cell, atoms, grid, channels), then
                          float32 little-endian values per channel, x fastest (VASP's order), point i at i/n
Several runs given in order (a relaxation, its continuations, an OSZICAR or Slurm output with energies only) make one
trajectory; steps without positions show in the energy history only.

Densities are reduced by a box average (width f, centred on every f-th point, periodic), so the cell's mean and the
integrated charge are kept. Reading a large CHGCAR is heavy for a login node: outside a Slurm job the inputs may be
at most LOGIN_MAX_MB in total and get LOGIN_CPU_S of CPU time; larger ones run in a small Slurm job (one core).
Python 3.6 compatible, stdlib only (the station's python3 on Expanse has no usable numpy).
"""
import json
import math
import os
import re
import struct
import sys
import time
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import qe_io  # noqa: E402

BOHR = qe_io.BOHR
MAX_POINTS = 262144                   # 64^3 per channel: about 1 MB of float32
MAX_FILE_MB = 8                       # a density file is never bigger (the results pull fetches it)
LOGIN_MAX_MB = 400                    # density inputs read on a login node, in total (about 22M grid values)
LOGIN_CPU_S = 240                     # CPU seconds a login-node run may use before the kernel stops it
FLOAT = re.compile(r"-?\d+\.\d*(?:[EeDd][-+]?\d+)?")


# ---------- what a file is ----------

VOLUMETRIC = ("CHGCAR", "CHG", "AECCAR", "PARCHG")


def kind_of(path):
    """outcar, xdatcar, oszicar, vasprun, chgcar, cube, poscar, qe-output, qe-input, filplot, or None."""
    name = os.path.basename(path)
    up = name.upper()
    if up.startswith("OUTCAR"):
        return "outcar"
    if up.startswith("XDATCAR") or name.endswith(".xdatcar"):
        return "xdatcar"
    if up.startswith("OSZICAR"):
        return "oszicar"
    if name.startswith("vasprun") and name.endswith(".xml"):
        return "vasprun"
    if up.startswith(VOLUMETRIC) or name.endswith((".chgcar", ".CHGCAR")):
        return "chgcar"
    if name.endswith((".cube", ".cub")):
        return "cube"
    if up.startswith(("POSCAR", "CONTCAR")) or name.endswith((".vasp", ".poscar")):
        return "poscar"
    try:
        with open(path, errors="replace") as f:
            head = f.read(65536)
    except OSError:
        return None
    if "Program PWSCF" in head:
        return "qe-output"
    prog = qe_io.program_of(path)
    if prog and prog[0] in ("pw", "neb", "cp"):
        return "qe-input"
    if re.search(r"^\s*\d+\s+(?:T=.*?)?F=\s*\S+\s+E0=", head, re.M):
        return "oszicar"                                   # VASP's stdout (a Slurm output) has OSZICAR's step lines
    lines = head.splitlines()
    if len(lines) > 3 and re.match(r"^\s*(\d+\s+){7}\d+\s*$", lines[1]):
        return "filplot"                                   # pp.x filplot: title, then nr1x nr2x nr3x nr1 nr2 nr3 nat ntyp
    return None


# ---------- POSCAR ----------

def clean_species(s):
    m = re.match(r"^[A-Z][a-z]?", s.strip())
    return m.group(0) if m else s.strip()


def poscar_from_lines(lines, start=0):
    """(structure, index after it) from POSCAR lines. structure: lattice (Å rows), elements per atom, frac,
    fixed (if_pos per atom, 1 = free; None without Selective dynamics), species and counts as written."""
    i = start
    title = lines[i].strip()
    scale = [float(x) for x in lines[i + 1].split()[:3]]
    lattice = [[float(x) for x in lines[i + k].split()[:3]] for k in (2, 3, 4)]
    vol = abs(qe_io.det3(lattice))
    if len(scale) == 3:
        lattice = [[v * scale[j] for j, v in enumerate(row)] for row in lattice]
    elif scale[0] < 0:
        s = (-scale[0] / vol) ** (1.0 / 3)
        lattice = [[v * s for v in row] for row in lattice]
    else:
        lattice = [[v * scale[0] for v in row] for row in lattice]
    i += 5
    tok = lines[i].split()
    species = None
    if tok and all(not re.match(r"^[-+]?\d+$", t) for t in tok):
        species = [clean_species(t) for t in tok]
        i += 1
        tok = lines[i].split()
    counts = [int(t) for t in tok]
    if species is None:                                    # VASP 4: names from the title, if it lists them
        guess = [clean_species(t) for t in re.split(r"[\s,;_-]+", title) if t]
        guess = [g for g in guess if g in qe_io.ELEMENTS]
        species = guess if len(guess) == len(counts) else ["X{}".format(k + 1) for k in range(len(counts))]
    i += 1
    sd = lines[i].strip()[:1].lower() == "s"
    if sd:
        i += 1
    cart = lines[i].strip()[:1].lower() in ("c", "k")
    i += 1
    n = sum(counts)
    inv = qe_io.inv3(lattice)
    frac, fixed = [], []
    for k in range(n):
        w = lines[i + k].split()
        v = [float(x) for x in w[:3]]
        if cart:
            s = scale[0] if len(scale) == 1 and scale[0] > 0 else 1.0
            v = [sum(v[j] * s * inv[j][c] for j in range(3)) for c in range(3)]
        frac.append(v)
        fixed.append([0 if x.upper().startswith("F") else 1 for x in w[3:6]] if sd and len(w) >= 6 else [1, 1, 1])
    elements = [species[k] for k, c in enumerate(counts) for _ in range(c)]
    st = {"title": title, "lattice": lattice, "elements": elements, "labels": list(elements), "frac": frac,
          "fixed": fixed if sd else None, "species": species, "counts": counts}
    return st, i + n


def read_poscar(path):
    with open(path, errors="replace") as f:
        lines = f.read().splitlines()
    return poscar_from_lines(lines)[0]


def blocks_of(st):
    """[(element, count)] runs in atom order (a POSCAR may repeat a species, e.g. O Si O)."""
    out = []
    for e in st["elements"]:
        if out and out[-1][0] == e:
            out[-1][1] += 1
        else:
            out.append([e, 1])
    return out


def write_poscar(st, title):
    b = blocks_of(st)
    sd = bool(st.get("fixed")) and any(0 in f for f in st["fixed"])
    out = [title, "1.0"] + ["  {:20.12f} {:20.12f} {:20.12f}".format(*row) for row in st["lattice"]]
    out += ["  " + "  ".join(e for e, _ in b), "  " + "  ".join(str(c) for _, c in b)]
    if sd:
        out.append("Selective dynamics")
    out.append("Direct")
    for i, f in enumerate(st["frac"]):
        line = "  {:16.12f} {:16.12f} {:16.12f}".format(*[x % 1.0 for x in f])
        if sd:
            line += "  " + " ".join("T" if x else "F" for x in st["fixed"][i])
        out.append(line)
    return "\n".join(out) + "\n"


def write_xdatcar(frames, title):
    """Every frame with its cell (VASP's variable-cell XDATCAR), atoms in the frames' own order."""
    b = blocks_of(frames[0])
    out = []
    for k, fr in enumerate(frames, 1):
        out += [title, "1.0"] + ["  {:20.12f} {:20.12f} {:20.12f}".format(*row) for row in fr["lattice"]]
        out += ["  " + "  ".join(e for e, _ in b), "  " + "  ".join(str(c) for _, c in b)]
        out.append("Direct configuration= {:5d}".format(k))
        out += ["  {:16.12f} {:16.12f} {:16.12f}".format(*[x % 1.0 for x in f]) for f in fr["frac"]]
    return "\n".join(out) + "\n"


def grouped(st):
    """A QE structure in POSCAR order (grouped by element) and the map QE index -> POSCAR index (0-based)."""
    seen, idx = qe_io.order(st)
    g = dict(st)
    for key in ("elements", "labels", "frac", "fixed", "forces"):
        if g.get(key):
            g[key] = [st[key][i] for i in idx]
    return g, {i: n for n, i in enumerate(idx)}


# ---------- VASP: trajectories, energies, moments ----------

def nearby(path, name):
    p = os.path.join(os.path.dirname(os.path.abspath(path)), name)
    return p if os.path.isfile(p) else None


def free_flags(path, n):
    """if_pos per atom from the POSCAR (or CONTCAR) next to a VASP output, or None."""
    for name in ("POSCAR", "CONTCAR"):
        p = nearby(path, name)
        if p:
            try:
                st = read_poscar(p)
            except (ValueError, IndexError, OSError):
                continue
            if len(st["frac"]) == n:
                return st["fixed"]
    return None


def fmax(forces, fixed):
    """Largest force on a free atom, fixed directions left out (eV/Å)."""
    best = 0.0
    for i, f in enumerate(forces):
        flags = fixed[i] if fixed else (1, 1, 1)
        best = max(best, math.sqrt(sum((f[k] if flags[k] else 0.0) ** 2 for k in range(3))))
    return best


def outcar(path):
    """Frames (lattice, frac, forces, F and E0 per ionic step) and the last magnetization tables of an OUTCAR,
    read line by line (an OUTCAR can be hundreds of MB)."""
    names, counts, nions = [], [], None
    lattice, frames = None, []
    mags, energy_block = {}, False
    with open(path, errors="replace") as f:
        for line in f:
            if "VRHFIN =" in line:
                names.append(clean_species(line.split("=", 1)[1].split(":")[0]))
            elif "ions per type =" in line:
                counts = [int(x) for x in line.split("=")[1].split()]
            elif nions is None and "NIONS =" in line:
                nions = int(line.split("NIONS =")[1].split()[0])
            elif "direct lattice vectors" in line:
                rows = [FLOAT.findall(next(f)) for _ in range(3)]
                lattice = [[float(x) for x in r[:3]] for r in rows]
            elif line.startswith(" POSITION") and "TOTAL-FORCE" in line and nions and lattice:
                next(f)
                cart, forces = [], []
                for _ in range(nions):
                    v = [float(x) for x in FLOAT.findall(next(f))[:6]]
                    cart.append(v[:3])
                    forces.append(v[3:6])
                frames.append({"lattice": lattice, "frac": [qe_io.to_frac(c, lattice) for c in cart], "forces": forces,
                               "F": None, "E0": None})
            elif "FREE ENERGIE OF THE ION-ELECTRON SYSTEM" in line:
                energy_block = True
            elif energy_block and "free  energy   TOTEN" in line and frames:
                frames[-1]["F"] = float(FLOAT.findall(line.split("=")[1])[0])
            elif energy_block and "energy(sigma->0)" in line and frames:
                frames[-1]["E0"] = float(FLOAT.findall(line.split("energy(sigma->0)")[1])[0])
                energy_block = False
            else:
                m = re.match(r"^\s*magnetization \(([xyz])\)\s*$", line)
                if m:
                    mags[m.group(1)] = magnetization_table(f)
    elements = []
    if names and counts and len(names) >= len(counts):
        elements = [names[k] for k, c in enumerate(counts) for _ in range(c)]
    else:
        p = nearby(path, "POSCAR") or nearby(path, "CONTCAR")
        elements = read_poscar(p)["elements"] if p else ["X"] * (nions or 0)
    for fr in frames:
        fr["elements"] = elements
        fr["labels"] = elements
    return {"frames": frames, "elements": elements, "mags": mags}


def magnetization_table(f):
    """Rows of a "magnetization (x)" table: the tot column per ion, and the tot row."""
    rows, total, started = [], None, False
    for line in f:
        s = line.strip()
        if not started:
            if s.startswith("# of ion"):
                started = True
                next(f)                                        # dashes
            elif s and not s.startswith("#") and not s.startswith("-"):
                return {"atoms": rows, "total": total}
            continue
        if s.startswith("---"):
            continue
        if s.startswith("tot"):
            total = float(s.split()[-1])
            break
        w = s.split()
        if not w or not re.match(r"^\d+$", w[0]):
            break
        rows.append(float(w[-1]))
    return {"atoms": rows, "total": total}


def oszicar_steps(path):
    """F and E0 per ionic step from an OSZICAR or VASP's stdout ("  12 F= ... E0= ...")."""
    out = []
    pat = re.compile(r"^\s*(\d+)\s+(?:T=.*?)?F=\s*(\S+)\s+E0=\s*(\S+)")
    with open(path, errors="replace") as f:
        for line in f:
            m = pat.match(line)
            if m:
                out.append({"F": qe_io.num(m.group(2)), "E0": qe_io.num(m.group(3))})
    return out


def xdatcar(path):
    """Frames of an XDATCAR (fixed or variable cell), with F and E0 from an OSZICAR next to it when the counts fit."""
    with open(path, errors="replace") as f:
        lines = f.read().splitlines()
    frames, i, n = [], 0, len(lines)
    st = None
    while i < n:
        s = lines[i].strip().lower()
        if not s:
            i += 1
            continue
        if s.startswith(("direct", "cartesian")) and st is not None:
            nat = len(st["elements"])
            vals = [[float(x) for x in lines[i + 1 + k].split()[:3]] for k in range(nat)]
            if s.startswith("cartesian"):
                vals = [qe_io.to_frac(v, st["lattice"]) for v in vals]
            frames.append({"lattice": st["lattice"], "elements": st["elements"], "labels": st["elements"],
                           "frac": vals, "F": None, "E0": None})
            i += 1 + nat
            continue
        st, _ = header_only(lines, i)                         # a header block: title, scale, cell, species, counts
        i += 7 if st["_species_line"] else 6
    osz = nearby(path, "OSZICAR")
    if osz:
        steps = oszicar_steps(osz)
        if len(steps) >= len(frames):
            for fr, e in zip(frames, steps):
                fr.update(e)
    return frames


def header_only(lines, i):
    """The cell, species and counts of an XDATCAR header at line i."""
    scale = float(lines[i + 1].split()[0])
    lattice = [[float(x) * scale for x in lines[i + k].split()[:3]] for k in (2, 3, 4)]
    tok = lines[i + 5].split()
    if all(not re.match(r"^[-+]?\d+$", t) for t in tok):
        species, counts, sp = [clean_species(t) for t in tok], [int(t) for t in lines[i + 6].split()], True
    else:
        counts, sp = [int(t) for t in tok], False
        guess = [clean_species(t) for t in re.split(r"[\s,;_-]+", lines[i].strip()) if t]
        guess = [g for g in guess if g in qe_io.ELEMENTS]
        species = guess if len(guess) == len(counts) else ["X{}".format(k + 1) for k in range(len(counts))]
    return {"lattice": lattice, "elements": [species[k] for k, c in enumerate(counts) for _ in range(c)],
            "_species_line": sp}, i


def vasprun(path):
    """Frames from vasprun.xml (cell, positions, forces, F and E0 per ionic step), read as a stream."""
    import xml.etree.ElementTree as ET
    elements, fixed, frames = [], None, []

    def vecs(el):
        return [[float(x) for x in v.text.split()] for v in el.findall("v")]
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == "atominfo":
            arr = [a for a in el.findall("array") if a.get("name") == "atoms"]
            if arr:
                elements = [clean_species(rc.findall("c")[0].text) for rc in arr[0].find("set").findall("rc")]
            el.clear()
        elif el.tag == "structure" and el.get("name") == "initialpos":
            sel = [v for v in el.findall("varray") if v.get("name") == "selective"]
            if sel:
                fixed = [[0 if x.upper().startswith("F") else 1 for x in v.text.split()] for v in sel[0].findall("v")]
        elif el.tag == "calculation":
            s = el.find("structure")
            if s is None:
                el.clear()
                continue
            basis = [v for v in s.find("crystal").findall("varray") if v.get("name") == "basis"][0]
            pos = [v for v in s.findall("varray") if v.get("name") == "positions"][0]
            frc = [v for v in el.findall("varray") if v.get("name") == "forces"]
            en = el.find("energy")
            val = {i.get("name"): float(i.text) for i in en.findall("i")} if en is not None else {}
            frames.append({"lattice": vecs(basis), "frac": vecs(pos), "forces": vecs(frc[0]) if frc else None,
                           "F": val.get("e_fr_energy"), "E0": val.get("e_0_energy"),
                           "elements": elements, "labels": elements})
            el.clear()
    for fr in frames:
        fr["fixed"] = fixed
    return frames


def vasp_moments(mags, elements):
    """Rows for the moments JSON from OUTCAR's last magnetization tables (tot column)."""
    if "x" not in mags or not mags["x"]["atoms"]:
        return [], None, None
    nc = "y" in mags and "z" in mags and len(mags["y"]["atoms"]) == len(mags["x"]["atoms"])
    rows = []
    for i, mx in enumerate(mags["x"]["atoms"]):
        m = [mx, mags["y"]["atoms"][i], mags["z"]["atoms"][i]] if nc else mx
        rows.append({"atom": i + 1, "element": elements[i] if i < len(elements) else "X", "magn": m, "poscar_index": i + 1})
    total = [mags[k]["total"] for k in "xyz"] if nc else mags["x"]["total"]
    return rows, total, "noncollinear" if nc else "collinear"


# ---------- sources: one or more runs in order ----------

def load_source(path):
    """{"kind", "frames", "steps", "moments", "structure"} for one file. Steps carry F, E0 and max force; a step has
    a frame when the file has positions."""
    kind = kind_of(path)
    out = {"kind": kind, "path": path, "frames": [], "moments": None, "structure": None}
    if kind == "outcar":
        d = outcar(path)
        fixed = free_flags(path, len(d["elements"]))
        for fr in d["frames"]:
            fr["fixed"] = fixed
            fr["fmax"] = fmax(fr["forces"], fixed) if fr.get("forces") else None
        out["frames"] = d["frames"]
        rows, total, how = vasp_moments(d["mags"], d["elements"])
        out["moments"] = {"atoms": rows, "total": total, "kind": how} if rows else None
    elif kind == "xdatcar":
        out["frames"] = xdatcar(path)
    elif kind == "vasprun":
        fr = vasprun(path)
        for x in fr:
            x["fmax"] = fmax(x["forces"], x["fixed"]) if x.get("forces") else None
        out["frames"] = fr
    elif kind == "oszicar":
        out["steps_only"] = oszicar_steps(path)
    elif kind == "poscar":
        out["frames"] = [read_poscar(path)]
        out["static"] = True
    elif kind == "qe-input":
        st = qe_io.structure_from_input(path)
        out["frames"] = [grouped(st)[0]] if st else []
        out["static"] = True
    elif kind == "qe-output":
        frames = [f for f in qe_io.output_frames(path) if f]
        mapped = []
        for fr in frames:
            g, _ = grouped(fr)
            g["E0"] = fr.get("energy_eV")
            g["F"] = None
            mapped.append(g)
        out["frames"] = mapped
        mags = qe_io.moments(path)
        if mags and frames:
            _, place = grouped(frames[-1])
            rows = [dict(m, element=frames[-1]["elements"][m["atom"] - 1], poscar_index=place.get(m["atom"] - 1, -1) + 1)
                    for m in mags if 0 < m["atom"] <= len(frames[-1]["elements"])]
            nc = any(isinstance(m["magn"], list) for m in rows)
            out["moments"] = {"atoms": rows, "total": None, "kind": "noncollinear" if nc else "collinear"}
    elif kind in ("chgcar", "cube", "filplot"):
        out["structure"] = density_structure(path, kind)
        out["frames"] = [out["structure"]] if out["structure"] else []
        out["static"] = True
    else:
        sys.exit("{}: not a file rcc-structure reads (VASP POSCAR, OUTCAR, XDATCAR, OSZICAR, vasprun.xml, CHGCAR; "
                 "QE pw.x input or output, pp.x cube or filplot).".format(path))
    if not out["frames"] and kind != "oszicar":
        sys.exit("{}: no structure found.".format(path))
    return out


def run_label(path):
    """A short name for a run: its folder relative to the task (cont-1/int_s0), else the file name."""
    full = os.path.abspath(path)
    task = os.environ.get("RCC_TASK_DIR")
    d = os.path.dirname(full)
    if task and (d + os.sep).startswith(os.path.realpath(task) + os.sep):
        rel = os.path.relpath(d, os.path.realpath(task))
    else:
        parts = d.split(os.sep)
        rel = os.sep.join(p for p in parts[-2:] if p)
        m = [k for k, p in enumerate(parts) if re.match(r"^(?:[A-Z]{2,5}\d{3}|T\d{3})", p)]   # a task folder (BTO001-..., LAB003-...)
        if m:
            rel = os.sep.join(parts[m[-1] + 1:]) or "."
    name = os.path.basename(full)
    return name if rel in (".", "") else "{}/{}".format(rel, name)


def combine(sources):
    """One trajectory from several runs in order: frames with positions, and every ionic step (energy, max force,
    run, the run's own step number, the frame index when it has one)."""
    frames, steps, runs = [], [], []
    for src in sources:
        label = run_label(src["path"])
        first = len(steps)
        if src.get("steps_only") is not None:
            for k, e in enumerate(src["steps_only"], 1):
                steps.append({"step": len(steps) + 1, "run": label, "run_step": k, "E0": e.get("E0"), "F": e.get("F")})
            runs.append({"run": label, "steps": [first + 1, len(steps)], "positions": False})
            continue
        if src.get("static"):
            continue
        for k, fr in enumerate(src["frames"]):
            frames.append(fr)
            steps.append({"step": len(steps) + 1, "run": label, "run_step": k + (0 if src["kind"] == "qe-output" else 1),
                          "frame": len(frames) - 1, "E0": fr.get("E0"), "F": fr.get("F"), "fmax": fr.get("fmax")})
        runs.append({"run": label, "steps": [first + 1, len(steps)], "positions": True})
    if frames:
        for fr in frames[1:]:
            if fr["elements"] != frames[0]["elements"]:
                sys.exit("The runs have different atoms ({} vs {}); give them separately.".format(
                    " ".join("{}{}".format(e, c) for e, c in blocks_of(frames[0])),
                    " ".join("{}{}".format(e, c) for e, c in blocks_of(fr))))
    for s in steps:
        for k in ("E0", "F", "fmax"):
            if s.get(k) is not None:
                s[k] = round(s[k], 6)
            elif k in s:
                del s[k]
    return frames, steps, runs


# ---------- densities ----------

class Tokens(object):
    """Whitespace-separated tokens of a file from its current position, read in 4 MB chunks."""

    def __init__(self, f):
        self.f, self.buf, self.pos, self.carry = f, [], 0, ""

    def _fill(self):
        chunk = self.f.read(1 << 22)
        if not chunk:
            if self.carry:
                self.buf, self.pos, self.carry = [self.carry], 0, ""
                return True
            return False
        text = self.carry + chunk
        if text[-1].isspace():
            self.carry = ""
        else:
            cut = max(text.rfind(" "), text.rfind("\n"), text.rfind("\t"))
            self.carry, text = text[cut + 1:], text[:cut + 1]
        self.buf, self.pos = text.split(), 0
        return True

    def floats(self, n):
        out = array("d")
        while len(out) < n:
            if self.pos >= len(self.buf) and not self._fill():
                raise ValueError("the file ends inside a grid ({} of {} values)".format(len(out), n))
            take = self.buf[self.pos:self.pos + n - len(out)]
            try:
                out.extend(map(float, take))
            except ValueError:
                out.extend(qe_io.num(t) if qe_io.num(t) is not None else 0.0 for t in take)   # 1.0D-5, or ******
            self.pos += len(take)
        return out

    def next(self):
        if self.pos >= len(self.buf) and not self._fill():
            return None
        self.pos += 1
        return self.buf[self.pos - 1]


def density_structure(path, kind):
    try:
        if kind == "chgcar":
            with open(path, errors="replace") as f:
                return vasp_header(f)[0]
        if kind == "cube":
            with open(path, errors="replace") as f:
                return cube_header(f)[0]
        with open(path, errors="replace") as f:
            return filplot_header(f)[0]
    except (ValueError, IndexError, StopIteration) as exc:
        sys.exit("{}: can't read its header ({}).".format(path, exc))


def vasp_header(f):
    """The structure at the top of a CHGCAR (a POSCAR), and the grid dimensions after it."""
    lines = [f.readline() for _ in range(6)]                  # title, scale, cell, species (or counts)
    if not re.match(r"^\s*\d", lines[5]):
        lines.append(f.readline())                            # counts after the species line
    counts = [int(x) for x in lines[-1].split()]
    mode = f.readline()
    lines.append(mode)
    if mode.strip()[:1].lower() == "s":
        lines.append(f.readline())
    lines += [f.readline() for _ in range(sum(counts))]
    st, _ = poscar_from_lines([l.rstrip("\n") for l in lines])
    line = f.readline()
    while line and not line.strip():
        line = f.readline()
    dims = [int(x) for x in line.split()[:3]]
    return st, dims


def cube_header(f):
    """Gaussian cube (pp.x output_format = 6): structure (bohr -> Å), grid dims (x, y, z), origin in fractions."""
    f.readline()
    f.readline()
    w = f.readline().split()
    nat_raw, origin = int(w[0]), [float(x) for x in w[1:4]]
    axes, dims, unit = [], [], BOHR
    for k in range(3):
        w = f.readline().split()
        n = int(w[0])
        if k == 0 and n < 0:                                  # negative counts: lengths in Å
            unit = 1.0
        dims.append(abs(n))
        axes.append([float(x) * unit * abs(n) for x in w[1:4]])
    elements, cart = [], []
    for _ in range(abs(nat_raw)):
        w = f.readline().split()
        z = int(float(w[0]))
        elements.append(ELEMENT_OF_Z[z] if 0 < z < len(ELEMENT_OF_Z) else "X")
        cart.append([float(x) * unit for x in w[2:5]])
    if nat_raw < 0:                                           # orbital cube: one more line before the values
        f.readline()
    st = {"title": "cube", "lattice": axes, "elements": elements, "labels": elements,
          "frac": [qe_io.to_frac(c, axes) for c in cart], "fixed": None}
    st["origin"] = qe_io.to_frac([x * unit for x in origin], axes)
    return regroup(st), dims


def regroup(st):
    """Atoms grouped by element (POSCAR order), as the desk card's .vasp has them."""
    g, _ = grouped(st)
    return g


def filplot_header(f):
    """pp.x filplot: structure and grid (nr1, nr2, nr3), the padded dims (nr1x...), plot_num."""
    f.readline()
    w = [int(x) for x in f.readline().split()]
    nrx, nr, nat, ntyp = w[0:3], w[3:6], w[6], w[7]
    w = f.readline().split()
    ibrav, celldm = int(w[0]), [float(x) for x in w[1:7]]
    alat = celldm[0]
    if ibrav == 0:
        at = [[float(x) for x in f.readline().split()[:3]] for _ in range(3)]
        lattice = [[x * alat * BOHR for x in row] for row in at]
    else:
        lattice = [[x * BOHR for x in row] for row in qe_io.latgen(ibrav, celldm)]
    w = f.readline().split()
    plot_num = int(w[-1])
    names = {}
    for _ in range(ntyp):
        w = f.readline().split()
        names[int(w[0])] = w[1]
    elements, cart = [], []
    for _ in range(nat):
        w = f.readline().split()
        cart.append([float(x) * alat * BOHR for x in w[1:4]])
        elements.append(qe_io.element_of(names.get(int(w[4]), "X")))
    st = {"title": "filplot", "lattice": lattice, "elements": elements, "labels": elements,
          "frac": [qe_io.to_frac(c, lattice) for c in cart], "fixed": None, "plot_num": plot_num}
    return regroup(st), nr, nrx, plot_num


ELEMENT_OF_Z = ["X"] + """H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr
Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os
Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr""".split()


def box_weights(f):
    """Offsets and weights of a box average of width f centred on a point (even f: half weight at both ends)."""
    if f == 1:
        return [(0, 1.0)]
    h = f // 2
    if f % 2:
        return [(o, 1.0 / f) for o in range(-h, h + 1)]
    return [(o, (0.5 if abs(o) == h else 1.0) / f) for o in range(-h, h + 1)]


def reduce_grid(data, dims, factors):
    """Box-average a periodic grid (axis 0 fastest) by integer factors that divide each dimension."""
    n0, n1, n2 = dims
    f0, f1, f2 = factors
    if f0 > 1:
        m0 = n0 // f0
        acc = None
        for o, w in box_weights(f0):
            sl = data[o % f0::f0]                     # per row: values at i*f0 + (o mod f0)
            if o < 0:                                 # i*f0 + o is one stride earlier: rotate each row right by one
                rot = array("d", sl)
                rot[1:] = sl[:-1]
                rot[0::m0] = sl[m0 - 1::m0]
                sl = rot
            acc = [w * x for x in sl] if acc is None else [a + w * x for a, x in zip(acc, sl)]
        data, n0 = array("d", acc), m0

    def along(data, block, n, f, outer):
        m, out, W = n // f, array("d"), box_weights(f)
        for o in range(outer):
            base = o * n * block
            for j in range(m):
                acc = None
                for off, w in W:
                    s = base + ((j * f + off) % n) * block
                    src = data[s:s + block]
                    acc = [w * x for x in src] if acc is None else [a + w * x for a, x in zip(acc, src)]
                out.extend(acc)
        return out, m
    if f1 > 1:
        data, n1 = along(data, n0, n1, f1, n2)
    if f2 > 1:
        data, n2 = along(data, n0 * n1, n2, f2, 1)
    return data, [n0, n1, n2]


def choose_factors(dims, lengths, max_points):
    """Factors that divide each dimension, reducing the finest axis first, until the grid has at most max_points."""
    f = [1, 1, 1]

    def size():
        return (dims[0] // f[0]) * (dims[1] // f[1]) * (dims[2] // f[2])
    while size() > max_points:
        best = None
        for k in range(3):
            nxt = next((d for d in range(f[k] + 1, dims[k] + 1) if dims[k] % d == 0), None)
            if nxt is None:
                continue
            spacing = lengths[k] * f[k] / dims[k]
            if best is None or spacing < best[0]:
                best = (spacing, k, nxt)
        if best is None:
            break
        f[best[1]] = best[2]
    return f


def transpose_zfast(data, dims):
    """A grid stored z fastest (cube files) to x fastest. dims are (nx, ny, nz)."""
    nx, ny, nz = dims
    out = array("d", bytes(8 * nx * ny * nz))
    for ix in range(nx):
        for iy in range(ny):
            col = data[(ix * ny + iy) * nz:(ix * ny + iy + 1) * nz]
            out[ix + nx * iy::nx * ny] = col
    return out


def read_grids(path, kind, max_points, want_spin=True):
    """(structure, reduced dims, factors, full dims, [(channel name, label, unit, values)]) for one density file.
    Values are per Å³ (e/Å³ or μB/Å³)."""
    out = []
    lengths = None
    with open(path, errors="replace") as f:
        if kind == "chgcar":
            st, dims = vasp_header(f)
            vol = abs(qe_io.det3(st["lattice"]))
            lengths = [math.sqrt(sum(x * x for x in r)) for r in st["lattice"]]
            fac = choose_factors(dims, lengths, max_points)
            tok = Tokens(f)
            n = dims[0] * dims[1] * dims[2]
            name = os.path.basename(path).upper()
            label = ("Partial charge density" if name.startswith("PARCHG") else
                     "All-electron density" if name.startswith("AECCAR") else "Charge density")
            blocks = 0
            while True:
                data = tok.floats(n)
                red, rdims = reduce_grid(data, dims, fac)
                del data
                scale = 1.0 / vol
                red = array("d", (x * scale for x in red))
                blocks += 1
                out.append(red)
                if blocks == 4 or not want_spin:
                    break
                if not seek_dims(tok, dims):
                    break
            chans = [("total", label, "e/Å³", out[0])]
            if len(out) == 2:
                chans.append(("spin", "Spin density (up − down)", "μB/Å³", out[1]))
            elif len(out) == 4:
                chans.append(("spin", "Magnetization density (z)", "μB/Å³", out[3]))
            return st, rdims, fac, dims, chans
        if kind == "cube":
            st, dims = cube_header(f)
            lengths = [math.sqrt(sum(x * x for x in r)) for r in st["lattice"]]
            fac = choose_factors(dims, lengths, max_points)
            data = Tokens(f).floats(dims[0] * dims[1] * dims[2])
            red, rz = reduce_grid(data, [dims[2], dims[1], dims[0]], [fac[2], fac[1], fac[0]])   # z fastest
            del data
            rdims = [rz[2], rz[1], rz[0]]
            red = transpose_zfast(red, rdims)
            scale = 1.0 / BOHR ** 3
            red = array("d", (x * scale for x in red))
            return st, rdims, fac, dims, [("total", "Density (cube)", "e/Å³", red)]
        st, nr, nrx, plot_num = filplot_header(f)
        lengths = [math.sqrt(sum(x * x for x in r)) for r in st["lattice"]]
        data = Tokens(f).floats(nrx[0] * nrx[1] * nrx[2])
        if nrx != nr:                                     # padded FFT dimensions: keep nr1 x nr2 x nr3
            data = array("d", (data[i + nrx[0] * (j + nrx[1] * k)] for k in range(nr[2]) for j in range(nr[1])
                               for i in range(nr[0])))
        fac = choose_factors(nr, lengths, max_points)
        red, rdims = reduce_grid(data, nr, fac)
        del data
        scale = 1.0 / BOHR ** 3
        red = array("d", (x * scale for x in red))
        name, label, unit = {0: ("total", "Charge density", "e/Å³"), 6: ("spin", "Spin density (up − down)", "μB/Å³")}.get(
            plot_num, ("total", "pp.x plot_num {}".format(plot_num), "per Å³"))
        return st, rdims, fac, nr, [(name, label, unit, red)]


def seek_dims(tok, dims):
    """Skip augmentation occupancies (and the magnetic moments line of ISPIN 2) to the next grid's dimension line."""
    want = [str(d) for d in dims]
    last = []
    while True:
        t = tok.next()
        if t is None:
            return False
        last = (last + [t])[-3:]
        if last == want:
            return True


def same_cell(a, b, tol=1e-3):
    return all(abs(x - y) <= tol for ra, rb in zip(a, b) for x, y in zip(ra, rb))


def write_density(path, st, rdims, full, fac, channels, sources, origin=None):
    """The viewer's density file: magic, header length, JSON header, float32 values (see the module docstring)."""
    vol = abs(qe_io.det3(st["lattice"]))
    meta = []
    blob = b""
    for name, label, unit, vals in channels:
        n = len(vals)
        mean = sum(vals) / n
        meta.append({"name": name, "label": label, "unit": unit, "min": round(min(vals), 8), "max": round(max(vals), 8),
                     "integral": round(mean * vol, 5), "integral_unit": "e" if unit.startswith("e/") else "μB"})
        a = array("f", vals)
        if sys.byteorder == "big":
            a.byteswap()
        blob += a.tobytes()
    b = blocks_of(st)
    header = {"format": "rcc-density-1", "title": st.get("title", ""), "lattice": st["lattice"],
              "species": [e for e, _ in b], "counts": [c for _, c in b],
              "frac": [[round(x, 6) for x in f] for f in st["frac"]],
              "grid": rdims, "order": "x fastest", "origin": origin or [0.0, 0.0, 0.0], "full_grid": full,
              "factors": fac, "method": "box average of width f centred on every f-th point (periodic)",
              "channels": meta, "sources": sources, "written": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": "rcc-structure"}
    text = json.dumps(header, ensure_ascii=False).encode("utf-8")
    text += b" " * (-len(text) % 4)
    data = b"RCCDENS1" + struct.pack("<I", len(text)) + text + blob
    if len(data) > MAX_FILE_MB * 1e6:
        sys.exit("The density file would be {:.1f} MB (limit {} MB); lower --max-points.".format(len(data) / 1e6, MAX_FILE_MB))
    with open(path, "wb") as f:
        f.write(data)
    return meta, len(data)


def login_guard(paths):
    """Outside a Slurm job, refuse density inputs above LOGIN_MAX_MB and cap the CPU time."""
    if os.environ.get("SLURM_JOB_ID"):
        return
    mb = sum(os.path.getsize(p) for p in paths) / 1e6
    if mb > LOGIN_MAX_MB:
        sys.exit("These density files are {:.0f} MB in total: too heavy for a login node (limit {} MB). Run the same "
                 "rcc-structure command as a small Slurm job (one core, 1 h, at most 8 GB; the cluster notes' job.sh "
                 "pattern, no MPI) or add it to the job.sh that writes the CHGCAR, after VASP; list it under Decisions "
                 "in your report.".format(mb, LOGIN_MAX_MB))
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_CPU)
        cap = LOGIN_CPU_S if hard == resource.RLIM_INFINITY else min(LOGIN_CPU_S, hard)
        resource.setrlimit(resource.RLIMIT_CPU, (cap, hard))
    except (ImportError, ValueError, OSError):
        pass


# ---------- outputs ----------

def guard_target(path, kinds):
    """Refuse writing outside the researcher's task (when run by one), into .rcc/ or a RUNNING folder."""
    task = os.environ.get("RCC_TASK_DIR")
    full = os.path.realpath(path)
    if task:
        root = os.path.realpath(task)
        if not (full + os.sep).startswith(root + os.sep):
            sys.exit("rcc-structure writes only inside your task folder ({}).".format(root))
        if (full + os.sep).startswith(os.path.join(root, ".rcc") + os.sep):
            sys.exit("rcc-structure doesn't write into .rcc/.")
    if os.path.exists(os.path.join(os.path.dirname(full), "RUNNING")):
        sys.exit("{} has a RUNNING marker; a job may be using it.".format(os.path.dirname(path) or "."))
    if not path.endswith(kinds):
        sys.exit("Name it *{}.".format(" or *".join(kinds)))


SUFFIX = {"structure": ".vasp", "trajectory": ".xdatcar", "moments": ".moments.json", "density": ".density.bin",
          "view": ".view.json"}


def stem_of(path):
    """analysis/relaxed.vasp, relaxed.xdatcar, relaxed.moments.json, ... -> analysis/relaxed"""
    for suf in (".moments.json", ".density.bin", ".view.json", ".xdatcar", ".vasp", ".json", ".bin"):
        if path.endswith(suf):
            return path[:-len(suf)]
    if os.path.basename(path).upper() == "XDATCAR":
        return os.path.join(os.path.dirname(path), "XDATCAR")
    return path


def update_view(stem, key, value):
    """Merge one entry into <stem>.view.json, the manifest the viewer looks for next to <stem>.vasp."""
    path = stem + ".view.json"
    try:
        with open(path) as f:
            view = json.load(f)
        if not isinstance(view, dict):
            view = {}
    except (OSError, ValueError):
        view = {}
    view["format"] = "rcc-view-1"
    view[key] = value
    view["written"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(view, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def rel(path, stem):
    return os.path.relpath(os.path.abspath(path), os.path.dirname(os.path.abspath(stem)))


def target(arg, base, kind):
    """The file an output option writes: its own value, or <stem of -o> + the kind's suffix when given bare."""
    if arg is True:
        if not base:
            sys.exit("--{} without a file name needs -o analysis/<name>.vasp (the files share its name).".format(kind))
        return stem_of(base) + SUFFIX[kind]
    return arg


def cmd_structure(args):
    import argparse
    p = argparse.ArgumentParser(
        prog="rcc-structure",
        description="Structure (POSCAR) for the desk-card viewer from VASP or QE files, and the viewer's extras: "
                    "trajectory, moments per atom, density. Several runs in order make one trajectory.")
    p.add_argument("files", nargs="+", help="VASP POSCAR/CONTCAR, OUTCAR, XDATCAR, OSZICAR, vasprun.xml, CHGCAR; QE pw.x "
                   "input or output, pp.x cube or filplot")
    p.add_argument("-o", "--output", help="write the structure here (analysis/<name>.vasp); default: print it")
    p.add_argument("--step", type=int, help="ionic step to export (0 = first frame; default: last)")
    p.add_argument("--trajectory", nargs="?", const=True, help="every ionic step as an XDATCAR (default "
                   "analysis/<name>.xdatcar, after -o), with energy and max force per step in <name>.view.json")
    p.add_argument("--moments", nargs="?", const=True, help="magnetic moment per atom as JSON (default <name>.moments.json)")
    p.add_argument("--density", nargs="?", const=True, help="charge (and spin) density on a small grid (default "
                   "<name>.density.bin), from a CHGCAR, cube or filplot")
    p.add_argument("--spin", help="QE: the spin density file (pp.x plot_num 6) to add as the spin channel")
    p.add_argument("--minus", nargs="+", default=[], help="add a difference channel: this density minus these "
                   "(same grid), e.g. interface minus its two parts")
    p.add_argument("--max-points", type=int, default=MAX_POINTS, help="grid points per channel (default {})".format(MAX_POINTS))
    p.add_argument("--kspacing", type=float, help="print the K_POINTS automatic mesh for this spacing (Å⁻¹, VASP's KSPACING)")
    p.add_argument("--cards", action="store_true", help="print the step as QE cards (CELL_PARAMETERS angstrom, "
                   "ATOMIC_POSITIONS crystal) for a continuation or an scf at the relaxed geometry")
    a = p.parse_args(args)

    sources = [load_source(f) for f in a.files]
    frames, steps, runs = combine(sources)
    statics = [s for s in sources if s.get("static")]
    pool = frames or [fr for s in statics for fr in s["frames"]]
    if not pool:
        sys.exit("No structure in {}.".format(", ".join(a.files)))
    k = a.step if a.step is not None else len(pool) - 1
    if not 0 <= k < len(pool):
        sys.exit("The files have frames 0 to {}.".format(len(pool) - 1))
    fr = pool[k]
    one = sources[-1]
    what = ("input geometry" if one["kind"] in ("qe-input", "poscar") else
            "density file" if one["kind"] in ("chgcar", "cube", "filplot") else
            "frame {} of {}".format(k, len(pool) - 1))
    title = "{} ({})".format(run_label(one["path"]), what)

    if a.kspacing:
        mesh = qe_io.kmesh(fr["lattice"], a.kspacing)
        print("k-spacing {} 1/A -> K_POINTS automatic: {} {} {} 0 0 0  (Gamma-centred). VASP Monkhorst-Pack equivalent: "
              "shift 1 on even divisions ({} {} {} {} {} {}).".format(a.kspacing, *mesh + mesh + [int(m % 2 == 0) for m in mesh]))
    if a.cards:
        print("CELL_PARAMETERS angstrom")
        for row in fr["lattice"]:
            print("  {:18.12f} {:18.12f} {:18.12f}".format(*row))
        print("ATOMIC_POSITIONS crystal")
        for lab, f, fx in zip(fr["labels"], fr["frac"], fr.get("fixed") or [[1, 1, 1]] * len(fr["labels"])):
            print("{:4} {:16.12f} {:16.12f} {:16.12f}{}".format(lab, *f, "" if all(fx) else "  {} {} {}".format(*fx)))
    text = write_poscar(fr, title)
    if a.output:
        guard_target(a.output, (".vasp",))
        os.makedirs(os.path.dirname(os.path.abspath(a.output)), exist_ok=True)
        with open(a.output, "w") as f:
            f.write(text)
        e = fr.get("E0")
        print("Wrote {}: {} atoms ({}), {}, cell volume {:.4f} A^3{}.".format(
            a.output, len(fr["frac"]), " ".join("{}{}".format(x, c) for x, c in blocks_of(fr)), what,
            abs(qe_io.det3(fr["lattice"])), ", E0 {} eV".format(round(e, 6)) if e is not None else ""))
        update_view(stem_of(a.output), "structure", os.path.basename(a.output))
    elif not (a.kspacing or a.trajectory or a.moments or a.cards or a.density):
        sys.stdout.write(text)

    if a.trajectory:
        out = target(a.trajectory, a.output, "trajectory")
        if not frames:
            sys.exit("--trajectory needs an output with ionic steps (OUTCAR, XDATCAR, vasprun.xml, pw.x output).")
        guard_target(out, (".xdatcar", "XDATCAR"))
        text = write_xdatcar(frames, run_label(sources[-1]["path"]))
        if len(text) > MAX_FILE_MB * 1e6:                     # a long MD: keep every k-th frame (and the last)
            k = int(math.ceil(len(text) / (MAX_FILE_MB * 1e6)))
            keep = sorted(set(list(range(0, len(frames), k)) + [len(frames) - 1]))
            new = {old: n for n, old in enumerate(keep)}
            for s in steps:
                if "frame" in s:
                    if s["frame"] in new:
                        s["frame"] = new[s["frame"]]
                    else:
                        del s["frame"]
            frames = [frames[i] for i in keep]
            text = write_xdatcar(frames, run_label(sources[-1]["path"]))
            print("The trajectory keeps every {}th frame (and the last) to stay under {} MB.".format(k, MAX_FILE_MB))
        with open(out, "w") as f:
            f.write(text)
        energy = [s for s in steps if s.get("E0") is not None]
        forces = [s for s in steps if s.get("fmax") is not None]
        fixed = next((x.get("fixed") for x in frames if x.get("fixed")), None)
        info = {"file": rel(out, stem_of(out)), "frames": len(frames), "steps": steps, "runs": runs,
                "energy": "E0 (energy sigma->0)" if any(s.get("F") is not None for s in steps) else "total energy",
                "energy_unit": "eV", "force": "largest force on a free atom", "force_unit": "eV/Å",
                "fixed_atoms": sum(1 for x in fixed if not any(x)) if fixed else 0}
        view = update_view(stem_of(out), "trajectory", info)
        no_pos = [r for r in runs if not r["positions"]]
        print("Wrote {}: {} frames; {} ionic steps in {} run(s){}{}. Viewer manifest: {}.".format(
            out, len(frames), len(steps), len(runs),
            ", energies for {}".format(len(energy)) if energy else "", ", forces for {}".format(len(forces)) if forces else "",
            view))
        for r in no_pos:
            print("  {}: steps {} to {} have energies only (no positions).".format(r["run"], *r["steps"]))
    if a.moments:
        out = target(a.moments, a.output, "moments")
        src = next((s for s in reversed(sources) if s.get("moments") is not None or s["kind"] in ("outcar", "qe-output")), None)
        if src is None:
            sys.exit("--moments needs an OUTCAR or a pw.x output.")
        mom = src.get("moments")
        guard_target(out, (".json",))
        rows = mom["atoms"] if mom else []
        with open(out, "w") as f:
            json.dump({"source": run_label(src["path"]), "unit": "Bohr magneton", "kind": (mom or {}).get("kind"),
                       "total": (mom or {}).get("total"), "atoms": rows}, f, indent=1)
        if rows:
            update_view(stem_of(out), "moments", {"file": rel(out, stem_of(out)), "atoms": len(rows),
                                                   "kind": mom.get("kind")})
        big = sorted(rows, key=lambda r: -(math.sqrt(sum(x * x for x in r["magn"])) if isinstance(r["magn"], list) else abs(r["magn"])))[:3]
        print("Wrote {}: moments for {} atoms{}{}.".format(
            out, len(rows), "" if rows else " (none: not spin-polarized, or VASP without LORBIT)",
            "; largest " + ", ".join("{}{} {}".format(r["element"], r["poscar_index"], r["magn"] if not isinstance(r["magn"], list)
                                                      else [round(x, 3) for x in r["magn"]]) for r in big) if rows else ""))
    if a.density:
        dens = [s for s in sources if s["kind"] in ("chgcar", "cube", "filplot")]
        if not dens:
            sys.exit("--density needs a CHGCAR (CHG, AECCAR, PARCHG), a cube file or a pp.x filplot.")
        out = target(a.density, a.output, "density")
        guard_target(out, (".density.bin",))
        main = dens[-1]
        extra = ([a.spin] if a.spin else []) + a.minus
        for x in extra:
            if not os.path.isfile(x):
                sys.exit("{}: no such file.".format(x))
        login_guard([main["path"]] + extra)
        st, rdims, fac, full, chans = read_grids(main["path"], main["kind"], a.max_points)
        if a.spin:
            sk = kind_of(a.spin)
            s2, d2, f2, full2, c2 = read_grids(a.spin, sk, a.max_points)
            if full2 != full or not same_cell(s2["lattice"], st["lattice"]):
                sys.exit("{} has another grid or cell than {}.".format(a.spin, main["path"]))
            chans = [c for c in chans if c[0] != "spin"] + [("spin", "Spin density (up − down)", "μB/Å³", c2[0][3])]
        if a.minus:
            diff = array("d", chans[0][3])
            for x in a.minus:
                s2, d2, f2, full2, c2 = read_grids(x, kind_of(x), a.max_points, want_spin=False)
                if full2 != full or not same_cell(s2["lattice"], st["lattice"]):
                    sys.exit("{} has another grid ({}) or cell than {} ({}); a difference needs the same grid and cell.".format(
                        x, "x".join(map(str, full2)), main["path"], "x".join(map(str, full))))
                diff = array("d", (u - v for u, v in zip(diff, c2[0][3])))
            chans.append(("difference", "Density difference: {} minus {}".format(
                run_label(main["path"]), ", ".join(run_label(x) for x in a.minus)), "e/Å³", diff))
        names = [run_label(main["path"])] + [run_label(x) for x in extra]
        meta, size = write_density(out, st, rdims, full, fac, chans, names, st.get("origin"))
        update_view(stem_of(out), "density", {"file": rel(out, stem_of(out)), "channels": [m["name"] for m in meta],
                                               "grid": rdims})
        print("Wrote {} ({:.2f} MB): grid {} (from {}), channels {}.".format(
            out, size / 1e6, "x".join(map(str, rdims)), "x".join(map(str, full)),
            "; ".join("{} [{:.4g}, {:.4g}] {}, integral {} {}".format(m["name"], m["min"], m["max"], m["unit"], m["integral"],
                                                                   m["integral_unit"]) for m in meta)))
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    if argv[0] == "structure":
        return cmd_structure(argv[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
