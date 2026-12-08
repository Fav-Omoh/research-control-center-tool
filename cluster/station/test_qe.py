#!/usr/bin/env python3
"""Self-test for the station's Quantum ESPRESSO code: vasp_check's per-program rules, qe_io's parsers
(inputs, structures, trajectories, moments, UPF identity, k-meshes, stale restart data) and the usage
ledger's QE records and plans. Outputs are synthetic, written with the lines QE 7.5 prints (its source's
format strings). Real outputs are checked on the clusters (see ARCHITECTURE.md).
Run: python3 test_qe.py   (creates a throwaway folder under $TMPDIR). Python 3.6 compatible.
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import qe_io  # noqa: E402
import usage  # noqa: E402
import vasp_check  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="rcc-qe-test-")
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


def check(name, files, converged, must=(), kind=""):
    r = vasp_check.check_dir(folder(name, files), kind)
    expect("{}: converged={}".format(name, converged), (not r["reasons"]) == converged, r["reasons"])
    text = " ".join(r["reasons"] + r.get("notes", []))
    for m in must:
        expect("{}: mentions {!r}".format(name, m), m in text, text)
    return r


# ---------- inputs ----------

SCF_IN = """&CONTROL
   calculation = 'scf', prefix = 'sto', outdir = './outdir', pseudo_dir = './'
   tprnfor = .true., tstress = .true.
/
&SYSTEM
   ibrav = 1, celldm(1) = 7.38, nat = 5, ntyp = 3
   ecutwfc = 75, ecutrho = 600, occupations = 'fixed'
/
&ELECTRONS
   conv_thr = 1.0d-12
/
ATOMIC_SPECIES
Sr 87.62 Sr_pbe_v1.uspp.F.UPF
Ti 47.867 ti_pbe_v1.4.uspp.F.UPF
O  15.999 O.pbe-n-kjpaw_psl.0.1.UPF
ATOMIC_POSITIONS {crystal}
Sr 0.0 0.0 0.0
Ti 0.5 0.5 0.5
O  0.5 0.5 0.0
O  0.5 0.0 0.5
O  0.0 0.5 0.5
K_POINTS {automatic}
6 6 6 0 0 0
"""
RELAX_IN = SCF_IN.replace("'scf'", "'relax'")
VCRELAX_IN = SCF_IN.replace("'scf'", "'vc-relax'").replace("/\nATOMIC_SPECIES", "/\n&IONS\n/\n&CELL\n   press_conv_thr = 0.1\n/\nATOMIC_SPECIES")
HSE_IN = SCF_IN.replace("occupations = 'fixed'", "occupations = 'fixed', input_dft = 'hse', nqx1 = 3, nqx2 = 3, nqx3 = 3")
NSCF_IN = SCF_IN.replace("'scf'", "'bands'")
PH_IN = """phonons of ZnO
&inputph
  prefix = 'sto', outdir = './outdir', tr2_ph = 1.0d-16, epsil = .true.
  ldisp = .true., nq1 = 2, nq2 = 2, nq3 = 2, fildyn = 'sto.dyn'
/
"""
HP_IN = "&inputhp\n prefix = 'sto', outdir = './outdir', nq1 = 2, nq2 = 2, nq3 = 2, conv_thr_chi = 1.0d-6\n/\n"
NEB_IN = """BEGIN
BEGIN_PATH_INPUT
&PATH
  string_method = 'neb', nstep_path = 60, num_of_images = 7, CI_scheme = 'auto', path_thr = 0.05
/
END_PATH_INPUT
BEGIN_ENGINE_INPUT
&CONTROL
  prefix = 'h2'
/
&SYSTEM
  ibrav = 0, nat = 2, ntyp = 1, ecutwfc = 30
/
&ELECTRONS
/
ATOMIC_SPECIES
H 1.008 H.upf
BEGIN_POSITIONS
FIRST_IMAGE
ATOMIC_POSITIONS {angstrom}
H 0 0 0
H 0 0 0.74
LAST_IMAGE
ATOMIC_POSITIONS {angstrom}
H 0 0 0
H 0 0 2.0
END_POSITIONS
K_POINTS {gamma}
CELL_PARAMETERS {angstrom}
10 0 0
0 10 0
0 0 10
END_ENGINE_INPUT
END
"""
WIN = "num_wann = 3\nnum_bands = 3\nnum_iter = 200\nconv_window = 3\nconv_tol = 1e-10\nmp_grid = 4 4 4\n"
Q2R_IN = "&input\n fildyn = 'sto.dyn', zasr = 'crystal', flfrc = 'sto.fc'\n/\n"
MATDYN_IN = "&input\n asr = 'crystal', flfrc = 'sto.fc', flfrq = 'sto.freq', q_in_band_form = .true.\n/\n2\n0 0 0 20\n0.5 0.5 0.5 1\n"
PROJ_IN = "&projwfc\n prefix = 'sto', outdir = './outdir', filpdos = 'sto', DeltaE = 0.01\n/\n"
EPW_IN = "--\n&inputepw\n prefix = 'sto', outdir = './outdir', elph = .true.\n/\n"

# ---------- outputs (lines as QE 7.5 writes them) ----------

HEAD = """
     Program PWSCF v.7.5 starts on 16Oct2026 at 10: 0: 0

     Number of MPI processes:                 8
     K-points division:     npool     =       2

     lattice parameter (alat)  =       7.3800  a.u.
     unit-cell volume          =     401.9475 (a.u.)^3
     number of atoms/cell      =            5
     number of electrons       =        40.00
     number of Kohn-Sham states=           20
     kinetic-energy cutoff     =      75.0000  Ry
     charge density cutoff     =     600.0000  Ry
     Exchange-correlation= PBE
                           (   1   4   3   4   0   0   0)

     crystal axes: (cart. coord. in units of alat)
               a(1) = (   1.000000   0.000000   0.000000 )
               a(2) = (   0.000000   1.000000   0.000000 )
               a(3) = (   0.000000   0.000000   1.000000 )

     Sum        1957    1957    493                52441    52441    6533

     site n.     atom                  positions (alat units)
         1           Sr  tau(   1) = (   0.0000000   0.0000000   0.0000000  )
         2           Ti  tau(   2) = (   0.5000000   0.5000000   0.5000000  )
         3           O   tau(   3) = (   0.5000000   0.5000000   0.0000000  )
         4           O   tau(   4) = (   0.5000000   0.0000000   0.5000000  )
         5           O   tau(   5) = (   0.0000000   0.5000000   0.5000000  )

     number of k points=    10

     Estimated max dynamical RAM per process >     120.00 MB
"""
SCF_STEP = """
     iteration #  1     ecut=    75.00 Ry     beta= 0.70
     total cpu time spent up to now is        1.0 secs
     iteration #  2     ecut=    75.00 Ry     beta= 0.70
     total cpu time spent up to now is        2.0 secs

     End of self-consistent calculation

     highest occupied, lowest unoccupied level (ev):    10.1234   11.8100

!    total energy              =    -287.01617513 Ry

     convergence has been achieved in   2 iterations

          total   stress  (Ry/bohr**3)                   (kbar)     P=       {p}
"""
TAIL = """
     PWSCF        :     33.72s CPU     39.07s WALL


=------------------------------------------------------------------------------=
   JOB DONE.
=------------------------------------------------------------------------------=
"""
STEP_POS = """
ATOMIC_POSITIONS (crystal)
Sr            0.0000000000        0.0000000000        0.0000000000
Ti            0.5000000000        0.5000000000        0.5100000000
O             0.5000000000        0.5000000000        0.0000000000
O             0.5000000000        0.0000000000        0.5000000000
O             0.0000000000        0.5000000000        0.5000000000
"""
CELL_STEP = """
CELL_PARAMETERS (angstrom)
   3.950000000   0.000000000   0.000000000
   0.000000000   3.950000000   0.000000000
   0.000000000   0.000000000   3.950000000
