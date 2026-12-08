#!/usr/bin/env python3
"""Task names (2026-12-03): <CODE><NNN>-<slug>. CODE is the project's code (2 to 5 capital letters, suggested by
the lab master, editable by the user, e.g. BTO001-dopant-site-energies), or LAB for work that belongs to no project
(convergence, validation, scaling). Numbers count per code. Older names (T012-...) are still understood.

  python3 hub/taskid.py next <CODE> [<known names> ...]   the next id for a code, e.g. BTO003
"""
import re
import sys

ID = r"(?:[A-Z]{2,5}\d{3}|T\d{3}[a-z]?)"           # BTO001, LAB012; T041 / T000b from before 2026-12-03
TASK_ID = re.compile(r"\b" + ID + r"\b")
FULL = re.compile(r"^" + ID + r"-[a-z0-9][a-z0-9-]*$")
CODE = re.compile(r"^[A-Z]{2,5}$")
LAB = "LAB"                                         # work with no project


def short(name):
    """'BTO001-dopant-site-energies' -> 'BTO001' (what the office and the notebooks show)."""
    return str(name or "").split("-")[0]


def check_code(code):
    code = str(code or "").strip().upper()
    if not CODE.match(code):
        raise ValueError("a project code is 2 to 5 capital letters, like BTO (got {!r})".format(code))
    if code == LAB:
        raise ValueError("LAB is kept for work with no project")
    return code


def next_id(code, known):
    """The next number for a code, given every name already used (ledger, cluster folders, results)."""
    pat = re.compile(r"^{}(\d{{3}})(?:-|$)".format(re.escape(code)))
    numbers = [int(m.group(1)) for m in (pat.match(str(k)) for k in known) if m]
    return "{}{:03d}".format(code, max(numbers + [0]) + 1)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "next":
        print(next_id(sys.argv[2], sys.argv[3:]))
    else:
        sys.exit(__doc__.strip())
