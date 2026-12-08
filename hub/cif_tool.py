#!/usr/bin/env python3
"""Download a structure from the Crystallography Open Database and sanity-check it.

    python3 hub/cif_tool.py <cod-id> <dest-dir> [filename]

Saves the genuine CIF (never a retyped copy) and prints the citation, cell, sites expanded by
symmetry, and the shortest distance for each pair of species. Unusually short bonds usually
mean corrupted coordinates.
"""
import itertools
import math
import os
import re
import sys
import urllib.request  # noqa: F401  (kept for callers that patch it)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cod  # noqa: E402  (the main COD site, or its mirror when it's down)

SAFE_SYMOP = re.compile(r"^[xyzXYZ0-9+\-*/. ]+$")


def number(text):
    return float(re.sub(r"\(.*?\)", "", text))


def field(cif, name):
    m = re.search(r"^{}\s+(.+)$".format(re.escape(name)), cif, re.M)
    return m.group(1).strip().strip("'\"") if m else None


def loop_rows(cif, first_tag):
    """Rows of the loop_ that contains first_tag, as dicts keyed by tag."""
    blocks = re.split(r"^loop_\s*$", cif, flags=re.M)
    for block in blocks:
        lines = [l for l in block.strip().splitlines() if l.strip() and not l.startswith("#")]
        tags = [l.split()[0] for l in lines if l.startswith("_")]
        if first_tag not in tags:
            continue
        data = " ".join(l for l in lines if not l.startswith("_"))
        values = re.findall(r"'[^']*'|\"[^\"]*\"|\S+", data)
        rows = []
        for i in range(0, len(values) - len(tags) + 1, len(tags)):
            rows.append(dict(zip(tags, (v.strip("'\"") for v in values[i:i + len(tags)]))))
        return rows
    return []


def lattice(a, b, c, alpha, beta, gamma):
    al, be, ga = (math.radians(v) for v in (alpha, beta, gamma))
    cx = c * math.cos(be)
    cy = c * (math.cos(al) - math.cos(be) * math.cos(ga)) / math.sin(ga)
    cz = math.sqrt(max(c * c - cx * cx - cy * cy, 0.0))
    return [(a, 0.0, 0.0), (b * math.cos(ga), b * math.sin(ga), 0.0), (cx, cy, cz)]


def main():
    cod_id, dest = sys.argv[1], sys.argv[2]
    if not cod_id.isdigit():
        sys.exit("COD ids are numbers, e.g. 1559964")
    name = sys.argv[3] if len(sys.argv) > 3 else "COD{}.cif".format(cod_id)
    try:
        data, site = cod.fetch("{}.cif".format(cod_id), timeout=30)
    except Exception as exc:
        sys.exit("COD {}: neither the main site nor its mirror answered ({})".format(cod_id, exc))
    cif = data.decode("utf-8", "replace")
    if "_cell_length_a" not in cif:
        sys.exit("COD {} did not return a CIF".format(cod_id))
    if cod.mirror_note(site):
        print(cod.mirror_note(site))
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, name), "w") as f:
        f.write(cif)

    cell = [number(field(cif, "_cell_length_" + k)) for k in "abc"] + \
           [number(field(cif, "_cell_angle_" + k) or "90") for k in ("alpha", "beta", "gamma")]
    ops = [r.get("_symmetry_equiv_pos_as_xyz") or r.get("_space_group_symop_operation_xyz")
           for r in (loop_rows(cif, "_symmetry_equiv_pos_as_xyz") or
                     loop_rows(cif, "_space_group_symop_operation_xyz"))]
    ops = [o for o in ops if o and SAFE_SYMOP.match(o.replace(",", ""))]
    no_ops = not ops
    ops = ops or ["x,y,z"]
    sites = []
    for row in loop_rows(cif, "_atom_site_label"):
        if "_atom_site_fract_x" not in row:
            continue
        element = re.match(r"[A-Z][a-z]?", row.get("_atom_site_type_symbol") or row["_atom_site_label"]).group()
        xyz = [number(row["_atom_site_fract_" + k]) for k in "xyz"]
        for op in ops:
            env = {"x": xyz[0], "y": xyz[1], "z": xyz[2], "__builtins__": {}}
            pos = [eval(part.lower(), env) % 1.0 for part in op.split(",")]  # symop chars checked above
            if not any(e == element and all(min(abs(p - q), 1 - abs(p - q)) < 1e-3 for p, q in zip(pos, s))
                       for e, s in sites):
                sites.append((element, pos))

    print("Saved {} ({} bytes) from {}/{}.cif".format(os.path.join(dest, name), len(cif), site, cod_id))
    print("Source: {} — {} {} ({}), {}".format(
        field(cif, "_journal_name_full"), field(cif, "_journal_volume"),
        field(cif, "_journal_page_first"), field(cif, "_journal_year"),
        "doi " + (field(cif, "_journal_paper_doi") or "none")))
    print("Temperature: {} K".format(field(cif, "_cell_measurement_temperature") or
                                     field(cif, "_diffrn_ambient_temperature") or "not stated"))
    print("Space group: {}   cell: a={} b={} c={} Å, α={} β={} γ={}°".format(
        field(cif, "_symmetry_space_group_name_H-M") or field(cif, "_space_group_name_H-M_alt"), *cell))
    if no_ops:
        print("NOTE: this CIF lists no symmetry operations (only the space-group symbol), so the "
              "sites below are the asymmetric unit, not the full cell. The researcher must expand "
              "them by the space group ({}) when building the POSCAR.".format(
                  field(cif, "_symmetry_space_group_name_H-M")))
    print("Sites {} ({} atoms):".format("listed" if no_ops else "in the cell", len(sites)))
    for element, pos in sites:
        print("  {:2} {:8.5f} {:8.5f} {:8.5f}".format(element, *pos))

    vec = lattice(*cell)
    shortest = {}
    for (e1, p1), (e2, p2) in itertools.combinations_with_replacement(sites, 2):
        for shift in itertools.product((-1, 0, 1), repeat=3):
            d = [p2[i] + shift[i] - p1[i] for i in range(3)]
            cart = [sum(d[i] * vec[i][j] for i in range(3)) for j in range(3)]
            dist = math.sqrt(sum(v * v for v in cart))
            if dist > 1e-3:
                pair = "-".join(sorted((e1, e2)))
                shortest[pair] = min(shortest.get(pair, 99.0), dist)
    print("Shortest distances (Å): " + ", ".join(
        "{} {:.3f}".format(k, v) for k, v in sorted(shortest.items(), key=lambda kv: kv[1])))
    if any(v < 1.2 for v in shortest.values()):
        print("WARNING: a distance below 1.2 Å. The coordinates are probably corrupted; don't use this entry.")


if __name__ == "__main__":
    main()
