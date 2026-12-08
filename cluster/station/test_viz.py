#!/usr/bin/env python3
"""Self-test for viz_io (rcc-structure's exports for the desk-card viewer): VASP POSCAR, OUTCAR, XDATCAR, OSZICAR,
vasprun.xml and CHGCAR readers, QE pw.x outputs, cube and filplot densities, the grid reduction, the density file,
the view manifest, trajectories from several runs, moments, and the write and login-node fences.
Files are synthetic, written in the layouts VASP 6 and QE 7.5 print. Run: python3 test_viz.py (throwaway folder under
$TMPDIR). Python 3.6 compatible.
"""
import contextlib
import io
import json
import math
import os
import random
import shutil
import struct
import sys
import tempfile
from array import array

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import viz_io  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="rcc-viz-test-")
failures = []


def expect(label, cond, detail=""):
    print("{} {}{}".format("ok  " if cond else "FAIL", label, "" if cond else "  -> " + str(detail)[:300]))
    if not cond:
        failures.append(label)


def write(rel, text):
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def run(args, env=None):
    """cmd_structure in-process: (exit code or message, stdout)."""
    old = dict(os.environ)
    for k, v in (env or {}).items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = viz_io.cmd_structure(args)
    except SystemExit as exc:
        code = exc.code
    finally:
        os.environ.clear()
        os.environ.update(old)
    return code, buf.getvalue()


# ---------- VASP files ----------

A, C = 3.9, 20.0
POSCAR = """Si2 O test
   1.0
     {a:.6f}    0.000000    0.000000
    -{h:.6f}    {k:.6f}    0.000000
     0.000000    0.000000   {c:.6f}
   Si   O
     2     1
Selective dynamics
Direct
  0.000000  0.000000  0.400000   F   F   F
  0.333333  0.666667  0.450000   T   T   T
  0.000000  0.000000  0.520000   T   T   F
""".format(a=A, h=A / 2, k=A * math.sqrt(3) / 2, c=C)

LAT = [[A, 0, 0], [-A / 2, A * math.sqrt(3) / 2, 0], [0, 0, C]]


def cart(f, lat=LAT):
    return [sum(f[j] * lat[j][k] for j in range(3)) for k in range(3)]


def outcar_step(frac, forces, F, E0, lat=LAT):
    s = "\n VOLUME and BASIS-vectors are now :\n -----------------------------------------------------------------------------\n"
    s += "  energy-cutoff  :      600.00\n  volume of cell :      263.45\n"
    s += "      direct lattice vectors                 reciprocal lattice vectors\n"
    for r in lat:
        s += "    {:13.9f}{:13.9f}{:13.9f}     0.256410256  0.148038 0.000000000\n".format(*r)
    s += "\n POSITION                                       TOTAL-FORCE (eV/Angst)\n"
    s += " -----------------------------------------------------------------------------------\n"
    for f, fo in zip(frac, forces):
        s += " {:12.5f} {:12.5f} {:12.5f}   {:13.6f} {:13.6f} {:13.6f}\n".format(*(cart(f, lat) + fo))
    s += " -----------------------------------------------------------------------------------\n"
    s += "    total drift:                               -0.000011     -0.000006     -0.002333\n\n\n"
    s += "  FREE ENERGIE OF THE ION-ELECTRON SYSTEM (eV)\n  ---------------------------------------------------\n"
    s += "  free  energy   TOTEN  =      {:.8f} eV\n\n".format(F)
    s += "  energy  without entropy=     {:.8f}  energy(sigma->0) =     {:.8f}\n".format(F + 0.001, E0)
    return s