"""

scf_ok = HEAD + SCF_STEP.format(p="62.05") + TAIL
check("pw-scf", {"scf.in": SCF_IN, "scf.out": scf_ok}, True)
r = vasp_check.check_dir(os.path.join(ROOT, "pw-scf"))
expect("pw-scf: energy in eV", abs(r["energy_eV"] - (-287.01617513 * 13.605693123)) < 1e-4, r["energy_eV"])
expect("pw-scf: HOMO/LUMO", r["homo_lumo_eV"] == [10.1234, 11.81], r["homo_lumo_eV"])
check("pw-scf-fail", {"scf.in": SCF_IN, "scf.out": HEAD + "\n     convergence NOT achieved after 100 iterations: stopping\n" + TAIL},
      False, ["SCF did not converge"])
check("pw-scf-crash", {"scf.in": SCF_IN, "scf.out": HEAD,
                       "CRASH": " %%%%\n     Error in routine cdiaghg (159):\n     S matrix not positive definite\n %%%%\n"},
      False, ["no JOB DONE", "S matrix not positive definite"])
check("pw-scf-missing", {"scf.in": SCF_IN}, False, ["No scf.out"])
check("pw-scaling", {"scf.in": SCF_IN, "scf.out": HEAD + SCF_STEP.format(p="1").replace("convergence has been achieved in   2 iterations",
      "convergence NOT achieved after   8 iterations: stopping") + TAIL}, True, kind="scaling")

relax_ok = HEAD + SCF_STEP.format(p="1") + STEP_POS + SCF_STEP.format(p="0.5") + \
    "\n     bfgs converged in   2 scf cycles and   1 bfgs steps\n\n     End of BFGS Geometry Optimization\n\n" \
    "     Final energy =    -287.0161751259 Ry\nBegin final coordinates\n" + STEP_POS + "End final coordinates\n" + TAIL
check("pw-relax", {"relax.in": RELAX_IN, "relax.out": relax_ok}, True)
check("pw-relax-bfgs-failed", {"relax.in": RELAX_IN, "relax.out": relax_ok.replace(
    "bfgs converged in   2 scf cycles and   1 bfgs steps", "bfgs failed after   2 scf cycles and   1 bfgs steps, convergence not achieved")},
      False, ["bfgs failed"])
check("pw-relax-nstep", {"relax.in": RELAX_IN, "relax.out": HEAD + SCF_STEP.format(p="1") + STEP_POS +
                         "\n     The maximum number of steps has been reached.\n\n     End of BFGS Geometry Optimization\n" + TAIL},
      False, ["hit nstep"])
vc = HEAD + SCF_STEP.format(p="-30.1") + CELL_STEP + STEP_POS + SCF_STEP.format(p="-0.21") + \
    "\n     bfgs converged in   2 scf cycles and   1 bfgs steps\n     End of BFGS Geometry Optimization\n\n" \
    "     Final enthalpy =    -287.0161751259 Ry\nBegin final coordinates\n" + CELL_STEP + STEP_POS + "End final coordinates\n" + \
    "\n     Final scf calculation at the relaxed structure.\n     The G-vectors are recalculated for the final unit cell\n" + \
    SCF_STEP.format(p="{final}") + TAIL
check("pw-vcrelax", {"vc-relax.in": VCRELAX_IN, "vc-relax.out": vc.replace("{final}", "-0.32")}, True, ["final scf P -0.32"])
check("pw-vcrelax-pulay", {"vc-relax.in": VCRELAX_IN, "vc-relax.out": vc.replace("{final}", "-3.40")}, False, ["run vc-relax"])
check("pw-hse-noexx", {"scf.in": HSE_IN, "scf.out": scf_ok}, False, ["EXX"])
check("pw-hse", {"scf.in": HSE_IN, "scf.out": scf_ok.replace("     PWSCF  ", "     EXX self-consistency reached\n     PWSCF  ")}, True)
check("pw-bands", {"bands.in": NSCF_IN, "bands.out": HEAD + "\n     End of band structure calculation\n" + TAIL}, True)
check("pw-bands-unfinished", {"bands.in": NSCF_IN, "bands.out": HEAD + TAIL}, False, ["band-structure step did not finish"])

# ---------- ph.x, q2r.x, matdyn.x ----------

def ph_out(nq_done, bad=0):
    q = "\n     Dynamical matrices for ( 2, 2, 2)  uniform grid of q-points\n     (   4 q-points):\n"
    body = ""
    for k in range(nq_done):
        body += "\n     Representation #   1 modes #   1  2  3\n\n      iter #   1 total cpu time :     1.0 secs   av.it.:   5.0\n" \
                "      iter #   2 total cpu time :     2.0 secs   av.it.:   5.0\n\n     End of self-consistent calculation\n\n" \
                "     Convergence has been achieved \n"
        if k == 0:
            body += "\n     End of electric fields calculation\n\n          Dielectric constant in cartesian axis \n\n" \
                    "          (       6.123456789       0.000000000       0.000000000 )\n" \
                    "          (       0.000000000       6.123456789       0.000000000 )\n" \
                    "          (       0.000000000       0.000000000       6.123456789 )\n\n" \
                    "          Effective charges (d Force / dE) in cartesian axis with asr applied: \n"
        body += "\n     Diagonalizing the dynamical matrix\n\n     freq (    1) =      {} [THz] =    {} [cm-1]\n".format(
            "-3.0" if k == 3 else "2.0", "-100.07" if k == 3 else "66.71")
        # ph.x then sums the modes up by symmetry, with one "=" per line (it once broke the check)
        body += "\n     Mode symmetry, O_h (m-3m)  point group:\n\n     freq (  1 -  3) =        {}  [cm-1]   --> T_1u G_15  G_4- I\n".format(
            "-100.1" if k == 3 else "66.7")
    body += "\n     No convergence has been achieved \n" * bad
    return "\n     Program PHONON v.7.5 starts on 16Oct2026\n     Number of MPI processes:                 8\n" + q + body + \
        "\n     PHONON       :   1m 2.00s CPU   1m 5.00s WALL\n" + TAIL.replace("PWSCF        :     33.72s CPU     39.07s WALL", "")


r = check("ph-dispersion", {"ph.in": PH_IN, "ph.out": ph_out(4)}, True,
          ["ph.x 4 of 4 q-points", "eps_inf diagonal 6.1235", "Born charges", "lowest mode -100.07 cm-1", "imaginary"])
check("ph-missing-q", {"ph.in": PH_IN, "ph.out": ph_out(3)}, False, ["3 of 4 q-points"])
check("ph-unconverged", {"ph.in": PH_IN, "ph.out": ph_out(4, bad=1)}, False, ["did not converge"])
check("ph-partial", {"ph.in": PH_IN.replace("fildyn", "start_q = 2, last_q = 3, fildyn"), "ph.out": ph_out(2)}, True, ["partial run"])
check("q2r", {"q2r.in": Q2R_IN, "q2r.out": "\n     fft-check success (sum of imaginary terms < 10^-12)\n" + TAIL, "sto.fc": "x"}, True)
check("q2r-nofc", {"q2r.in": Q2R_IN, "q2r.out": TAIL}, False, ["sto.fc"])
check("matdyn", {"matdyn.in": MATDYN_IN, "matdyn.out": TAIL, "sto.freq": "x"}, True)
check("matdyn-nofreq", {"matdyn.in": MATDYN_IN, "matdyn.out": TAIL}, False, ["sto.freq"])

# ---------- hp.x ----------

HP_DAT = """
  =-------------------------------------------------------------------------------=

                                 Hubbard U parameters:

       site n.  type  label  spin  new_type  new_label  manifold  Hubbard U (eV)
         1      2   Ti      1      2          Ti         3d       5.1234

  =-------------------------------------------------------------------------------=
