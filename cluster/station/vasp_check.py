"""Plain-code convergence check for a finished VASP or Quantum ESPRESSO job (no model involved).

A job that ends without error is not the same as a converged calculation (CLAUDE.md): the user's
job.sh ends with `rm RUNNING`, so Slurm reports COMPLETED even when VASP crashed. This reads
OUTCAR/OSZICAR/INCAR (VASP) or <name>.in/<name>.out pairs (QE; <seed>.win/<seed>.wout for wannier90)
and the Slurm output to decide. Each QE program has its own rule (judge_qe): pw.x SCF, EXX, nscf and
relaxation markers, ph.x linear-response convergence and every q-point, hp.x, neb.x path convergence,
wannier90 disentanglement and spread convergence, and JOB DONE (EPW: its closing citation block) for all.
A run that rcc-stop-before stopped before the time limit (its rcc-stop.txt; QE's "Maximum CPU time exceeded" or
"Program stopped by user request") is a clean stop: unconverged but intact, continued from CONTCAR or the restart data.
    python3 vasp_check.py <calc dir>...   print the check of each folder (rcc-context uses it)
Python 3.6 compatible, stdlib only.
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qe_io  # noqa: E402

OUTCAR_ERRORS = ("ZBRENT", "EDDDAV", "BRMIX", "VERY BAD NEWS", "internal error",
                 "Error EDDRMM", "Sub-Space-Matrix is not hermitian", "LAPACK: Routine")
SLURM_ERRORS = re.compile(r"error|killed|oom|cancelled|due to time limit|segmentation fault|"
                          r"bad termination|license", re.I)


def read_incar(path):
    tags = {}
    if not os.path.isfile(path):
        return tags
    with open(path, errors="replace") as f:
        for line in f:
            line = re.split(r"[#!]", line, 1)[0]
            for part in line.split(";"):
                if "=" in part:
                    key, value = part.split("=", 1)
                    tags[key.strip().upper()] = value.strip()
    return tags


def as_int(value, default):
    try:
        return int(float(str(value).split()[0]))
    except (ValueError, IndexError):
        return default


def scan_outcar(path):
    out = {"finished": False, "ediff_reached": 0, "ionic_reached": False, "energy_eV": None,
           "pressure_kB": None, "efermi_eV": None, "errors": []}
    if not os.path.isfile(path):
        return None
    with open(path, errors="replace") as f:
        for line in f:
            if "General timing and accounting" in line:
                out["finished"] = True
            elif "aborting loop because EDIFF is reached" in line:
                out["ediff_reached"] += 1
            elif "reached required accuracy" in line:
                out["ionic_reached"] = True
            elif "free  energy   TOTEN" in line:
                out["energy_eV"] = float(line.split("=")[1].split()[0])
            elif "external pressure" in line:
                out["pressure_kB"] = float(line.split("=")[1].split()[0])
            elif line.lstrip().startswith("E-fermi"):
                out["efermi_eV"] = float(line.split(":")[1].split()[0])
            elif any(e in line for e in OUTCAR_ERRORS):
                text = line.strip()[:160]
                if text not in out["errors"] and len(out["errors"]) < 5:
                    out["errors"].append(text)
    return out


def stop_record(calc_dir, jobs=(), ended=None):
    """rcc-stop-before's record in a calculation folder (rcc-stop.txt, copied back by rcc-stage out): {"job", "lstop",
    "labort", "before"} (epoch seconds; "before" = seconds left at LSTOP) when it asked the code here to stop before the time
    limit. None when there is none, when it names none of jobs, or when the output (ended = its mtime) wasn't written
    between that request and the limit: the code had already ended, or a later run wrote it."""
    path = os.path.join(calc_dir, "rcc-stop.txt")
    if not os.path.isfile(path):
        return None
    text = open(path, errors="replace").read()
    who = re.search(r"job (\d+)(?: \(array (\d+)_)?", text)
    soft = re.search(r"LSTOP at [^(\n]*\((\d+)\), (\d+) s before the limit", text)
    hard = re.search(r"LABORT at [^(\n]*\((\d+)\)", text)
    if not who or not soft:
        return None
    if jobs and not {who.group(1), who.group(2)} & {str(j) for j in jobs}:
        return None
    lstop, before = int(soft.group(1)), int(soft.group(2))
    if ended is not None and not lstop - 120 <= ended <= lstop + before + 600:
        return None
    return {"job": who.group(1), "lstop": lstop, "labort": int(hard.group(1)) if hard else None, "before": before}


def electronic_steps(path):
    """Electronic step count for each ionic step in OSZICAR."""
    counts, current = [], 0
    if not os.path.isfile(path):
        return counts
    with open(path, errors="replace") as f:
        for line in f:
            if re.match(r"^(DAV|RMM|CG |CGA|EDD|DMP|SDA):", line):
                current = as_int(line.split(":")[1], current)
            elif " F= " in line:
                counts.append(current)
                current = 0
    if current:
        counts.append(current)
    return counts


def scan_slurm(task_dir, job_id):
    """Error lines from slurm-<id>.out, or from slurm-<id>_<n>.out for each array element,
    in the task dir or a subfolder the job was submitted from."""
    paths = []
    for where in ("", "*"):
        for name in ("slurm-{}.out", "slurm-{}_*.out"):
            paths += sorted(glob.glob(os.path.join(task_dir, where, name.format(job_id))))
    hits = []
    for path in paths:
        label = "" if len(paths) == 1 else os.path.relpath(path, task_dir) + ": "
        with open(path, errors="replace") as f:
            for line in f:
                if SLURM_ERRORS.search(line) and len(hits) < 5:
                    hits.append(label + line.strip()[:160])
    return hits


def qe_inputs(calc_dir):
    """QE inputs in a folder: (file, program, calculation) for each *.in that a QE program reads (a Fortran
    namelist, or a neb.x path input) and each wannier90 *.win. program is qe_io's name ("pw", "ph", "hp",
    "projwfc", "wannier90", ...); calculation is pw.x's (scf, relax, ...) or the program's own."""
    found = []
    for name in sorted(os.listdir(calc_dir)):
        path = os.path.join(calc_dir, name)
        if not (name.endswith((".in", ".win")) and os.path.isfile(path)):
            continue
        kind = qe_io.program_of(path)
        if kind:
            found.append((name, kind[0], kind[1]))
    return found


def is_calc_dir(path):
    return os.path.isfile(os.path.join(path, "INCAR")) or bool(qe_inputs(path))


def listed_dirs(task_dir):
    """Folders the job.sh here names in bash arrays (DIRS=(c16_k1 c24_k3 ...), or one per case branch),
    when every word of such an array is a subfolder. None when it names none: then every folder counts."""
    script = os.path.join(task_dir, "job.sh")
    if not os.path.isfile(script):
        return None
    named = []
    for body in re.findall(r"^[ \t]*(?:\d+\)\s*)?\w+=\(([^)]*)\)", open(script, errors="replace").read(), re.M):
        words = [w.strip("'\"").rstrip("/") for w in body.split()]
        if words and all(re.match(r"^[\w.+-]+$", w) and os.path.isdir(os.path.join(task_dir, w)) for w in words):
            named += [w for w in words if w not in named]
    return named or None


NEST_DEPTH = 3          # task/<run>/<cell>/ is 2; deeper trees are rare, and each level costs a listdir


def nested_calc_dirs(path, depth):
    """path if it holds a calculation, else the calculation folders below it (a batch kept at <run>/<cell>/),
    down to depth more levels. A calculation folder's own subfolders aren't searched."""
    if is_calc_dir(path):
        return [path]
    if depth <= 0:
        return []
    return [c for d in sorted(os.listdir(path)) if os.path.isdir(os.path.join(path, d)) and not d.startswith(".")
            for c in nested_calc_dirs(os.path.join(path, d), depth - 1)]


def calc_dirs(task_dir):
    """The task dir itself if it holds a calculation, plus subfolders that do (scf/, bands/...), or the calculation
    folders nested inside a subfolder that doesn't (run1/c16/...). When job.sh lists its folders in a bash array, only
    those: a stray folder it never runs isn't a failure."""
    listed = listed_dirs(task_dir)
    subs = sorted(d for d in (listed or os.listdir(task_dir))
                  if os.path.isdir(os.path.join(task_dir, d)) and not d.startswith((".", "analysis", "triage")))
    dirs = [c for d in subs for c in nested_calc_dirs(os.path.join(task_dir, d), NEST_DEPTH - 1)]
    if is_calc_dir(task_dir) or not dirs:
        dirs.insert(0, task_dir)
    return dirs