MAG = """
 magnetization (x)

# of ion       s       p       d       tot
------------------------------------------
    1        0.002   0.000   0.022   0.024
    2        0.023   0.193   0.000   0.215
    3       -0.010  -0.190   0.000  -0.200
--------------------------------------------------
tot          0.015   0.003   0.022   0.039

"""
OUT_HEAD = """ vasp.6.1.1 18Aug20 (build Oct 2 2026) complex
 POTCAR:    PAW_PBE Si 05Jan2001
 POTCAR:    PAW_PBE O 08Apr2002
   VRHFIN =Si: s2p2
   VRHFIN =O: s2p4
   ions per type =               2   1
   number of dos      NEDOS =   3000   number of ions     NIONS =      3
"""
F0 = [[0.0, 0.0, 0.4], [1 / 3.0, 2 / 3.0, 0.45], [0.0, 0.0, 0.52]]
F1 = [[0.0, 0.0, 0.4], [1 / 3.0, 2 / 3.0, 0.46], [0.0, 0.0, 0.53]]
F2 = [[0.0, 0.0, 0.4], [1 / 3.0, 2 / 3.0, 0.461], [0.0, 0.0, 0.531]]
FORCES0 = [[0.0, 0.0, 9.0], [0.3, 0.0, 0.4], [0.0, 0.0, 5.0]]           # atom 1 fixed, atom 3's z fixed
LAT2 = [[A * 1.01, 0, 0], [-A * 1.01 / 2, A * 1.01 * math.sqrt(3) / 2, 0], [0, 0, C]]
outcar_text = OUT_HEAD + outcar_step(F0, FORCES0, -20.0, -20.01) + outcar_step(F1, FORCES0, -20.5, -20.51, LAT2) + MAG
r1 = write("T901-test/relax/OUTCAR", outcar_text)
write("T901-test/relax/POSCAR", POSCAR)
write("T901-test/relax/OSZICAR", "   1 F= -.20000000E+02 E0= -.20010000E+02  d E =-.2E+02  mag=     0.0390\n"
                                 "   2 F= -.20500000E+02 E0= -.20510000E+02  d E =-.5E+00  mag=     0.0390\n")
cont = write("T901-test/cont-1/relax/OUTCAR", OUT_HEAD + outcar_step(F2, [[0, 0, 0]] * 3, -20.6, -20.61) + MAG.replace("0.215", "0.300"))
write("T901-test/cont-1/relax/POSCAR", POSCAR)
gap = write("T901-test/triage-2/slurm-1.out", " running on 96 total cores\n   1 F= -.20520000E+02 E0= -.20530000E+02  d E =-.2E-01\n"
                                               "   2 F= -.20550000E+02 E0= -.20560000E+02  d E =-.3E-01  mag=  0.04\n")

expect("kind: OUTCAR", viz_io.kind_of(r1) == "outcar")
expect("kind: VASP stdout is energies only", viz_io.kind_of(gap) == "oszicar", viz_io.kind_of(gap))
p = viz_io.read_poscar(os.path.join(ROOT, "T901-test/relax/POSCAR"))
expect("POSCAR: species, counts, selective flags", p["elements"] == ["Si", "Si", "O"] and p["fixed"][0] == [0, 0, 0]
       and p["fixed"][2] == [1, 1, 0], p)
neg = viz_io.poscar_from_lines(POSCAR.replace("   1.0\n", "  -{:.6f}\n".format(A * A * math.sqrt(3) / 2 * C * 8)).splitlines())[0]
expect("POSCAR: negative scale is a volume", abs(abs(viz_io.qe_io.det3(neg["lattice"])) - A * A * math.sqrt(3) / 2 * C * 8) < 1e-3)

d = viz_io.outcar(r1)
expect("OUTCAR: two ionic steps", len(d["frames"]) == 2, len(d["frames"]))
expect("OUTCAR: elements from VRHFIN and ions per type", d["elements"] == ["Si", "Si", "O"], d["elements"])
expect("OUTCAR: E0 and F per step", d["frames"][1]["E0"] == -20.51 and d["frames"][1]["F"] == -20.5, d["frames"][1])
expect("OUTCAR: the cell per step (ISIF 3)", abs(d["frames"][1]["lattice"][0][0] - A * 1.01) < 1e-6, d["frames"][1]["lattice"])
expect("OUTCAR: fractional positions", abs(d["frames"][1]["frac"][1][2] - 0.46) < 1e-5, d["frames"][1]["frac"][1])
src = viz_io.load_source(r1)
expect("max force skips fixed atoms and directions", abs(src["frames"][0]["fmax"] - 0.5) < 1e-9, src["frames"][0]["fmax"])
expect("moments: collinear tot column", [r["magn"] for r in src["moments"]["atoms"]] == [0.024, 0.215, -0.2]
       and src["moments"]["total"] == 0.039, src["moments"])
nc = OUT_HEAD + outcar_step(F0, FORCES0, -20.0, -20.01) + MAG + MAG.replace("(x)", "(y)").replace("0.215", "0.0") + \
    MAG.replace("(x)", "(z)").replace("-0.200", "0.500")
src_nc = viz_io.load_source(write("nc/OUTCAR", nc))
expect("moments: noncollinear vectors", src_nc["moments"]["kind"] == "noncollinear" and src_nc["moments"]["atoms"][2]["magn"] == [-0.2, -0.2, 0.5],
       src_nc["moments"]["atoms"][2])

XD = "Si2 O\n           1\n" + "".join("    {:11.6f} {:11.6f} {:11.6f}\n".format(*r) for r in LAT) + \
     "   Si   O\n     2     1\n"
