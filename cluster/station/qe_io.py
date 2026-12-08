#!/usr/bin/env python3
"""Quantum ESPRESSO files, read with plain code (no model): which program an input is for, the structure
in a pw.x input or output (every ionic step), magnetic moments per atom, pseudopotential (UPF) identity,
k-point meshes from a spacing, and whether the restart data a pw.x run left in scratch belongs to the
structure about to run.

Used by the station's checks (vasp_check), the usage ledger (usage) and the researchers' tools:
    rcc-structure  ->  viz_io.py structure (structures, trajectories, moments and densities for VASP and QE; it reads
                       QE files with the parsers here)
    rcc-upf        ->  qe_io.py upf <file.UPF | input.in | --set pbe|pbesol El...>
    rcc-stage in   ->  qe_io.py stale <task calc dir> <scratch calc dir>   (paths of stale restart data, one per line)
UPF identity never prints file contents beyond header fields; UPFs are open (not license-restricted like
POTCARs) but too long to read whole.
Python 3.6 compatible, stdlib only.
"""
import glob
import hashlib
import json
import math
import os
import re
import sys

BOHR = 0.529177210903                # Å
RY_EV = 13.605693122994

ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr
Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os
Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr""".split())

CARDS = ("ATOMIC_SPECIES", "ATOMIC_POSITIONS", "K_POINTS", "CELL_PARAMETERS", "HUBBARD", "OCCUPATIONS",
         "CONSTRAINTS", "ATOMIC_VELOCITIES", "ATOMIC_FORCES", "ADDITIONAL_K_POINTS", "SOLVENTS", "TOTAL_CHARGE",
         "REF_CELL_PARAMETERS", "BEGIN_POSITIONS", "FIRST_IMAGE", "INTERMEDIATE_IMAGE", "LAST_IMAGE", "END_POSITIONS")

# The program that reads an input, from its first namelist. "input" and "inputpp" are shared, so keys decide.
NAMELIST_PROGRAM = {"control": "pw", "inputph": "ph", "inputhp": "hp", "projwfc": "projwfc", "dos": "dos",
                    "bands": "bands", "inputepw": "epw", "lr_input": "turbo", "input_xspectra": "xspectra",
                    "inputgipaw": "gipaw", "path": "neb", "inputcond": "pwcond", "inputpp": "pp", "input": "input"}
EXECUTABLE = {"pw": "pw.x", "ph": "ph.x", "hp": "hp.x", "projwfc": "projwfc.x", "dos": "dos.x", "bands": "bands.x",
              "pp": "pp.x", "pw2wannier90": "pw2wannier90.x", "wannier90": "wannier90.x", "q2r": "q2r.x",
              "matdyn": "matdyn.x", "dynmat": "dynmat.x", "neb": "neb.x", "epw": "epw.x", "turbo": "turbo_lanczos.x",
              "xspectra": "xspectra.x", "gipaw": "gipaw.x", "pwcond": "pwcond.x", "cp": "cp.x", "input": "?"}


# ---------- small helpers ----------

def num(text):
    try:
        return float(str(text).replace("d", "e").replace("D", "e"))
    except (TypeError, ValueError):
        return None


def element_of(label):
    """Element of a QE species label (Fe1, O_up, Ti2, SR) or a UPF element field."""
    label = re.sub(r"[^A-Za-z].*$", "", (label or "").strip())
    if not label:
        return "X"
    label = label[0].upper() + label[1:].lower()
    if label[:2] in ELEMENTS:
        return label[:2]
    return label[:1] if label[:1] in ELEMENTS else label


def strip_comment(line):
    """Drop a ! or # comment outside quotes."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch in "!#":
            return line[:i]
    return line


def value(text):
    text = text.strip().rstrip(",").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    low = text.lower()
    if low in (".true.", ".t.", "true", "t"):
        return True
    if low in (".false.", ".f.", "false", "f"):
        return False
    v = num(text)
    if v is None:
        return text
    return int(v) if re.match(r"^[-+]?\d+$", text) else v


def split_assignments(body):
    """key = value pieces of a namelist body, split on commas and newlines outside quotes."""
    parts, buf, quote = [], [], None
    for ch in body:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch in ",\n":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    out, last = {}, None
    for p in parts:
        if "=" in p:
            key, val = p.split("=", 1)
            last = re.sub(r"\s+", "", key).lower()
            out[last] = value(val)
        elif p.strip() and last:                       # an array continued on the next line: keep the first value
            pass
    return out


# ---------- inputs ----------