QE_ERRORS = ("convergence NOT achieved", "S matrix not positive definite", "too many bands are not converged",
             "problems computing cholesky", "The maximum number of steps has been reached", "bfgs failed",
             "No convergence has been achieved", "Convergence has not been reached", "Not all q points were considered",
             "Maximum CPU time exceeded", "Program stopped by user request", "history already reset at previous step: stopping",
             "Maximum number of disentanglement iterations reached", "reached the maximum number of")
# Markers of a real QE failure, as opposed to what a clean stop (max_seconds, <prefix>.EXIT) leaves unfinished.
QE_REAL = ("bfgs failed", "The maximum number of steps has been reached", "Convergence has not been reached",
           "Maximum number of disentanglement iterations reached", "reached the maximum number of")
RY_EV = 13.605693123
DONE = {"wannier90": "All done: wannier90 exiting", "postw90": "All done: postw90 exiting"}


def qe_output(calc_dir, name, prog):
    """The output a QE input is paired with: <name>.out, or <seed>.wout for wannier90's <seed>.win."""
    return name[:-4] + ".wout" if prog == "wannier90" else name[:-3] + ".out"


def scan_qe_out(path):
    """Markers in one QE output, in one pass: whether it finished, error lines (with the message after
    "Error in routine"), and what the per-program rules below need."""
    m = {"done": False, "errors": [], "scf_ok": 0, "scf_bad": 0, "exx_ok": False, "exx": False, "nscf_ok": False,
         "relax_ok": False, "final_scf": False, "p_after_final": None, "energy": None, "pressure": None,
         "efermi": None, "homo_lumo": None, "magnetization": None, "ph_ok": 0, "ph_bad": 0, "ph_diag": 0, "ph_nq": None,
         "eps": [], "zeu": False, "freq_min": None, "freq_min_q": None, "neb_ok": False, "ea": [], "w90_ok": False,
         "w90_dis": None, "w90_conv": False, "omega": None, "spreads": [], "fft_ok": None, "seen": set()}
    with open(path, errors="replace") as f:
        lines = f.read().splitlines()
    eps_rows = 0
    for k, line in enumerate(lines):
        s = line.strip()
        if "JOB DONE." in line or "Please consider citing the following papers" in line or s in DONE.values():
            m["done"] = True
        elif "Error in routine" in line:
            nxt = next((l.strip() for l in lines[k + 1:k + 4] if l.strip() and not l.strip().startswith("%")), "")
            m["errors"].append("{}: {}".format(s, nxt)[:160])
        elif s.startswith("convergence has been achieved"):
            m["scf_ok"] += 1
        elif s.startswith("convergence NOT achieved"):
            if "stopped by user" not in s:                                   # max_seconds or <prefix>.EXIT: a clean stop
                m["scf_bad"] += 1
        elif s.startswith("EXX self-consistency reached"):
            m["exx_ok"] = True
        elif s.startswith("EXX: now go back to refine") or "est. exchange err" in s:
            m["exx"] = True
        elif s.startswith("End of band structure calculation"):
            m["nscf_ok"] = True
        elif s.startswith(("bfgs converged", "Damped Dynamics: convergence achieved", "FIRE: convergence achieved")) \
                or re.match(r"^convergence achieved, Efinal", s):
            m["relax_ok"] = True
        elif s.startswith("Final scf calculation at the relaxed structure"):
            m["final_scf"] = True
        elif s.startswith("!") and "total energy" in s:
            m["energy"] = round(float(s.split("=")[1].split()[0]) * RY_EV, 6)
        elif "the Fermi energy is" in s:
            m["efermi"] = float(s.split("is")[1].split()[0])
        elif "highest occupied, lowest unoccupied level" in s:
            m["homo_lumo"] = [float(x) for x in s.split(":")[1].split()[:2]]
        elif s.startswith("highest occupied level"):
            m["homo_lumo"] = [float(s.split(":")[1].split()[0]), None]
        elif s.startswith("total magnetization") and "Bohr mag/cell" in s:
            m["magnetization"] = float(s.split("=")[1].split()[0])
        elif "total   stress" in s and "P=" in s:
            m["pressure"] = float(s.split("P=")[1].split()[0])
            if m["final_scf"]:
                m["p_after_final"] = m["pressure"]
        elif s.startswith("Convergence has been achieved"):                 # ph.x, per irreducible representation
            m["ph_ok"] += 1
        elif s.startswith("No convergence has been achieved"):
            m["ph_bad"] += 1
        elif s.startswith("Diagonalizing the dynamical matrix"):
            m["ph_diag"] += 1
        elif m["ph_nq"] is None and re.match(r"^\(\s*\d+\s*q-points\):", s):
            m["ph_nq"] = int(re.findall(r"\d+", s)[0])
        elif s.startswith("Dielectric constant in cartesian axis") and "DV_Hxc=0" not in s:
            m["eps"], eps_rows = [], 3
        elif eps_rows and s.startswith("("):
            m["eps"].append([float(x) for x in s.strip("()").split()[:3]])
            eps_rows -= 1
        elif s.startswith("Effective charges (d Force / dE)"):
            m["zeu"] = True
        elif s.startswith("freq (") and "[cm-1]" in s:
            # Each mode: "freq (    1) =  2.0 [THz] =  66.7 [cm-1]". The mode-symmetry summary repeats them rounded,
            # "freq (  1 -  3) =  -1.2  [cm-1]   --> T_1u", with one "=" (checks broke on it, 2026-10-20): skipped.
            got = re.search(r"([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)\s*\[cm-1\]", s) if s.count("=") >= 2 else None
            f = float(got.group(1).replace("D", "E").replace("d", "e")) if got else None
            if f is not None and (m["freq_min"] is None or f < m["freq_min"]):
                m["freq_min"], m["freq_min_q"] = f, m["ph_diag"]
        elif s.startswith(("neb: convergence achieved", "smd: convergence achieved")):
            m["neb_ok"] = True
        elif s.startswith("activation energy"):
            m["ea"].append(float(s.split("=")[1].split()[0]))
        elif "Disentanglement convergence criteria satisfied" in s:
            m["w90_dis"] = True
        elif "Wannierisation convergence criteria satisfied" in s:
            m["w90_conv"] = True
        elif s.startswith("WF centre and spread"):
            m["spreads"].append(float(s.split(")")[-1].split()[0]))
        elif s.startswith("Final State"):
            m["spreads"] = []
        elif "Omega Total" in s and "=" in s:
            m["omega"] = float(s.split("=")[1].split()[0])
        elif s.startswith("fft-check success"):
            m["fft_ok"] = True
        elif s.startswith("fft-check warning"):
            m["fft_ok"] = False
        for e in QE_ERRORS:
            if e in line:
                m["seen"].add(e)
    return m


