#!/usr/bin/env python3
"""The lab's systems: one page each in hub/lab/systems/<slug>.md, kept by the lab master.

    python3 hub/systems.py list          one line per system (slug, status, code, title), for the lab master
    python3 hub/systems.py task-gate     a task.json on stdin: why its jobs would run outside the standards

A system is a set of calculations whose energies get combined, run with one method (see
hub/lab/STANDARDS.md). Its page starts with a title and "- Status:" and "- Projects:" lines;
status is untested, partial or converged. Its code is the "- Code:" line (vasp or qe), else the first
word of "- Method:" (VASP, or Quantum ESPRESSO / QE). Tasks on a system that isn't converged are refused
at creation (push_task.py) unless they are its convergence task or the user overrides them; a task whose
"code" isn't one the lab runs, or isn't its system's, is refused with no override.

A page that says converged still counts as partial while any Parameters row's status says
untested or testing, or any Target quantities row isn't "approved": adding a structure type or a
target quantity (as untested rows) blocks new tasks until that part is tested.
"""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(HERE, "hub", "lab", "systems")
STATUSES = ("untested", "partial", "converged")
# The codes the lab runs, and the programs a task.json may list under "programs". "script" is any program: the station
# counts its job finished when job.sh writes its done marker. VASP and Quantum ESPRESSO are the DFT pack, checked by
# their outputs (cluster/station/vasp_check.py).
CODES = {"script": "Script (any program)", "vasp": "VASP", "qe": "Quantum ESPRESSO"}
PROGRAMS = {
    "script": None,                                   # any executable

    "vasp": ("vasp_std", "vasp_gam", "vasp_ncl"),
    "qe": ("pw.x", "ph.x", "q2r.x", "matdyn.x", "dynmat.x", "hp.x", "neb.x", "projwfc.x", "dos.x", "bands.x", "pp.x",
           "pw2wannier90.x", "wannier90.x", "postw90.x", "epw.x", "turbo_lanczos.x", "turbo_davidson.x", "turbo_eels.x",
           "turbo_spectrum.x", "turbo_magnon.x", "xspectra.x", "gipaw.x", "cp.x", "pwcond.x", "average.x", "ppacf.x",
           "plotband.x", "sumpdos.x", "fermi_velocity.x", "fermi_proj.x", "open_grid.x", "ev.x", "d3hess.x", "pw2bgw.x",
           "pw2critic.x", "kcw.x", "dvscf_q2r.x", "postahc.x", "bands_unfold.x", "projwfc_box.x", "fqha.x", "lambda.x",
           "alpha2f.x", "ZG.x"),
}


def code_of(text):
    """script, vasp or qe from a system page's "- Code:" line, else from the first word of its "- Method:" line."""
    m = re.search(r"^- Code:\s*(\S+)", text, re.M)
    if m:
        return m.group(1).strip(".,;").lower()
    method = (re.search(r"^- Method:\s*(.+)$", text, re.M) or [None, ""])[1]
    if re.match(r"VASP\b", method):
        return "vasp"
    if re.match(r"(Quantum ESPRESSO|QE)\b", method, re.I):
        return "qe"
    return None


def code_problem(meta, system=None):
    """Why a task's code can't run (unknown, not its system's, a program the code doesn't have), or None."""
    code = meta.get("code")
    if code is None:
        return None
    if code not in CODES:
        return 'unknown code {!r} in task.json (the lab runs: {})'.format(code, ", ".join(sorted(CODES)))
    if system and system.get("code") and system["code"] != code:
        return "task.json says code {} but system {} is {} ({}); use a {} system or change the code".format(
            code, system["slug"], system["code"], CODES.get(system["code"], system["code"]), code)
    progs = meta.get("programs") or []
    if not isinstance(progs, list):
        return '"programs" must be a list of executables, e.g. ["pw.x", "ph.x"]'
    bad = [p for p in progs if PROGRAMS[code] is not None and p not in PROGRAMS[code]]
    if bad:
        return "{} isn't a {} program here (known: {})".format(", ".join(map(str, bad)), CODES[code], ", ".join(PROGRAMS[code][:12]) + ", ...")
    return None


def rows(text, heading):
    """The body rows of the first table under '## <heading>', as lists of cells."""
    part = re.split(r"^## {}\s*$".format(re.escape(heading)), text, maxsplit=1, flags=re.M)
    if len(part) < 2:
        return []
    out = []
    for line in re.split(r"^## ", part[1], maxsplit=1, flags=re.M)[0].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        if cells and not all(set(c) <= set(":- ") for c in cells):
            out.append(cells)
    return out[1:]                                          # drop the header row


def open_rows(text):
    """What keeps a page from counting as converged: untested parameters, unapproved targets."""
    params = [r[0] for r in rows(text, "Parameters") if len(r) > 2 and re.search(r"untested|testing", r[2], re.I)]
    targets = [r[0] for r in rows(text, "Target quantities") if len(r) > 2 and not r[2].lower().startswith("approved")]
    return params + ["target: " + t for t in targets]


def load():
    """slug -> {title, status, projects, open, path} for every system page."""
    out = {}
    for path in sorted(glob.glob(os.path.join(DIR, "*.md"))):
        slug, text = os.path.basename(path)[:-3], open(path, errors="replace").read()
        field = lambda name: (re.search(r"^- {}:\s*(.+)$".format(name), text, re.M) or [None, ""])[1].strip()
        title = (re.search(r"^# (.+)$", text, re.M) or [None, slug])[1].strip()
        status = field("Status").split()[0].lower() if field("Status") else "untested"
        status = status if status in STATUSES else "untested"
        pending = open_rows(text)
        if status == "converged" and pending:
            status = "partial"                              # the page says converged, but something new is untested
        out[slug] = {"slug": slug, "title": title.split(": ", 1)[-1], "status": status, "open": pending,
                     "projects": [p.strip() for p in re.split(r"[,;]", field("Projects")) if p.strip()], "path": path,
                     "code": code_of(text)}
    return out


def gate(meta):
    """(why a draft can't be created yet, whether the user can override that), or (None, False).
    Convergence tasks always pass; a missing or unknown system can't be overridden."""
    slug = meta.get("system")
    if not slug:
        return 'task.json names no "system" (a page in hub/lab/systems/)', False
    system = load().get(slug)
    if not system:
        return "no system page hub/lab/systems/{}.md".format(slug), False
    problem = code_problem(meta, system)
    if problem:
        return problem, False
    if meta.get("kind") == "convergence" or system["status"] == "converged":
        return None, False
    return "system {} is {}: run its convergence task first{}".format(
        slug, system["status"], " ({})".format("; ".join(system["open"][:4])) if system["open"] else ""), True


def task_gate(meta):
    """For an existing task (an approval, a running job): why it runs outside the standards, or None.
    The user's recorded override (untested_system_ok) clears it, and every case can be overridden,
    since tasks created before systems existed name none."""
    if meta.get("untested_system_ok"):
        return None
    return gate(meta)[0]


def main():
    if sys.argv[1:] == ["task-gate"]:
        import json
        print(task_gate(json.load(sys.stdin)) or "")
    elif sys.argv[1:] == ["list"]:
        systems = load()
        for s in systems.values():
            print("- {} ({}, {}): {}. Projects: {}. Page: hub/lab/systems/{}.md{}".format(
                s["slug"], s["status"], s["code"] or "code?", s["title"], ", ".join(s["projects"]) or "none", s["slug"],
                ". Not yet converged: " + "; ".join(s["open"]) if s["open"] else ""))
        if not systems:
            print("(no systems yet)")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