"""
hp_ok = "\n     Program HP v.7.5\n      atom #  1   q point #   1   iter #  1\n      atom #  1   q point #   1   iter #  2\n" + \
    "\n     HP           :     12.00s CPU     13.00s WALL\n" + TAIL
check("hp", {"hp.in": HP_IN, "hp.out": hp_ok, "sto.Hubbard_parameters.dat": HP_DAT}, True, ["U Ti 3d 5.123 eV"])
check("hp-unconverged", {"hp.in": HP_IN, "hp.out": "\n      Convergence has not been reached after 100 iterations!\n      Stopping...\n" + TAIL},
      False, ["linear-response loop did not converge"])
check("hp-nofile", {"hp.in": HP_IN, "hp.out": hp_ok}, False, ["Hubbard_parameters.dat"])

# ---------- neb.x, wannier90, post-processing, EPW ----------

neb_ok = "\n     activation energy (->) =   0.452100 eV\n     activation energy (<-) =   0.100000 eV\n\n" \
         "     neb: convergence achieved in  23 iterations\n" + TAIL
check("neb", {"neb.in": NEB_IN, "neb.out": neb_ok}, True, ["activation energy 0.4521 eV"])
check("neb-nstep", {"neb.in": NEB_IN, "neb.out": "\n     neb: reached the maximum number of steps\n" + TAIL}, False, ["nstep_path"])
W90_OK = """ Final State
  WF centre and spread    1  (  0.000000,  0.000000,  0.000000 )     1.23456789
  WF centre and spread    2  (  0.500000,  0.000000,  0.000000 )     1.50000000
             <<< Wannierisation convergence criteria satisfied >>>
                            Omega Total  =      2.734567890
 Total Execution Time           0.150 (sec)
 All done: wannier90 exiting