def read_input(path, limit=400000):
    """{"namelists": {name: {key: value}}, "cards": {CARD: {"option": str, "lines": [...]}}, "title": str}
    for a QE input (namelists, then cards). neb.x inputs: the engine input's namelists and cards, plus
    "path" (the &PATH namelist) and "images" (each image's ATOMIC_POSITIONS lines)."""
    with open(path, errors="replace") as f:
        text = f.read(limit)
    lines = [strip_comment(l).rstrip() for l in text.splitlines()]
    out = {"namelists": {}, "cards": {}, "title": "", "images": [], "neb": "BEGIN_PATH_INPUT" in text.upper()}
    i, n, card = 0, len(lines), None
    while i < n:
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        m = re.match(r"^&(\w+)\s*(.*)$", s)
        if m:
            name, body = m.group(1).lower(), [m.group(2)]
            quote, done = None, False
            while True:
                seg = body[-1]
                for k, ch in enumerate(seg):                  # a bare / outside quotes ends the namelist
                    if quote:
                        if ch == quote:
                            quote = None
                    elif ch in "'\"":
                        quote = ch
                    elif ch == "/":
                        body[-1] = seg[:k]
                        done = True
                        break
                if done or re.match(r"^\s*&end\s*$", seg, re.I):
                    if not done:
                        body[-1] = ""
                    break
                i += 1
                if i >= n:
                    break
                body.append(lines[i])
            out["namelists"].setdefault(name, {}).update(split_assignments("\n".join(body)))
            card = None
            i += 1
            continue
        head = re.match(r"^([A-Za-z_]+)", s)
        word = head.group(1).upper() if head else ""
        if word in CARDS:
            option = s[len(word):].strip().strip("{}()").strip().lower()
            if word in ("FIRST_IMAGE", "INTERMEDIATE_IMAGE", "LAST_IMAGE"):
                out["images"].append({"kind": word.lower(), "option": "", "lines": []})
                card = "_IMAGE"
            elif word in ("BEGIN_POSITIONS", "END_POSITIONS"):
                card = None
            elif word == "ATOMIC_POSITIONS" and card == "_IMAGE":
                out["images"][-1]["option"] = option
                card = "_IMAGEPOS"
            else:
                out["cards"][word] = {"option": option, "lines": []}
                card = word
            i += 1
            continue
        if card == "_IMAGEPOS":
            out["images"][-1]["lines"].append(s)
        elif card and card in out["cards"]:
            out["cards"][card]["lines"].append(s)
        elif not out["namelists"] and not out["title"]:
            out["title"] = s                                  # ph.x and others start with a title line
        i += 1
    if out["neb"] and out["images"] and "ATOMIC_POSITIONS" not in out["cards"]:
        first = out["images"][0]
        out["cards"]["ATOMIC_POSITIONS"] = {"option": first["option"], "lines": list(first["lines"])}
    return out


def read_win(path):
    """A wannier90 .win: {"keys": {key: value}, "blocks": {name: [lines]}}."""
    keys, blocks, block = {}, {}, None
    for raw in open(path, errors="replace"):
        line = strip_comment(raw).strip()
        if not line:
            continue
        m = re.match(r"^begin\s+(\w+)", line, re.I)
        if m:
            block = m.group(1).lower()
            blocks[block] = []
            continue
        if re.match(r"^end\s+\w+", line, re.I):
            block = None
            continue
        if block:
            blocks[block].append(line)
            continue
        m = re.match(r"^([\w.]+)\s*[=:]?\s*(.*)$", line)
        if m:
            keys[m.group(1).lower()] = value(m.group(2)) if m.group(2) else True
    return {"keys": keys, "blocks": blocks}


def program_of(path):
    """(program, calculation) for a QE input file, or None if it isn't one. Programs are the keys of
    EXECUTABLE; calculation is pw.x's (scf, relax, ...) or the program's own kind."""
    if path.endswith(".win"):
        return ("wannier90", "wannierise")
    try:
        with open(path, errors="replace") as f:
            head = f.read(20000)
    except OSError:
        return None
    if re.search(r"^\s*BEGIN_PATH_INPUT", head, re.M | re.I):
        return ("neb", "neb")
    m = re.search(r"^\s*&(\w+)", head, re.M)
    if not m:
        return None
    name = m.group(1).lower()
    prog = NAMELIST_PROGRAM.get(name, name)
    low = head.lower()
    keys = lambda *ks: any(re.search(r"\b{}\s*=".format(re.escape(k)), low) for k in ks)
    if prog == "input":                                     # q2r.x, matdyn.x and dynmat.x share &input
        if keys("flfrq", "fldos", "q_in_band_form", "q_in_cryst_coord", "dos", "nk1", "readtau", "fleig"):
            prog = "matdyn"
        elif keys("flfrc") and keys("fildyn"):
            prog = "q2r"
        elif keys("fildyn"):
            prog = "dynmat"
        else:
            prog = "other"
    elif prog == "pp" and keys("seedname", "write_mmn", "write_amn", "write_unk", "wan_mode"):
        prog = "pw2wannier90"
    calc = None
    if prog == "pw":
        c = re.search(r"calculation\s*=\s*['\"]([\w-]+)", head, re.I)
        calc = c.group(1).lower() if c else "scf"
        if calc in ("cp", "cp-wf"):
            prog = "cp"
    elif prog == "ph":
        calc = "dispersion" if re.search(r"ldisp\s*=\s*\.?t", low) else "phonon"
    return (prog, calc or prog)


# ---------- cells and structures ----------

def det3(m):
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