def first_q_count(inp):
    """q-points a partial ph.x or hp.x run was told to do (start_q..last_q), or None for all of them."""
    nl = inp["namelists"].get("inputph") or inp["namelists"].get("inputhp") or {}
    if "start_q" in nl or "last_q" in nl:
        return nl.get("last_q", 10 ** 6) - nl.get("start_q", 1) + 1
    return None


def hubbard_values(path):
    """[(label, manifold, U eV)] from hp.x's <prefix>.Hubbard_parameters.dat."""
    out = []
    for line in open(path, errors="replace"):
        w = line.split()
        if len(w) == 8 and w[0].isdigit() and re.match(r"^-?\d+\.\d+$", w[-1]):
            out.append((w[2], w[6], float(w[7])))
    return out


def judge_qe(calc_dir, name, prog, calc, m, reasons, notes):
    """The per-program rules: what must be in a finished, converged output. Appends to reasons (not
    converged) and notes (numbers worth seeing in the summary)."""
    out = qe_output(calc_dir, name, prog)
    inp = qe_io.read_input(os.path.join(calc_dir, name)) if prog != "wannier90" else None
    say = lambda text: reasons.append("{}: {}".format(out, text))
    if prog == "pw":
        system = inp["namelists"].get("system", {})
        hybrid = m["exx"] or str(system.get("input_dft", "")).lower() in ("hse", "pbe0", "b3lyp", "gaupbe", "hf", "x3lyp")
        if m["scf_bad"]:
            say("SCF did not converge ({} time(s) 'convergence NOT achieved')".format(m["scf_bad"]))
        if calc in ("scf", "relax", "vc-relax", "md", "vc-md") and not m["scf_ok"] and not m["scf_bad"]:
            say("SCF never reached convergence")
        if hybrid and calc in ("scf", "relax") and not m["exx_ok"]:
            say("the EXX (hybrid) outer loop never reached self-consistency")
        if calc in ("nscf", "bands") and not m["nscf_ok"]:
            say("band-structure step did not finish")
        if calc in ("relax", "vc-relax"):
            if "bfgs failed" in m["seen"]:
                say("relaxation failed (bfgs failed: energy and forces disagree; check the SCF threshold and forces)")
            elif "The maximum number of steps has been reached" in m["seen"]:
                say("relaxation hit nstep before converging")
            elif not m["relax_ok"]:
                say("relaxation did not converge")
        if calc == "vc-relax" and m["relax_ok"]:
            cell = inp["namelists"].get("cell", {})
            press = float(cell.get("press", 0) or 0)
            if not m["final_scf"]:
                say("no final scf at the relaxed cell")
            elif m["p_after_final"] is not None and str(cell.get("cell_dofree", "all")).lower() in ("all", "ibrav", "shape", "volume") \
                    and abs(m["p_after_final"] - press) > 1.0:
                say("final scf at the relaxed cell has P = {} kbar (target {}): the basis changed; run vc-relax "
                    "again from the final cell".format(m["p_after_final"], press))
            if m["p_after_final"] is not None:
                notes.append("final scf P {} kbar".format(m["p_after_final"]))
        if m["magnetization"] is not None and abs(m["magnetization"]) > 1e-3:
            notes.append("total magnetization {} Bohr mag/cell".format(m["magnetization"]))
    elif prog == "ph":
        nl = inp["namelists"].get("inputph", {})
        if m["ph_bad"]:
            say("{} linear-response SCF(s) did not converge (No convergence has been achieved)".format(m["ph_bad"]))
        partial = first_q_count(inp) or (1 if any(k in nl for k in ("start_irr", "last_irr", "only_init")) else None)
        if nl.get("ldisp"):
            want = partial or m["ph_nq"]
            if want and m["ph_diag"] < min(want, m["ph_nq"] or want):
                say("dynamical matrices for {} of {} q-points".format(m["ph_diag"], min(want, m["ph_nq"] or want)))
            notes.append("ph.x {} of {} q-points{}".format(m["ph_diag"], m["ph_nq"] or "?", " (partial run)" if partial else ""))
        elif not m["ph_diag"] and not nl.get("only_init"):
            say("no dynamical matrix was computed")
        if nl.get("epsil") and not m["eps"]:
            say("epsil = .true. but no dielectric tensor in the output")
        if m["eps"]:
            notes.append("eps_inf diagonal {}".format(" ".join("{:.4f}".format(m["eps"][i][i]) for i in range(min(3, len(m["eps"]))))))
        if m["zeu"]:
            notes.append("Born charges computed")
        if m["freq_min"] is not None:
            notes.append("lowest mode {} cm-1 (q #{}{})".format(m["freq_min"], m["freq_min_q"] + 1,
                                                                ", imaginary" if m["freq_min"] < -5 else ""))
    elif prog == "hp":
        nl = inp["namelists"].get("inputhp", {})
        if "Convergence has not been reached" in m["seen"]:
            say("the linear-response loop did not converge (niter_max)")
        partial = first_q_count(inp) or nl.get("perturb_only_atom(1)") or any(k.startswith("perturb_only_atom") for k in nl)
        if "Not all q points were considered" in m["seen"] and not partial:
            say("not all q-points were done")
        dat = os.path.join(calc_dir, "{}.Hubbard_parameters.dat".format(nl.get("prefix", "pwscf")))
        if os.path.isfile(dat):
            vals = hubbard_values(dat)
            if vals:
                notes.append("U " + ", ".join("{} {} {:.3f} eV".format(*v) for v in vals[:6]))
        elif not partial and m["done"]:
            say("no {} (hp.x writes it at the end)".format(os.path.basename(dat)))
    elif prog == "neb":
        if "reached the maximum number of" in m["seen"]:
            say("NEB hit nstep_path before the path converged")
        elif not m["neb_ok"]:
            say("NEB path did not converge")
        if m["ea"]:
            notes.append("activation energy {} eV (->), {} eV (<-)".format(*(m["ea"] + [None])[:2]))
    elif prog == "wannier90":
        win = qe_io.read_win(os.path.join(calc_dir, name))["keys"]
        if "Maximum number of disentanglement iterations reached" in m["seen"]:
            say("disentanglement hit dis_num_iter before converging")
        if int(win.get("conv_window", -1) or -1) > 1 and int(win.get("num_iter", 100) or 0) > 0 and not m["w90_conv"]:
            say("wannierisation did not meet conv_tol over conv_window before num_iter")
        if m["omega"] is not None:
            notes.append("total spread {} A^2{}".format(m["omega"], ", largest WF {:.3f}".format(max(m["spreads"])) if m["spreads"] else ""))
    elif prog == "q2r":
        flfrc = (inp["namelists"].get("input", {}) or {}).get("flfrc")
        if flfrc and m["done"] and not os.path.isfile(os.path.join(calc_dir, str(flfrc))):
            say("force constants {} not written".format(flfrc))
        if m["fft_ok"] is False:
            notes.append("q2r fft-check warning (q-grid or ASR)")
    elif prog == "matdyn":
        nl = inp["namelists"].get("input", {}) or {}
        want = str(nl.get("fldos", "matdyn.dos")) if nl.get("dos") else str(nl.get("flfrq", "matdyn.freq"))
        if m["done"] and not os.path.isfile(os.path.join(calc_dir, want)):
            say("{} not written".format(want))