"""
check("wannier90", {"sto.win": WIN, "sto.wout": W90_OK}, True, ["total spread 2.73456789 A^2", "largest WF 1.500"])
check("wannier90-unconverged", {"sto.win": WIN, "sto.wout": W90_OK.replace(
    "             <<< Wannierisation convergence criteria satisfied >>>\n", "")}, False, ["conv_window"])
check("wannier90-dis", {"sto.win": WIN, "sto.wout": "  <<< Warning: Maximum number of disentanglement iterations reached >>>\n" + W90_OK},
      False, ["disentanglement"])
check("wannier90-pp-only", {"sto.win": WIN, "sto.wout": " Exiting... sto.nnkp written.\n"}, False, ["'All done'"])
check("projwfc", {"projwfc.in": PROJ_IN, "projwfc.out": TAIL}, True)
check("projwfc-unfinished", {"projwfc.in": PROJ_IN, "projwfc.out": "     Calling projwave ....\n"}, False, ["no JOB DONE"])
check("epw", {"epw.in": EPW_IN, "epw.out": "     Please consider citing the following papers.\n"}, True)
check("chain", {"scf.in": SCF_IN, "scf.out": scf_ok, "projwfc.in": PROJ_IN, "projwfc.out": TAIL}, True)
r = vasp_check.check_dir(os.path.join(ROOT, "chain"))
expect("chain: calc_type names the programs", r["calc_type"] == "QE projwfc+scf", r["calc_type"])

# ---------- program detection ----------

d = folder("detect", {"ph.in": PH_IN, "q2r.in": Q2R_IN, "matdyn.in": MATDYN_IN, "neb.in": NEB_IN, "sto.win": WIN,
                      "pw2wan.in": "&inputpp\n seedname = 'sto', write_mmn = .true.\n/\n",
                      "pp.in": "&inputpp\n plot_num = 0, filplot = 'rho'\n/\n&plot\n iflag = 3\n/\n",
                      "dynmat.in": "&input\n fildyn = 'sto.dynG', asr = 'crystal'\n/\n", "notes.in": "just text\n",
                      "bandsx.in": "&bands\n prefix = 'sto'\n/\n", "hp.in": HP_IN, "epw.in": EPW_IN})
got = {n: p for n, p, _ in vasp_check.qe_inputs(d)}
want = {"ph.in": "ph", "q2r.in": "q2r", "matdyn.in": "matdyn", "neb.in": "neb", "sto.win": "wannier90",
        "pw2wan.in": "pw2wannier90", "pp.in": "pp", "dynmat.in": "dynmat", "bandsx.in": "bands", "hp.in": "hp", "epw.in": "epw"}
expect("program detection", got == want, got)

# ---------- qe_io: structures ----------

s = qe_io.structure_from_input(os.path.join(ROOT, "pw-scf", "scf.in"))
expect("ibrav 1 celldm cell", abs(s["lattice"][0][0] - 7.38 * qe_io.BOHR) < 1e-9, s["lattice"])
for ibrav, cd, vol in ((2, [10.2, 0, 0, 0, 0, 0], 10.2 ** 3 / 4), (3, [6.0, 0, 0, 0, 0, 0], 108.0), (-3, [6.0, 0, 0, 0, 0, 0], 108.0),
                       (4, [5.8, 0, 1.6, 0, 0, 0], 5.8 ** 3 * 1.6 * 3 ** 0.5 / 2), (6, [7.0, 0, 1.1, 0, 0, 0], 7.0 ** 3 * 1.1),
                       (7, [7.0, 0, 1.1, 0, 0, 0], 7.0 ** 3 * 1.1 / 2), (8, [7.0, 1.2, 1.3, 0, 0, 0], 7.0 ** 3 * 1.2 * 1.3),
                       (9, [7.0, 1.2, 1.3, 0, 0, 0], 7.0 ** 3 * 1.2 * 1.3 / 2), (10, [7.0, 1.2, 1.3, 0, 0, 0], 7.0 ** 3 * 1.2 * 1.3 / 4),
                       (11, [7.0, 1.2, 1.3, 0, 0, 0], 7.0 ** 3 * 1.2 * 1.3 / 2), (12, [7.0, 1.2, 1.3, 0.2, 0, 0], 7.0 ** 3 * 1.2 * 1.3 * (1 - 0.04) ** 0.5)):
    v = abs(qe_io.det3(qe_io.latgen(ibrav, cd)))
    expect("latgen ibrav {} volume".format(ibrav), abs(v - vol) < 1e-6 * vol, (v, vol))
inp = qe_io.read_input(os.path.join(ROOT, "detect", "neb.in"))
expect("neb first image structure", qe_io.structure_from_input(inp)["frac"][1][2] == 0.074, qe_io.structure_from_input(inp)["frac"])
abc = os.path.join(folder("abc", {"x.in": SCF_IN.replace("ibrav = 1, celldm(1) = 7.38", "ibrav = 6, A = 3.9, C = 4.2")}), "x.in")
s = qe_io.structure_from_input(abc)
expect("ibrav 6 from A, C", abs(s["lattice"][2][2] - 4.2) < 1e-9 and abs(s["lattice"][0][0] - 3.9) < 1e-9, s["lattice"])
cp = os.path.join(folder("cellp", {"x.in": SCF_IN.replace("ibrav = 1, celldm(1) = 7.38", "ibrav = 0").replace(
    "K_POINTS", "CELL_PARAMETERS angstrom\n 3.9 0 0\n 0 3.9 0\n 0 0 3.9\nK_POINTS").replace("{crystal}", "{angstrom}").replace(
    "Ti 0.5 0.5 0.5", "Ti 1.95 1.95 1.95  0 0 1")}), "x.in")
s = qe_io.structure_from_input(cp)
expect("ibrav 0, angstrom positions, if_pos", abs(s["frac"][1][0] - 0.5) < 1e-12 and s["fixed"][1] == [0, 0, 1], (s["frac"][1], s["fixed"]))
expect("k-mesh for 0.2/A on a = 3.9 A", qe_io.kmesh(s["lattice"], 0.2) == [9, 9, 9], qe_io.kmesh(s["lattice"], 0.2))
frames = qe_io.output_frames(os.path.join(ROOT, "pw-vcrelax", "vc-relax.out"))
expect("vc-relax frames: start + step (final block deduplicated)", len(frames) == 2, len(frames))
expect("vc-relax final cell 3.95 A", abs(frames[-1]["lattice"][0][0] - 3.95) < 1e-9, frames[-1]["lattice"])
expect("vc-relax final scf energy kept", frames[-1].get("energy_final_scf_eV") is not None, frames[-1])
pos = qe_io.poscar(frames[-1], "t")
expect("POSCAR groups species", pos.splitlines()[5].split() == ["Sr", "Ti", "O"] and pos.splitlines()[6].split() == ["1", "1", "3"], pos)
xd = qe_io.xdatcar(frames, "t")
expect("XDATCAR has every frame", xd.count("Direct configuration=") == 2, xd[:200])
mag = folder("mag", {"scf.out": HEAD + "\n     Magnetic moment per site  (integrated on atomic sphere of radius R)\n"
                     "     atom    1 (R=0.190)  charge=  8.1234  magn=  0.0012\n     atom    2 (R=0.190)  charge= 10.0000  magn=  1.2345\n\n"
                     "     Magnetic moment per site  (integrated on atomic sphere of radius R)\n"
                     "     atom    1 (R=0.190)  charge=  8.1234  magn=  0.0000\n     atom    2 (R=0.190)  charge= 10.0000  magn=  2.5000\n\n" + TAIL})
m = qe_io.moments(os.path.join(mag, "scf.out"))
expect("moments: last report", [x["magn"] for x in m] == [0.0, 2.5], m)

# ---------- qe_io: UPF identity ----------

V2 = '<UPF version="2.0.1">\n<PP_INFO>\n Generated using "atomic" code\n</PP_INFO>\n<PP_HEADER\n generated="x"\n element="O"\n ' \
     'pseudo_type="PAW"\n relativistic="scalar"\n core_correction="F"\n functional="SLA  PW   PBX  PBC"\n z_valence="6.0"\n ' \
     'wfc_cutoff="46.6"\n rho_cutoff="186.6"/>\n<PP_MESH>\n'
V1 = "<PP_INFO>\n x\n</PP_INFO>\n<PP_HEADER>\n   0                   Version Number\n  Sr                   Element\n" \
     "   US                  Ultrasoft pseudopotential\n    T                  Nonlinear Core Correction\n" \
     " SLA  PW   PSX  PSC    PBESOL Exchange-Correlation functional\n   10.00000000000      Z valence\n" \
     "   30.0  240.0   Suggested cutoff for wfc and rho\n</PP_HEADER>\n"
up = folder("upf", {"O.UPF": V2, "Sr.UPF": V1})
h2, h1 = qe_io.upf_header(os.path.join(up, "O.UPF")), qe_io.upf_header(os.path.join(up, "Sr.UPF"))
expect("UPF v2 header", (h2["element"], h2["type"], h2["functional"], h2["z_valence"], h2["rho_cutoff"]) == ("O", "PAW", "PBE", 6.0, 186.6), h2)
expect("UPF v1 header", (h1["element"], h1["type"], h1["functional"], h1["z_valence"], h1["wfc_cutoff"]) == ("Sr", "US", "PBEsol", 10.0, 30.0), h1)
with open(os.path.join(up, "SSSP_1.3.0_PBE_precision.json"), "w") as f:
    json.dump({"O": {"filename": "O.UPF", "md5": h2["md5"], "pseudopotential": "031PAW", "cutoff_wfc": 75.0, "cutoff_rho": 600.0}}, f)
line = qe_io.identity_line(os.path.join(up, "O.UPF"))[0]
expect("identity line names SSSP cutoffs and md5 match", "75/600 Ry" in line and "matches SSSP" in line, line)

# ---------- qe_io: stale restart data ----------

XML = """<?xml version="1.0"?>
<qes:espresso xmlns:qes="http://www.quantum-espresso.org/ns/qes/qes-1.0">
<input><atomic_structure nat="5" alat="7.38"><atomic_positions>
<atom name="Sr" index="1">0 0 0</atom><atom name="Ti" index="2">3.69 3.69 3.69</atom><atom name="O" index="3">3.69 3.69 0</atom>
<atom name="O" index="4">3.69 0 3.69</atom><atom name="O" index="5">0 3.69 3.69</atom></atomic_positions>
<cell><a1>7.38 0 0</a1><a2>0 7.38 0</a2><a3>0 0 7.38</a3></cell></atomic_structure></input>
<output><atomic_structure nat="5" alat="{a}"><atomic_positions>
<atom name="Sr" index="1">0 0 0</atom><atom name="Ti" index="2">{h} {h} {h}</atom><atom name="O" index="3">{h} {h} 0</atom>
<atom name="O" index="4">{h} 0 {h}</atom><atom name="O" index="5">0 {h} {h}</atom></atomic_positions>
<cell><a1>{a} 0 0</a1><a2>0 {a} 0</a2><a3>0 0 {a}</a3></cell></atomic_structure></output>
</qes:espresso>
"""
task = folder("stale-task", {"scf.in": SCF_IN, "scf.out": "old"})
run = folder("stale-run", {"outdir/sto.save/data-file-schema.xml": XML.format(a="7.38", h="3.69"), "outdir/sto.wfc1": "x",
                           "outdir/sto.mix1": "x", "outdir/_ph0/x": "x", "scf.in": SCF_IN})
expect("same structure: nothing stale", qe_io.stale(task, run) == [], qe_io.stale(task, run))
with open(os.path.join(run, "outdir", "sto.save", "data-file-schema.xml"), "w") as f:
    f.write(XML.format(a="7.50", h="3.75"))
st = [os.path.relpath(p, run) for p in qe_io.stale(task, run)]
expect("other cell: save, wfc, mix and _ph0 stale, inputs kept",
       sorted(st) == sorted(["outdir/sto.save", "outdir/sto.wfc1", "outdir/sto.mix1", "outdir/_ph0"]), st)
with open(os.path.join(task, "scf.in"), "w") as f:
    f.write(SCF_IN.replace("calculation = 'scf'", "calculation = 'scf', restart_mode = 'restart'"))
expect("restart_mode restart keeps it", qe_io.stale(task, run) == [], qe_io.stale(task, run))
with open(os.path.join(task, "relax2.in"), "w") as f:
    f.write(SCF_IN.replace("celldm(1) = 7.38", "celldm(1) = 7.50"))
with open(os.path.join(task, "scf.in"), "w") as f:
    f.write(SCF_IN)
expect("one input matching the save keeps it", qe_io.stale(task, run) == [], qe_io.stale(task, run))

# ---------- usage: ledger records and plans ----------

recs = usage.scan_dir(os.path.join(ROOT, "pw-scf"))
expect("pw.x record", len(recs) == 1 and recs[0]["program"] == "pw.x" and recs[0]["system"]["npw"] == 6533
       and recs[0]["parallel"]["kpar"] == 2 and recs[0]["run"]["elapsed_s"] == 39.07, recs)
phd = folder("ph-ledger", {"scf.in": SCF_IN, "scf.out": scf_ok, "ph.in": PH_IN, "ph.out": ph_out(4)})
recs = usage.scan_dir(phd)
ph = [r for r in recs if r["program"] == "ph.x"]
expect("ph.x record: perturbations, iterations, wall, bands from pw.x", ph and ph[0]["system"]["perturbations"] == 12
       and ph[0]["run"]["scf_steps"] == 8 and ph[0]["run"]["elapsed_s"] == 65.0 and ph[0]["system"]["nbands"] == 20, ph)
hpd = folder("hp-ledger", {"hp.in": HP_IN, "hp.out": hp_ok})
rec = usage.scan_dir(hpd)
expect("hp.x record: one perturbation, two iterations", rec and rec[0]["system"]["perturbations"] == 1 and rec[0]["run"]["scf_steps"] == 2, rec)
p = usage.planned_lr(phd, "ph.in", "ph")
expect("ph.x plan: 4 irreducible q of a 2x2x2 mesh in Pm-3m, 3 x 5 atoms each, + 3 E-fields",
       p and p["perturbations"] == 3 * 5 * 4 + 3, p and (p["perturbations"], p["how"]))
pw_rec = dict(usage.scan_dir(os.path.join(ROOT, "pw-scf"))[0], task="T999", job="1", dir=".", norm={})
pw_rec["norm"] = usage.normalize(pw_rec)
bucket, steps, how = usage.bucket_for(p, [pw_rec])
expect("ph.x without ph records: rough rule on pw.x records", bucket == [pw_rec] and steps == 63 * 36 and "rough" in how, (steps, how))
p = usage.planned_lr(folder("neb-plan", {"neb.in": NEB_IN}), "neb.in", "neb")
expect("neb.x plan: images x path steps", p and p["neb_steps"] == 7 * 40 * 10, p and p.get("neb_steps"))
pq = usage.planned_qe(os.path.join(ROOT, "pw-scf"), "scf.in")
expect("pw.x plan: 6x6x6 mesh, 20 irreducible points in Pm-3m", pq["kmesh"] == 216 and pq["nk_irr"] == 20 and pq["natoms"] == 5, pq)
ph_hse = usage.planned_qe(folder("hse-plan", {"scf.in": HSE_IN}), "scf.in")
expect("hybrid plan: class and EXX q-pairs", ph_hse["class"] == "hybrid" and ph_hse["pairs"] == 27, ph_hse["class"])
# nosym keeps time reversal (260 of a Gamma 8x8x8, as a rhombohedral rho-nosym run had), noinv drops it
sym_in = lambda flags, mesh="8 8 8": SCF_IN.replace("occupations = 'fixed'", "occupations = 'fixed', " + flags).replace("6 6 6 0 0 0", mesh + " 0 0 0")
pn = usage.planned_qe(folder("nosym-plan", {"scf.in": sym_in("nosym = .true.")}), "scf.in")
expect("pw.x plan with nosym: 260 points of a Gamma 8x8x8 (time reversal only)",
       pn["nk_irr"] == 260 and pn["symmetry"] == "time reversal only", (pn["nk_irr"], pn["symmetry"]))
pn = usage.planned_qe(folder("nosym-noinv-plan", {"scf.in": sym_in("nosym = .true., noinv = .true.")}), "scf.in")
expect("pw.x plan with nosym and noinv: the whole mesh", pn["nk_irr"] == 512 and pn["symmetry"] == "none", (pn["nk_irr"], pn["symmetry"]))
pn = usage.planned_qe(folder("noinv-plan", {"scf.in": sym_in("noinv = .true.", "6 6 6")}), "scf.in")
expect("pw.x plan with noinv only: Pm-3m has inversion, still 20", pn["nk_irr"] == 20 and pn["symmetry"] == "no time reversal",
       (pn["nk_irr"], pn["symmetry"]))
import plan  # noqa: E402
e = plan.estimate(os.path.join(ROOT, "nosym-plan"), [pw_rec])[0]
expect("rcc-usage plan with nosym from a symmetric record: 260 k and says no symmetry-free record",
       e.get("nk") == 260 and e.get("no_symfree") is True, e)
e = plan.estimate(os.path.join(ROOT, "pw-scf"), [pw_rec])[0]
expect("rcc-usage plan with symmetry: no such note", e.get("nk") == 20 and e.get("no_symfree") is False, e)
expect("the estimate keeps the record's k count (KPAR passes are counted against it)", e.get("nk_ref") == pw_rec["system"]["nkpts"], e)

# KPAR and the irreducible k count (2026-12-08): two 135-atom VASP relaxations with 6 k got KPAR 4, NCORE 4 at 96 cores,
# counted as 1.5 passes over the k-points; VASP runs 2, as on KPAR 3, on smaller groups. A scaling test of that cell
# (2026-10-19, below) measured 96 cores KPAR 3 NCORE 8 and 128 cores KPAR 2 NCORE 8 as the best.
scaling = [(32, 4, 2, 112.95), (64, 8, 2, 61.32), (96, 8, 3, 39.68), (128, 8, 2, 32.82)]
er = {"p": {"code": "vasp", "class": "semilocal"}, "nbands": 608, "nk": 6, "nk_ref": 6, "k_ref": 2, "r_ref": 64, "s_ref": 61.32,
      "serial": plan.serial_from_rows(scaling, 64), "steps": 1, "startup": 0, "mem_kb": lambda r: r * 0.26 * 1024 ** 2}
model = {(r, k, c): plan.layout_time(er, r, k, c) for r, c, k, _ in scaling}
expect("KPAR passes: the model is within 6 % of each measured layout", all(abs(model[(r, k, c)] / s - 1) < 0.06
       for r, c, k, s in scaling), {key: round(v, 1) for key, v in model.items()})
expect("KPAR passes: 6 k on KPAR 4 takes as many passes as KPAR 3 and is slower at 96 cores",
       plan.k_passes(6, 4) == plan.k_passes(6, 3) == 2 and plan.layout_time(er, 96, 4, 4) > plan.layout_time(er, 96, 3, 8))
expect("KPAR passes: 6 k at 96 cores leaves out KPAR 4 and offers 3 and 6",
       {k for k, _ in plan.parallel_settings(er, 96)} == {1, 2, 3, 6}, plan.parallel_settings(er, 96))
expect("KPAR passes: 7 k keeps KPAR 4 (2 passes against KPAR 2's 4)", 4 in {k for k, _ in plan.parallel_settings(dict(er, nk=7), 64)})
expected = {96: (3, 8), 128: (2, 8)}
got = {r: plan.fastest([(plan.layout_time(er, r, k, c), k, c) for k, c in plan.parallel_settings(er, r)])[1:] for r in expected}
expect("KPAR passes: 96 cores run KPAR 3 NCORE 8 and 128 cores KPAR 2 NCORE 8, as measured", got == expected, got)
one_node = {"default": "shared", "partitions": {"shared": {"cores_per_node": 128, "max_cores_per_job": 127, "mem_per_node_gb": 243,
           "max_nodes": 1, "max_hours": 48, "charge": "per-core", "gb_per_core_free": 2}}}
pick = plan.choose(dict(er, steps=300, startup=90), one_node)[0]
expect("KPAR passes: rcc-usage plan picks KPAR 2 or 3 at 96 to 128 cores for that relaxation on a 127-core shared partition",
       pick and 96 <= pick["ranks"] <= 128 and pick["kpar"] in (2, 3), pick)

# Array splits (plan.job_groups): ZEO002's case arms name a cell (CELL=p333) and the steps are built as $CELL/$S;
# folder lists and NAME=(...) arrays indexed by the array id still read as before.
jg = os.path.join(ROOT, "groups")
fake = [{"dir": os.path.join(jg, c, s)} for c in ("p333", "erti", "pair-up") for s in ("relax", "scf", "dos")]
rels = lambda g: [os.path.relpath(x["dir"], jg) for x in g]
CELLS = """#!/bin/bash
#SBATCH --array=0-2
case "$SLURM_ARRAY_TASK_ID" in
  0) CELL=p333;     CAP=$((6*3600)) ;;
  1) CELL=erti;     CAP=$((10*3600)) ;;
  2) CELL=pair-up;  CAP=$((16*3600)) ;;
