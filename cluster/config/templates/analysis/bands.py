"""Lab template (config/templates/analysis/bands.py): parse a VASP line-mode bands run (bands/EIGENVAL, bands/KPOINTS),
compute the exact gap, and plot analysis/bands.png and .pdf. Copy it into your task's analysis/ and run
`rcc-py analysis/bands.py [TASK_DIR]` (default: the current directory).

Also cross-checks against the scf/EIGENVAL mesh gap. Spin-restricted (ISPIN 1, one eigenvalue column per band):
VBM = max(band NELECT/2), CBM = min(band NELECT/2 + 1). Adapt it for spin-polarized or metallic cases.

Path breaks (e.g. X|M) are detected generically from the line-mode KPOINTS: a break sits
between consecutive segments when the next start point differs from the previous end point,
or coincides with it but carries a different label. At a break the cumulative k-distance does
not advance, the two labels merge into one 'A|B' tick, and each continuous piece is plotted
separately so no line is drawn across the break.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

TASK = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
VBM_BAND = CBM_BAND = None          # set from NELECT in main() (ISPIN 1: NELECT/2 occupied bands)


def read_eigenval(path):
    with open(path) as f:
        lines = f.readlines()
    nelect, nkpts, nbands = (int(x) for x in lines[5].split())
    kpts = []
    bands = []  # bands[ik] = array of shape (nbands,)
    i = 7
    for ik in range(nkpts):
        kx, ky, kz, w = (float(x) for x in lines[i].split())
        kpts.append((kx, ky, kz))
        i += 1
        eigs = np.empty(nbands)
        for ib in range(nbands):
            parts = lines[i].split()
            eigs[ib] = float(parts[1])
            i += 1
        bands.append(eigs)
        i += 1  # blank line between kpoint blocks
    return nelect, np.array(kpts), np.array(bands)  # bands: (nkpts, nbands)


def read_line_kpoints(path):
    """Return list of (start_label, start_frac, end_label, end_frac) segments, pts_per_seg."""
    with open(path) as f:
        lines = [l.rstrip("\n") for l in f.readlines()]
    pts_per_seg = int(lines[1].split()[0])
    segs = []
    i = 4
    while i < len(lines):
        if lines[i].strip() == "":
            i += 1
            continue
        l1 = lines[i]
        l2 = lines[i + 1]
        p1 = [float(x) for x in l1.split("!")[0].split()]
        lab1 = l1.split("!")[1].strip() if "!" in l1 else "?"
        p2 = [float(x) for x in l2.split("!")[0].split()]
        lab2 = l2.split("!")[1].strip() if "!" in l2 else "?"
        segs.append((lab1, p1, lab2, p2))
        i += 2
    return segs, pts_per_seg


LABEL_MAP = {"Gamma": r"$\Gamma$", "X": "X", "M": "M", "R": "R"}


def build_path(segs, pts_per_seg, b):
    """Cumulative k-distance with generic break detection.

    Returns dist (per k-point), a list of index arrays (one per continuous piece), and ticks
    as (position, label) with the label at a break merged into one 'A|B' tick.
    """
    dists = []
    pieces = [[]]
    ticks = []
    pos = 0.0
    idx = 0
    prev = None  # (raw end label, end frac, mapped end label)
    for lab1, p1, lab2, p2 in segs:
        p1c, p2c = np.array(p1) @ b, np.array(p2) @ b
        seg_len = np.linalg.norm(p2c - p1c)
        l1 = LABEL_MAP.get(lab1, lab1)
        l2 = LABEL_MAP.get(lab2, lab2)
        if prev is None:
            ticks.append([pos, l1])
        elif not (np.allclose(p1, prev[1]) and lab1 == prev[0]):
            # break: distance does not advance, merge labels into one tick, start new piece
            ticks[-1][1] = f"{prev[2]}|{l1}"
            pieces.append([])
        for k in range(pts_per_seg):
            dists.append(pos + seg_len * k / (pts_per_seg - 1))
            pieces[-1].append(idx)
            idx += 1
        pos = dists[-1]
        ticks.append([pos, l2])
        prev = (lab2, p2, l2)
    return np.array(dists), [np.array(p) for p in pieces], [tuple(t) for t in ticks]


def main():
    nelect_b, kpts_b, bands_b = read_eigenval(f"{TASK}/bands/EIGENVAL")
    segs, pts_per_seg = read_line_kpoints(f"{TASK}/bands/KPOINTS")
    global VBM_BAND, CBM_BAND
    VBM_BAND, CBM_BAND = nelect_b // 2, nelect_b // 2 + 1
    nkpts, nbands = bands_b.shape
    assert nkpts == len(segs) * pts_per_seg, (nkpts, len(segs), pts_per_seg)

    vbm_col = bands_b[:, VBM_BAND - 1]
    cbm_col = bands_b[:, CBM_BAND - 1]
    ivbm = int(np.argmax(vbm_col))
    icbm = int(np.argmin(cbm_col))
    vbm_e = vbm_col[ivbm]
    cbm_e = cbm_col[icbm]
    gap = cbm_e - vbm_e
    direct = ivbm == icbm

    smallest_direct = float(np.min(cbm_col - vbm_col))
    ismallest = int(np.argmin(cbm_col - vbm_col))

    def kpt_label(idx):
        seg_idx = idx // pts_per_seg
        within = idx % pts_per_seg
        lab1, p1, lab2, p2 = segs[seg_idx]
        frac = within / (pts_per_seg - 1)
        kp = tuple(np.array(p1) + frac * (np.array(p2) - np.array(p1)))
        label = None
        if within == 0:
            label = lab1
        elif within == pts_per_seg - 1:
            label = lab2
        return kp, label

    kp_vbm, lab_vbm = kpt_label(ivbm)
    kp_cbm, lab_cbm = kpt_label(icbm)
    kp_sd, lab_sd = kpt_label(ismallest)

    # --- scf mesh cross-check ---
    nelect_s, kpts_s, bands_s = read_eigenval(f"{TASK}/scf/EIGENVAL")
    assert nelect_s == nelect_b
    vbm_mesh = float(np.max(bands_s[:, VBM_BAND - 1]))
    cbm_mesh = float(np.min(bands_s[:, CBM_BAND - 1]))
    mesh_gap = cbm_mesh - vbm_mesh

    # --- plot ---
    b = np.eye(3)  # cubic cell: k-distance in units of 2pi/a
    dists, pieces, ticks = build_path(segs, pts_per_seg, b)
    e0 = vbm_e

    fig, ax = plt.subplots(figsize=(7, 5))
    for piece in pieces:  # each continuous piece separately: no line across a break
        for ib in range(nbands):
            ax.plot(dists[piece], bands_b[piece, ib] - e0, color="steelblue", lw=1.0)

    xt = [t[0] for t in ticks]
    xl = [t[1] for t in ticks]
    assert len(xt) == 7, xl
    for p in xt:
        ax.axvline(p, color="gray", lw=0.5, ls="--")
    ax.set_xticks(xt)
    ax.set_xticklabels(xl)

    ax.axhline(0, color="k", lw=0.6)
    ax.set_ylim(-6, 6)
    pad = 0.02 * (dists.max() - dists.min())
    ax.set_xlim(dists.min() - pad, dists.max() + pad)
    ax.set_ylabel("E - VBM (eV)")
    ax.set_xlabel(r"k-path (units of 2$\pi$/a)")
    # No title: the caption goes in SUMMARY's figures entry (the lab's plot style).

    xv, xc = dists[ivbm], dists[icbm]
    ycb = cbm_e - e0
    ax.scatter([xv], [0.0], color="red", zorder=5, label="VBM (R)")
    ax.scatter([xc], [ycb], color="green", zorder=5, label=r"CBM ($\Gamma$)")
    # indirect gap: arrow from VBM (R) to CBM (Gamma)
    ax.annotate("", xy=(xc, ycb), xytext=(xv, 0.0),
                arrowprops=dict(arrowstyle="->", color="black", lw=1.5), zorder=6)
    ax.text(0.5 * (xv + xc), 0.5 * ycb + 0.25, f"indirect {gap:.4f} eV",
            fontsize=9, ha="center")
    # direct gap at Gamma: vertical bracket between band 16 and band 17 at the same k
    e_vg = bands_b[ismallest, VBM_BAND - 1] - e0
    xg = dists[ismallest]
    bx = xg + 0.06
    ax.plot([xg, bx, bx, xg], [e_vg, e_vg, ycb, ycb], color="darkorange", lw=1.2, zorder=4)
    ax.text(bx + 0.03, 0.5 * (e_vg + ycb) - 1.0, f"direct {smallest_direct:.4f} eV",
            fontsize=9, color="darkorange")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(f"{TASK}/analysis/bands.png")
    fig.savefig(f"{TASK}/analysis/bands.pdf")

    print("ticks:", [(round(p, 4), l) for p, l in ticks])
    print("VBM band", VBM_BAND, "index", ivbm, "kpt", kp_vbm, "label", lab_vbm, "E=", vbm_e)
    print("CBM band", CBM_BAND, "index", icbm, "kpt", kp_cbm, "label", lab_cbm, "E=", cbm_e)
    print("gap = %.4f eV, direct=%s" % (gap, direct))
    print("smallest direct gap = %.4f eV at index %d kpt %s label %s" % (smallest_direct, ismallest, kp_sd, lab_sd))
    print("mesh (scf/EIGENVAL) vbm=%.4f cbm=%.4f mesh_gap=%.4f" % (vbm_mesh, cbm_mesh, mesh_gap))
    print("path_gap <= mesh_gap check:", gap <= mesh_gap)


if __name__ == "__main__":
    main()