def crash_lines(calc_dir, newest):
    """Error lines from QE's CRASH file when it belongs to this run (written within 2 min of its newest output)."""
    path = os.path.join(calc_dir, "CRASH")
    if not os.path.isfile(path) or os.path.getmtime(path) < newest - 120:
        return []
    text = open(path, errors="replace").read().splitlines()
    return ["CRASH: {}: {}".format(l.strip(), next((x.strip() for x in text[k + 1:k + 4] if x.strip() and not x.strip().startswith("%")), ""))[:160]
            for k, l in enumerate(text) if "Error in routine" in l][:2]


def check_qe_dir(calc_dir, inputs, jobs=()):
    """Each input must have its output (<name>.out; <seed>.wout for wannier90), finished (JOB DONE, or the
    program's own end line) and converged by its program's rules (judge_qe). A stop at max_seconds or at
    rcc-stop-before's <prefix>.EXIT is a clean stop before the time limit (restartable): "clean_stop" (relax, md or
    scf) when nothing else went wrong (no error lines, failed SCF or linear response, failed BFGS, step limits); what
    the stop left unfinished or never started doesn't count against it."""
    kinds = [calc if prog == "pw" else prog for _, prog, calc in inputs]
    result = {"code": "qe", "calc_type": "QE " + "+".join(kinds), "energy_eV": None,
              "pressure_kB": None, "efermi_eV": None, "homo_lumo_eV": None, "errors": [], "reasons": [],
              "programs": [], "notes": []}
    reasons, newest, real = result["reasons"], 0, False
    for name, prog, calc in inputs:
        out = qe_output(calc_dir, name, prog)
        path = os.path.join(calc_dir, out)
        result["programs"].append({"input": name, "program": qe_io.EXECUTABLE.get(prog, prog), "calc": calc})
        if not os.path.isfile(path):
            reasons.append("No {} for {}: the program never ran or wrote its output elsewhere".format(out, name))
            continue
        newest = max(newest, os.path.getmtime(path))
        m = scan_qe_out(path)
        real = real or bool(m["errors"] or m["scf_bad"] or m["ph_bad"] or any(x in m["seen"] for x in QE_REAL))
        result["programs"][-1]["done"] = m["done"]
        for e in m["errors"]:
            if e not in result["errors"] and len(result["errors"]) < 5:
                result["errors"].append(e)
                reasons.append("{}: {}".format(out, e))
        if not m["done"]:
            reasons.append("{} has no {}: the program stopped before finishing".format(
                out, "'All done'" if prog in DONE else "JOB DONE"))
        if "Maximum CPU time exceeded" in m["seen"]:
            reasons.append("{}: stopped at max_seconds (restartable: restart_mode = 'restart', or recover for ph.x)".format(out))
            result["stopped_before_limit"] = "max_seconds"
        elif "Program stopped by user request" in m["seen"]:
            reasons.append("{}: stopped cleanly before the time limit (rcc-stop-before's .EXIT file; restartable: "
                           "restart_mode = 'restart', or recover for ph.x)".format(out))
            result["stopped_before_limit"] = ".EXIT"
        elif not m["done"]:
            stop = stop_record(calc_dir, jobs, os.path.getmtime(path))
            if stop:
                reasons.append("{}: rcc-stop-before asked it to stop {} s before the limit, but it didn't stop in time; "
                               "raise the margin".format(out, stop["before"]))
        judge_qe(calc_dir, name, prog, calc, m, reasons, result["notes"])
        if prog == "pw":
            for key, field in (("energy", "energy_eV"), ("pressure", "pressure_kB"), ("efermi", "efermi_eV"),
                               ("homo_lumo", "homo_lumo_eV")):
                if m[key] is not None:
                    result[field] = m[key]
    for line in crash_lines(calc_dir, newest):
        real = True
        if line not in result["errors"]:
            result["errors"].append(line)
            reasons.append(line)
    if result.get("stopped_before_limit") and reasons and not real:
        calcs = [c for _, prog, c in inputs if prog == "pw"]
        result["clean_stop"] = "md" if any(c in ("md", "vc-md") for c in calcs) else \
            "relax" if any(c in ("relax", "vc-relax") for c in calcs) else "scf"
    return result


