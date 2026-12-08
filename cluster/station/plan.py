"""Choosing compute resources for a planned calculation (rcc-usage plan), checking a job.sh against
that choice (the approval card's resource check), and reading a scaling test (rcc-usage scaling).

Per SCF step, time on r ranks with KPAR k (QE: -nk pools) is modelled as
    s(r, k) = s_ref * (a / 3 + (2a / 3) * passes + (1 - a) * (r_ref / r) * band_rounding * passes * k / k_ref)
    passes = (ceil(nk / k) / nk) / (ceil(nk_ref / k_ref) / nk_ref)      (k_ref / k when both divide evenly)
s_ref comes from the ledger's estimate at the nearest record's rank count r_ref (as rcc-usage like makes it), which
ran nk_ref irreducible k-points on KPAR k_ref. A group works through whole k-points, so 6 k on KPAR 4 takes 2 passes as on
KPAR 3, with groups idle in the last one (the passes * k / k_ref factor).
a is the share of a step that doesn't shrink with more ranks: from the system's scaling test (its page's
"## Scaling" table), else assumed 0.15. (Not from the ledger: its records ran on a narrow range of rank
counts, so they show how cost grows with cell size, not with ranks.) k-point groups (KPAR) split
two thirds of that fixed share (each group repeats it for fewer k-points); the last third (density mixing,
work every rank shares) never shrinks. VASP rounds NBANDS up to a multiple of the band groups (ranks / KPAR / NCORE), which
adds work. Cost follows each cluster's billing (config/resources.json): a shared partition may bill
max(cores, memory GB / 2) per hour, a whole-node one bills whole nodes, and a cluster without service units is
reported in core-hours. The recommendation is the cheapest layout that finishes in time, then more cores only while a
doubling still gives at least a 1.6x speedup for at most 30 % more cost.

Python 3.6 compatible, stdlib only.
"""
import json
import math
import os
import re
import statistics

import usage
import vasp_check

SPECS = os.path.join(usage.RCC_HOME, "config", "resources.json")
SYSTEMS = os.path.join(usage.RCC_HOME, "config", "systems")
DEFAULT_SERIAL = 0.15
RANKS = (1, 2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512)


def specs():
    try:
        return json.load(open(SPECS))
    except (OSError, ValueError):
        return None


def task_of(path):
    """(task folder, task.json) for a calculation folder inside a task."""
    d = os.path.realpath(path)
    while d.startswith(usage.TASKS) and d != usage.TASKS:
        meta = os.path.join(d, ".rcc", "task.json")
        if os.path.isfile(meta):
            try:
                return d, json.load(open(meta))
            except ValueError:
                return d, {}
        d = os.path.dirname(d)
    return None, {}


def scaling_table(slug):
    """(ranks, NCORE, KPAR, s per SCF step) rows from the system page's "## Scaling" table."""
    path = os.path.join(SYSTEMS, "{}.md".format(slug or ""))
    if not slug or not os.path.isfile(path):
        return []
    text = open(path, errors="replace").read()
    part = re.split(r"^## Scaling\s*$", text, maxsplit=1, flags=re.M)
    rows = []
    for line in (part[1].split("\n## ")[0].splitlines() if len(part) > 1 else []):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        nums = [usage.num(re.sub(r"[^\d.]", "", c)) for c in cells[:4]]
        if len(cells) >= 4 and all(n is not None for n in nums) and nums[0] >= 1:
            rows.append((int(nums[0]), int(nums[1]), int(nums[2]), nums[3]))
    return rows


