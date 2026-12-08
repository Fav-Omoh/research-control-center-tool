"""Lab template (config/templates/analysis/lattice_match.py): coincidence-lattice search for a strained 2D film on an
unstrained substrate surface. Set the film and substrate below; the example values are a hexagonal oxide monolayer
(a = 3.281 Å, 3 atoms per cell) on Si(111) and Si(001) (1x1 spacing 3.8669 Å, 8 layers of 1 atom per 1x1 cell).
Atoms = FILM_ATOMS*detZ + SUB_ATOMS*detS. Criterion: max |principal strain| of the film <= TOL (which bounds every
Cartesian component in any frame). Writes matches.md next to this script."""
import numpy as np, itertools, math, os
AZ, AS = 3.281, 5.4686/np.sqrt(2)     # film and substrate 1x1 lattice constants (Å): set for your system
FILM_ATOMS, SUB_ATOMS = 3, 8          # atoms per film 1x1 cell, and per substrate 1x1 column in the slab
TOL, NMAX = 0.03, 120                 # strain limit, largest cell (atoms)
REF = None                            # optionally (face, detS, detZ) of a cell to mark REF in the table
hexv = lambda a: np.array([[a, 0], [a/2, a*np.sqrt(3)/2]])
sqv = lambda a: np.array([[a, 0], [0, a]])
surf = {'Si(111)': (hexv(AS), 60.0), 'Si(001)': (sqv(AS), 90.0)}
LZ = hexv(AZ)

def hnfs(n):
    for a in range(1, n+1):
        if n % a == 0:
            d = n//a
            for b in range(d):
                yield np.array([[a, b], [0, d]])

def bases(H, L, lmax):
    """all positively oriented bases of sublattice H (rows, unit-lattice coeffs) built from short vectors"""
    vecs = []
    for i in range(-14, 15):
        for j in range(-14, 15):
            c = i*H[0] + j*H[1]
            v = c @ L
            if 1e-9 < np.linalg.norm(v) <= lmax:
                vecs.append((c, v))
    target = abs(np.linalg.det(H))*abs(np.linalg.det(L))
    out = []
    for (c1, v1), (c2, v2) in itertools.product(vecs, vecs):
        if abs(v1[0]*v2[1]-v1[1]*v2[0] - target) < 1e-6:
            out.append((np.array([c1, c2]), np.array([v1, v2])))
    return out

def strain(Sv, Zv):
    F = np.linalg.solve(Zv, Sv).T      # column vectors: S = F Z
    w, V = np.linalg.eigh(F.T @ F)
    U = V @ np.diag(np.sqrt(w)) @ V.T
    R = F @ np.linalg.inv(U)
    return U - np.eye(2), R

rows = []
for name, (LS, per) in surf.items():
    aS = abs(np.linalg.det(LS)); aZ = abs(np.linalg.det(LZ))
    seen = set()
    for dS in range(1, 15):
        for dZ in range(1, (NMAX-SUB_ATOMS*dS)//FILM_ATOMS+1):
            if abs(dS*aS/(dZ*aZ) - 1) > 0.075: continue   # area ratio must allow <=3 % strains
            Sb = [(HS, b) for HS in hnfs(dS) for b in bases(HS, LS, 2.0*np.sqrt(dS*aS))]
            Zb = [(HZ, b) for HZ in hnfs(dZ) for b in bases(HZ, LZ, 2.0*np.sqrt(dZ*aZ))]
            for HS, (Nc, Sv) in Sb:
                for HZ, (Mc, Zv) in Zb:
                    e, R = strain(Sv, Zv)
                    pe = np.sort(np.linalg.eigvalsh(e))
                    if np.abs(pe).max() > TOL: continue
                    eS = R @ e @ R.T   # film strain tensor in the substrate frame
                    v = R @ np.array([1.0, 0.0])
                    th = math.degrees(math.atan2(v[1], v[0]))
                    t = th % per
                    thm = min(t, per-t)
                    key = (dS, dZ, round(pe[0], 4), round(pe[1], 4), round(thm, 1))
                    if key in seen: continue
                    seen.add(key)
                    rows.append(dict(face=name, natoms=FILM_ATOMS*dZ+SUB_ATOMS*dS, dS=dS, dZ=dZ, N=Nc.astype(int).tolist(), M=Mc.astype(int).tolist(),
                        theta=th, exx=eS[0, 0], eyy=eS[1, 1], exy=eS[0, 1], p1=pe[0], p2=pe[1],
                        area=abs(np.linalg.det(Sv)), maxs=np.abs(pe).max()))
rows.sort(key=lambda r: (r['natoms'], r['face'], r['maxs']))
out = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(out, 'matches.md'), 'w') as f:
    f.write("Strain = film strain tensor in the substrate frame (x along substrate a1); theta = film a1 direction vs substrate a1 (deg). Matrices: rows are supercell vectors in units of the 1x1 vectors. Substrate unstrained. Sorted by atom count. REF = the requested reference row.\n\n")
    f.write("| # | face | atoms | detS / detZ | area (A^2) | N (substrate) | M (film) | theta | exx % | eyy % | exy % | principal % |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n")
    for i, r in enumerate(rows, 1):
        ref = REF is not None and (r['face'], r['dS'], r['dZ']) == tuple(REF)
        f.write("| %d%s | %s | %d | %d / %d | %.2f | %s | %s | %.1f | %+.2f | %+.2f | %+.2f | %+.2f, %+.2f |\n" % (
            i, ' REF' if ref else '', r['face'], r['natoms'], r['dS'], r['dZ'], r['area'], r['N'], r['M'], r['theta'],
            100*r['exx'], 100*r['eyy'], 100*r['exy'], 100*r['p1'], 100*r['p2']))
print(len(rows), "matches;", ", ".join("{} on {}".format(sum(r['face'] == k for r in rows), k) for k in surf))
if REF is not None:
    print("ref:", [(r['natoms'], round(r['p1'], 4), round(r['p2'], 4), round(r['theta'], 1)) for r in rows if (r['face'], r['dS'], r['dZ']) == tuple(REF)])