def inv3(m):
    d = det3(m)
    return [[(m[(j + 1) % 3][(i + 1) % 3] * m[(j + 2) % 3][(i + 2) % 3]
              - m[(j + 1) % 3][(i + 2) % 3] * m[(j + 2) % 3][(i + 1) % 3]) / d for j in range(3)] for i in range(3)]


def to_frac(cart, lattice):
    inv = inv3(lattice)                                       # rows are lattice vectors: frac = cart . inv
    return [sum(cart[j] * inv[j][i] for j in range(3)) for i in range(3)]


def celldm_of(system):
    """celldm(1..6) from celldm(i) or A, B, C, cosAB, cosAC, cosBC (QE's abc2celldm)."""
    cd = [0.0] * 6
    for i in range(6):
        v = system.get("celldm({})".format(i + 1))
        if isinstance(v, (int, float)):
            cd[i] = float(v)
    a = system.get("a")
    if isinstance(a, (int, float)) and a > 0 and not cd[0]:
        ibrav = int(system.get("ibrav", 0))
        cd[0] = a / BOHR
        cd[1] = float(system.get("b", 0) or 0) / a
        cd[2] = float(system.get("c", 0) or 0) / a
        cab, cac, cbc = (float(system.get(k, 0) or 0) for k in ("cosab", "cosac", "cosbc"))
        if ibrav in (14, 0):
            cd[3], cd[4], cd[5] = cbc, cac, cab
        elif ibrav in (-12, -13):
            cd[4] = cac
        elif ibrav in (5, -5, 12, 13):
            cd[3] = cab
    return cd


def latgen(ibrav, cd):
    """Lattice vectors in bohr for QE's ibrav and celldm (Modules/latgen.f90)."""
    a = cd[0]
    sr2, sr3 = math.sqrt(2.0), math.sqrt(3.0)
    z = lambda: [[0.0] * 3 for _ in range(3)]
    v = z()
    if ibrav == 1:
        v = [[a, 0, 0], [0, a, 0], [0, 0, a]]
    elif ibrav == 2:
        t = a / 2
        v = [[-t, 0, t], [0, t, t], [-t, t, 0]]
    elif abs(ibrav) == 3:
        t = a / 2
        v = [[t, t, t], [-t, t, t], [-t, -t, t]] if ibrav == 3 else [[-t, t, t], [t, -t, t], [t, t, -t]]
    elif ibrav == 4:
        v = [[a, 0, 0], [-a / 2, a * sr3 / 2, 0], [0, 0, a * cd[2]]]
    elif abs(ibrav) == 5:
        t1, t2 = math.sqrt(1 + 2 * cd[3]), math.sqrt(1 - cd[3])
        if ibrav == 5:
            a2 = [0, sr2 * a * t2 / sr3, a * t1 / sr3]
            a1 = [a * t2 / sr2, -(a * t2 / sr2) / sr3, a2[2]]
            v = [a1, a2, [-a1[0], a1[1], a2[2]]]
        else:
            x, y = a * (t1 - 2 * t2) / 3, a * (t1 + t2) / 3
            v = [[x, y, y], [y, x, y], [y, y, x]]
    elif ibrav == 6:
        v = [[a, 0, 0], [0, a, 0], [0, 0, a * cd[2]]]
    elif ibrav == 7:
        h, c = a / 2, cd[2] * a / 2
        v = [[h, -h, c], [h, h, c], [-h, -h, c]]
    elif ibrav == 8:
        v = [[a, 0, 0], [0, a * cd[1], 0], [0, 0, a * cd[2]]]
    elif abs(ibrav) == 9:
        h = a / 2
        v = [[h, h * cd[1], 0], [-h, h * cd[1], 0], [0, 0, a * cd[2]]] if ibrav == 9 else \
            [[h, -h * cd[1], 0], [h, h * cd[1], 0], [0, 0, a * cd[2]]]
    elif ibrav == 91:
        v = [[a, 0, 0], [0, a * cd[1] / 2, -a * cd[2] / 2], [0, a * cd[1] / 2, a * cd[2] / 2]]
    elif ibrav == 10:
        h = a / 2
        v = [[h, 0, h * cd[2]], [h, h * cd[1], 0], [0, h * cd[1], h * cd[2]]]
    elif ibrav == 11:
        h = a / 2
        v = [[h, h * cd[1], h * cd[2]], [-h, h * cd[1], h * cd[2]], [-h, -h * cd[1], h * cd[2]]]
    elif ibrav == 12:
        sen = math.sqrt(1 - cd[3] ** 2)
        v = [[a, 0, 0], [a * cd[1] * cd[3], a * cd[1] * sen, 0], [0, 0, a * cd[2]]]
    elif ibrav == -12:
        sen = math.sqrt(1 - cd[4] ** 2)
        v = [[a, 0, 0], [0, a * cd[1], 0], [a * cd[2] * cd[4], 0, a * cd[2] * sen]]
    elif ibrav == 13:
        sen = math.sqrt(1 - cd[3] ** 2)
        h = a / 2
        v = [[h, 0, -h * cd[2]], [a * cd[1] * cd[3], a * cd[1] * sen, 0], [h, 0, h * cd[2]]]
    elif ibrav == -13:
        sen = math.sqrt(1 - cd[4] ** 2)
        h = a / 2
        v = [[h, h * cd[1], 0], [-h, h * cd[1], 0], [a * cd[2] * cd[4], 0, a * cd[2] * sen]]
    elif ibrav == 14:
        sg = math.sqrt(1 - cd[5] ** 2)
        t = math.sqrt((1 + 2 * cd[3] * cd[4] * cd[5] - cd[3] ** 2 - cd[4] ** 2 - cd[5] ** 2) / (1 - cd[5] ** 2))
        v = [[a, 0, 0], [a * cd[1] * cd[5], a * cd[1] * sg, 0],
             [a * cd[2] * cd[4], a * cd[2] * (cd[3] - cd[4] * cd[5]) / sg, a * cd[2] * t]]
    else:
        return None
    return [[float(x) for x in row] for row in v]