# A scaling test runs a fixed number of SCF steps (NELM, with an EDIFF it can't reach; QE: electron_maxstep
# with a conv_thr it can't reach) to time them.
SCALING_OK = ("Last ionic step used all NELM", "Electronic loop never reached EDIFF")
SCALING_OK_QE = ("SCF did not converge", "SCF never reached convergence", "convergence NOT achieved")


DFT_RUN = re.compile(r"\bvasp_(?:std|gam|ncl)\b|(?<![\w.-])(?:{})(?![\w.])".format(
    "|".join(re.escape(x) for x in qe_io.EXECUTABLE.values() if x != "?")))


def runs_dft(script):
    """'VASP' or 'QE' when a line of the job.sh (comments aside) runs one of their executables, else None."""
    for line in open(script, errors="replace"):
        m = DFT_RUN.search(line.split("#", 1)[0])
        if m:
            return "VASP" if m.group().startswith("vasp") else "QE"
    return None


def log_tail(calc_dir, lines=3, depth=0):
    """The newest *.log in the folder, or up to `depth` folders below it (a script job runs its program in run/):
    (its path from the folder, its last non-empty lines, each cut to 160 characters), or None when there is none.
    Hidden folders and earlier triage-N/ attempts are skipped. Only the last 8 kB are read: a long log costs nothing."""
    logs = []
    for root, dirs, names in os.walk(calc_dir):
        rel = os.path.relpath(root, calc_dir)
        level = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [d for d in dirs if level < depth and not d.startswith((".", "triage-"))]
        logs += [os.path.join(root, n) for n in names if n.endswith(".log") and os.path.isfile(os.path.join(root, n))]
    if not logs:
        return None
    path = max(logs, key=os.path.getmtime)
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - 8192))
        text = f.read().decode("utf-8", "replace")
    return os.path.relpath(path, calc_dir), [l.strip()[:160] for l in text.splitlines() if l.strip()][-lines:]