xd_text = XD + "Direct configuration=     1\n" + "".join("  {:.8f} {:.8f} {:.8f}\n".format(*f) for f in F0) + \
    XD.replace("{:11.6f}".format(A), "{:11.6f}".format(A * 1.01)) + "Direct configuration=     2\n" + \
    "".join("  {:.8f} {:.8f} {:.8f}\n".format(*f) for f in F1)
xd = viz_io.xdatcar(write("T901-test/relax/XDATCAR", xd_text))
expect("XDATCAR: variable cell, two frames", len(xd) == 2 and abs(xd[1]["lattice"][0][0] - A * 1.01) < 1e-6, xd and xd[-1]["lattice"])
expect("XDATCAR: energies from the OSZICAR next to it", xd[1]["E0"] == -20.51 and xd[0]["F"] == -20.0, xd[1])
fixed_cell = XD + "Direct configuration=     1\n" + "".join("  {:.8f} {:.8f} {:.8f}\n".format(*f) for f in F0) + \
    "Direct configuration=     2\n" + "".join("  {:.8f} {:.8f} {:.8f}\n".format(*f) for f in F1)
xd2 = viz_io.xdatcar(write("fixedcell/XDATCAR", fixed_cell))
expect("XDATCAR: fixed cell", len(xd2) == 2 and abs(xd2[1]["frac"][2][2] - 0.53) < 1e-9, len(xd2))

VR = """<?xml version="1.0" encoding="ISO-8859-1"?>
<modeling>
 <atominfo><atoms>3</atoms><types>2</types>
  <array name="atoms"><dimension dim="1">ion</dimension><field type="string">element</field><field type="int">atomtype</field>
   <set><rc><c>Si</c><c>1</c></rc><rc><c>Si</c><c>1</c></rc><rc><c>O </c><c>2</c></rc></set></array>
 </atominfo>
 <structure name="initialpos"><crystal><varray name="basis">{basis}</varray></crystal>
  <varray name="positions">{pos0}</varray>
  <varray name="selective"><v type="logical"> F F F </v><v type="logical"> T T T </v><v type="logical"> T T F </v></varray>
 </structure>
 <calculation><scstep><energy><i name="e_fr_energy">-1.0</i></energy></scstep>
  <structure><crystal><varray name="basis">{basis}</varray></crystal><varray name="positions">{pos0}</varray></structure>
  <varray name="forces">{forces}</varray>
  <energy><i name="e_fr_energy">-20.00</i><i name="e_wo_entrp">-20.001</i><i name="e_0_energy">-20.01</i></energy>
 </calculation>
 <calculation>
  <structure><crystal><varray name="basis">{basis}</varray></crystal><varray name="positions">{pos1}</varray></structure>
  <varray name="forces">{forces}</varray>
  <energy><i name="e_fr_energy">-20.50</i><i name="e_0_energy">-20.51</i></energy>
 </calculation>
</modeling>
"""


def vs(rows):
    return "".join("<v> {} {} {} </v>".format(*r) for r in rows)


vr = viz_io.load_source(write("vr/vasprun.xml", VR.format(basis=vs(LAT), pos0=vs(F0), pos1=vs(F1), forces=vs(FORCES0))))
expect("vasprun.xml: frames, energies, selective flags, max force", len(vr["frames"]) == 2 and vr["frames"][1]["E0"] == -20.51
       and abs(vr["frames"][0]["fmax"] - 0.5) < 1e-9 and vr["frames"][0]["elements"] == ["Si", "Si", "O"], vr["frames"][0])

# ---------- trajectories from several runs ----------

task = os.path.join(ROOT, "T901-test")
out = os.path.join(task, "analysis", "relaxed")
os.makedirs(os.path.dirname(out))
code, text = run([r1, gap, cont, "-o", out + ".vasp", "--trajectory", "--moments"], {"RCC_TASK_DIR": task})
expect("rcc-structure: VASP runs in order", code == 0, text)
view = json.load(open(out + ".view.json"))
steps = view["trajectory"]["steps"]
expect("manifest: every ionic step, frames only where positions exist", len(steps) == 5 and view["trajectory"]["frames"] == 3
       and "frame" not in steps[2] and steps[4]["frame"] == 2, steps)
expect("manifest: runs labelled by folder", [r["run"] for r in view["trajectory"]["runs"]] ==
       ["relax/OUTCAR", "triage-2/slurm-1.out", "cont-1/relax/OUTCAR"], view["trajectory"]["runs"])