def lattice_from_input(inp):
    """(lattice rows in Å, alat in bohr) from &SYSTEM and CELL_PARAMETERS, or (None, None)."""
    system = inp["namelists"].get("system", {})
    ibrav = int(system.get("ibrav", 0) or 0)
    cd = celldm_of(system)
    alat = cd[0] or None
    if ibrav == 0:
        card = inp["cards"].get("CELL_PARAMETERS")
        if not card or len(card["lines"]) < 3:
            return None, alat
        vec = [[num(x) for x in l.split()[:3]] for l in card["lines"][:3]]
        if any(x is None for row in vec for x in row):
            return None, alat
        unit = card["option"] or ("alat" if alat else "bohr")
        if unit.startswith("alat"):
            m = re.search(r"alat\s*=\s*([\d.]+)", card["option"])
            alat = num(m.group(1)) if m else (alat or math.sqrt(sum(x * x for x in vec[0])))
            if not cd[0] and not m:                           # no lattice parameter: QE takes |a1| as alat (bohr)
                return [[x * BOHR for x in row] for row in vec], alat
            scale = alat * BOHR
        elif unit.startswith("bohr"):
            scale = BOHR
        else:
            scale = 1.0
        return [[x * scale for x in row] for row in vec], alat
    vec = latgen(ibrav, cd) if cd[0] else None
    return ([[x * BOHR for x in row] for row in vec] if vec else None), alat


def positions(lines, nat, option, lattice, alat):
    """(species labels, fractional positions, if_pos flags) from ATOMIC_POSITIONS lines."""
    labels, frac, fixed = [], [], []
    unit = (option or "alat").lower()
    for line in lines[:nat]:
        w = line.split()
        if len(w) < 4:
            break
        v = [num(x) for x in w[1:4]]
        if any(x is None for x in v):
            break
        if unit.startswith("crystal"):
            f = v
        else:
            scale = {"bohr": BOHR, "angstrom": 1.0}.get(unit, (alat or 0) * BOHR)
            f = to_frac([x * scale for x in v], lattice)
        labels.append(w[0])
        frac.append(f)
        fixed.append([int(x) if re.match(r"^-?\d+$", x) else 1 for x in w[4:7]] if len(w) >= 7 else [1, 1, 1])
    return labels, frac, fixed


def species_files(inp):
    """{label: (mass, UPF file name)} from ATOMIC_SPECIES."""
    out = {}
    for line in (inp["cards"].get("ATOMIC_SPECIES") or {}).get("lines", []):
        w = line.split()
        if len(w) >= 3:
            out[w[0]] = (num(w[1]), w[2])
    return out


def structure_from_input(path_or_inp):
    """{"lattice", "labels", "elements", "frac", "fixed"} from a pw.x (or neb.x first image) input, or None."""
    inp = read_input(path_or_inp) if isinstance(path_or_inp, str) else path_or_inp
    system = inp["namelists"].get("system", {})
    nat = int(system.get("nat", 0) or 0)
    lattice, alat = lattice_from_input(inp)
    card = inp["cards"].get("ATOMIC_POSITIONS")
    if not lattice or not card or not nat:
        return None
    alat = alat or math.sqrt(sum(x * x for x in lattice[0])) / BOHR     # ibrav 0 in Å or bohr: alat is |a1|
    labels, frac, fixed = positions(card["lines"], nat, card["option"], lattice, alat)
    if len(labels) != nat:
        return None
    return {"lattice": lattice, "labels": labels, "elements": [element_of(l) for l in labels], "frac": frac,
            "fixed": fixed, "energy_eV": None}


# ---------- outputs ----------