def check_dir(calc_dir, kind="", jobs=(), exit_code=None):
    """jobs: the Slurm job ids whose outputs these are; rcc-stop-before's record must name one (any, when empty).
    exit_code: the job's Slurm exit code, named when a post-processing job didn't finish."""
    inputs = [] if os.path.isfile(os.path.join(calc_dir, "INCAR")) else qe_inputs(calc_dir)
    if not inputs and not os.path.isfile(os.path.join(calc_dir, "INCAR")) and not os.path.isfile(os.path.join(calc_dir, "OUTCAR")) \
            and os.path.isfile(os.path.join(calc_dir, "job.sh")):
        # A post-processing job (rcc-structure --density on a CHGCAR too large for the login node, a Python script): no
        # VASP or QE inputs, its own job.sh, and the done marker job.sh writes at the end. A job.sh that runs VASP or QE
        # isn't one: its calculations are somewhere calc_dirs didn't look, so they went unchecked.
        code = runs_dft(os.path.join(calc_dir, "job.sh"))
        if code:
            return {"calc_type": "missing", "reasons": [
                "job.sh runs {} but no calculation folder (INCAR or a QE <name>.in) was found within {} levels; "
                "nothing was checked".format(code, NEST_DEPTH)]}
        if os.path.isfile(os.path.join(calc_dir, "done")):
            return {"calc_type": "post-processing", "reasons": [], "notes": ["Post-processing job (no VASP or QE inputs); done"]}
        # Not finished: say so with what the job itself left, never an OUTCAR reason (2026-12-08: a Python-only figure
        # job failed on a bad timeout call and the check said "No OUTCAR: VASP never ran").
        tail = log_tail(calc_dir)
        log = "no *.log in the folder" if not tail else "newest log {} is empty".format(tail[0]) if not tail[1] else \
            "newest log {} ends: {}".format(tail[0], " | ".join(tail[1]))
        return {"calc_type": "post-processing", "log_tail": tail and {"file": tail[0], "lines": tail[1]},
                "reasons": ["Post-processing job (no VASP or QE inputs) ended without its done marker{}; {}".format(
                    ", Slurm exit {}".format(exit_code) if exit_code else "", log)]}
    if inputs:
        result = check_qe_dir(calc_dir, inputs, jobs)
        if kind == "scaling":
            result["reasons"][:] = [r for r in result["reasons"] if not any(x in r for x in SCALING_OK_QE)]
        return result
    incar = read_incar(os.path.join(calc_dir, "INCAR"))
    nsw = as_int(incar.get("NSW"), 0)
    ibrion = as_int(incar.get("IBRION"), -1 if nsw == 0 else 0)
    nelm = as_int(incar.get("NELM"), 60)
    if as_int(incar.get("ICHARG"), 0) >= 10:
        calc = "non-scf"
    else:
        calc = "static" if nsw == 0 or ibrion == -1 else "relax"
    outcar = scan_outcar(os.path.join(calc_dir, "OUTCAR"))
    steps = electronic_steps(os.path.join(calc_dir, "OSZICAR"))
    result = {"calc_type": calc, "nelm": nelm, "ionic_steps": len(steps),
              "scf_steps_last": steps[-1] if steps else None,
              "ionic_steps_hitting_nelm": [i + 1 for i, n in enumerate(steps) if n >= nelm],
              "reasons": []}
    reasons = result["reasons"]
    if outcar is None:
        reasons.append("No OUTCAR: VASP never ran or wrote output")
        return result
    result.update(outcar)
    if not outcar["finished"]:
        reasons.append("OUTCAR has no final timing block: VASP stopped before finishing")
    if steps and steps[-1] >= nelm:
        reasons.append("Last ionic step used all NELM={} electronic steps".format(nelm))
    if calc in ("static", "non-scf") and not outcar["ediff_reached"]:
        reasons.append("Electronic loop never reached EDIFF")
    if calc == "relax" and not outcar["ionic_reached"]:
        reasons.append("Relaxation did not reach the required ionic accuracy (EDIFFG)")
    if kind == "scaling":
        reasons[:] = [r for r in reasons if not r.startswith(SCALING_OK)]
    stop = stop_record(calc_dir, jobs, os.path.getmtime(os.path.join(calc_dir, "OUTCAR")))
    if stop:
        how = "LSTOP, then LABORT" if stop["labort"] else "LSTOP"
        result["stopped_before_limit"] = how
        if not outcar["finished"]:
            reasons.append("rcc-stop-before asked VASP to stop {} s before the limit ({}), but it didn't stop in time; "
                           "raise the margin".format(stop["before"], how))
        else:                       # LSTOP ends a relaxation between ionic steps; only LABORT cuts an SCF short
            cut = "Relaxation did not reach" if calc == "relax" else "Electronic loop never reached" if stop["labort"] else None
            kept = [r for r in reasons if not (cut and r.startswith(cut))]
            if len(kept) < len(reasons):
                reasons[:] = ["Stopped cleanly before the time limit {} (rcc-stop-before, {}): unconverged but intact; {}".format(
                    "after {} ionic step(s)".format(len(steps)) if calc == "relax" else "during the SCF", how,
                    "continue from CONTCAR" if calc == "relax" else "continue from the restart files in scratch")] + kept
                if not kept:                    # nothing else wrong: the station continues it without using a triage round
                    result["clean_stop"] = "md" if calc == "relax" and ibrion == 0 else "relax" if calc == "relax" else "scf"
    return result


