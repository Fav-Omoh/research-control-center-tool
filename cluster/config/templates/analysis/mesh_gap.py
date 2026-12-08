#!/usr/bin/env python3
"""Lab template (config/templates/analysis/mesh_gap.py): mesh gap cross-check from scf/EIGENVAL.

Same band-index convention as gap.py (ISPIN 1): VBM = max(band NELECT/2), CBM = min(the next band). A mesh gap is
an upper bound on the fundamental gap when the mesh misses the band-edge k-points (an even MP mesh never samples
Gamma or R in a cubic cell).
"""
import numpy as np

EIGENVAL = "scf/EIGENVAL"

with open(EIGENVAL) as f:
    lines = f.readlines()

nelect, nkpts, nbands = (int(x) for x in lines[5].split())
nocc = nelect // 2                     # ISPIN 1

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

vb = bands[:, nocc - 1]
cb = bands[:, nocc]

ik_vbm = int(np.argmax(vb))
ik_cbm = int(np.argmin(cb))
vbm = vb[ik_vbm]
cbm = cb[ik_cbm]
gap = cbm - vbm
is_direct = ik_vbm == ik_cbm

direct_gap_per_k = cb - vb
ik_direct = int(np.argmin(direct_gap_per_k))
direct_gap_at_min = direct_gap_per_k[ik_direct]

print(f"NELECT={nelect} NKPTS={nkpts} NBANDS={nbands}")
print(f"Mesh VBM = {vbm:.4f} eV at kpt {kpts[ik_vbm]}")
print(f"Mesh CBM = {cbm:.4f} eV at kpt {kpts[ik_cbm]}")
print(f"Mesh gap = {gap:.4f} eV, {'DIRECT' if is_direct else 'INDIRECT'} (upper bound if the mesh misses the band edges)")
print(f"Mesh smallest direct gap = {direct_gap_at_min:.4f} eV at kpt {kpts[ik_direct]}")