def output_frames(path):
    """Every geometry in a pw.x output (the starting one, then one per ionic step), as structure dicts,
    each with the total energy of that geometry when the output has it. vc-relax steps carry their cell."""
    with open(path, errors="replace") as f:
        lines = f.read().splitlines()
    alat, axes, labels, start, nat = None, [], [], [], None
    frames, energies = [], []
    i, n = 0, len(lines)
    cell = None
    while i < n:
        s = lines[i].strip()
        if alat is None and s.startswith("lattice parameter (alat)"):
            alat = num(s.split("=")[1].split()[0])
        elif nat is None and s.startswith("number of atoms/cell"):
            nat = int(num(s.split("=")[1].split()[0]))
        elif not axes and s.startswith("crystal axes:"):
            for k in range(1, 4):
                m = re.search(r"\(\s*([-\d.Ee+]+)\s+([-\d.Ee+]+)\s+([-\d.Ee+]+)\s*\)", lines[i + k])
                axes.append([num(x) * alat * BOHR for x in m.groups()])
            cell = axes
        elif not start and s.startswith("site n.") and "alat units" in s and nat:
            for k in range(1, nat + 1):
                m = re.match(r"\s*\d+\s+(\S+)\s+tau\(\s*\d+\)\s*=\s*\(\s*(\S+)\s+(\S+)\s+(\S+)", lines[i + k])
                if not m:
                    break
                labels.append(m.group(1))
                start.append(to_frac([num(x) * alat * BOHR for x in m.groups()[1:]], axes))
            if len(start) == nat:
                frames.append({"lattice": axes, "labels": list(labels), "frac": start, "fixed": None})
        elif s.startswith("!") and "total energy" in s:
            energies.append(num(s.split("=")[1].split()[0]))
        elif s.startswith("CELL_PARAMETERS") and frames:
            option = s[len("CELL_PARAMETERS"):].strip().strip("()").lower()
            vec = [[num(x) for x in lines[i + k].split()[:3]] for k in (1, 2, 3)]
            m = re.search(r"alat\s*=\s*([\d.]+)", option)
            scale = (num(m.group(1)) * BOHR if m else alat * BOHR) if option.startswith("alat") else \
                (BOHR if option.startswith("bohr") else 1.0)
            cell = [[x * scale for x in row] for row in vec]
        elif s.startswith("ATOMIC_POSITIONS") and frames and nat:
            option = s[len("ATOMIC_POSITIONS"):].strip().strip("()").lower()
            labs, frac, fixed = positions([lines[i + k] for k in range(1, nat + 1)], nat, option, cell, alat)
            if len(labs) == nat:
                frames.append({"lattice": cell, "labels": labs, "frac": frac, "fixed": fixed})
            i += nat
        i += 1
    unique = []
    for fr in frames:                                         # "Begin final coordinates" repeats the last step
        if unique and same_geometry(unique[-1], fr, 1e-6):
            unique[-1]["fixed"] = unique[-1]["fixed"] or fr["fixed"]
            continue
        unique.append(fr)
    for k, fr in enumerate(unique):
        fr["elements"] = [element_of(l) for l in fr["labels"]]
        fr["energy_eV"] = round(energies[k] * RY_EV, 6) if k < len(energies) else None
    if unique and len(energies) > len(unique):                # vc-relax: the final scf at the relaxed cell
        unique[-1]["energy_final_scf_eV"] = round(energies[-1] * RY_EV, 6)
    return unique


def same_geometry(a, b, tol_A=1e-3):
    """Same species, cell and positions (minimum image) within tol_A Å."""
    if len(a["frac"]) != len(b["frac"]) or [element_of(x) for x in a["labels"]] != [element_of(x) for x in b["labels"]]:
        return False
    if any(abs(x - y) > tol_A for ra, rb in zip(a["lattice"], b["lattice"]) for x, y in zip(ra, rb)):
        return False
    for fa, fb in zip(a["frac"], b["frac"]):
        d = [(x - y) - round(x - y) for x, y in zip(fa, fb)]
        cart = [sum(d[j] * a["lattice"][j][k] for j in range(3)) for k in range(3)]
        if math.sqrt(sum(c * c for c in cart)) > tol_A:
            return False
    return True


def moments(path):
    """Magnetic moment per atom from the last report in a pw.x output: [{"atom", "charge", "magn"}] (collinear,
    magn in Bohr magnetons) or with "magn" as [mx, my, mz] (noncollinear). [] when the run isn't magnetic."""
    last, block, vec = [], None, None
    site = re.compile(r"\s*atom\s+(\d+)\s+\(R=\s*[\d.]+\)\s+charge=\s*([-\d.]+)\s+magn=\s*([-\d.]+)")
    for line in open(path, errors="replace"):
        if "Magnetic moment per site" in line:
            block = []
            continue
        if block is not None:
            m = site.match(line)
            if m:
                block.append({"atom": int(m.group(1)), "charge": float(m.group(2)), "magn": float(m.group(3))})
                continue
            if block or line.strip():                          # the report ended (blank lines before it are fine)
                last = block or last
                block = None
            continue
        m = re.match(r"\s*atom number\s+(\d+)\s+relative position", line)
        if m:                                                  # noncollinear: one block per atom
            if int(m.group(1)) == 1:
                last = []
            vec = {"atom": int(m.group(1))}
        elif vec is not None and line.strip().startswith("charge :"):
            vec["charge"] = num(line.split(":")[1].split()[0])
        elif vec is not None and line.strip().startswith("magnetization :"):
            vec["magn"] = [num(x) for x in line.split(":")[1].split()[:3]]
            last.append(vec)
            vec = None
    return block or last