def check_script(job_dir, exit_code=""):
    """A job of any program (task.json "code": "script"): it finished when job.sh wrote its `done` marker (job.sh writes
    it last, so a crash or a time limit leaves none). Whether the result is right is the analysis's call. Not finished:
    the reason quotes the job's newest log, as for a post-processing job."""
    if os.path.isfile(os.path.join(job_dir, "done")):
        return {"calc_type": "script", "reasons": [], "notes": ["done marker written"]}
    tail = log_tail(job_dir, depth=2)
    log = "no *.log in the folder or the two levels below it" if not tail else "newest log {} is empty".format(tail[0]) if not tail[1] else \
        "newest log {} ends: {}".format(tail[0], " | ".join(tail[1]))
    return {"calc_type": "script", "log_tail": tail and {"file": tail[0], "lines": tail[1]},
            "reasons": ["job.sh didn't write its done marker{}; {}".format(
                ", Slurm exit {}".format(exit_code) if exit_code else "", log)]}


def check(task_dir, job_id, sacct_state, exit_code, sub="", kind="", also=(), code=""):
    """sub: the folder the job was submitted from (e.g. triage-1), whose calculations it ran. code: the task's code;
    "script" jobs are checked by check_script, the rest (VASP, QE; the DFT pack) by their outputs.
    kind: the task's kind ("scaling" runs don't need to converge). also: the other jobs submitted
    with this one (one approval, several sbatch lines), whose Slurm output counts too.
    "clean_stop": the job ended on its own (Slurm COMPLETED or FAILED, not TIMEOUT) and every calculation that
    didn't converge stopped cleanly before the time limit, with nothing else wrong."""
    calcs = []
    job_dir = os.path.join(task_dir, sub) if sub else task_dir
    for d in [job_dir] if code == "script" else calc_dirs(job_dir):
        r = check_script(d, exit_code) if code == "script" else check_dir(d, kind, [job_id] + list(also), exit_code)
        r["dir"] = os.path.relpath(d, task_dir)
        calcs.append(r)
    result = dict(calcs[-1])
    errors = [line for jid in [job_id] + list(also) for line in scan_slurm(task_dir, jid)][:5]
    result.update({"job": job_id, "sacct_state": sacct_state, "exit_code": exit_code,
                   "slurm_errors": errors, "calcs": calcs, "reasons": []})
    if also:
        result["jobs"] = [job_id] + list(also)
    if sacct_state != "COMPLETED":
        result["reasons"].append("Slurm state is {} (exit {})".format(sacct_state, exit_code))
    for r in calcs:
        prefix = "" if r["dir"] == "." else "{}: ".format(r["dir"])
        result["reasons"].extend(prefix + reason for reason in r["reasons"])
    result["converged"] = not result["reasons"]
    result.pop("clean_stop", None)                       # the last calculation's own mark, copied above
    if not result["converged"] and sacct_state in ("COMPLETED", "FAILED") and any(r.get("clean_stop") for r in calcs) \
            and all(r.get("clean_stop") or not r["reasons"] for r in calcs):
        result["clean_stop"] = True
    return result


