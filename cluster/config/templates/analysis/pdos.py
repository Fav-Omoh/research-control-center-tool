"""Lab template (config/templates/analysis/pdos.py): projected DOS for an ABO3 perovskite SCF run (VASP DOSCAR,
LORBIT 11, ISPIN 1). Copy it into your task's analysis/pdos/ and set B_SITE and XLIM for your system.

Usage: rcc-py analysis/pdos/pdos.py [TASK_DIR]     (default: the task dir containing this script)
Reads  TASK/scf/DOSCAR, TASK/scf/POSCAR (site order/species), TASK/bands/EIGENVAL.
Writes TASK/analysis/pdos/pdos.png and prints metrics.

Energy zero = exact VBM = max of the last occupied band (NELECT/2) in bands/EIGENVAL. The
DOSCAR energy grid and the EIGENVAL energies share one absolute scale (same potential; checked
via identical XC(G=0) in the two OUTCARs), so no Fermi-level shift is used.
Species roles are found by symbol: the A-site is the first species, the B-site is the species
named in B_SITE (default Ti), oxygen is O. t2g = dxy+dyz+dxz, eg = dz2+dx2-y2 (valid only when
the cell axes are the cubic axes). The DOS is Gaussian-smeared, so its onset is NOT a gap.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

B_SITE = "Ti"
XLIM = (-6.0, 6.0)
# LORBIT 11 column order after the energy column
LM = ["s", "py", "pz", "px", "dxy", "dyz", "dz2", "dxz", "dx2-y2"]
COLORS = dict(total="black", A="tab:green", Bd="tab:blue", Op="tab:red",
              t2g="tab:purple", eg="tab:orange")


def read_poscar_sites(path):
    lines = Path(path).read_text().splitlines()
    names = lines[5].split()
    counts = [int(x) for x in lines[6].split()]
    return [n for n, c in zip(names, counts) for _ in range(c)]


def read_doscar(path, nions):
    lines = Path(path).read_text().splitlines()
    hdr = lines[5].split()
    nedos = int(hdr[2])
    efermi = float(hdr[3])
    i = 6
    tot = np.array([[float(x) for x in l.split()] for l in lines[i:i + nedos]])
    i += nedos
    e = tot[:, 0]
    dos = tot[:, 1]
    sites = []
    for _ in range(nions):
        i += 1  # per-site header line
        blk = np.array([[float(x) for x in l.split()] for l in lines[i:i + nedos]])
        i += nedos
        assert blk.shape[1] == 1 + len(LM), blk.shape  # ISPIN 1, LORBIT 11
        sites.append({n: blk[:, 1 + j] for j, n in enumerate(LM)})
    return e, dos, sites, efermi


def read_eigenval(path):
    lines = Path(path).read_text().splitlines()
    nelect, nkpts, nbands = (int(x) for x in lines[5].split())
    bands = np.empty((nkpts, nbands))
    i = 7
    for ik in range(nkpts):
        i += 1
        for ib in range(nbands):
            bands[ik, ib] = float(lines[i].split()[1])
            i += 1
        i += 1
    return nelect, bands


def integ(e, y, lo, hi):
    m = (e >= lo) & (e <= hi)
    return float(np.sum(y[m]) * (e[1] - e[0]))


def main():
    task = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    out = task / "analysis" / "pdos"
    species = read_poscar_sites(task / "scf" / "POSCAR")
    a_sym = species[0]
    e_abs, dos, sites, efermi_scf = read_doscar(task / "scf" / "DOSCAR", len(species))
    nelect, bands = read_eigenval(task / "bands" / "EIGENVAL")
    nocc = nelect // 2
    vbm = float(bands[:, nocc - 1].max())
    cbm = float(bands[:, nocc].min())
    e = e_abs - vbm
    cbm_rel = cbm - vbm
    de = e[1] - e[0]

    iA = [i for i, s in enumerate(species) if s == a_sym]
    iB = [i for i, s in enumerate(species) if s == B_SITE]
    iO = [i for i, s in enumerate(species) if s == "O"]

    def ch(idx, names):
        return sum(sites[i][n] for i in idx for n in names)

    A_all = ch(iA, LM)
    A_p = ch(iA, ["py", "pz", "px"])
    Bd = ch(iB, ["dxy", "dyz", "dz2", "dxz", "dx2-y2"])
    B_all = ch(iB, LM)
    Op = ch(iO, ["py", "pz", "px"])
    O_all = ch(iO, LM)
    t2g = ch(iB, ["dxy", "dyz", "dxz"])
    eg = ch(iB, ["dz2", "dx2-y2"])
    proj_all = A_all + B_all + O_all

    # ---- plot ----
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7, 7), sharex=True)
    ax1.plot(e, dos, color=COLORS["total"], lw=1.4, label="Total")
    ax1.plot(e, A_all, color=COLORS["A"], lw=1.1, label=f"{a_sym} (all)")
    ax1.plot(e, Bd, color=COLORS["Bd"], lw=1.1, label=f"{B_SITE} d")
    ax1.plot(e, Op, color=COLORS["Op"], lw=1.1, label="O p (3 O summed)")
    ax2.plot(e, t2g, color=COLORS["t2g"], lw=1.3, label=f"{B_SITE} t2g (dxy+dyz+dxz)")
    ax2.plot(e, eg, color=COLORS["eg"], lw=1.3, label=f"{B_SITE} eg (dz2+dx2-y2)")
    for ax in (ax1, ax2):
        ax.axvline(0.0, color="gray", lw=0.7, ls="--")
        ax.axvline(cbm_rel, color="gray", lw=0.7, ls=":")
        ax.set_xlim(*XLIM)
        m = (e >= XLIM[0]) & (e <= XLIM[1])
        ax.set_ylim(0, 1.05 * max(dos[m].max() if ax is ax1 else max(t2g[m].max(), eg[m].max()), 1e-9))
        ax.set_ylabel("DOS (states/eV/cell)" if ax is ax1 else "PDOS (states/eV/site)")
        ax.legend(fontsize=8, loc="upper left")
    ax2.set_xlabel("E - VBM (eV)")
    ax1.set_title(f"{task.name}: PDOS, Gaussian smearing (SIGMA 0.1), 10x10x10 mesh\n"
                  "dashed: VBM (0); dotted: CBM from bands/ (DOS onset is NOT the gap)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "pdos.png")
    fig.savefig(out / "pdos.pdf")

    # ---- metrics ----
    def frac(lo, hi):
        tot = integ(e, proj_all, lo, hi)
        return {k: integ(e, v, lo, hi) / tot for k, v in
                [(f"{B_SITE} d", Bd), ("O p", Op), (a_sym, A_all), ("O s", ch(iO, ["s"])),
                 (f"{B_SITE} s+p", ch(iB, ["s", "py", "pz", "px"]))]}

    def fmt(d):
        return ", ".join(f"{k} {100 * v:.1f}%" for k, v in d.items())

    print(f"sites: {species}; nocc={nocc}; NELECT={nelect}")
    print(f"VBM={vbm:.6f} eV (bands/EIGENVAL band {nocc}); CBM={cbm:.6f} eV; gap={cbm - vbm:.4f} eV")
    print(f"DOSCAR efermi (scf) = {efermi_scf:.4f} eV absolute; EFERMI - VBM = {efermi_scf - vbm:.4f} eV")
    print(f"VB top   (-2..0 eV)  fractions of projected DOS: {fmt(frac(-2.0, 0.0))}")
    print(f"CB bottom (CBM..CBM+2): {fmt(frac(cbm_rel, cbm_rel + 2.0))}")

    # O 2p valence band: the contiguous region containing the VBM where O p PDOS > 2% of its max
    # (window -8..0.2 eV excludes the O 2s and semicore states); also band-based width.
    m = (e > -8.0) & (e < 0.2)
    thr = 0.02 * Op[m].max()
    idx = np.where(m & (Op > thr))[0]
    lo_e, hi_e = e[idx.min()], e[idx.max()]
    print(f"O 2p VB extent from PDOS (O p > 2% of max): {lo_e:.2f} to {hi_e:.2f} eV, width {hi_e - lo_e:.2f} eV")
    # bands 8..nocc = 9 O 2p bands when bands 1..7 are (A 5s, A 5p x3, O 2s x3); sanity-check by gap
    n_low = 7
    o2p_lo = float(bands[:, n_low].min() - vbm)
    print(f"O 2p VB width from bands (bands {n_low + 1}-{nocc}, path k): {-o2p_lo:.2f} eV "
          f"(bottom {o2p_lo:.2f} eV); assumes bands 1-7 = A 5s, A 5p, O 2s")
    # semicore A-site p position: peak of A p PDOS in -15..-5 eV
    ms = (e > -15) & (e < -5)
    ip = np.argmax(A_p[ms])
    cen = np.sum(e[ms] * A_p[ms]) / np.sum(A_p[ms])
    print(f"{a_sym} p semicore: peak {e[ms][ip]:.2f} eV, centroid {cen:.2f} eV (window -15..-5)")
    # O 2s position
    ms2 = (e > -22) & (e < -12)
    print(f"O s peak (window -22..-12): {e[ms2][np.argmax(ch(iO, ['s'])[ms2])]:.2f} eV")

    # t2g / eg at CB bottom
    w = (e >= cbm_rel) & (e <= cbm_rel + 2.0)
    for name, y in (("t2g", t2g), ("eg", eg)):
        I = integ(e, y, cbm_rel, cbm_rel + 2.0)
        c = np.sum(e[w] * y[w]) / np.sum(y[w])
        pk = e[w][np.argmax(y[w])]
        pk_all = e[(e >= cbm_rel) & (e <= 8)][np.argmax(y[(e >= cbm_rel) & (e <= 8)])]
        on = e[np.where((y > 0.05 * y[(e >= cbm_rel) & (e <= 8)].max()) & (e >= cbm_rel - 0.5))[0][0]]
        print(f"{name}: integral CBM..CBM+2 = {I:.3f} states/site, centroid {c:.2f} eV, "
              f"peak in window {pk:.2f} eV, onset (5% of max) {on:.2f} eV, main peak (to +8) {pk_all:.2f} eV")
    print(f"smearing check: DOS at VBM {np.interp(0.0, e, dos):.3f}, at CBM {np.interp(cbm_rel, e, dos):.3f} "
          f"states/eV; DOS at mid-gap {np.interp(0.5 * cbm_rel, e, dos):.3f}")
    first = e[np.where((dos > 0.01) & (e > 0.2))[0][0]]
    print(f"first E>0.2 eV with DOS>0.01: {first:.2f} eV (smeared onset, CBM is {cbm_rel:.4f} eV)")


if __name__ == "__main__":
    main()