# ---------- POSCAR, trajectory and k-mesh output ----------

def order(structure):
    """Atom indices grouped by element in order of first appearance (POSCAR needs contiguous species)."""
    els = structure["elements"]
    seen = []
    for e in els:
        if e not in seen:
            seen.append(e)
    return seen, [i for e in seen for i in range(len(els)) if els[i] == e]


def poscar(structure, title):
    seen, idx = order(structure)
    els = structure["elements"]
    fixed = structure.get("fixed")
    sd = bool(fixed) and any(0 in f for f in fixed)
    out = [title, "1.0"] + ["  {:20.12f} {:20.12f} {:20.12f}".format(*row) for row in structure["lattice"]]
    out += ["  " + "  ".join(seen), "  " + "  ".join(str(els.count(e)) for e in seen)]
    if sd:
        out.append("Selective dynamics")
    out.append("Direct")
    for i in idx:
        line = "  {:16.12f} {:16.12f} {:16.12f}".format(*[x % 1.0 for x in structure["frac"][i]])
        if sd:
            line += "  " + " ".join("T" if f else "F" for f in fixed[i])
        out.append(line)
    return "\n".join(out) + "\n"


def xdatcar(frames, title):
    """Frames as an XDATCAR (the cell repeated per frame, VASP's variable-cell form), so VASP and QE
    trajectories share one format."""
    seen, idx = order(frames[0])
    els = frames[0]["elements"]
    out = []
    for k, fr in enumerate(frames, 1):
        out += [title, "1.0"] + ["  {:20.12f} {:20.12f} {:20.12f}".format(*row) for row in fr["lattice"]]
        out += ["  " + "  ".join(seen), "  " + "  ".join(str(els.count(e)) for e in seen)]
        out.append("Direct configuration= {:5d}".format(k))
        out += ["  {:16.12f} {:16.12f} {:16.12f}".format(*[x % 1.0 for x in fr["frac"][i]]) for i in idx]
    return "\n".join(out) + "\n"


def kmesh(lattice, spacing):
    """Mesh for a k-point spacing in Å⁻¹ (VASP's KSPACING: N_i = max(1, ceil(2π|b_i| / spacing)))."""
    inv = inv3(lattice)
    out = []
    for i in range(3):
        b = math.sqrt(sum(inv[j][i] ** 2 for j in range(3)))     # |b_i| without 2π, Å⁻¹
        out.append(max(1, int(math.ceil(2 * math.pi * b / spacing - 1e-9))))
    return out


# ---------- pseudopotentials (UPF) ----------

def upf_header(path):
    """Identity fields from a UPF's header (v1 or v2), read from the start of the file only, plus its md5."""
    head, seen = [], False
    with open(path, errors="replace") as f:
        for k, line in enumerate(f):
            head.append(line)
            seen = seen or "<PP_HEADER" in line
            if (seen and ("/>" in line or "</PP_HEADER>" in line)) or "<PP_MESH" in line or k > 3000:
                break
    text = "".join(head)
    d = {"file": os.path.basename(path), "element": None, "type": None, "functional": None, "z_valence": None,
         "wfc_cutoff": None, "rho_cutoff": None, "relativistic": None, "core_correction": None, "generator": None}
    m = re.search(r"<PP_HEADER(.*?)/?>", text, re.S)
    attrs = dict((k.lower(), v.strip()) for k, v in re.findall(r"(\w+)\s*=\s*\"([^\"]*)\"", m.group(1))) if m else {}
    if attrs.get("element"):                                  # UPF v2: attributes
        d.update(element=element_of(attrs.get("element")), type=attrs.get("pseudo_type"),
                 functional=attrs.get("functional"), z_valence=num(attrs.get("z_valence")),
                 wfc_cutoff=num(attrs.get("wfc_cutoff")), rho_cutoff=num(attrs.get("rho_cutoff")),
                 relativistic=attrs.get("relativistic"), core_correction=attrs.get("core_correction"),
                 generator=attrs.get("generated") or attrs.get("author"))
    else:                                                     # UPF v1: one value per line, labelled
        body = text.split("<PP_HEADER>", 1)[-1]
        for line in body.splitlines():
            w = line.split()
            low = line.lower()
            if not w:
                continue
            if "element" in low:
                d["element"] = element_of(w[0])
            elif re.match(r"^\s*(US|NC|PAW|SL)\b", line) and ("pseudo" in low or "augment" in low):
                d["type"] = w[0]
            elif "exchange-correlation" in low:
                d["functional"] = " ".join(w[:4])
            elif "z valence" in low:
                d["z_valence"] = num(w[0])
            elif "suggested cutoff" in low:
                d["wfc_cutoff"], d["rho_cutoff"] = num(w[0]), num(w[1])
            elif "nonlinear core correction" in low:
                d["core_correction"] = w[0]
    if d["type"]:
        t = d["type"].upper()
        d["type"] = {"SL": "NC", "1/R": "NC", "USPP": "US", "ULTRASOFT": "US"}.get(t, t)
    d["functional"] = functional_name(d["functional"])
    md5 = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            md5.update(chunk)
    d["md5"] = md5.hexdigest()
    return d