def summary(result):
    """One short paragraph for a researcher brief or a notification."""
    if result["converged"]:
        head = "Converged ({})".format(", ".join(
            "{} {}".format(r["dir"], r["calc_type"]) if r["dir"] != "." else r["calc_type"]
            for r in result["calcs"]))
    else:
        head = "NOT converged ({})".format("; ".join(result["reasons"]))
    parts = [head, "Slurm {} exit {}".format(result["sacct_state"], result["exit_code"])]
    for r in result["calcs"]:
        where = "" if r["dir"] == "." else r["dir"] + ": "
        bits = []
        if r.get("scf_steps_last") is not None:
            bits.append("{} ionic step(s), last SCF took {} of NELM={}".format(
                r["ionic_steps"], r["scf_steps_last"], r["nelm"]))
        for key, label in (("energy_eV", "total energy {} eV" if r.get("code") == "qe" else "TOTEN {} eV"),
                           ("pressure_kB", "external pressure {} kB"), ("efermi_eV", "E-fermi {} eV"),
                           ("homo_lumo_eV", "HOMO/LUMO {} eV")):
            if r.get(key) is not None:
                bits.append(label.format(r[key]))
        bits.extend(r.get("notes") or [])                     # QE programs: q-points, eps_inf, U, spreads, ...
        if r.get("errors"):
            bits.append(("Output" if r.get("code") == "qe" else "OUTCAR") + " error lines: " + " | ".join(r["errors"]))
        if bits:
            parts.append(where + ", ".join(bits))
    if result.get("slurm_errors"):
        parts.append("Slurm output lines: " + " | ".join(result["slurm_errors"]))
    rec = result.get("recovered") or {}
    if rec.get("copied") or rec.get("running_removed"):
        bits = []
        if rec.get("copied"):
            bits.append("copied back {} file(s) the job's stage-out missed ({}{})".format(
                len(rec["copied"]), ", ".join(rec["copied"][:8]), ", ..." if len(rec["copied"]) > 8 else ""))
        if rec.get("running_removed"):
            bits.append("removed a stale RUNNING marker in {}".format(", ".join(
                "the task folder" if d == "." else d for d in rec["running_removed"])))
        parts.append("Station " + " and ".join(bits))
    return ". ".join(parts) + "."


if __name__ == "__main__":
    for d in sys.argv[1:]:
        r = check_dir(d)
        r.update({"dir": ".", "sacct_state": "n/a", "exit_code": "n/a"})
        r = dict(r, calcs=[r], reasons=list(r["reasons"]), converged=not r["reasons"])
        print(summary(r).replace("Slurm n/a exit n/a. ", ""))