esac
STEPS="relax scf dos"
DIRS=""; for S in $STEPS; do DIRS="$DIRS $CELL/$S"; done
"""
g = plan.job_groups(CELLS, jg, fake)
expect("array split by cell name: each element gets its cell's three steps",
       g and rels(g[0]) == ["p333/relax", "p333/scf", "p333/dos"] and rels(g[2]) == ["pair-up/relax", "pair-up/scf", "pair-up/dos"],
       g and {i: rels(x) for i, x in g.items()})
LISTS = """#SBATCH --array=0-1
case $SLURM_ARRAY_TASK_ID in
  0) DIRS=(p333/relax p333/scf) ;;
  1) DIRS=(erti/relax erti/scf erti/dos pair-up/relax) ;;
esac
"""
g = plan.job_groups(LISTS, jg, fake)
expect("array split by folder lists: unchanged", g and rels(g[0]) == ["p333/relax", "p333/scf"] and len(g[1]) == 4,
       g and {i: rels(x) for i, x in g.items()})
NAMED = """#SBATCH --array=0-2
CELLS=(p333 erti pair-up)
CELL=${CELLS[$SLURM_ARRAY_TASK_ID]}
"""
g = plan.job_groups(NAMED, jg, fake)
expect("array split by a NAME=(...) list of cells: each element gets its cell's steps",
       g and rels(g[1]) == ["erti/relax", "erti/scf", "erti/dos"], g and {i: rels(x) for i, x in g.items()})
expect("no array: one group with everything", plan.job_groups("#!/bin/bash\n", jg, fake) == {None: fake})

# A step's report must be written during the step (2026-12-06: PRC analyses stopped on the usage limit and the
# station read the morning's REPORT-analysis.md as their result).
import station  # noqa: E402
import time  # noqa: E402
rd = folder("stale-report", {"REPORT-analysis.md": "# REPORT\nStatus: NEEDS_DECISION\n"})
then = time.time() - 3 * 3600
os.utime(os.path.join(rd, "REPORT-analysis.md"), (then, then))
at = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t))
expect("an earlier step's report doesn't count for a run that wrote none",
       station.report_status(rd, "analysis", since=at(time.time() - 600)) == "NO_REPORT")
expect("a report written during the step counts", station.report_status(rd, "analysis", since=at(then - 60)) == "NEEDS_DECISION")
# A later step appends a part with its own Status line; the last one counts (2026-12-06, MOF006: part 1 said READY,
# part 3 NEEDS_DECISION with two decisions for the user).
ap = folder("appended-report", {
    "REPORT-analysis.md": "# REPORT: T, analysis (part 1)\nStatus: READY\n\n## Summary\nPart 1.\n\n---\n"
                          "# Part 3 (step 5, 2026-12-06): the series\nStatus: NEEDS_DECISION (Fig. 4(d) needs a job)\n\n"
                          "## Results\n| Status: READY | table rows don't count |\n",
    "REPORT-setup.md": "# REPORT: T, setup\n**Status:** BLOCKED\n",
    "REPORT-triage.md": "# REPORT: T, triage\nStatus: see below, nothing decided yet\n"})
expect("report status: an appended part's Status line wins over part 1's", station.report_status(ap, "analysis") == "NEEDS_DECISION")
expect("report status: a bold Status line is read", station.report_status(ap, "setup") == "BLOCKED")
expect("report status: a Status line without a status word is NO_REPORT", station.report_status(ap, "triage") == "NO_REPORT")
# The lab master's own report fixes after his review keep his card and its choices (2026-12-07: a card's ENCUT and
# EDIFFG choices vanished from the desk while his report fix ran).
fx = folder("fixes-since-review", {"REVIEW-labmaster.md": "# REVIEW\n"})
rv = time.time() - 600
os.utime(os.path.join(fx, "REVIEW-labmaster.md"), (rv, rv))
by_him, by_owner = "Follow-up requested by the lab master via the hub.", "Follow-up requested by Ada via the hub."
before = {"n": 5, "role": "analysis", "started": at(rv - 900), "ended": at(rv - 300), "reason": by_owner}
meta = {"steps": [before, {"n": 6, "role": "analysis", "started": at(rv + 5), "ended": at(rv + 200), "reason": by_him}]}
expect("fixes since review: only the lab master's own fix ran after his review", station.fixes_since_review(fx, meta))
meta["steps"][1]["reason"] = by_owner
expect("fixes since review: a step Ada asked for after the review is not just his fixes",
       not station.fixes_since_review(fx, meta))
meta["steps"][1].update(reason=by_him, ended=None)
expect("fixes since review: his fix still running counts", station.fixes_since_review(fx, meta))
expect("fixes since review: nothing after the review is not 'fixes only'", not station.fixes_since_review(fx, {"steps": [before]}))
expect("fixes since review: no review, no", not station.fixes_since_review(ap, meta))
# a Status with a bold value counts too ("Status: **BLOCKED**").
expect("report status: a bold status word is read", station.report_status(
    folder("bold-value", {"REPORT-analysis.md": "Status: **BLOCKED**\n"}), "analysis") == "BLOCKED")

# Frozen jobs (2026-12-06: an OOM-killed VASP process left the job RUNNING for 20 h with nothing written).
now = time.time()
station.scratch_runs = lambda: os.path.join(ROOT, "scratch")
real_cpu_activity, real_in_queue = station.cpu_activity, station.in_queue
station.cpu_activity = lambda ids, now, queue=None: {i: None for i in ids}   # Slurm can't say: judged on files alone
station.in_queue = lambda bases: None
def frozen_task(name, logs, scratch_age_h):
    td = folder(name, {f: text for f, (text, _) in logs.items()})
    for f, (_, age) in logs.items():
        os.utime(os.path.join(td, f), (now - age * 3600,) * 2)
    sd = os.path.join(ROOT, "scratch", name, "run")
    os.makedirs(sd, exist_ok=True)
    open(os.path.join(sd, "OUTCAR"), "w").write("x")
    os.utime(os.path.join(sd, "OUTCAR"), (now - scratch_age_h * 3600,) * 2)
    return td
OOM_LOG = "DAV: 5\nslurmstepd: error: Detected 1 oom_kill event in StepId=1.1.\nsrun: error: task 2: Out Of Memory\n"
ft = frozen_task("frozen-oom", {"slurm-700_5.out": (OOM_LOG, 20)}, 20)
expect("frozen: an OOM kill in a running job's Slurm log", set(station.frozen_jobs(ft, "700", {"elapsed": "21:00:00"}, now=now)) == {"700_5"})
expect("frozen: a fresh log is not frozen",
       not station.frozen_jobs(frozen_task("frozen-ok", {"slurm-701.out": ("DAV\n", 0.02)}, 0.02), "701", {"elapsed": "09:00:00"}, now=now))
expect("frozen: a quiet log with fresh scratch outputs (QE writes its own .out) is not frozen",
       not station.frozen_jobs(frozen_task("frozen-qe", {"slurm-702.out": ("x\n", 8)}, 0.1), "702", {"elapsed": "09:00:00"}, now=now))
expect("frozen: nothing written for 5 h", set(station.frozen_jobs(frozen_task("frozen-quiet", {"slurm-703.out": ("x\n", 5)}, 5),
                                                                  "703", {"elapsed": "06:00:00"}, now=now)) == {"703"})
fa = frozen_task("frozen-array", {"slurm-704_0.out": ("DAV\n", 0.01), "slurm-704_1.out": (OOM_LOG, 4)}, 0.01)
expect("frozen: only the OOM element of an array", set(station.frozen_jobs(fa, "704", {"elapsed": "05:00:00"}, now=now)) == {"704_1"})
# ZEO002's erba (2026-12-06): a crash in the log, then silence, while Slurm said RUNNING for 9 h.
CRASH_LOG = "erba/relax: no OUTCAR, retrying once\nFortran runtime error: Cannot open file 'CHGCAR': No such device\nError termination. Backtrace:\n"
cr = frozen_task("frozen-crash", {"slurm-710_2.out": (CRASH_LOG, 0.5)}, 0.4)
got = station.frozen_jobs(cr, "710", {"elapsed": "00:40:00"}, now=now)
expect("frozen: a crash in the log, then 30 min of silence", set(got) == {"710_2"} and "crashed" in got.get("710_2", ""), got)
expect("frozen: a crash followed by a retry that is still writing is not frozen",
       not station.frozen_jobs(frozen_task("frozen-retry", {"slurm-711_2.out": (CRASH_LOG + "DAV: 1\n", 0.02)}, 0.02),
                               "711", {"elapsed": "00:40:00"}, now=now))
# Each array element judged on its own scratch folders: one cell still writing must not hide a frozen neighbour.
EL_JOB = ("#!/bin/bash\n#SBATCH --array=0-1\ncase \"$SLURM_ARRAY_TASK_ID\" in\n  0) CELL=a ;;\n  1) CELL=b ;;\nesac\n"
          "for S in relax; do DIRS=\"$CELL/$S\"; done\n")
calc = {"INCAR": "ISTART = 0\n", "POSCAR": "x\n", "KPOINTS": "x\n"}
et = folder("frozen-elements", dict([("job.sh", EL_JOB)] + [(c + "/relax/" + k, v) for c in ("a", "b") for k, v in calc.items()] +
                                    [("slurm-720_0.out", "DAV\n"), ("slurm-720_1.out", "DAV\n")]))
os.utime(os.path.join(et, "slurm-720_0.out"), (now - 60,) * 2)
os.utime(os.path.join(et, "slurm-720_1.out"), (now - 5 * 3600,) * 2)
for c, age in (("a", 0.02), ("b", 5)):
    sd = os.path.join(ROOT, "scratch", "frozen-elements", c, "relax")
    os.makedirs(sd, exist_ok=True)
    open(os.path.join(sd, "OUTCAR"), "w").write("x")
    os.utime(os.path.join(sd, "OUTCAR"), (now - age * 3600,) * 2)
got = station.frozen_jobs(et, "720", {"elapsed": "06:00:00"}, now=now)
expect("frozen: the quiet element is flagged although its neighbour still writes", set(got) == {"720_1"} and "own folders" in got.get("720_1", ""), got)
# A quiet job whose CPUs are busy is computing (2026-12-07, MOF007: pw.x bands write nothing until a k-point is done,
# flagged after 3 h with every core busy), or spinning in an MPI hang, so it gets QUIET_BUSY_HOURS.
qb = frozen_task("frozen-busy", {"slurm-730.out": ("x\n", 5)}, 5)
station.cpu_activity = lambda ids, now, queue=None: {i: "busy" for i in ids}
expect("frozen: quiet 5 h with busy CPUs is not frozen", not station.frozen_jobs(qb, "730", {"elapsed": "06:00:00"}, now=now))
got = station.frozen_jobs(frozen_task("frozen-busy-long", {"slurm-731.out": ("x\n", 13)}, 13), "731", {"elapsed": "14:00:00"}, now=now)
expect("frozen: quiet 13 h with busy CPUs is flagged, saying it may be a hang", set(got) == {"731"} and "spinning" in got["731"], got)
station.cpu_activity = lambda ids, now, queue=None: {i: "first" for i in ids}
expect("frozen: the first look at a quiet job's CPU waits a cycle", not station.frozen_jobs(qb, "730", {"elapsed": "06:00:00"}, now=now))
station.cpu_activity = lambda ids, now, queue=None: {i: "idle" for i in ids}
got = station.frozen_jobs(qb, "730", {"elapsed": "06:00:00"}, now=now)
expect("frozen: quiet 5 h with idle CPUs is flagged", set(got) == {"730"} and "isn't growing" in got["730"], got)
# An array runs while any element does; its finished elements aren't judged (MOF005's 0 and 1 finished at 03:44 and
# 03:46 and were flagged at 03:55).
done_el = frozen_task("frozen-finished", {"slurm-750_0.out": (OOM_LOG, 5), "slurm-750_1.out": ("x\n", 5)}, 5)
station.in_queue = lambda bases: {"750_1": "752"}
got = station.frozen_jobs(done_el, "750", {"elapsed": "06:00:00"}, now=now)
expect("frozen: a finished element of a running array is not judged, the running one is", set(got) == {"750_1"}, got)
station.in_queue = lambda bases: {"750_0": "751", "750_1": "752"}
expect("frozen: while both run, both are judged", set(station.frozen_jobs(done_el, "750", {"elapsed": "06:00:00"}, now=now)) == {"750_0", "750_1"})
station.cpu_activity, station.in_queue = real_cpu_activity, real_in_queue
class FakeRun:
    def __init__(self, out):
        self.stdout, self.returncode = out, 0
reading = [""]
real_subprocess_run = station.subprocess.run
station.subprocess.run = lambda args, **kw: FakeRun("740_1 741\n" if args[0] == "squeue" else reading[0])
reading[0] = "741.extern|00:00:00\n741.batch|00:00:05\n741.0|2-01:00:00\n"
first = station.cpu_activity(["740_1"], now)
reading[0] = "741.extern|00:00:00\n741.batch|00:00:05\n741.0|2-01:30:00.123\n"
busy = station.cpu_activity(["740_1"], now + 180)
reading[0] = "741.extern|213503982334-14:25:51\n741.batch|00:00:05\n741.0|2-01:30:30\n799.batch|9-00:00:00\n"
idle = station.cpu_activity(["740_1"], now + 360)
reading[0] = ""
gone = station.cpu_activity(["740_1"], now + 540)
station.subprocess.run = real_subprocess_run
expect("cpu activity: an element's raw id from squeue, then first look, busy, idle (another job's steps ignored), "
       "and unknown when sstat is empty",
       [first, busy, idle, gone] == [{"740_1": x} for x in ("first", "busy", "idle", None)], [first, busy, idle, gone])
os.makedirs(os.path.join(ft, ".rcc"), exist_ok=True)
station.save_json(os.path.join(ft, ".rcc", "task.json"), {"id": "frozen-oom", "status": "job_running"})
station.event = lambda *a, **k: None
station.mark_frozen(ft, {"700_5": "oom"})
m = station.load_json(os.path.join(ft, ".rcc", "task.json"), {})
expect("frozen: recorded in task.json", (m.get("frozen") or {}).get("jobs") == ["700_5"], m.get("frozen"))
m["frozen_kept"] = ["700_5"]; m.pop("frozen")
station.save_json(os.path.join(ft, ".rcc", "task.json"), m)
station.mark_frozen(ft, {"700_5": "oom"})
expect("frozen: a job Ada kept running isn't flagged again",
       not station.load_json(os.path.join(ft, ".rcc", "task.json"), {}).get("frozen"))

# One station at a time (2026-12-06: two ran on Alpha's two login nodes for hours). A throwaway run folder, so a
# deploy's self-test never touches the live station's heartbeat.
real_run = station.RUN
station.RUN = os.path.join(ROOT, "run-test")
os.makedirs(station.RUN, exist_ok=True)
hbp = os.path.join(station.RUN, "heartbeat.json")
station.LAST_BEAT[0] = 0.0
started = time.time() - 60
station.save_json(hbp, {"epoch": time.time(), "host": "login2.example", "pid": 4242, "note": "ok"})
expect("one station: another node's newer heartbeat is seen", station.other_station(started) == ("login2.example", 4242))
station.save_json(hbp, {"epoch": time.time(), "host": station.HOST, "pid": os.getpid(), "note": "ok"})
expect("one station: its own heartbeat is not another station", station.other_station(started) is None)
station.save_json(hbp, {"epoch": time.time(), "host": "login2.example", "pid": 4242, "note": "stopped"})
expect("one station: a stopped station's last heartbeat doesn't count", station.other_station(started) is None)
station.save_json(hbp, {"epoch": started - 30, "host": "login2.example", "pid": 4242, "note": "ok"})
expect("one station: a heartbeat older than this station's start doesn't count", station.other_station(started) is None)
station.RUN = real_run

# A researcher is active while its process lives, whatever its log says (2026-12-06: claude -p wrote a "result" line
# at the usage limit and carried on; MOF004 got three researchers at once).
import subprocess  # noqa: E402
rs = folder("run-state", {".rcc/run.jsonl": '{"type":"result","result":"You\'ve hit your 5-hour limit"}\n'})
open(os.path.join(rs, ".rcc", "pid"), "w").write("{} {}\n".format(os.getpid(), station.HOST))
expect("run state: a live process is active even with a result line in its log", station.run_state(rs) == "active")
dead = subprocess.Popen(["true"]); dead.wait()
open(os.path.join(rs, ".rcc", "pid"), "w").write("{} {}\n".format(dead.pid, station.HOST))
expect("run state: an ended process with a result is finished", station.run_state(rs) == "finished")
open(os.path.join(rs, ".rcc", "run.jsonl"), "w").write('{"type":"assistant"}\n')
expect("run state: an ended process without a result crashed", station.run_state(rs) == "crashed")
expect("run state: a login node that can't be asked counts as unknown", station.pid_alive(1, "no-such-node.invalid") is None)
station.REMOTE_PIDS["login9.example"] = (time.time(), {4242})
expect("run state: another node's process list (one ssh per node) says a pid there is alive",
       station.pid_alive(4242, "login9.example") is True and station.pid_alive(4243, "login9.example") is False)
station.REMOTE_PIDS["login9.example"] = (time.time(), None)
open(os.path.join(rs, ".rcc", "pid"), "w").write("4242 login9.example\n")
expect("run state: an unreachable node's run without a result is still active", station.run_state(rs) == "active")
open(os.path.join(rs, ".rcc", "run.jsonl"), "w").write('{"type":"result","result":"done"}\n')
expect("run state: an unreachable node's run with a result is finished", station.run_state(rs) == "finished")
del station.REMOTE_PIDS["login9.example"]
# A refused start (a run is still active) keeps the request queued and records no step.
fake = os.path.join(ROOT, "fake-rcc-run")
open(fake, "w").write("#!/bin/sh\necho 'A run is already active in x (pid 1 on login1, yes)' >&2\nexit 1\n")
os.chmod(fake, 0o755)
real_rcc_run, station.RCC_RUN = station.RCC_RUN, fake
lt_task = folder("launch-deferred", {".rcc/task.json": '{"id": "launch-deferred", "status": "waiting_owner", "steps": []}'})
meta = station.load_json(os.path.join(lt_task, ".rcc", "task.json"), {})
got = station.launch(lt_task, meta, "analysis", "do it", "Follow-up requested", dict(station.DEFAULTS))
expect("launch: a refused start is deferred, no step recorded, no brief left behind",
       got is False and meta["steps"] == [] and not os.listdir(os.path.join(lt_task, ".rcc", "steps")), (got, meta["steps"]))
station.RCC_RUN = real_rcc_run
# an analysis that ends READY while the task's jobs run leaves the task waiting on them, not done (LIGA004,
# 2026-12-07: array 36096193's relax elements ran on while the desk showed done and offered Accept).
rf = folder("finished-jobs-live", {"REPORT-analysis.md": "Status: READY\n",
                                   ".rcc/run.jsonl": '{"type":"result","result":"done"}\n',
                                   ".rcc/jobs.tsv": "36096193\t2026-12-07T20:00:00\tsbatch job.sh (approved by Ada)\n"})
def finish(jobs, report="Status: READY\n"):
    open(os.path.join(rf, "REPORT-analysis.md"), "w").write(report)
    meta = {"id": "finished-jobs-live", "status": "working", "steps": [{"n": 3, "role": "analysis", "started": None}]}
    station.researcher_finished(rf, meta, "finished", {"jobs": jobs, "queue": []}, dict(station.DEFAULTS))
    saved = station.load_json(os.path.join(rf, ".rcc", "task.json"), {})
    return meta["status"] if saved.get("status") == meta["status"] else "not saved"
expect("finished READY: a running job keeps the task job_running", finish({"36096193": {"state": "RUNNING"}}) == "job_running")
expect("finished READY: a job sacct hasn't listed yet counts as running", finish({}) == "job_running")
expect("finished READY: its jobs ended and checked, the task is done",
       finish({"36096193": {"state": "COMPLETED", "handled": True}}) == "done")
expect("finished READY: a cancelled job (handled) doesn't hold it", finish({"36096193": {"state": "RUNNING", "handled": True}}) == "done")
expect("finished: a question for Ada still waits on her while jobs run",
       finish({"36096193": {"state": "RUNNING"}}, "Status: NEEDS_DECISION\n") == "waiting_owner")

# Ledger and estimates (2026-12-06, PRZ002's re-relax: its vacuum series never reached the ledger because vac2/job.sh
# lists folders relative to vac2/, and the planner sized the relax from another molecule with 20 assumed ionic steps).
lt = folder("ledger-task", {"vac2/job.sh": "#SBATCH --array=0-2\nDIRS=(g12 g14 g18)\nN=${DIRS[$SLURM_ARRAY_TASK_ID]}\n",
                            ".rcc/jobs.tsv": "500\t2026-12-06T12:24\tsbatch vac2/job.sh (approved by Ada)\n"})
got = usage.element_dirs(lt, "500", ["vac2/g12", "vac2/g14", "vac2/g18"], {"0": {}, "1": {}, "2": {}})
expect("ledger: a job.sh in a subfolder maps its elements to vac2/g12, vac2/g14, vac2/g18",
       got == {"0": "vac2/g12", "1": "vac2/g14", "2": "vac2/g18"}, got)
qt = folder("ledger-qe", {"a/scf.out": "x", "b/scf.out": "x", "job.sh": "#SBATCH --array=0-1\n"})
end = lambda age: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - age))
os.utime(os.path.join(qt, "a", "scf.out"), (now - 3600,) * 2)
os.utime(os.path.join(qt, "b", "scf.out"), (now - 60,) * 2)
got = usage.element_dirs(qt, "501", ["a", "b"], {"0": {"end": end(3590)}, "1": {"end": end(70)}})
expect("ledger: QE folders (no OUTCAR) matched to elements by their .out times", got == {"0": "a", "1": "b"}, got)
rec = lambda task, ionic, scf, calc="relax": {"task": task, "calc": calc, "run": {"ionic_steps": ionic, "scf_steps": scf}}
bulk = [rec("PRQ001", 4, 60), rec("LAB010", 6, 70), rec("LAB019", 5, 64), rec("X", 1, 20, "static")]
plan_relax = {"calc": "relax", "nsw": 200, "code": "qe"}                  # PRZ002's relax-g18 sets nstep = 200
fam = [rec("PRZ001", 70, 1287), rec("X", 1, 20, "static")]
steps, how = usage.planned_steps(plan_relax, bulk + [rec("PRZ001", 70, 1287)], family=fam)
expect("estimate: ionic steps from the same system's relaxation (70), not the ledger's bulk median",
       "70 ionic steps (as this system" in how, how)
steps, how = usage.planned_steps(dict(plan_relax, nsw=50), bulk, family=fam)
expect("estimate: capped by the input's nstep (50)", how.startswith("50 ionic steps"), how)
steps, how = usage.planned_steps(plan_relax, bulk)
expect("estimate: no relaxation of the system yet: the ledger's median, at least 20", how.startswith("20 ionic steps (assumed)"), how)
p_cell = {"natoms": 34, "volume": 17928.0, "encut": 1360.0}
expect("estimate: same cell recognised (34 atoms, same box)",
       plan.same_cell(p_cell, {"system": {"natoms": 34, "volume_A3": 17930.0, "encut_eV": 1360.0}}))
expect("estimate: another molecule or box is not the same cell",
       not plan.same_cell(p_cell, {"system": {"natoms": 92, "volume_A3": 15557.0, "encut_eV": 1360.0}}))

# "script" tasks (any program): finished when Slurm says COMPLETED and job.sh wrote its done marker.
sd = folder("script-task", {"job.sh": "#!/bin/bash\nset -e\npython3 train.py\ntouch done\n", "train.py": "print(1)\n"})
r = vasp_check.check(sd, "701", "COMPLETED", "0:0", code="script")
expect("script: no done marker is not finished", not r["converged"] and "done marker" in " ".join(r["reasons"]), r["reasons"])
open(os.path.join(sd, "done"), "w").close()
r = vasp_check.check(sd, "701", "COMPLETED", "0:0", code="script")
expect("script: COMPLETED with its done marker is finished", r["converged"] and r["calc_type"] == "script", r)
r = vasp_check.check(sd, "702", "TIMEOUT", "0:15", code="script")
expect("script: a time limit isn't finished, even with a marker left from before", not r["converged"], r["reasons"])
expect("script: the summary says so", vasp_check.summary(vasp_check.check(sd, "701", "COMPLETED", "0:0", code="script")).startswith("Converged (script)"))
# The template runs the program in run/: the reason quotes its log from there, not an older one from a triage attempt.
sr = folder("script-run", {"job.sh": "#!/bin/bash\n", "run/md.log": "step 100\nFatal error: out of memory\n",
                           "triage-1/old.log": "older attempt\n", ".rcc/x.log": "hidden\n"})
os.utime(os.path.join(sr, "run", "md.log"), (1, 1))
r = vasp_check.check(sr, "703", "FAILED", "1:0", code="script")
expect("script: the reason quotes the program's log in run/", "run/md.log ends: step 100 | Fatal error: out of memory" in " ".join(r["reasons"]), r["reasons"])
expect("script: no log anywhere says so", "no *.log" in " ".join(vasp_check.check(folder("script-nolog", {"job.sh": ""}), "704", "FAILED", "1:0", code="script")["reasons"]))

shutil.rmtree(ROOT)
print("\n{} failure(s), python {}".format(len(failures), sys.version.split()[0]))
sys.exit(1 if failures else 0)