def serial_from_rows(rows, r_ref):
    """Fit s = a + b / r over the fastest setting at each rank count; the fixed share at r_ref."""
    best = {}
    for r, _, _, s in rows:
        best[r] = min(s, best.get(r, s))
    pts = sorted(best.items())
    if len(pts) < 2:
        return None
    xs, ys = [1.0 / r for r, _ in pts], [s for _, s in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    a = my - b * mx
    if b <= 0:
        return None
    a = max(a, 0.0)
    return min(0.6, max(0.01, a / (a + b / r_ref)))


_SYSTEMS = {}


def record_system(task):
    """The system slug of the task a ledger record came from (cached), or None."""
    if task not in _SYSTEMS:
        _, meta = task_of(os.path.join(usage.TASKS, task, ".rcc"))
        _SYSTEMS[task] = meta.get("system")
    return _SYSTEMS[task]


def same_cell(p, r):
    """A record of the same structure in the same box: same atom count, volume within 2 %, same cutoff."""
    s = r["system"]
    return (s.get("natoms") == p["natoms"] and p["volume"] and s.get("volume_A3")
            and abs(p["volume"] / s["volume_A3"] - 1) < 0.02 and (not p["encut"] or not s.get("encut_eV")
                                                                  or abs(p["encut"] / s["encut_eV"] - 1) < 0.01))


def estimate(calc_dir, recs):
    """The ledger's estimate for one folder, at the nearest record's rank count, plus what the
    scaling model needs. None when there is nothing to scale from."""
    if os.path.isfile(os.path.join(calc_dir, "INCAR")):
        plans = [usage.planned_vasp(calc_dir)]
    else:                                           # pw.x, and ph.x / hp.x / neb.x sized from the pw.x run they build on
        plans = [p for name, prog, _ in vasp_check.qe_inputs(calc_dir) for p in [usage.plan_for(calc_dir, name, prog)] if p]
    out = []
    for p in plans:
        bucket, lr_steps, lr_how = usage.bucket_for(p, recs)
        if not bucket or not p["natoms"]:
            out.append({"p": p, "dir": calc_dir, "why": "no {} {} records on this cluster to scale from".format(
                p["code"], p["class"] if not lr_steps else "pw.x") if not bucket else "couldn't read the structure"})
            continue
        # 2026-12-06: PRC002's 18 Å re-relax was sized from PRC001's relax (another molecule, 92 atoms against
        # 34) at ~8 s per SCF step, while PRC002's own scf in that box took ~21 s at 64 ranks. A run of the same task
        # in the same cell, when there is one, is the record to scale from; and the system's own relaxations say how
        # many ionic steps to expect, not every relaxation in the ledger (bulk crystals settle in a few).
        task_dir, meta = task_of(calc_dir)
        task_id = os.path.basename(task_dir) if task_dir else None
        own_cell = [r for r in bucket if r.get("task") == task_id and same_cell(p, r)]
        near = sorted((usage.scale_from(p, r, r["parallel"]["ranks"]) for r in (own_cell or bucket)), key=lambda x: x["dist"])[0]
        r, pl = near["rec"], near["planned"]
        r_ref, s_ref = r["parallel"]["ranks"], near["s_scf"]
        family = [x for x in bucket if meta.get("system") and record_system(x.get("task", "")) == meta.get("system")]
        steps, how = (lr_steps, lr_how) if lr_steps else usage.planned_steps(p, bucket, family=family)
        serial, source = None, None
        # a run in the same cell is measured; the ledger-wide fit only helps when scaling from something else
        tfit = usage.fit_time(bucket) if p["class"] == "semilocal" and not own_cell else None
        if tfit:                                    # the fit gives a better absolute time at r_ref, not the scaling
            work = usage.fit_work(dict(pl), p["class"])
            if work:
                s_ref = tfit[0] + tfit[1] * work / r_ref
        table = scaling_table(meta.get("system"))
        if table:
            fitted = serial_from_rows(table, r_ref)
            if fitted is not None:
                serial, source = fitted, "the {} scaling test".format(meta.get("system"))
        if serial is None:
            serial, source = DEFAULT_SERIAL, "assumed (no scaling data yet)"
        fit = usage.fit_memory(bucket, p["class"].startswith("hybrid"))
        nk = pl["nkpts_full"] if p["class"].startswith("hybrid") else pl["nkpts"]
        wf_total = nk * (p["ispin"] or 1) * pl["nbands"] * pl["npw"] * 16 / 1024.0          # kB
        if fit:
            mem = lambda ranks, a=fit[0], b=fit[1]: ranks * a + b * wf_total
        else:
            per_rank = r["run"]["mem_rank_kb"] + 3.0 * max(0.0, wf_total / r_ref - r["system"]["nkpts"] * (r["system"].get("ispin") or 1)
                                                         * r["system"]["nbands"] * r["system"]["npw"] * 16 / 1024.0 / r_ref)
            mem = lambda ranks, m=per_rank: m * ranks                                         # per rank held fixed: conservative
        out.append({"p": p, "dir": calc_dir, "steps": steps, "steps_how": how, "s_ref": s_ref, "r_ref": r_ref,
                    "same_cell": bool(own_cell), "steps_assumed": "assumed" in (how or ""),
                    "scf_per_ionic": usage.scf_per_ionic(bucket) if p["code"] == "vasp" and p["calc"] == "relax" else None,
                    "k_ref": r["parallel"].get("kpar") or 1, "nk_ref": max(1, int(round(r["system"].get("nkpts") or pl["nkpts"]))),
                    "serial": serial, "serial_source": source, "mem_kb": mem,
                    "nk": max(1, int(round(pl["nkpts"]))), "nbands": max(1, int(round(pl["nbands"]))),
                    "startup": usage.median(usage.startup_by_job(bucket)) or 30.0, "near": r["task"].split("-")[0] + " " + r["dir"],
                    # nosym/noinv: a record ran without symmetry when it kept at least half its mesh (time reversal at most)
                    "no_symfree": bool(p.get("symmetry")) and not any(
                        x["system"].get("kmesh_points") and 2 * x["system"]["nkpts"] >= x["system"]["kmesh_points"] for x in bucket),
                    "far": near["growth"] > 8 or near["growth"] < 1 / 8.0 or (bool(lr_steps) and "rough" in (lr_how or ""))})
    return out


def k_passes(nk, kpar):
    """k-points the busiest k-point group (QE: pool) works through. VASP and pw.x hand out whole k-points, so
    6 k on KPAR 4 takes 2 passes, as on KPAR 3, on smaller groups."""
    return int(math.ceil(nk / float(max(1, min(kpar, nk)))))


def layout_time(e, ranks, kpar, ncore):
    groups = max(1, ranks // (kpar * ncore))                    # band groups VASP spreads NBANDS over
    rounded = math.ceil(e["nbands"] / float(groups)) * groups / float(e["nbands"]) if e["p"]["code"] == "vasp" else 1.0
    a = e["serial"]
    # each group's share of the k-points, against the reference run's (k_ref / kpar when both divide evenly)
    nk, nk_ref = e["nk"], e.get("nk_ref") or e["nk"]
    passes = (k_passes(nk, kpar) / float(nk)) / (k_passes(nk_ref, e["k_ref"]) / float(nk_ref))
    idle = passes * kpar / float(e["k_ref"])                    # > 1 when KPAR leaves groups idle in the last pass
    s = e["s_ref"] * (a / 3.0 + (2 * a / 3.0) * passes + (1 - a) * e["r_ref"] / float(ranks) * rounded * idle)
    return e["steps"] * s + e["startup"]


def parallel_settings(e, ranks):
    """(KPAR, NCORE) choices that suit this rank count: k-point groups of at least 4 ranks, NCORE about
    the square root of the group (1 for hybrids, as STANDARDS.md says). KPAR is a power of two or divides the
    irreducible k-points; one that takes as many passes over them as a smaller KPAR is left out (6 k: KPAR 3, not 4)."""
    hybrid = e["p"]["class"].startswith("hybrid")
    nk = e["nk"]
    fit = [k for k in sorted({1, 2, 4, 8, 16} | {d for d in range(3, 17) if nk % d == 0})
           if k <= nk and not ranks % k and (ranks // k >= 4 or k == 1)]
    out = []
    for k in fit:
        if any(j < k and k_passes(nk, j) == k_passes(nk, k) for j in fit):
            continue
        g = ranks // k
        ncore = 1 if hybrid or e["p"]["code"] != "vasp" else max([c for c in (1, 2, 4, 8, 16) if g % c == 0 and c * c <= 2 * g] or [1])
        out.append((k, ncore))
    return out or [(1, 1)]


def fastest(choices):
    """The (seconds, KPAR, NCORE) to run among choices: the fewest k-point groups within 5 % of the fastest. The
    model is 2 to 5 % off a measured scaling test, and more groups need more memory per rank, which it doesn't price."""
    quickest = min(t for t, _, _ in choices)
    return min((x for x in choices if x[0] <= 1.05 * quickest), key=lambda x: (x[1], x[0]))


def cost(part, ranks, nodes, mem_gb, hours):
    if part.get("charge") == "whole-node":
        return nodes * part.get("node_su_per_hour", part["cores_per_node"]) * hours
    return max(ranks, mem_gb / float(part.get("gb_per_core_free") or 2)) * hours


def layouts(e, name, part):
    """Every layout the partition allows, with its expected time, memory and cost."""
    out = []
    cap = min(part["cores_per_node"] * part.get("max_nodes", 1), part.get("max_cores_per_job", 10 ** 9))
    for ranks in RANKS:
        if ranks > cap or ranks > part.get("max_cores_per_user", 10 ** 9):
            continue
        nodes = int(math.ceil(ranks / float(part["cores_per_node"])))
        if ranks % nodes or (part.get("charge") == "whole-node" and ranks != nodes * part["cores_per_node"]):
            continue
        mem_gb = e["mem_kb"](ranks) / 1024.0 ** 2
        if mem_gb / nodes > 0.9 * part["mem_per_node_gb"]:
            continue
        t, kpar, ncore = fastest([(layout_time(e, ranks, k, c), k, c) for k, c in parallel_settings(e, ranks)])
        out.append({"partition": name, "ranks": ranks, "nodes": nodes, "per_node": ranks // nodes, "kpar": kpar, "ncore": ncore,
                    "hours": t / 3600.0, "mem_gb": mem_gb, "cost": cost(part, ranks, nodes, mem_gb, t / 3600.0)})
    return out


def choose(e, sp, within_h=12.0, partition=None):
    """(recommended, cheapest, the layouts considered, unit) for one estimate."""
    names = [partition] if partition else [n for n in sp["partitions"] if n not in ("debug", "devel")]
    rows = []
    for n in names:
        part = sp["partitions"].get(n)
        if not part:
            continue
        limit = min(part["max_hours"], within_h) if n == sp.get("default") or partition else part["max_hours"]
        rows += [l for l in layouts(e, n, part) if 2 * l["hours"] <= part["max_hours"] and l["hours"] <= limit]
    if not rows:
        return None, None, [], sp.get("unit", "SU")
    cheapest = min(rows, key=lambda l: (l["cost"], l["hours"]))
    pick, same = cheapest, sorted([l for l in rows if l["partition"] == cheapest["partition"]], key=lambda l: l["ranks"])
    for l in same:                                               # more cores while doubling still pays off
        if l["ranks"] <= pick["ranks"]:
            continue
        speedup = pick["hours"] / l["hours"]
        factor = l["ranks"] / float(pick["ranks"])
        if speedup >= 1.6 ** math.log(factor, 2) and l["cost"] <= 1.3 * cheapest["cost"]:
            pick = l
        else:
            break
    return pick, cheapest, same, sp.get("unit", "SU")


def stop_margin(e, l):
    """rcc-stop-before's margin for layout l, in minutes: max(15, 1.5 x the longest stretch the code runs before it can
    stop). LSTOP lets a VASP relaxation (or MD) finish its ionic step; otherwise the code stops after an SCF step (VASP
    LABORT, QE max_seconds and <prefix>.EXIT). Returns (minutes, seconds of that stretch, its name)."""
    scf = max(0.0, l["hours"] * 3600 - e["startup"]) / max(1, e["steps"])
    per, what = (scf * e["scf_per_ionic"], "ionic step") if e.get("scf_per_ionic") else (scf, "SCF step")
    return max(15, int(math.ceil(1.5 * per / 60.0))), per, what


def request_lines(l, sp, e_mem_gb):
    part = sp["partitions"][l["partition"]]
    hours = max(0.5, min(part["max_hours"], 2 * l["hours"]))
    hh, mm = int(hours), int(round((hours - int(hours)) * 60 / 15.0)) * 15
    if mm == 60:
        hh, mm = hh + 1, 0
    free = (part.get("gb_per_core_free") or 2) * l["ranks"] if part.get("charge") != "whole-node" else part["mem_per_node_gb"] * l["nodes"]
    mem = int(math.ceil(max(1.5 * e_mem_gb, 2)))
    mem = min(max(mem, 2), int(free)) if 1.5 * e_mem_gb <= free else mem   # stay inside what's free when it's enough
    lines = ["#SBATCH --partition={}".format(l["partition"]), "#SBATCH --nodes={}".format(l["nodes"]),
             "#SBATCH --ntasks-per-node={}".format(l["per_node"]), "#SBATCH --cpus-per-task=1",
             "#SBATCH --time={:02d}:{:02d}:00".format(hh, mm)]
    if part.get("charge") != "whole-node":
        lines.append("#SBATCH --mem={}G".format(int(math.ceil(mem / float(l["nodes"])))))
    return lines


# ---------- rcc-usage plan ----------

def ledger_records(skip=()):
    return [r for r in usage.ledger() if not any(r["task"].startswith(t) for t in skip)
            and r.get("finished") and r["norm"].get("s_per_scf") and r["system"].get("npw")
            and r["system"].get("nkpts") and r["system"].get("nbands") and r["parallel"].get("ranks")]


def cmd_plan(args):
    sp = specs()
    if not sp:
        print("No config/resources.json on this cluster (hub/deploy.sh writes it).")
        return
    recs = ledger_records(args.skip)
    for d in args.dirs:
        for e in estimate(os.path.realpath(d), recs):
            label = d + ("/" + e["p"]["file"] if e["p"].get("file") else "")
            if "why" in e:
                print("{}: {}; size it from the template and flag it.".format(label, e["why"]))
                continue
            pick, cheapest, rows, unit = choose(e, sp, args.within, args.partition)
            print("{}: {} {} {}, {} atoms, ~{} k-points, ~{} bands, {} SCF steps ({}); scaled from {}".format(
                label, e["p"]["code"], e["p"]["class"], e["p"]["calc"], e["p"]["natoms"], e["nk"], e["nbands"],
                e["steps"], e["steps_how"], e["near"]))
            print("  fixed share of an SCF step: {:.0%}, from {}".format(e["serial"], e["serial_source"]))
            if e.get("no_symfree"):
                print("  symmetry off ({}): k-points counted that way, but no record ran without symmetry; time scaled "
                      "from symmetric records by k-point count. Compare with the first measured step.".format(e["p"]["symmetry"]))
            if not pick:
                print("  No layout finishes inside the partition limits; split the job, or run it on more nodes by hand.")
                continue
            print("  {:>6} {:>5} {:>5} {:>5} {:>9} {:>8} {:>9}".format("cores", "nodes", "KPAR", "NCORE", "time", "memory", unit))
            for l in rows:
                mark = " <- recommended" if l is pick else (" (cheapest)" if l is cheapest else "")
                print("  {:>6} {:>5} {:>5} {:>5} {:>9} {:>7.1f}G {:>9.1f}{}".format(
                    l["ranks"], l["nodes"], l["kpar"], l["ncore"], usage.fmt_s(l["hours"] * 3600), l["mem_gb"], l["cost"], mark))
            print("  job.sh:  " + "\n           ".join(request_lines(pick, sp, pick["mem_gb"])))
            m, per, what = stop_margin(e, pick)
            print("  stop:    rcc-stop-before {}   (1.5 x ~{} per {}, at least 15 min)".format(m, usage.fmt_s(per), what))
            if e["p"]["code"] == "vasp":
                print("  INCAR:   NCORE = {}   KPAR = {}".format(pick["ncore"], pick["kpar"]))
            else:
                print("  {}: -nk {}   (k-point pools; neb.x and ph.x can also split images with -ni)".format(
                    {"ph": "ph.x", "hp": "hp.x", "neb": "neb.x"}.get(e["p"]["class"], "pw.x"), pick["kpar"]))
            if e["far"]:
                print("  rough: the nearest record is far from this cell; a short probe (NELM = 3) gives a real number.")
    print("Assumes the same code and functional class as the ledger's records, and node speeds like theirs "
          "(a partition that mixes CPU generations varies more). A scaling test on the system page sharpens it.")


# ---------- the approval card's check of a job.sh ----------

def read_job(path=None, text=None):
    text = open(path, errors="replace").read() if text is None else text
    opt = lambda *keys: next((m.group(1) for k in keys for m in [re.search(                # --mem never matches --mem-per-cpu
        r"^#SBATCH\s+" + k + (r"(?:=|\s+)" if k.startswith("--") else r"(?:=|\s*)") + r"(\S+)", text, re.M)] if m), None)
    nodes = usage.num(opt("--nodes", "-N"), int) or 1
    per_node, total = usage.num(opt("--ntasks-per-node"), int), usage.num(opt("--ntasks", "-n"), int)
    ranks = per_node * nodes if per_node else (total or 1)
    mem = opt("--mem")
    mem_gb = None
    if mem:
        m = re.match(r"([\d.]+)\s*([KMGT]?)", mem.upper())
        if m:
            mem_gb = float(m.group(1)) * {"": 1 / 1024.0, "K": 1 / 1024.0 ** 2, "M": 1 / 1024.0, "G": 1, "T": 1024}[m.group(2)] * nodes
    per_cpu = opt("--mem-per-cpu")
    if per_cpu and not mem_gb:
        m = re.match(r"([\d.]+)\s*([KMGT]?)", per_cpu.upper())
        if m:
            mem_gb = float(m.group(1)) * {"": 1 / 1024.0, "K": 1 / 1024.0 ** 2, "M": 1 / 1024.0, "G": 1, "T": 1024}[m.group(2)] * ranks
    array = opt("--array", "-a")
    n_array = None
    if array:
        n_array = 0
        for part in array.split("%")[0].split(","):
            lo, _, hi = part.partition("-")
            n_array += (int(hi.split(":")[0]) - int(lo) + 1) if hi else 1
    t = opt("--time", "-t")
    return {"partition": opt("--partition", "-p"), "nodes": nodes, "ranks": ranks, "mem_gb": mem_gb,
            "hours": (usage.hms(t) or 0) / 3600.0 if t else None, "array": n_array}


def job_groups(text, work, ests):
    """{array index: the folders that element runs, in order}, from a case "$SLURM_ARRAY_TASK_ID" block
    or a NAME=(...) list indexed by the array id; {None: every folder} for a job that isn't an array.
    None when an array's split can't be read.
    A word may name a calculation folder or a folder of them: `0) CELL=p333;;` with the steps built later as
    $CELL/relax, $CELL/scf, $CELL/dos claims every calculation under p333/ (2026-12-06: a card said "submit.txt runs 0 of the 24
    calculations" and sized nothing, because only folder lists were read)."""
    rel = [(os.path.relpath(x["dir"], work), x) for x in ests]

    def pick(words):
        out = []
        for w in words:
            w = w.strip("\"';/")
            out += [x for r, x in rel if (r == w or r.startswith(w + "/")) and x not in out] if w else []
        return out
    if not re.search(r"^#SBATCH\s+(--array|-a)\b", text, re.M):
        return {None: ests}
    groups = {}
    block = re.search(r"case\s+\"?\$\{?SLURM_ARRAY_TASK_ID\}?\"?\s+in(.*?)\besac\b", text, re.S)
    for m in re.finditer(r"^\s*([\d|]+)\s*\)(.*?);;", block.group(1) if block else "", re.M | re.S):
        body = m.group(2)
        listed = re.search(r"=\((.*?)\)", body, re.S)                       # NAME=(a b c): the folders
        values = re.findall(r"\b\w+=(\"[^\"]*\"|'[^']*'|[^\s;]+)", body)     # NAME=value; NAME="a b"
        words = listed.group(1).split() if listed else \
            [w for v in values for w in v.strip("\"'").split()] if values else body.split()
        for i in m.group(1).split("|"):
            groups[int(i)] = pick(words)
    if not groups:
        for name, words in re.findall(r"^\s*(\w+)=\((.*?)\)", text, re.M | re.S):
            if re.search(r"\$\{" + name + r"\[\$\{?SLURM_ARRAY_TASK_ID\}?\]\}", text):
                groups = {i: pick([w]) for i, w in enumerate(words.split())}
                break
    groups = {i: g for i, g in groups.items() if g}
    return groups if sum(len(g) for g in groups.values()) >= 0.5 * len(ests) else None


def indices(array):
    """Array indices in an --array value ("0-3,7", "0-17%4")."""
    out = []
    for part in (array or "").split("%")[0].split(","):
        lo, _, hi = part.partition("-")
        if lo.strip().isdigit():
            step = int(hi.split(":")[1]) if ":" in hi else 1
            out += list(range(int(lo), int(hi.split(":")[0]) + 1, step)) if hi else [int(lo)]
    return out


def submit_requests(work, header):
    """One request per line of work/submit.txt (sbatch options for parts of different sizes): the
    header with that line's options taking precedence, plus the array indices it runs."""
    path = os.path.join(work, "submit.txt")
    if not os.path.isfile(path):
        return []
    out = []
    for line in open(path, errors="replace"):
        words = [w for w in line.split("#", 1)[0].split() if w not in ("sbatch", "job.sh")]
        if not words:
            continue
        opts, i = [], 0
        while i < len(words):
            if "=" in words[i] or i + 1 == len(words) or words[i + 1].startswith("-"):
                opts.append(words[i].replace("=", " ", 1))
                i += 1
            else:
                opts.append(words[i] + " " + words[i + 1])
                i += 2
        text = "".join("#SBATCH {}\n".format(o) for o in opts) + header
        req = read_job(text=text)
        arr = re.search(r"^#SBATCH\s+(?:--array|-a)[= ]?\s*(\S+)", text, re.M)
        req["indices"] = indices(arr.group(1)) if arr else []
        out.append(req)
    return out


def qe_pools(calc_dir):
    """k-point pools (pw.x -nk / -npool) in the job.sh that runs a QE folder, else 1."""
    for d in (calc_dir, os.path.dirname(calc_dir)):
        path = os.path.join(d, "job.sh")
        if os.path.isfile(path):
            m = re.search(r"\s-(?:nk|npools?|nkpools?)\s+(\d+)", open(path, errors="replace").read())
            return int(m.group(1)) if m else 1
    return 1


def folder_time(x, ranks, best=False):
    """(seconds, KPAR, NCORE) for one folder: its own INCAR's KPAR/NCORE (QE: job.sh's -nk pools), or the best
    ones for this rank count."""
    if not best:
        incar = vasp_check.read_incar(os.path.join(x["dir"], "INCAR")) if x["p"]["code"] == "vasp" else {}
        k, c = vasp_check.as_int(incar.get("KPAR"), 1) or 1, vasp_check.as_int(incar.get("NCORE"), 1) or 1
        if x["p"]["code"] == "qe":
            k = qe_pools(x["dir"])
        return layout_time(x, ranks, min(k, x["nk"]), c), k, c
    return fastest([(layout_time(x, ranks, k, c), k, c) for k, c in parallel_settings(x, ranks)])


def job_layouts(groups, name, part):
    """Like layouts(), for the whole job: time is its longest part, cost is every part's added up."""
    out = []
    cap = min(part["cores_per_node"] * part.get("max_nodes", 1), part.get("max_cores_per_job", 10 ** 9))
    allx = [x for g in groups for x in g]
    big = max(allx, key=lambda x: layout_time(x, 16, 1, 1))
    for ranks in RANKS:
        if ranks > cap or ranks > part.get("max_cores_per_user", 10 ** 9):
            continue
        nodes = int(math.ceil(ranks / float(part["cores_per_node"])))
        if ranks % nodes or (part.get("charge") == "whole-node" and ranks != nodes * part["cores_per_node"]):
            continue
        mem_gb = max(x["mem_kb"](ranks) for x in allx) / 1024.0 ** 2
        if mem_gb / nodes > 0.9 * part["mem_per_node_gb"]:
            continue
        hours = [sum(folder_time(x, ranks, best=True)[0] for x in g) / 3600.0 for g in groups]
        _, kpar, ncore = folder_time(big, ranks, best=True)
        out.append({"partition": name, "ranks": ranks, "nodes": nodes, "per_node": ranks // nodes, "kpar": kpar, "ncore": ncore,
                    "hours": max(hours), "mem_gb": mem_gb, "cost": sum(cost(part, ranks, nodes, mem_gb, h) for h in hours)})
    return out


def pick_layout(rows):
    """The cheapest layout, then more cores while a doubling still pays off."""
    if not rows:
        return None
    cheapest = min(rows, key=lambda l: (l["cost"], l["hours"]))
    pick = cheapest
    for l in sorted(rows, key=lambda l: l["ranks"]):
        if l["ranks"] <= pick["ranks"]:
            continue
        if l["hours"] * 1.6 ** math.log(l["ranks"] / float(pick["ranks"]), 2) <= pick["hours"] and l["cost"] <= 1.3 * cheapest["cost"]:
            pick = l
        else:
            break
    return pick


QE_RUN = sorted({x[:-2] for x in vasp_check.qe_io.EXECUTABLE.values() if x.endswith(".x")} | {"postw90", "turbo_[a-z]+"})
CODE_RUN = re.compile(r"\bvasp_(?:std|gam|ncl)\b|(?<![\w.-])(?:{})\.x(?![\w.])".format("|".join(QE_RUN)))  # VASP or a QE program


def stop_timer_flag(text):
    """The approval card's warning for a job.sh that runs VASP or a QE program without rcc-stop-before (comments don't
    count). Every Slurm job has a time limit (its -t, a submit.txt line, or the partition's default), and without the
    timer the code is killed mid-step there, with 30 s left for stage-out."""
    lines = [re.sub(r"(^|\s)#.*$", "", l) for l in text.splitlines() if not l.lstrip().startswith("#")]
    code = "\n".join(lines)
    m = CODE_RUN.search(code)
    if not m or "rcc-stop-before" in code:
        return None
    return ("No stop timer: at the time limit {} is killed mid-step and stage-out can be cut short; add rcc-stop-before "
            "(the cluster notes' job.sh pattern).".format("VASP" if m.group(0).startswith("vasp") else m.group(0)))


def check_job(task_dir, sub):
    """Requested vs recommended for the job.sh in task_dir/sub, with what looks wasteful or risky.
    The job runs in parts: array elements, or the lines of a submit.txt (one sbatch each, own size).
    Its time is the longest part, its cost every part added up."""
    sp = specs()
    work = os.path.join(task_dir, sub) if sub and sub != "." else task_dir
    job = os.path.join(work, "job.sh")
    if not sp or not os.path.isfile(job):
        return None
    _, meta = task_of(work)
    text = open(job, errors="replace").read()
    timer = stop_timer_flag(text)                       # a warning; Approve still works
    header = read_job(text=text)
    lines = submit_requests(work, text)
    name = header["partition"] or sp.get("default")
    recs = ledger_records()
    every = [e for d in vasp_check.calc_dirs(work) for e in estimate(d, recs)]
    ests = [e for e in every if "why" not in e]
    if name not in sp["partitions"] or not ests:
        return {"requested": header, "flags": [timer] if timer else [], "note": "no records to compare with yet"
                if name in sp["partitions"] else "unknown partition {}".format(name)}
    groups = job_groups(text, work, ests)
    if lines:                                           # (request, folders) for each part
        parts = [(q, [x for i in q["indices"] for x in (groups or {}).get(i, [])] if q["indices"] else ests) for q in lines]
    elif groups is None:                                # an array split we can't read: spread the folders evenly
        n = header["array"] or 1
        parts = [(header, ests[i::n]) for i in range(n) if ests[i::n]]
    else:
        parts = [(header, g) for g in groups.values()]
    parts = [(q, g) for q, g in parts if g]
    flags = [timer] if timer else []
    if len(ests) < len(every):
        flags.append("{} of {} calculations have no records like them to scale from; the estimate leaves them out.".format(
            len(every) - len(ests), len(every)))
    if lines and sum(len(g) for _, g in parts) < len(ests):
        flags.append("submit.txt runs {} of the {} calculations.".format(sum(len(g) for _, g in parts), len(ests)))
    rows, bad = [], set()
    for q, g in parts:
        pname = q["partition"] or sp.get("default")
        part = sp["partitions"].get(pname)
        label = "{} ({} cores)".format(", ".join(os.path.relpath(x["dir"], work) for x in g[:2]) + (" ..." if len(g) > 2 else ""), q["ranks"])
        if not part:
            flags.append("{}: unknown partition {}.".format(label, pname))
            continue
        times = [folder_time(x, q["ranks"]) for x in g]
        hours = sum(t for t, _, _ in times) / 3600.0
        need = max(x["mem_kb"](q["ranks"]) for x in g) / 1024.0 ** 2
        rows.append({"q": q, "part": part, "pname": pname, "hours": hours, "need": need,
                     "cost": cost(part, q["ranks"], q["nodes"], q["mem_gb"] or need, hours)})
        who = label if len(parts) > 1 else "The job"
        if q["ranks"] > part.get("max_cores_per_job", 10 ** 9):
            flags.append("{} asks {} cores; {} allows at most {} per job.".format(who, q["ranks"], pname, part["max_cores_per_job"]))
        if q["mem_gb"] and q["mem_gb"] > part["mem_per_node_gb"] * q["nodes"]:
            flags.append("{} asks {:.0f} GB; a {} node schedules at most {} GB.".format(who, q["mem_gb"], pname, part["mem_per_node_gb"]))
        if q["hours"] and hours > 0.9 * q["hours"]:
            flags.append("{} takes about {} against a {} walltime cap: it may time out.".format(
                who, usage.fmt_s(hours * 3600), usage.fmt_s(q["hours"] * 3600)))
        if part.get("charge") == "whole-node" and q["ranks"] < q["nodes"] * part["cores_per_node"]:
            flags.append("{}: {} bills whole nodes, and {} of {} cores per node are in use.".format(
                who, pname, q["ranks"] // q["nodes"], part["cores_per_node"]))
        free = (part.get("gb_per_core_free") or 2) * q["ranks"]
        if part.get("charge") != "whole-node" and q["mem_gb"] and q["mem_gb"] > 1.05 * free and q["mem_gb"] > 2 * need:
            flags.append("{} asks {:.0f} GB, which bills as {:.0f} cores; about {:.0f} GB is needed.".format(
                who, q["mem_gb"], q["mem_gb"] / (part.get("gb_per_core_free") or 2), need))
        bad |= {os.path.relpath(x["dir"], work) for x, (_, k, c) in zip(g, times)
                if q["ranks"] % k or (x["p"]["code"] == "vasp" and (q["ranks"] // k) % c)}
    if not rows:
        return {"requested": header, "flags": flags, "note": "no part could be sized"}
    if bad:
        flags.append("{} don't divide the cores evenly in {}{}.".format(
            "NCORE and KPAR" if ests[0]["p"]["code"] == "vasp" else "The -nk pools",
            ", ".join(sorted(bad)[:3]), " and {} more".format(len(bad) - 3) if len(bad) > 3 else ""))
    hours, total = max(r["hours"] for r in rows), sum(r["cost"] for r in rows)
    if not lines and header["hours"] and header["hours"] > 4 * hours and header["hours"] - hours > 2:
        rough = [e for e in ests if not e.get("same_cell") and (e.get("far") or e.get("steps_assumed"))]
        if rough:                                       # (2026-12-06: PRC002's 9 h was right, the 25 min estimate wasn't)
            flags.append("The {} cap is far above the ~{} estimate, but that estimate is rough ({}); keep the cap unless "
                         "you know the run is shorter.".format(usage.fmt_s(header["hours"] * 3600), usage.fmt_s(hours * 3600),
                                                             "scaled from " + rough[0].get("near", "another run") +
                                                             (", ionic steps assumed" if rough[0].get("steps_assumed") else "")))
        else:
            flags.append("The {} cap is far above the ~{} expected; a cap near 2x the estimate starts sooner.".format(
                usage.fmt_s(header["hours"] * 3600), usage.fmt_s(hours * 3600)))
    big = max(ests, key=lambda x: layout_time(x, header["ranks"], 1, 1))
    _, kpar, ncore = folder_time(big, header["ranks"])
    if lines:
        ranks = sorted(q["ranks"] for q in lines)
        requested = {"partition": ", ".join(sorted({r["pname"] for r in rows})), "lines": len(lines), "ranks": ranks[-1],
                     "ranks_min": ranks[0], "hours": max(q["hours"] or 0 for q in lines) or None, "nodes": max(q["nodes"] for q in lines)}
    else:
        requested = dict(header, partition=name, ncore=ncore, kpar=kpar)
    out = {"requested": requested, "unit": sp.get("unit", "SU"), "flags": flags,
           "expected": {"hours": round(hours, 2), "cost": round(total, 1), "mem_gb": round(max(r["need"] for r in rows), 1),
                        "parts": len(rows), "calcs": len(ests)},
           "serial_source": big["serial_source"]}
    if lines or meta.get("kind") == "scaling":
        return out                                       # sizes chosen per part (a scaling test varies them on purpose)
    part = sp["partitions"][name]
    pick = pick_layout([l for l in job_layouts([g for _, g in parts], name, part) if 2 * l["hours"] <= part["max_hours"]])
    if pick and header["ranks"] > 1.5 * pick["ranks"] and total > 1.3 * pick["cost"]:
        flags.append("{} cores cost about {:.0%} more than {} cores{}.".format(
            header["ranks"], total / pick["cost"] - 1, pick["ranks"],
            " for a run {:.0%} faster".format(1 - hours / pick["hours"]) if pick["hours"] > hours else ""))
    if pick:
        out["recommended"] = {k: (round(pick[k], 2) if k in ("hours", "cost") else pick[k])
                              for k in ("partition", "ranks", "nodes", "kpar", "ncore", "hours", "cost")}
    return out


# ---------- rcc-usage scaling ----------

def loop_times(outcar):
    """Real time of each SCF step (OUTCAR's LOOP lines)."""
    out = []
    for line in open(outcar, errors="replace"):
        if line.strip().startswith("LOOP:"):
            m = re.search(r"real time\s+([\d.]+)", line)
            if m:
                out.append(float(m.group(1)))
    return out


def qe_step_times(out):
    """Time of each SCF step in a pw.x output, from its "total cpu time spent up to now" lines (rank 0's
    clock; with one thread per rank it follows wall time)."""
    marks = []
    for line in open(out, errors="replace"):
        if "total cpu time spent up to now is" in line:
            marks.append(float(line.split("is")[1].split()[0]))
    return [b - a for a, b in zip(marks, marks[1:])]


def cmd_scaling(args):
    """One row per run folder: cores, NCORE, KPAR (QE: -nk pools, NCORE 1) and seconds per SCF step (after
    the first 3 steps, which do extra work), for the system page's "## Scaling" table."""
    rows = []
    for d in args.dirs:
        outcar = os.path.join(d, "OUTCAR")
        rec = usage.scan_vasp(d) if os.path.isfile(outcar) else None
        times = loop_times(outcar) if rec else []
        if not rec:                                     # QE: the first pw.x output in the folder
            for name, prog, _ in vasp_check.qe_inputs(d):
                if prog == "pw":
                    rec = usage.scan_qe(d, name)
                    times = qe_step_times(os.path.join(d, name[:-3] + ".out")) if rec else []
                    break
        if not times:
            print("{}: no OUTCAR or pw.x output with SCF steps".format(d))
            continue
        steady = times[3:] or times
        cell = "{} ({} atoms)".format(rec["system"].get("formula") or "?", rec["system"].get("natoms") or "?")
        rows.append((cell, rec["parallel"]["ranks"], rec["parallel"].get("ncore") or 1, rec["parallel"].get("kpar") or 1,
                     statistics.median(steady), d))
    if not rows:
        return
    print("| Cores | NCORE | KPAR | s per SCF step | Efficiency | Run |")
    print("|---|---|---|---|---|---|")
    for cell in sorted({r[0] for r in rows}):                  # efficiency only between runs of the same cell
        mine = sorted(r for r in rows if r[0] == cell)
        base = min(mine, key=lambda r: r[1])
        if len({r[0] for r in rows}) > 1:
            print("| {} | | | | | |".format(cell))
        for r in sorted(mine, key=lambda r: (r[1], r[4])):
            eff = base[4] * base[1] / (r[4] * r[1])
            print("| {} | {} | {} | {:.2f} | {:.0%} | {} |".format(r[1], r[2], r[3], r[4], eff, os.path.basename(r[5].rstrip("/"))))