expect("manifest: energies-only run noted", view["trajectory"]["runs"][1]["positions"] is False and steps[2]["E0"] == -20.53, steps[2])
expect("manifest: max force and fixed atoms", steps[0]["fmax"] == 0.5 and view["trajectory"]["fixed_atoms"] == 1, steps[0])
expect("manifest: names the structure, trajectory and moments", view["structure"] == "relaxed.vasp" and
       view["trajectory"]["file"] == "relaxed.xdatcar" and view["moments"]["file"] == "relaxed.moments.json", view)
xtext = open(out + ".xdatcar").read()
expect("XDATCAR written with a cell per frame", xtext.count("Direct configuration=") == 3 and xtext.count("Si   O") == 0
       and xtext.count("  Si  O") == 3, xtext[:300])
back = viz_io.xdatcar(out + ".xdatcar")
expect("XDATCAR reads back", len(back) == 3 and abs(back[1]["lattice"][0][0] - A * 1.01) < 1e-9, len(back))
mom = json.load(open(out + ".moments.json"))
expect("moments from the last run", [r["magn"] for r in mom["atoms"]] == [0.024, 0.3, -0.2] and mom["atoms"][1]["poscar_index"] == 2, mom)
pos = open(out + ".vasp").read()
expect("structure: the last frame, selective flags kept", "Selective dynamics" in pos and "0.531" in pos, pos)
code, text = run([r1, "--trajectory", os.path.join(ROOT, "elsewhere.xdatcar")], {"RCC_TASK_DIR": task})
expect("refuses writing outside the task", code != 0 and "inside your task" in str(code), code)
write("T901-test/busy/RUNNING", "")
code, text = run([r1, "--moments", os.path.join(task, "busy", "m.moments.json")], {"RCC_TASK_DIR": task})
expect("refuses a folder with RUNNING", code != 0 and "RUNNING" in str(code), code)
code, text = run([r1, "--trajectory"], {"RCC_TASK_DIR": task})
expect("a bare --trajectory needs -o", code != 0 and "-o" in str(code), code)
other = OUT_HEAD.replace("2   1", "1   2") + outcar_step(F0, FORCES0, -1, -1)
code, text = run([r1, write("T901-test/x/OUTCAR", other), "--trajectory", os.path.join(task, "analysis", "x.xdatcar")])
expect("refuses runs with different atoms", code != 0 and "different atoms" in str(code), code)

# QE pw.x output: frames grouped by element, moments mapped to the POSCAR order.
QE = """
     Program PWSCF v.7.5 starts on 16Oct2026 at 10: 0: 0
     lattice parameter (alat)  =       7.3800  a.u.
     number of atoms/cell      =            3
     crystal axes: (cart. coord. in units of alat)
               a(1) = (   1.000000   0.000000   0.000000 )
               a(2) = (   0.000000   1.000000   0.000000 )
               a(3) = (   0.000000   0.000000   1.000000 )
     site n.     atom                  positions (alat units)
         1           O   tau(   1) = (   0.0000000   0.0000000   0.0000000  )
         2           Fe  tau(   2) = (   0.5000000   0.5000000   0.5000000  )
         3           O   tau(   3) = (   0.5000000   0.5000000   0.0000000  )
!    total energy              =    -100.00000000 Ry
     Magnetic moment per site  (integrated on atomic sphere of radius R)
     atom    1 (R=0.190)  charge=  6.1  magn=  0.0100
     atom    2 (R=0.190)  charge= 14.0  magn=  2.5000
     atom    3 (R=0.190)  charge=  6.1  magn= -0.0200

ATOMIC_POSITIONS (crystal)
O             0.0000000000        0.0000000000        0.0100000000
Fe            0.5000000000        0.5000000000        0.5000000000
O             0.5000000000        0.5000000000        0.0000000000
!    total energy              =    -100.01000000 Ry
   JOB DONE.
"""
qo = write("T901-test/qe/relax.out", QE)
code, text = run([qo, "-o", os.path.join(task, "analysis", "qe.vasp"), "--trajectory", "--moments"], {"RCC_TASK_DIR": task})
qv = json.load(open(os.path.join(task, "analysis", "qe.view.json")))
qm = json.load(open(os.path.join(task, "analysis", "qe.moments.json")))
expect("QE output: two frames with energies in eV", code == 0 and len(qv["trajectory"]["steps"]) == 2 and
       abs(qv["trajectory"]["steps"][1]["E0"] - (-100.01 * 13.605693122994)) < 1e-4, (code, text, qv.get("trajectory")))
expect("QE moments: mapped to the POSCAR order (O O Fe)",
       [(r["element"], r["poscar_index"], r["magn"]) for r in qm["atoms"]] == [("O", 1, 0.01), ("Fe", 3, 2.5), ("O", 2, -0.02)], qm["atoms"])