def functional_name(xc):
    """'SLA PW PBX PBC' or 'SLA  PW   PSX  PSC' -> PBE or PBEsol; other names unchanged."""
    if not xc:
        return xc
    parts = xc.upper().replace("-", " ").split()
    if "PSX" in parts or "PSC" in parts or "PBESOL" in parts:
        return "PBEsol"
    if "PBX" in parts or "PBE" in parts:
        return "PBE"
    if parts[:2] == ["SLA", "PZ"] or parts[:1] in (["PZ"], ["LDA"]):
        return "LDA"
    return xc.strip()


def sssp_entry(path):
    """(library name, entry) when the UPF sits in a folder with an SSSP JSON that lists it, else (None, None)."""
    folder = os.path.dirname(os.path.abspath(path))
    for js in sorted(glob.glob(os.path.join(folder, "SSSP_*.json"))):
        try:
            data = json.load(open(js))
        except (OSError, ValueError):
            continue
        for el, e in data.items():
            if e.get("filename") == os.path.basename(path):
                return os.path.basename(js)[:-5], dict(e, element=el)
    return None, None


def identity_line(path):
    d = upf_header(path)
    lib, e = sssp_entry(path)
    parts = ["{:3}".format(d["element"] or "?"), d["file"], d["type"] or "?", d["functional"] or "?",
             "Zval {}".format(fmt(d["z_valence"]))]
    if d["wfc_cutoff"] or d["rho_cutoff"]:
        parts.append("UPF suggests {}/{} Ry".format(fmt(d["wfc_cutoff"]), fmt(d["rho_cutoff"])))
    if e:
        parts.append("{} ({}): {}/{} Ry".format(lib.replace("_", " "), e.get("pseudopotential"), fmt(e["cutoff_wfc"]),
                                                fmt(e["cutoff_rho"])))
    parts.append("md5 {}{}".format(d["md5"], "" if not e else (" matches SSSP" if e.get("md5") == d["md5"] else " DIFFERS FROM SSSP")))
    return "  ".join(parts), d, e


def fmt(x):
    if x is None:
        return "?"
    return "{:g}".format(x)


def pseudo_dir_of(inp, input_path):
    d = inp["namelists"].get("control", {}).get("pseudo_dir")
    if not d:
        d = os.environ.get("ESPRESSO_PSEUDO") or os.path.expanduser("~/espresso/pseudo")
    d = os.path.expanduser(os.path.expandvars(str(d)))
    return d if os.path.isabs(d) else os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(input_path)), d))


def cmd_upf(args):
    """rcc-upf: identity lines for UPF files, for the species of a QE input, or for SSSP elements."""
    if not args or args[0] in ("-h", "--help"):
        print("usage: rcc-upf <file.UPF>...  |  rcc-upf <input.in>  |  rcc-upf --set pbe|pbesol <element>...")
        return 2
    if args[0] == "--set":
        env = {"pbe": "RCC_SSSP_PBE", "pbesol": "RCC_SSSP_PBESOL"}.get((args[1:2] or [""])[0].lower())
        folder = os.environ.get(env or "", "")
        js = glob.glob(os.path.join(folder, "SSSP_*.json")) if folder else []
        if not js:
            print("No SSSP set for {!r} on this cluster (config/local.env: {}).".format(args[1:2], env))
            return 1
        data = json.load(open(js[0]))
        print("{} in {}".format(os.path.basename(js[0])[:-5], folder))
        cut = []
        for el in args[2:]:
            e = data.get(element_of(el))
            if not e:
                print("{:3} not in this SSSP set".format(el))
                continue
            line, _, _ = identity_line(os.path.join(folder, e["filename"]))
            print(line)
            cut.append((e["cutoff_wfc"], e["cutoff_rho"], el))
        if cut:
            w, r = max(c[0] for c in cut), max(c[1] for c in cut)
            print("SSSP starting point for these elements: ecutwfc {} Ry, ecutrho {} Ry (dual {:g}). A starting point "
                  "for convergence tests, not a converged value.".format(fmt(w), fmt(r), r / w))
        return 0
    status = 0
    for a in args:
        if a.endswith((".UPF", ".upf")) or os.path.basename(a).lower().endswith(".upf"):
            if not os.path.isfile(a):
                print("{}: no such file".format(a))
                status = 1
                continue
            print(identity_line(a)[0])
            continue
        inp = read_input(a)
        folder = pseudo_dir_of(inp, a)
        species = species_files(inp)
        if not species:
            print("{}: no ATOMIC_SPECIES card".format(a))
            status = 1
            continue
        system = inp["namelists"].get("system", {})
        print("{}: pseudo_dir {}".format(a, folder))
        types, rec, funcs = set(), [], set()
        for label, (_, name) in species.items():
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                print("{:3} {}: NOT FOUND in pseudo_dir".format(label, name))
                status = 1
                continue
            line, d, e = identity_line(path)
            print(line)
            types.add((d["type"] or "?").upper())
            funcs.add((d["functional"] or "?").upper().replace(" ", ""))
            if e:
                rec.append((e["cutoff_wfc"], e["cutoff_rho"], label))
        w, r = num(system.get("ecutwfc")), num(system.get("ecutrho"))
        if w:
            r = r or 4 * w
            print("This input: ecutwfc {} Ry, ecutrho {} Ry (dual {:g}).".format(fmt(w), fmt(r), r / w))
            if rec:
                rw, rr = max(x[0] for x in rec), max(x[1] for x in rec)
                print("SSSP starting point: ecutwfc {} Ry, ecutrho {} Ry (largest over the species).{}".format(
                    fmt(rw), fmt(rr), " This input is below it." if w < rw or r < rr else ""))
            if types & {"US", "PAW"} and r / w < 8 - 1e-9:
                print("Note: ultrasoft or PAW species with dual < 8; the density usually needs 8 to 12x ecutwfc.")
            if r / w < 4 - 1e-9:
                print("Error: ecutrho is below 4x ecutwfc.")
        if len(funcs) > 1:
            print("Note: the pseudopotentials were generated with different functionals: {}.".format(", ".join(sorted(funcs))))
        if system.get("input_dft"):
            print("input_dft = {} overrides the pseudopotentials' functional.".format(system["input_dft"]))
    return status


