#!/usr/bin/env python3
"""Lab template (config/templates/analysis/gap.py): exact gap from a VASP line-mode bands run (bands/EIGENVAL).
Run it from the task directory: `rcc-py analysis/gap.py`.

ISPIN 1: NELECT/2 occupied bands. VBM = max of band NELECT/2, CBM = min of the next band, taken over the
line-mode k-path.
Also parses the k-point path segments/labels from bands/KPOINTS to locate
the VBM/CBM on the path, and reports the smallest direct (same-k) gap.
"""
import numpy as np

EIGENVAL = "bands/EIGENVAL"
KPOINTS = "bands/KPOINTS"

# --- parse KPOINTS line-mode segments to build labels along the line-mode path ---
with open(KPOINTS) as f:
    klines = [l.rstrip("\n") for l in f.readlines()]
npts_per_seg = int(klines[1].split()[0])
seg_lines = [l for l in klines[4:] if l.strip() != ""]
segments = []
for i in range(0, len(seg_lines), 2):
    a = seg_lines[i].split("!")
    b = seg_lines[i + 1].split("!")
    label_a = a[1].strip() if len(a) > 1 else "?"
    label_b = b[1].strip() if len(b) > 1 else "?"
    ka = tuple(float(x) for x in a[0].split())
    kb = tuple(float(x) for x in b[0].split())
    segments.append((label_a, ka, label_b, kb))

label_fix = {"Gamma": "Γ"}

path_labels = []  # (path_index, label) at segment boundaries
for iseg, (la, ka, lb, kb) in enumerate(segments):
    start_idx = iseg * npts_per_seg
    end_idx = start_idx + npts_per_seg - 1
    path_labels.append((start_idx, label_fix.get(la, la)))
    path_labels.append((end_idx, label_fix.get(lb, lb)))

# --- parse EIGENVAL ---
with open(EIGENVAL) as f:
    lines = f.readlines()

nelect, nkpts, nbands = (int(x) for x in lines[5].split())
nocc = nelect // 2                     # ISPIN 1
assert nbands > nocc, "NBANDS must exceed NELECT/2 to see the conduction band"

kpts = []
bands = np.zeros((nkpts, nbands))
pos = 7
for ik in range(nkpts):
    kline = lines[pos].split()
    kpts.append(tuple(float(x) for x in kline[:3]))
    pos += 1
    for ib in range(nbands):
        parts = lines[pos].split()
        bands[ik, ib] = float(parts[1])
        pos += 1
    pos += 1
kpts = np.array(kpts)

vb = bands[:, nocc - 1]  # highest occupied
cb = bands[:, nocc]      # lowest unoccupied

ik_vbm = int(np.argmax(vb))
ik_cbm = int(np.argmin(cb))
vbm = vb[ik_vbm]
cbm = cb[ik_cbm]
gap = cbm - vbm
is_direct = ik_vbm == ik_cbm

direct_gap_per_k = cb - vb
ik_direct = int(np.argmin(direct_gap_per_k))
direct_gap_at_min = direct_gap_per_k[ik_direct]


def nearest_label(idx):
    dists = [(abs(idx - i), lab, i) for i, lab in path_labels]
    dists.sort()
    d, lab, i = dists[0]
    if d == 0:
        return lab
    return f"near {lab} (path idx {idx}, {d} steps away)"


print(f"NELECT={nelect} NKPTS={nkpts} NBANDS={nbands}")
print(f"path segments (labels): {[(a, b) for a, _, b, _ in segments]}")
print(f"VBM (vb) = {vbm:.4f} eV at path idx {ik_vbm} kpt={kpts[ik_vbm]} label={nearest_label(ik_vbm)}")
print(f"CBM (cb) = {cbm:.4f} eV at path idx {ik_cbm} kpt={kpts[ik_cbm]} label={nearest_label(ik_cbm)}")
print(f"Path fundamental gap = {gap:.4f} eV, {'DIRECT' if is_direct else 'INDIRECT'}")
print(
    f"Smallest direct (same-k) gap on path = {direct_gap_at_min:.4f} eV "
    f"at path idx {ik_direct} kpt={kpts[ik_direct]} label={nearest_label(ik_direct)}"
)

np.savez(
    "analysis/gap_data.npz",
    kpts=kpts,
    bands=bands,
    vbm=vbm,
    cbm=cbm,
    ik_vbm=ik_vbm,
    ik_cbm=ik_cbm,
    npts_per_seg=npts_per_seg,
    path_labels=np.array(path_labels, dtype=object),
)
