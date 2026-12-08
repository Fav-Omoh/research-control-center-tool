"""Synthetic perovskite (ABO3) cell for ui/structure-test.html: a spin density (Ti d_z2-like lobes, negative O halo) and a
bonding difference (bond charge minus slightly larger O spheres). No real CHGCAR with ISPIN 2 survives on the clusters.
Rebuild (in a scratch folder, never ui/): python3 make_fixture.py, then
  rcc-structure src/iface/CHGCAR -o abo3.vasp --density --minus src/part/CHGCAR --max-points 8000
abo3.moments.json is a hand-written noncollinear example (Ti and one O)."""
import math
a = 4.0; N = 40
atoms = [("Ba", (0, 0, 0)), ("Ti", (.5, .5, .52)), ("O", (.5, .5, 0)), ("O", (.5, 0, .5)), ("O", (0, .5, .5))]
V = a ** 3
def d(p, q):
    v = [((x - y + .5) % 1 - .5) * a for x, y in zip(p, q)]
    return v, math.sqrt(sum(t * t for t in v))
def total(p, bond=True):
    s = 0
    for el, q in atoms:
        v, r = d(p, q)
        s += {"Ba": 5, "Ti": 8, "O": 4 if bond else 4.25}[el] * math.exp(-r * r / {"Ba": .9, "Ti": .5, "O": .35}[el])
        if bond and el == "O":                         # charge piled up along Ti-O bonds
            ti = atoms[1][1]
            mid = [(x + y) / 2 for x, y in zip(q, ti)]
            v2, r2 = d(p, mid)
            if r2 < 1.4: s += 0.6 * math.exp(-r2 * r2 / 0.08)
    return s
def spin(p):
    v, r = d(p, atoms[1][1])
    z = v[2]
    lobe = (3 * z * z - r * r) / (r * r + 1e-9) if r > 1e-6 else 2
    s = 0.9 * math.exp(-r * r / 0.35) * lobe
    for el, q in atoms[2:]:
        v, r = d(p, q)
        s -= 0.15 * math.exp(-r * r / 0.3)
    return s
def write(path, fns):
    out = open(path, "w")
    out.write("ABO3 synthetic\n 1.0\n {0:.6f} 0 0\n 0 {0:.6f} 0\n 0 0 {0:.6f}\n Ba Ti O\n 1 1 3\nDirect\n".format(a))
    for _, q in atoms: out.write(" %.6f %.6f %.6f\n" % q)
    for b, fn in enumerate(fns):
        if b: out.write("  0.000  1.000  0.000  0.000  0.000\n")
        out.write("\n %d %d %d\n" % (N, N, N))
        vals = [fn((i / N, j / N, k / N)) * V for k in range(N) for j in range(N) for i in range(N)]
        for m in range(0, len(vals), 5): out.write(" " + " ".join("%17.11E" % x for x in vals[m:m + 5]) + "\n")
        out.write("augmentation occupancies   1  4\n  0.1E+00  0.2E+00  0.3E+00  0.4E+00\n")
write("src/iface/CHGCAR", [total, spin])
write("src/part/CHGCAR", [lambda p: total(p, bond=False)])