# ---------- rcc-structure ----------

def cmd_structure(args):
    """rcc-structure lives in viz_io.py (VASP and QE alike); kept here so `qe_io.py structure` still works."""
    import viz_io
    return viz_io.cmd_structure(args)


# ---------- stale restart data in scratch ----------

def xml_structure(path):
    """The last atomic_structure in a QE data-file-schema.xml (the output's, when the run wrote one)."""
    import xml.etree.ElementTree as ET
    last = None
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag.endswith("atomic_structure"):
            last = el
        elif el.tag.endswith("output") or el.tag.endswith("input"):
            pass
    if last is None:
        return None
    cell = [[num(x) * BOHR for x in (last.find("cell/" + k).text or "").split()] for k in ("a1", "a2", "a3")]
    atoms = last.findall("atomic_positions/atom")
    labels = [a.get("name") for a in atoms]
    frac = [to_frac([num(x) * BOHR for x in a.text.split()], cell) for a in atoms]
    return {"lattice": cell, "labels": labels, "frac": frac}


RESTART_FILES = ("{prefix}.wfc*", "{prefix}.mix*", "{prefix}.hub*", "{prefix}.bfgs", "{prefix}.restart*",
                 "{prefix}.igk*", "{prefix}.paw", "{prefix}.oldwfc*", "{prefix}.update", "{prefix}.md", "{prefix}.exx*",
                 "{prefix}.a2Fsave", "{prefix}.esm1", "{prefix}.xml", "_ph*", "HP")


def stale(task_dir, run_dir):
    """Restart data in run_dir (the scratch copy of a calculation folder) that no pw.x input in task_dir
    describes: <outdir>/<prefix>.save and the prefix's other files, and ph.x/hp.x folders. A run that
    continues on purpose (restart_mode = 'restart') keeps its data."""
    groups = {}
    for name in sorted(os.listdir(task_dir)):
        path = os.path.join(task_dir, name)
        if not (name.endswith(".in") and os.path.isfile(path)):
            continue
        prog = program_of(path)
        if not prog or prog[0] != "pw":
            continue
        inp = read_input(path)
        control = inp["namelists"].get("control", {})
        outdir = str(control.get("outdir") or os.environ.get("ESPRESSO_TMPDIR") or "./")
        key = (outdir if os.path.isabs(outdir) else os.path.normpath(os.path.join(run_dir, outdir)),
               str(control.get("prefix") or "pwscf"))
        g = groups.setdefault(key, {"keep": False, "structures": []})
        if str(control.get("restart_mode", "")).lower() == "restart":
            g["keep"] = True
        s = structure_from_input(inp)
        if s:
            g["structures"].append(s)
    out = []
    for (outdir, prefix), g in groups.items():
        xml = os.path.join(outdir, prefix + ".save", "data-file-schema.xml")
        if g["keep"] or not g["structures"] or not os.path.isfile(xml):
            continue
        try:
            old = xml_structure(xml)
        except Exception:                                    # unreadable: treat as stale
            old = None
        if old and any(same_geometry(s, old) for s in g["structures"]):
            continue
        out.append(os.path.join(outdir, prefix + ".save"))
        for pat in RESTART_FILES:                            # never inputs or outputs: only what pw.x, ph.x, hp.x write
            out += sorted(p for p in glob.glob(os.path.join(outdir, pat.format(prefix=prefix))) if p not in out)
    return out


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "upf":
        return cmd_upf(rest)
    if cmd == "structure":
        return cmd_structure(rest)
    if cmd == "stale":
        for p in stale(rest[0], rest[1]):
            print(p)
        return 0
    if cmd == "program":
        for f in rest:
            print(f, program_of(f))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