qx = viz_io.xdatcar(os.path.join(task, "analysis", "qe.xdatcar"))
expect("QE trajectory grouped like the POSCAR", qx[0]["elements"] == ["O", "O", "Fe"] and abs(qx[1]["frac"][0][2] - 0.01) < 1e-9, qx[0]["elements"])

# ---------- densities ----------

def naive(data, dims, fac):
    """Box average by brute force (periodic), for checking reduce_grid."""
    n0, n1, n2 = dims
    m = [dims[k] // fac[k] for k in range(3)]
    W = [viz_io.box_weights(f) for f in fac]
    out = []
    for k in range(m[2]):
        for j in range(m[1]):
            for i in range(m[0]):
                s = 0.0
                for oc, wc in W[2]:
                    for ob, wb in W[1]:
                        for oa, wa in W[0]:
                            s += wa * wb * wc * data[(i * fac[0] + oa) % n0 + n0 * (((j * fac[1] + ob) % n1) + n1 * ((k * fac[2] + oc) % n2))]
                out.append(s)
    return out


random.seed(7)
for dims, fac in (([12, 10, 9], [2, 5, 3]), ([12, 8, 6], [4, 2, 1]), ([6, 6, 6], [3, 3, 2]), ([8, 4, 10], [1, 4, 5])):
    data = array("d", (random.random() for _ in range(dims[0] * dims[1] * dims[2])))
    red, rd = viz_io.reduce_grid(data, dims, fac)
    ref = naive(data, dims, fac)
    expect("reduce_grid {} by {}: matches a brute-force box average".format(dims, fac),
           rd == [dims[k] // fac[k] for k in range(3)] and max(abs(a - b) for a, b in zip(red, ref)) < 1e-12)
    expect("reduce_grid {} by {}: keeps the mean".format(dims, fac), abs(sum(red) / len(red) - sum(data) / len(data)) < 1e-12)
f = viz_io.choose_factors([140, 140, 384], [11.6, 11.6, 31.0], 262144)
expect("factors divide the grid and fit the budget", all(n % k == 0 for n, k in zip([140, 140, 384], f)) and
       (140 // f[0]) * (140 // f[1]) * (384 // f[2]) <= 262144, f)
expect("small grids are kept whole", viz_io.choose_factors([48, 48, 48], [3.9] * 3, 262144) == [1, 1, 1])


def field(x, y, z, centres, sign=1.0):
    """Two Gaussians (periodic) on a cubic cell of side A: total integrates to 2 * (pi * 0.5)^1.5."""
    v = 0.0
    for n, (px, py, pz) in enumerate(centres):
        dx, dy, dz = [((u - p + 0.5) % 1 - 0.5) * A for u, p in ((x, px), (y, py), (z, pz))]
        v += (sign if n else 1.0) * math.exp(-(dx * dx + dy * dy + dz * dz) / 0.5)
    return v


N = [12, 12, 16]
CEN = [(0.0, 0.0, 0.0), (0.5, 0.5, 0.5)]
VOL = A ** 3
GAUSS = (math.pi * 0.5) ** 1.5
CUBE_LAT = "     {a:.6f}    0.000000    0.000000\n     0.000000    {a:.6f}    0.000000\n     0.000000    0.000000    {a:.6f}\n".format(a=A)


def chgcar(scale=1.0, spin=True):
    vals = [field(i / N[0], j / N[1], k / N[2], CEN) * VOL * scale for k in range(N[2]) for j in range(N[1]) for i in range(N[0])]
    mag = [field(i / N[0], j / N[1], k / N[2], CEN, -1.0) * VOL for k in range(N[2]) for j in range(N[1]) for i in range(N[0])]

    def block(v):
        return "".join(" " + " ".join("{:17.11E}".format(x) for x in v[i:i + 5]) + "\n" for i in range(0, len(v), 5))
    s = "SrTi test\n   1.0\n" + CUBE_LAT + "   Sr   Ti\n     1     1\nDirect\n  0.0 0.0 0.0\n  0.5 0.5 0.5\n\n"
    s += " {:4d} {:4d} {:4d}\n".format(*N) + block(vals)
    s += "augmentation occupancies   1  12\n  0.1234567E+00  0.2345678E-01  0.1E+00\naugmentation occupancies   2   3\n 0.1E+00\n"
    if spin:
        s += "   0.000   1.000\n\n {:4d} {:4d} {:4d}\n".format(*N) + block(mag) + "augmentation occupancies   1  12\n 0.1E+00\n"
    return s


ch = write("T901-test/scf/CHGCAR", chgcar())
write("T901-test/part/CHGCAR", chgcar(0.25, spin=False))
dens = os.path.join(task, "analysis", "sto")
code, text = run([ch, "-o", dens + ".vasp", "--density", "--minus", os.path.join(task, "part", "CHGCAR"),
                  "--max-points", "300"], {"RCC_TASK_DIR": task, "SLURM_JOB_ID": None})
expect("rcc-structure: CHGCAR to a density file", code == 0 and os.path.isfile(dens + ".density.bin"), (code, text))
raw = open(dens + ".density.bin", "rb").read()
hl = struct.unpack("<I", raw[8:12])[0]
hdr = json.loads(raw[12:12 + hl].decode("utf-8"))
vals = array("f")
vals.frombytes(raw[12 + hl:])
if sys.byteorder == "big":
    vals.byteswap()
ng = hdr["grid"][0] * hdr["grid"][1] * hdr["grid"][2]
expect("density file: magic, 4-byte aligned header, three channels", raw[:8] == b"RCCDENS1" and (12 + hl) % 4 == 0 and
       [c["name"] for c in hdr["channels"]] == ["total", "spin", "difference"] and len(vals) == 3 * ng, hdr["channels"])
expect("density file: grid within --max-points, factors divide 12x12x16", ng <= 300 and hdr["full_grid"] == N, hdr["grid"])
tot = hdr["channels"][0]
ELECTRONS = sum(field(i / N[0], j / N[1], k / N[2], CEN) for k in range(N[2]) for j in range(N[1]) for i in range(N[0])) \
    / (N[0] * N[1] * N[2]) * VOL                              # the fine grid's own integral (about 2 Gaussians)
expect("total integrates to the electrons", abs(tot["integral"] - ELECTRONS) < 1e-4 and abs(ELECTRONS - 2 * GAUSS) < 0.01,
       (tot["integral"], ELECTRONS))
expect("spin channel: up minus down cancels", abs(hdr["channels"][1]["integral"]) < 1e-3 and hdr["channels"][1]["min"] < 0,
       hdr["channels"][1])
expect("difference = total minus a quarter of it", abs(hdr["channels"][2]["integral"] - 0.75 * ELECTRONS) < 1e-4, hdr["channels"][2])
expect("values in e/Å³ (CHGCAR divided by the volume)", abs(max(vals[:ng]) - tot["max"]) < 1e-5 and tot["max"] < 1.01, tot["max"])
expect("header carries the cell and atoms", hdr["species"] == ["Sr", "Ti"] and abs(hdr["lattice"][0][0] - A) < 1e-9)
dv = json.load(open(dens + ".view.json"))
expect("manifest lists the density channels", dv["density"]["channels"] == ["total", "spin", "difference"] and dv["structure"] == "sto.vasp", dv)
write("T901-test/odd/CHGCAR", chgcar().replace(" {:4d} {:4d} {:4d}\n".format(*N), " {:4d} {:4d} {:4d}\n".format(16, 12, 12), 1))
code, text = run([ch, "--density", dens + "2.density.bin", "--minus", os.path.join(task, "odd", "CHGCAR")], {"RCC_TASK_DIR": task})
expect("a difference needs the same grid", code != 0 and "same grid" in str(code), code)

# The same field as a Gaussian cube (pp.x: bohr, z fastest, e/bohr^3) gives the same grid.
B = viz_io.BOHR


def cube():
    s = " Cube from pp.x\n total charge\n    2    0.000000    0.000000    0.000000\n"
    for k in range(3):
        v = [0.0, 0.0, 0.0]
        v[k] = A / B / N[k]
        s += " {:4d} {:12.6f} {:12.6f} {:12.6f}\n".format(N[k], *v)
    s += "   38    38.000000    0.000000    0.000000    0.000000\n"
    s += "   22    22.000000 {:12.6f} {:12.6f} {:12.6f}\n".format(*[A / 2 / B] * 3)
    for i in range(N[0]):
        for j in range(N[1]):
            col = [field(i / N[0], j / N[1], k / N[2], CEN) * B ** 3 for k in range(N[2])]
            s += "".join(" " + " ".join("{:13.5E}".format(x) for x in col[m:m + 6]) + "\n" for m in range(0, len(col), 6))
    return s


cb = write("T901-test/qe/rho.cube", cube())
st, rd, fac, full, chans = viz_io.read_grids(cb, "cube", 10 ** 6)
st2, rd2, fac2, full2, chans2 = viz_io.read_grids(ch, "chgcar", 10 ** 6)
expect("cube: same grid and values as the CHGCAR (z fastest transposed)", rd == rd2 and
       max(abs(a - b) for a, b in zip(chans[0][3], chans2[0][3])) < 1e-4, (rd, rd2))
expect("cube: structure in Å, grouped", st["elements"] == ["Sr", "Ti"] and abs(st["lattice"][0][0] - A) < 1e-5 and
       abs(st["frac"][1][0] - 0.5) < 1e-6, st)
st3, rd3, fac3, full3, chans3 = viz_io.read_grids(cb, "cube", 300)
expect("cube reduced like a CHGCAR", max(abs(a - b) for a, b in zip(chans3[0][3], viz_io.read_grids(ch, "chgcar", 300)[4][0][3])) < 1e-4)


def filplot(plot_num, padx=0):
    s = " filplot test\n" + "".join("{:8d}".format(x) for x in [N[0] + padx, N[1], N[2], N[0], N[1], N[2], 2, 2]) + "\n"
    s += "{:6d}{:12.8f}{:12.8f}{:12.8f}{:12.8f}{:12.8f}{:12.8f}\n".format(1, A / B, 0, 0, 0, 0, 0)
    s += "        300.0000000000          4.0000000000         37.5000000000{:6d}\n".format(plot_num)
    s += "   1   Sr   10.00\n   2   Ti   12.00\n   1      0.000000000    0.000000000    0.000000000    1\n"
    s += "   2      0.500000000    0.500000000    0.500000000    2\n"
    vals = []
    for k in range(N[2]):
        for j in range(N[1]):
            for i in range(N[0] + padx):
                vals.append(field(i / N[0], j / N[1], k / N[2], CEN) * B ** 3 if i < N[0] else 99.0)
    s += "".join("".join("{:17.9E}".format(x) for x in vals[m:m + 5]) + "\n" for m in range(0, len(vals), 5))
    return s


fp = write("T901-test/qe/rho.filplot", filplot(0, padx=1))
expect("kind: filplot", viz_io.kind_of(fp) == "filplot", viz_io.kind_of(fp))
st4, rd4, fac4, full4, chans4 = viz_io.read_grids(fp, "filplot", 10 ** 6)
expect("filplot: padded x dimension dropped, same values", rd4 == rd2 and
       max(abs(a - b) for a, b in zip(chans4[0][3], chans2[0][3])) < 1e-4 and chans4[0][0] == "total", rd4)
sp = write("T901-test/qe/spin.filplot", filplot(6))
code, text = run([cb, "--density", dens + "-qe.density.bin", "--spin", sp], {"RCC_TASK_DIR": task})
raw = open(dens + "-qe.density.bin", "rb").read()
hq = json.loads(raw[12:12 + struct.unpack("<I", raw[8:12])[0]].decode("utf-8"))
expect("QE: --spin adds the spin channel", code == 0 and [c["name"] for c in hq["channels"]] == ["total", "spin"], (code, text))

# Login nodes: too large an input is refused, outside a Slurm job only.
old = viz_io.LOGIN_MAX_MB
viz_io.LOGIN_MAX_MB = 0.001
code, text = run([ch, "--density", dens + "3.density.bin"], {"RCC_TASK_DIR": task, "SLURM_JOB_ID": None})
expect("login node: a large density input is refused", code != 0 and "Slurm job" in str(code), code)
code, text = run([ch, "--density", dens + "3.density.bin"], {"RCC_TASK_DIR": task, "SLURM_JOB_ID": "123"})
expect("in a Slurm job: no size limit", code == 0, (code, text))
viz_io.LOGIN_MAX_MB = old

# A post-processing job (rcc-structure in its own job.sh, no VASP or QE inputs) passes the station's check once done.
import vasp_check  # noqa: E402
pp = os.path.dirname(write("T901-test/density/job.sh", "#!/bin/bash\nrcc-structure CHGCAR --density x.density.bin\n"))
r = vasp_check.check_dir(pp)
expect("post-processing job without done: not finished", bool(r["reasons"]), r)
write("T901-test/density/done", "")
r = vasp_check.check_dir(pp)
expect("post-processing job with done: passes", not r["reasons"] and r["calc_type"] == "post-processing", r)
r = vasp_check.check_dir(os.path.dirname(write("T901-test/novasp/done", "")))
expect("a folder without job.sh still needs an OUTCAR", bool(r["reasons"]), r)

# A Python post-processing job that failed (fig4d/job.sh, no done) is read as post-processing, with the Slurm
# exit code and its newest log's tail, never as VASP ("No OUTCAR").
fig = os.path.dirname(write("pp-task/fig4d/job.sh", "#!/bin/bash\nT=4800\ntimeout $((T - SECONDS)) python fig4d.py 12 > fig4d.log\n"))
write("pp-task/fig4d/fig4d.log", "")
os.utime(os.path.join(fig, "fig4d.log"), (1, 1))
write("pp-task/fig4d/dos_60_0.005.log", "k 1 of 37\nstarting\n\ntimeout: invalid option -- '4'\nTry 'timeout --help' for more information.\n")
r = vasp_check.check(os.path.dirname(fig), "1234568", "FAILED", "1:0", sub="fig4d")
pp_reason = next((x for x in r["reasons"] if x.startswith("fig4d: ")), "")
expect("post-processing: failed Python job reads as post-processing, not VASP", r["calcs"][0]["calc_type"] == "post-processing"
       and not any("OUTCAR" in x for x in r["reasons"]) and not r["converged"], r["reasons"])
expect("post-processing: names the Slurm exit code and the newest log's tail", "Slurm exit 1:0" in pp_reason
       and "dos_60_0.005.log ends: starting | timeout: invalid option -- '4' | Try 'timeout --help'" in pp_reason
       and "k 1 of 37" not in pp_reason, pp_reason)
t = os.path.getmtime(os.path.join(fig, "dos_60_0.005.log")) + 60    # clearly newer: "now" tied with the other log
os.utime(os.path.join(fig, "fig4d.log"), (t, t))                     # within a second (flaky on a busy cluster file system, 2026-12-08)
r = vasp_check.check_dir(fig, exit_code="1:0")
expect("post-processing: an empty newest log is named as empty", "fig4d.log is empty" in r["reasons"][0], r["reasons"])
r = vasp_check.check_dir(os.path.dirname(write("pp-task/nolog/job.sh", "#!/bin/bash\npython x.py\n")))
expect("post-processing: no log, no exit code given: says so", r["reasons"][0].endswith("done marker; no *.log in the folder"), r["reasons"])
r = vasp_check.check_dir(os.path.dirname(write("pp-task/vasp/job.sh", "#!/bin/bash\nsrun vasp_std\n")))
expect("post-processing: a job.sh running VASP with no inputs is flagged as missing, done or not", r["calc_type"] == "missing", r)

# VASP folders kept two levels down (<run>/<cell>/) are found; a job.sh that runs VASP with no
# calculation folder found is flagged, not passed as post-processing.
nest = os.path.join(ROOT, "deep-nest")
for rel in ("r1/c16/INCAR", "r1/c24/INCAR", "r2/c16/INCAR", "flat/INCAR", "flat/old/INCAR", "analysis/x/INCAR"):
    write("deep-nest/" + rel, "ENCUT = 520\n")
write("deep-nest/job.sh", "#!/bin/bash\nsrun vasp_std\n")
write("deep-nest/done", "")
got = [os.path.relpath(d, nest) for d in vasp_check.calc_dirs(nest)]
expect("nested calculation folders found, not inside one, not in analysis/",
       got == ["flat", "r1/c16", "r1/c24", "r2/c16"], got)
r = vasp_check.check(nest, "1", "COMPLETED", "0:0")
expect("nested folders are checked (no OUTCAR: not converged)", not r["converged"] and len(r["calcs"]) == 4, r["reasons"])
lost = os.path.dirname(write("deep-lost/job.sh", "#!/bin/bash\n# no pw.x here\ncd a/b/c/d && srun vasp_std\n"))
write("deep-lost/done", "")
r = vasp_check.check(lost, "1", "COMPLETED", "0:0")
expect("job.sh runs VASP, no calculation folder: flagged", not r["converged"] and "runs VASP" in r["reasons"][0], r["reasons"])
write("deep-lost/job.sh", "#!/bin/bash\nmpirun /opt/qe/bin/pw.x -in scf.in > scf.out\n")
expect("QE executable detected", vasp_check.runs_dft(os.path.join(lost, "job.sh")) == "QE")
r = vasp_check.check(pp, "1", "COMPLETED", "0:0")
expect("rcc-structure job.sh still passes as post-processing", r["converged"], r["reasons"])

# The manifest merges: a later export keeps the earlier entries.
viz_io.update_view(dens, "moments", {"file": "sto.moments.json"})
dv = json.load(open(dens + ".view.json"))
expect("manifest merges entries", "density" in dv and "moments" in dv and dv["format"] == "rcc-view-1", dv)

shutil.rmtree(ROOT)
print("\n{} failure(s), python {}".format(len(failures), sys.version.split()[0]))
sys.exit(1 if failures else 0)
