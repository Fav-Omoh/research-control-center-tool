#!/usr/bin/env python3
"""Research Control Center station: watches control-center jobs and starts researchers.

One background process per cluster (start it with bin/rcc-station). It uses no model itself.
Each cycle it makes one sacct call for the jobs the control center submitted, checks finished
jobs with plain code, runs approvals the hub dropped in run/inbox/, and starts a researcher only
when a task's plan calls for one. Everything it does is appended to run/events.jsonl.

Python 3.6 compatible, stdlib only.
"""
import argparse
import glob
import importlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import traceback
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan  # noqa: E402
import qe_io  # noqa: E402
import usage  # noqa: E402
import vasp_check  # noqa: E402

RCC_HOME = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
RUN = os.path.join(RCC_HOME, "run")
TASKS = os.path.join(RCC_HOME, "tasks")
RCC_RUN = os.path.join(RCC_HOME, "bin", "rcc-run")
RCC_STAGE = os.path.join(RCC_HOME, "bin", "rcc-stage")
HOST = socket.gethostname()
DEFAULTS = {"poll_minutes": 3, "max_concurrent": 6, "max_triage_rounds": 2,
            "max_clean_stops": 6, "min_progress_eV": 0.001,  # continuations after clean stops (2026-10-17)
            "model": "sonnet", "effort": "medium",
            "role_effort": {"triage": "high"}}                  # diagnosing failures needs more thought (2026-09-30)
TERMINAL = {"COMPLETED", "FAILED", "TIMEOUT", "OUT_OF_MEMORY", "CANCELLED", "NODE_FAIL",
            "PREEMPTED", "BOOT_FAIL", "DEADLINE"}


# ---------- small helpers ----------

def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load_json(path, default):
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return default
    if path.endswith("task.json") and isinstance(data, dict) and str(data.get("status", "")).startswith("waiting_"):
        data["status"] = "waiting_owner"            # a task waiting for the lab's owner (older files: an earlier name)
    return data


def save_json(path, data):
    tmp = "{}.tmp-{}".format(path, os.getpid())
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def event(kind, **fields):
    fields.update({"time": stamp(), "type": kind, "host": HOST})
    with open(os.path.join(RUN, "events.jsonl"), "a") as f:
        f.write(json.dumps(fields) + "\n")


def settings():
    cfg = dict(DEFAULTS)
    cfg.update(load_json(os.path.join(RUN, "settings.json"), {}))
    return cfg


LAST_BEAT = [0.0]                   # when this process last wrote heartbeat.json


def heartbeat(cfg, note="ok"):
    LAST_BEAT[0] = time.time()
    save_json(os.path.join(RUN, "heartbeat.json"),
              {"time": stamp(), "epoch": LAST_BEAT[0], "host": HOST, "pid": os.getpid(),
               "poll_minutes": cfg["poll_minutes"], "note": note})


def other_station(started):
    """(host, pid) of another station that wrote the heartbeat since this one last did, or None. Two stations once
    ran together on a cluster's two login nodes for hours (2026-12-06): each stop request stopped one of them
    and the deploy then started another, and both checked and launched the same work."""
    hb = load_json(os.path.join(RUN, "heartbeat.json"), {})
    if (hb.get("host"), hb.get("pid")) == (HOST, os.getpid()) or hb.get("note") in ("stopped", "once"):
        return None
    return (hb.get("host"), hb.get("pid")) if hb.get("epoch", 0) > max(LAST_BEAT[0], started) else None


# ---------- tasks and researcher runs ----------

def all_tasks():
    for meta_path in sorted(glob.glob(os.path.join(TASKS, "*", ".rcc", "task.json"))):
        task_dir = os.path.dirname(os.path.dirname(meta_path))
        yield task_dir, load_json(meta_path, {})


def save_task(task_dir, meta):
    save_json(os.path.join(task_dir, ".rcc", "task.json"), meta)


REMOTE_PIDS = {}      # host -> (epoch, set of our pids there, or None when the node couldn't be asked)


def remote_pids(host):
    """Our process ids on another login node, one ssh per node per minute (a status call checks every task)."""
    seen = REMOTE_PIDS.get(host)
    if seen and time.time() - seen[0] < 60:
        return seen[1]
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, "ps -o pid= -u $(id -u)"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=20)
        pids = {int(p) for p in r.stdout.split() if p.isdigit()} if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        pids = None
    REMOTE_PIDS[host] = (time.time(), pids)
    return pids


def pid_alive(pid, host):
    """True or False: is this process running, on this login node or (over ssh) another; None when the other node
    can't be asked."""
    if host == HOST:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    pids = remote_pids(host)
    return None if pids is None else pid in pids


def run_state(task_dir):
    """none | active | finished | crashed, for the task's current researcher run. A run whose process is alive is
    active whatever its log says (2026-12-06: claude -p writes a "result" line when it hits the usage limit,
    then waits and carries on; a task's step 9 finished its fits an hour after the station had recorded it as ended,
    while two more researchers were started beside it). A run on the other login node is asked over ssh."""
    pid_file = os.path.join(task_dir, ".rcc", "pid")
    if not os.path.isfile(pid_file):
        return "none"
    parts = open(pid_file).read().split()
    pid, host = int(parts[0]), (parts[1] if len(parts) > 1 else HOST)
    alive = pid_alive(pid, host)
    if alive:
        return "active"
    log = os.path.join(task_dir, ".rcc", "run.jsonl")
    if os.path.isfile(log):
        with open(log, "rb") as f:
            f.seek(max(0, os.path.getsize(log) - 65536))
            if b'"type":"result"' in f.read():
                return "finished"
    return "active" if alive is None else "crashed"     # the other node can't be asked and the log isn't done: wait


def fixes_since_review(task_dir, meta):
    """True when a review exists and every step that ended after it (or is still running) was one the lab master sent
    himself: report-only fixes, by his role, so the card he wrote with that review still stands and the desk keeps
    its choices (2026-12-07: a card's ENCUT and EDIFFG choices vanished while his own report fix ran)."""
    review = os.path.join(task_dir, "REVIEW-labmaster.md")
    if not os.path.isfile(review):
        return False
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(review)))
    later = [s for s in meta.get("steps") or [] if not s.get("ended") or s["ended"] > since]
    return bool(later) and all("the lab master" in (s.get("reason") or "") for s in later)


def report_status(task_dir, role, since=None):
    """The last Status line of REPORT-<role>.md: a later step appends a part with its own Status line, as the hub's
    timeline reads it (2026-12-06: a task's step 5 appended NEEDS_DECISION under part 1's READY, and the first
    line would have marked the task done with two decisions unseen). With since (a step's start stamp): NO_REPORT unless the report was written
    after it, so a run that wrote nothing can't pass an earlier step's report off as its own (2026-12-06: three
    PRC analyses stopped on Claude's usage limit and the desk showed the morning's reports as their results)."""
    path = os.path.join(task_dir, "REPORT-{}.md".format(role))
    if os.path.isfile(path) and since and \
            time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path))) < since:
        return "NO_REPORT"
    if os.path.isfile(path):
        found = None
        with open(path, errors="replace") as f:
            for line in f:                                  # the last Status line: a later step appends its own part
                m = re.match(r"\s*\**Status:\**\s*\**\s*([A-Z_]+)", line)
                if m:
                    found = m.group(1)
        if found:
            return found
    return "NO_REPORT"


# Why a researcher run ended without its work (2026-12-03: "so I know why it failed"). Two tasks sat on
# the desk as NO_REPORT, "reply to the researcher", when Claude's sign-in had expired on both clusters and every run
# stopped on its first turn. The run's last line says why; the desk shows it, with Try again.
SIGN_IN = re.compile(r"authenticat|auth login|setup-token|oauth|not logged in|log ?in again|sign ?in again|/login", re.I)
ENDED = {"error_max_turns": "it reached its turn limit before finishing",
         "error_during_execution": "it stopped with an error during the run"}


def run_error(log, crashed=False):
    """{"text", "sign_in", "turns"} when the run whose stream is `log` (.rcc/run.jsonl, or a history copy) ended in an
    error, else None. A crash (the process died without a result line) gives run.err's last line."""
    if not os.path.isfile(log):
        return None
    with open(log, "rb") as f:
        f.seek(max(0, os.path.getsize(log) - 65536))
        tail = f.read().decode("utf-8", "replace")
    for line in reversed(tail.splitlines()):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("type") != "result":
            continue
        sub = str(r.get("subtype") or "")
        if not r.get("is_error") and not sub.startswith("error"):
            return None
        text = " ".join(str(r.get("result") or ENDED.get(sub) or sub or "the run ended with an error").split())[:400]
        return {"text": text, "sign_in": bool(SIGN_IN.search(text)) or '"authentication_failed"' in tail,
                "turns": r.get("num_turns")}
    if crashed:
        err = os.path.join(os.path.dirname(log), "run.err")
        last = [l.strip() for l in open(err, errors="replace")][-1:] if os.path.isfile(err) else []
        text = "the researcher's process ended without finishing" + (": " + last[0][:300] if last and last[0] else "")
        return {"text": text, "sign_in": bool(SIGN_IN.search(text)), "turns": None}
    return None


def step_logs(task_dir, meta):
    """Step number -> its run's stream: the current .rcc/run.jsonl for the last step, and for earlier ones the copy
    rcc-run archived in .rcc/history/<time it was last written>/ when the next step began (between the step's start
    and the next one's)."""
    steps = meta.get("steps") or []
    logs = {}
    if steps:
        logs[steps[-1]["n"]] = os.path.join(task_dir, ".rcc", "run.jsonl")
    hist = sorted(glob.glob(os.path.join(task_dir, ".rcc", "history", "*", "run.jsonl")))
    flat = lambda s: (s or "").replace("-", "").replace(":", "").replace("T", "-")   # 2026-12-03T05:05:41 -> 20261203-050541
    for a, b in zip(steps, steps[1:]):
        inside = [h for h in hist if flat(a.get("started")) <= os.path.basename(os.path.dirname(h)) <= flat(b.get("started"))]
        if inside:
            logs[a["n"]] = inside[-1]
    return logs


def failed_steps(task_dir, meta):
    """The last steps, newest last, whose runs ended in an error without a report (none while a run is active)."""
    steps = meta.get("steps") or []
    if not steps or run_state(task_dir) == "active":
        return []
    logs, out = step_logs(task_dir, meta), []
    for s in reversed(steps):
        if s.get("report_status") not in ("NO_REPORT", "RUN_FAILED", "CRASHED"):
            break
        err = s.get("run_error") or (run_error(logs[s["n"]], s.get("report_status") == "CRASHED") if s["n"] in logs else None)
        if not err:
            break
        out.insert(0, (s, err))
    return out


def retry_brief(task_dir, failed):
    """Try again: why the failed steps were started and what they were asked, as one follow-up for the same role.
    The reason goes too: it names the job, the station check and the triage folders the step was meant to use."""
    asked = []
    for s, _ in failed:
        path = os.path.join(task_dir, s.get("brief") or "")
        text = open(path, errors="replace").read() if s.get("brief") and os.path.isfile(path) else ""
        head, _, job = text.partition("## Your job")
        why = (s.get("reason") or head.partition("## Why you were started")[2]).strip()
        if why.startswith("Follow-up requested by"):              # says nothing; a follow-up's own job carries it
            why = ""
        asked.append("Step {}: {}{}".format(s["n"], "why it was started: {}\nWhat it was asked: ".format(why) if why else "",
                                            job.strip() or "(its brief is missing)"))
    early = all(e.get("sign_in") or (e.get("turns") or 0) <= 1 for _, e in failed)
    s, it, they = ("s", "them", "they") if len(failed) > 1 else ("", "it", "it")
    return "Your earlier run{0} (step{0} {1}) {2} ({3}), so {4}. Do what {5} asked:\n{6}".format(
        s, ", ".join(str(x["n"]) for x, _ in failed), "couldn't start" if early else "stopped with an error before finishing",
        "Claude wasn't signed in on the cluster" if failed[-1][1].get("sign_in") else failed[-1][1]["text"][:160], "nothing from {} was done".format(it) if early else "check what {} left".format(they),
        they, "\n".join(asked))


# Is Claude signed in on this cluster? Researchers can't start without it. `claude auth status` (a second or two) runs
# from the station's loop, cached in run/claude-auth.json: every 30 min while signed in, every cycle while signed out.
CLAUDE = os.environ.get("CLAUDE_BIN") or os.path.expanduser("~/.local/bin/claude")
AUTH = os.path.join(RUN, "claude-auth.json")


def claude_auth(cfg=None, force=False):
    cached = load_json(AUTH, {})
    age = time.time() - cached.get("epoch", 0)
    if not force and cached and age < (1800 if cached.get("signed_in") else 60 * (cfg or DEFAULTS)["poll_minutes"] - 10):
        return cached
    try:
        out = subprocess.run([CLAUDE, "auth", "status"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, timeout=60)
        data = json.loads(out.stdout[out.stdout.index("{"):])
        now = {"signed_in": bool(data.get("loggedIn")), "method": data.get("authMethod")}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        now = {"signed_in": None, "note": "couldn't check: {}".format(exc)[:200]}
    now.update(time=stamp(), epoch=time.time())
    save_json(AUTH, now)
    return now


def job_ids(task_dir):
    ids = []
    path = os.path.join(task_dir, ".rcc", "jobs.tsv")
    if os.path.isfile(path):
        for line in open(path):
            first = line.split("\t", 1)[0].strip()
            if first.isdigit() and first not in ids:
                ids.append(first)
    return ids


def submitted_dirs(task_dir):
    """Job id -> folder it was submitted from ('' = the task folder), from .rcc/jobs.tsv."""
    dirs = {}
    path = os.path.join(task_dir, ".rcc", "jobs.tsv")
    if os.path.isfile(path):
        for line in open(path):
            parts = line.rstrip("\n").split("\t")
            if len(parts) > 2 and parts[0].strip().isdigit() and parts[2].startswith("sbatch "):
                dirs[parts[0].strip()] = os.path.dirname(parts[2].split()[1])
    return dirs


def batches(task_dir):
    """Job id -> every id approved with it (several sbatch lines from one submit.txt), from the
    "batch <first id>" column of .rcc/jobs.tsv. Single jobs map to themselves."""
    groups, of = {}, {}
    path = os.path.join(task_dir, ".rcc", "jobs.tsv")
    if os.path.isfile(path):
        for line in open(path):
            parts = line.rstrip("\n").split("\t")
            jid = parts[0].strip()
            if not jid.isdigit():
                continue
            m = re.match(r"batch (\d+)$", parts[3].strip()) if len(parts) > 3 else None
            key = m.group(1) if m else jid
            if jid not in groups.setdefault(key, []):
                groups[key].append(jid)
            of[jid] = key
    return {jid: groups[key] for jid, key in of.items()}


def last_runs(task_dir):
    """Folder ('' = the task folder) -> when its last job ran: its sbatch time in .rcc/jobs.tsv or, once
    the job ended, when the station checked it (.rcc/checks/<id>.json). Outputs the job copied back are
    older than that, so only a later file there is a revision."""
    runs, group = {}, batches(task_dir)
    path = os.path.join(task_dir, ".rcc", "jobs.tsv")
    if os.path.isfile(path):
        for line in open(path):
            parts = line.rstrip("\n").split("\t")
            jid = parts[0].strip()
            if len(parts) < 3 or not jid.isdigit() or not parts[2].startswith("sbatch "):
                continue
            try:
                t = time.mktime(time.strptime(parts[1].strip(), "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                t = time.time()                                 # unreadable time: as if it just ran
            for j in group.get(jid, [jid]):                     # a batch is checked once, under one of its ids
                check = os.path.join(task_dir, ".rcc", "checks", "{}.json".format(j))
                if os.path.isfile(check):
                    t = max(t, os.path.getmtime(check))
            d = os.path.dirname(parts[2].split()[1])
            runs[d] = max(runs.get(d, 0), t)
    return runs


# sbatch options a submit.txt line may set: sizing only. The script is always the folder's job.sh.
SUBMIT_OPTS = re.compile(r"^(--array|-a|--ntasks-per-node|--ntasks|-n|--nodes|-N|--cpus-per-task|-c|--mem|"
                         r"--mem-per-cpu|--time|-t|--partition|-p|--job-name|-J)(=[\w.:,%\[\]-]+)?$")


def submit_lines(work):
    """sbatch options for each job in work/submit.txt, one job per line, for a job.sh whose parts need
    different sizes (a scaling test: 16 to 128 cores). [] when there is no submit.txt."""
    path = os.path.join(work, "submit.txt")
    if not os.path.isfile(path):
        return []
    jobs = []
    for n, line in enumerate(open(path, errors="replace"), 1):
        words = shlex.split(line.split("#", 1)[0])
        if words[:1] == ["sbatch"]:
            words = words[1:]
        if words[-1:] == ["job.sh"]:
            words = words[:-1]
        if not words:
            continue
        opts, i = [], 0
        while i < len(words):
            m = SUBMIT_OPTS.match(words[i])
            if not m:
                raise ValueError("submit.txt line {}: {!r} isn't an allowed option (sizing options only)".format(n, words[i]))
            if m.group(2):
                opts.append(words[i])
                i += 1
            elif i + 1 < len(words) and re.match(r"^[\w.:,%\[\]][\w.:,%\[\]-]*$", words[i + 1]):
                opts += words[i:i + 2]
                i += 2
            else:
                raise ValueError("submit.txt line {}: {} needs a value".format(n, words[i]))
        jobs.append(opts)
    if len(jobs) > 64:
        raise ValueError("submit.txt has {} lines; at most 64".format(len(jobs)))
    return jobs


def sbatch(work, opts, test=False):
    """Job id (or, with test, Slurm's estimate line) for sbatch [--test-only] <opts> job.sh in work."""
    out = subprocess.run(["sbatch"] + (["--test-only"] if test else []) + opts + ["job.sh"], cwd=work,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    if test:
        if out.returncode != 0:
            raise ValueError("sbatch {}: {}".format(" ".join(opts), " ".join(out.stdout.split())[:300]))
        return out.stdout.strip()
    m = re.search(r"Submitted batch job (\d+)", out.stdout)
    if not m:
        raise RuntimeError(out.stdout.strip())
    return m.group(1)


def triage_fix_dir(task_dir):
    """The newest triage-<n>/ with a job.sh that was never submitted: the fix a triage step prepared."""
    done = set(submitted_dirs(task_dir).values())
    found = [(int(m.group(1)), d) for d in os.listdir(task_dir)
             for m in [re.match(r"triage-(\d+)$", d)]
             if m and d not in done and os.path.isfile(os.path.join(task_dir, d, "job.sh"))]
    return max(found)[1] if found else None


def newest_input(task_dir, top):
    """Newest file time in a job's folder, skipping other jobs' folders, archives and analysis."""
    t = 0
    for r, ds, fs in os.walk(top):
        ds[:] = [d for d in ds if not d.startswith((".", "archive", "analysis", "refs"))
                 and not (r == task_dir and os.path.isfile(os.path.join(r, d, "job.sh")))]
        t = max([t] + [os.path.getmtime(os.path.join(r, f)) for f in fs        # reports aren't inputs
                       if not f.startswith(("slurm-", "REPORT-", "SUMMARY-", "REVIEW-", "."))])
    return t


def prepared_dir(task_dir, meta):
    """The folder whose job.sh the last setup or triage step prepared, relative to the task ('.' for
    the task folder), or (None, why). Never-submitted job scripts come first (a new scan-1H-low/ or
    triage-1/); otherwise the one whose files changed during that step and after its last job ran
    (inputs revised in place). A folder that ran and is unchanged since never counts: T023's
    triage-2/ was made during the step, so it was offered and resubmitted again (2026-10-16)."""
    done, ran = set(submitted_dirs(task_dir).values()), last_runs(task_dir)
    started = (meta.get("steps") or [{}])[-1].get("started")
    since = time.mktime(time.strptime(started, "%Y-%m-%dT%H:%M:%S")) if started else 0
    jobs = []
    for root, dirs, files in os.walk(task_dir):
        rel = os.path.relpath(root, task_dir)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("analysis", "refs") and rel.count(os.sep) < 1]
        if "job.sh" in files:
            d = "" if rel == "." else rel
            jobs.append((d, newest_input(task_dir, root) >= max(since, ran.get(d, 0))))
    fresh = [d for d, _ in jobs if d not in done]
    if len(fresh) > 1:
        fresh = [d for d, ch in jobs if d not in done and ch] or fresh
    if len(fresh) == 1:
        return (fresh[0] or "."), None
    if len(fresh) > 1:
        return None, "several job scripts were never submitted ({}); reply to the researcher to say which".format(", ".join(d or "." for d in fresh))
    changed = [d for d, ch in jobs if ch]
    if len(changed) == 1:
        return (changed[0] or "."), None
    return None, "the last {} step prepared no new job script, and none changed since its job ran; reply to the researcher".format(
        (meta.get("steps") or [{}])[-1].get("role", "setup"))


# ---------- frozen jobs (2026-12-06) ----------
# A pair job: one of its 26 VASP processes was killed for memory at 17:54, the other 25 waited for it, and
# Slurm said RUNNING for 20 hours while nothing was written; the station only acts on jobs that ended. Each cycle a
# running job is flagged frozen when its Slurm log shows an OOM kill, or when neither its Slurm log nor anything of
# the task in scratch changed for FROZEN_HOURS. The desk then offers Cancel the frozen job (scancel that job only;
# the next cycle checks what it left and starts triage, as after any failure) or Keep running.
FROZEN_HOURS = 3
OOM_KILL = re.compile(r"oom[_-]kill|Out Of Memory", re.I)
# A crash the job never recovered from (2026-12-06: "Cannot open file 'CHGCAR': No such device", a
# few ranks never exited, and the job sat 9 h at RUNNING). Job scripts retry once, so a crash message alone isn't
# frozen: it is when the log has then been silent for CRASH_QUIET.
CRASHED = re.compile(r"Fortran runtime error|Error termination|Job step aborted|PMI_Abort|forrtl: severe|"
                     r"Segmentation fault|srun: error: .*(?:Exited with exit code|Killed)")
CRASH_QUIET = 15 * 60


def scratch_runs():
    """RCC_SCRATCH_RUNS from config/local.env (where job.sh runs staged calculations), or None."""
    try:
        for line in open(os.path.join(RCC_HOME, "config", "local.env")):
            m = re.match(r"\s*(?:export\s+)?RCC_SCRATCH_RUNS=[\"']?([^\"'\s]+)", line)
            if m:
                return m.group(1)
    except OSError:
        pass
    return None


def owner():
    """RCC_OWNER from config/local.env (hub/deploy.sh adds it from site.env): whom a waiting task waits for."""
    try:
        for line in open(os.path.join(RCC_HOME, "config", "local.env")):
            m = re.match(r'\s*(?:export\s+)?RCC_OWNER="([^"]*)"', line)
            if m and m.group(1):
                return m.group(1)
    except OSError:
        pass
    return "PI"


def newest_mtime(paths, depth=3, limit=5000):
    """The newest modification time among these files and the files under these folders (to depth), 0 if none."""
    best, seen, stack = 0, 0, [(p, 0) for p in paths]
    while stack and seen < limit:
        p, d = stack.pop()
        try:
            if os.path.isdir(p):
                if d < depth:
                    stack += [(os.path.join(p, e), d + 1) for e in os.listdir(p)]
                continue
            best, seen = max(best, os.path.getmtime(p)), seen + 1
        except OSError:
            continue
    return best


def element_scratch(task_dir, log, root):
    """The scratch folders of the calculations one array element runs (from its job.sh, plan.job_groups), so a
    quiet element is judged on its own files: one element waited 9 h for the other cells to stop writing."""
    m = re.match(r"slurm-\d+_(\d+)\.out$", os.path.basename(log))
    if not m or not root:
        return None
    work = os.path.dirname(log)
    script = os.path.join(work, "job.sh")
    if not os.path.isfile(script):
        return None
    dirs = [{"dir": d} for d in vasp_check.calc_dirs(work)]
    groups = plan.job_groups(open(script, errors="replace").read(), work, dirs) or {}
    mine = groups.get(int(m.group(1)))
    if not mine or None in groups:
        return None
    return [os.path.join(root, os.path.basename(task_dir), os.path.relpath(x["dir"], task_dir)) for x in mine]


QUIET_BUSY_HOURS = 12
CPU_SEEN = {}          # job or array element id -> (epoch, {step: CPU seconds}) at the station's last look


def in_queue(bases):
    """{job or array element id: raw job id} for what is still in Slurm's queue (squeue), None when squeue can't say.
    An array counts as running while any element runs, so its finished elements must be told apart (the user,
    2026-12-07: an array's elements 0 and 1 finished at 03:44 and 03:46 and were flagged frozen at 03:55)."""
    try:
        p = subprocess.run(["squeue", "-h", "-j", ",".join(sorted(bases)), "-o", "%i %A"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, universal_newlines=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return dict(line.split()[:2] for line in p.stdout.splitlines() if len(line.split()) >= 2)


def cpu_activity(ids, now, queue=None):
    """{id: "busy" | "idle" | "first" | None} for running jobs or array elements (35994810_2): busy when one of its
    Slurm steps used more CPU time since the station's last look, first on the first look, None when Slurm can't say.
    A quiet job whose CPUs are busy is computing, or spinning in an MPI hang (MPI busy-waits), so it gets
    QUIET_BUSY_HOURS before it is flagged, not FROZEN_HOURS (2026-12-07: a pw.x bands run, one k-point per
    node group and nothing written until it's done, were flagged after 3 h with every core busy)."""
    raw = queue if queue is not None else (in_queue({i.split("_")[0] for i in ids}) or {})
    result = {}
    for i in ids:
        r = raw.get(i) or (i if "_" not in i else None)
        steps = {}
        try:
            out = subprocess.run(["sstat", "-n", "-P", "-a", "-o", "JobID,AveCPU", "-j", r], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, universal_newlines=True, timeout=30).stdout if r else ""
            for line in out.splitlines():
                step, _, cpu = line.partition("|")
                # Only this job's own steps: sstat on an array's own id lists every element's. Slurm reports
                # nonsense for .extern.
                if cpu.strip() and step.split(".")[0] == r and not step.endswith(".extern"):
                    steps[step] = seconds(cpu.strip().split(".")[0])
        except (OSError, subprocess.TimeoutExpired, ValueError):
            steps = {}
        before = CPU_SEEN.get(i)
        if steps:
            CPU_SEEN[i] = (now, steps)
        if not steps:
            result[i] = None
        elif not before:
            result[i] = "first"
        else:
            result[i] = "busy" if any(cpu > before[1].get(step, -1) + 60 for step, cpu in steps.items()) else "idle"
    return result


def frozen_jobs(task_dir, jid, row, now=None):
    """{job id to cancel: why} for a running job that looks frozen. An array's elements are judged one by one from
    their own Slurm logs (slurm-<id>_<n>.out) and their own scratch folders, so a healthy element is never cancelled
    with a frozen one."""
    now, base = now or time.time(), jid.split("_")[0]
    logs = sorted(set(glob.glob(os.path.join(task_dir, "slurm-{}*.out".format(base))) +
                      glob.glob(os.path.join(task_dir, "*", "slurm-{}*.out".format(base)))))
    queue = in_queue({base}) if any("_" in os.path.basename(x) for x in logs) else None
    ended = lambda e: queue is not None and "_" in e and e not in queue      # an array element that has finished
    out = {}
    for log in logs:
        m = re.match(r"slurm-(\d+(?:_\d+)?)\.out$", os.path.basename(log))
        if not m or m.group(1).split("_")[0] != base or ended(m.group(1)):
            continue
        try:
            with open(log, errors="replace") as f:
                f.seek(max(0, os.path.getsize(log) - 200000))
                tail = f.read()
        except OSError:
            continue
        if OOM_KILL.search(tail):
            out[m.group(1)] = "a process was killed for running out of memory (its Slurm log says so), yet Slurm still shows it running"
        elif CRASHED.search(tail[-20000:]) and now - os.path.getmtime(log) > CRASH_QUIET:
            line = [l for l in tail[-20000:].splitlines() if CRASHED.search(l)][-1].strip()[:140]
            out[m.group(1)] = "it crashed (\"{}\") and its log has been silent for {:.0f} min, yet Slurm still shows it running".format(
                line, (now - os.path.getmtime(log)) / 60)
    if seconds(row.get("elapsed") or "0") < FROZEN_HOURS * 3600:
        return out
    root = scratch_runs()
    last_scratch = newest_mtime([os.path.join(root, os.path.basename(task_dir))]) if root else 0
    quiet = {}                                          # id -> (hours quiet, what was quiet)
    for log in logs:
        m = re.match(r"slurm-(\d+(?:_\d+)?)\.out$", os.path.basename(log))
        if not m or m.group(1) in out or ended(m.group(1)):
            continue
        try:
            own = element_scratch(task_dir, log, root)
        except Exception:                               # an unreadable job.sh: judge on the whole task's scratch
            own = None
        last = newest_mtime(own) if own and any(os.path.isdir(x) for x in own) else last_scratch
        q = now - max(os.path.getmtime(log), last)
        if q > FROZEN_HOURS * 3600:
            quiet[m.group(1)] = (q / 3600, "its Slurm log and {} in scratch".format("its own folders" if own else "the task's files"))
    if not logs and last_scratch and now - last_scratch > FROZEN_HOURS * 3600:
        quiet[jid] = ((now - last_scratch) / 3600, "the task's scratch folder")
    cpu = cpu_activity(sorted(quiet), now, queue) if quiet else {}
    for i, (hours, what) in quiet.items():
        if cpu.get(i) == "first" or (cpu.get(i) == "busy" and hours < QUIET_BUSY_HOURS):
            continue                                    # computing without writing (or not yet measured)
        if cpu.get(i) == "busy":
            out[i] = ("nothing it writes has changed for {:.0f} h ({}), though its CPUs are busy: a very long step, "
                      "or processes spinning in a hang").format(hours, what)
        else:
            out[i] = "nothing it writes has changed for {:.0f} h ({}){}".format(
                hours, what, ", and its CPU time isn't growing" if cpu.get(i) == "idle" else "")
    return out


def mark_frozen(task_dir, found):
    """Record (or clear) the task's frozen jobs in task.json; a job the user chose to keep running is never flagged again."""
    path = os.path.join(task_dir, ".rcc", "task.json")
    meta = load_json(path, {})
    kept = set(meta.get("frozen_kept") or [])
    now = {j: w for j, w in found.items() if j not in kept}
    old = meta.get("frozen")
    if now and (not old or sorted(old.get("jobs") or []) != sorted(now)):
        meta["frozen"] = {"jobs": sorted(now), "why": "; ".join(sorted(set(now.values()))), "since": (old or {}).get("since") or stamp()}
        save_task(task_dir, meta)
        event("job_frozen", task=meta.get("id"), jobs=sorted(now), detail=meta["frozen"]["why"][:300])
    elif not now and old:
        meta.pop("frozen", None)
        save_task(task_dir, meta)


def keep_reports(task_dir, meta):
    """Copy every REPORT-<role>.md and SUMMARY-<role>.json to .rcc/reports/<role>-step<n>.md/.json
    before a new step can replace them. n is the last step of that role that started before the file
    was written; existing copies are never overwritten."""
    for path in glob.glob(os.path.join(task_dir, "REPORT-*.md")) + glob.glob(os.path.join(task_dir, "SUMMARY-*.json")):
        name = os.path.basename(path)
        role, ext = name.split("-", 1)[1].rsplit(".", 1)
        written = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))
        steps = [s["n"] for s in meta.get("steps", []) if s.get("role") == role and s.get("started", "") <= written]
        if not steps:
            continue
        dest = os.path.join(task_dir, ".rcc", "reports", "{}-step{}.{}".format(role, steps[-1], ext))
        if not os.path.exists(dest):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(path, dest)


def fix_structures(task_dir):
    """A summary's 3D-viewer structure must sit under analysis/, the only folder the Mac fetches besides the reports
    and summaries (2026-12-06: a setup card pointed at pair-up/relax/POSCAR and the viewer showed a 404;
    another had scf/POSCAR). If a summary names a POSCAR, CONTCAR or .vasp file elsewhere in the task, copy it to
    analysis/<its path, dashed>.vasp and point the summary there. Returns [(old, new)] for what it moved."""
    moved, top = [], os.path.realpath(task_dir)
    for path in glob.glob(os.path.join(task_dir, "SUMMARY-*.json")):
        with open(path) as f:
            summ = json.load(f)
        st = summ.get("structure")
        rel = st.get("file") if isinstance(st, dict) else None
        if not isinstance(rel, str) or not rel.strip() or rel.startswith("analysis/"):
            continue
        src = os.path.realpath(os.path.join(task_dir, rel))
        base = os.path.basename(rel)
        if not src.startswith(top + os.sep) or not os.path.isfile(src) or \
                not (re.match(r"(POSCAR|CONTCAR)", base, re.I) or base.lower().endswith((".vasp", ".poscar"))):
            continue
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.splitext(rel)[0] if base.lower().endswith((".vasp", ".poscar"))
                      else rel).strip("-.") or "structure"
        new = "analysis/{}.vasp".format(name)
        os.makedirs(os.path.join(task_dir, "analysis"), exist_ok=True)
        shutil.copy2(src, os.path.join(task_dir, new))
        st["file"] = new
        with open(path + ".tmp", "w") as f:
            json.dump(summ, f, indent=1, ensure_ascii=False)
        os.replace(path + ".tmp", path)
        moved.append((rel, new))
    return moved


def launch(task_dir, meta, role, instructions, reason, cfg):
    """Write a step brief and start a researcher on it via bin/rcc-run."""
    try:
        keep_reports(task_dir, meta)
    except Exception as exc:                                    # a failed copy must not block the step
        event("error", task=meta.get("id"), detail="keeping reports: {}".format(exc))
    steps = meta.setdefault("steps", [])
    number = len(steps) + 1
    rel = os.path.join(".rcc", "steps", "{:02d}-{}.md".format(number, role))
    os.makedirs(os.path.join(task_dir, ".rcc", "steps"), exist_ok=True)
    with open(os.path.join(task_dir, rel), "w") as f:
        f.write("# {}, step {}: {}\n\n## Why you were started\n{}\n\n## Your job\n{}\n".format(
            meta.get("id", os.path.basename(task_dir)), number, role, reason, instructions))
    step_cfg = meta.get("plan", {}).get("roles", {}).get(role, {})
    cmd = [RCC_RUN, task_dir, role, step_cfg.get("model", cfg["model"]),
           step_cfg.get("effort", cfg["role_effort"].get(role, cfg["effort"])), rel]
    out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         universal_newlines=True)
    ok = out.returncode == 0
    if not ok and "already active" in out.stdout:      # another run still works here: keep the request queued,
        os.remove(os.path.join(task_dir, rel))          # record no step (a step 12 once began and never ended)
        event("researcher_deferred", task=meta.get("id"), role=role, detail=out.stdout.strip()[-200:])
        return False
    steps.append({"n": number, "role": role, "brief": rel, "started": stamp(),
                  "reason": reason, "ok": ok})
    meta["status"] = "working" if ok else "waiting_owner"
    save_task(task_dir, meta)
    event("researcher_started" if ok else "error", task=meta.get("id"), role=role,
          detail=out.stdout.strip()[-300:])
    return ok


# ---------- jobs ----------

def job_records(state):
    """Every control-center job for status and the UI: the station's record, or SUBMITTED while sacct
    hasn't returned a row for it yet (just approved, or the sacct query failed)."""
    rows = {jid: dict(rec) for jid, rec in state["jobs"].items()}
    for task_dir, meta in all_tasks():
        for jid in job_ids(task_dir):
            rows.setdefault(jid, {"state": "SUBMITTED", "task": meta.get("id")})
    return rows


SACCT_FAILING = [False]      # log a failing sacct once when it starts and once when it recovers


def seconds(elapsed):
    """Slurm [D-]HH:MM:SS (or MM:SS) as seconds."""
    days, _, clock = elapsed.rpartition("-")
    total = 0
    for part in clock.split(":"):
        total = total * 60 + int(part or 0)
    return total + 86400 * int(days or 0)


def sacct(ids):
    """State per submitted job id. sacct lists an array job as its elements (<id>_3, or
    <id>_[4-10] while pending), so those fold into the parent id: it ends only when every
    element has, and it is COMPLETED only if every element is."""
    if not ids:
        return {}
    out = subprocess.run(["sacct", "-X", "-n", "-P", "-j", ",".join(ids),
                          "-o", "JobID,State,ExitCode,Elapsed"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if (out.returncode != 0) != SACCT_FAILING[0]:
        SACCT_FAILING[0] = out.returncode != 0
        event("error" if SACCT_FAILING[0] else "sacct_recovered",
              detail="sacct failed (exit {}): {}".format(out.returncode, out.stderr.strip()[:200]) if SACCT_FAILING[0] else "")
    info, arrays = {}, {}
    for line in out.stdout.splitlines():
        fields = line.split("|")
        if len(fields) != 4:
            continue
        jid, _, element = fields[0].partition("_")
        if jid not in ids:
            continue
        row = {"state": fields[1].split()[0], "exit": fields[2], "elapsed": fields[3]}
        if element:
            arrays.setdefault(jid, {})[element] = row
        else:
            info[jid] = row
    for jid, rows in arrays.items():
        order = sorted(rows, key=lambda e: (not e.isdigit(), int(e) if e.isdigit() else 0, e))
        live = [rows[e]["state"] for e in order if rows[e]["state"] not in TERMINAL]
        bad = [e for e in order if rows[e]["state"] != "COMPLETED"]
        longest = max((rows[e]["elapsed"] for e in order), key=seconds)
        if live:
            state = "RUNNING" if "RUNNING" in live else live[0]
        else:
            state = rows[bad[0]]["state"] if bad else "COMPLETED"
        note = "array of {}: {}".format(len(order), "all COMPLETED" if not bad else "; ".join(
            "element {} {} (exit {})".format(e, rows[e]["state"], rows[e]["exit"]) for e in bad))
        info[jid] = {"state": state, "exit": rows[bad[0]]["exit"] if bad else "0:0",
                     "elapsed": longest, "array": note, "elements": rows}
    return info


def job_chain(task_dir, job_id):
    """The task's jobs up to and including job_id, newest first, one id per batch (its first: the one checked)."""
    ids, batch = job_ids(task_dir), batches(task_dir)
    if job_id not in ids:
        return [job_id]
    chain = []
    for jid in reversed(ids[:ids.index(job_id) + 1]):
        key = batch.get(jid, [jid])[0]                  # jobs approved together are one round
        if key not in chain:
            chain.append(key)
    return chain


def clean_stop_of(task_dir, job_id):
    """Whether the station's check of a job found a clean stop before the time limit (vasp_check's clean_stop)."""
    return bool(load_json(os.path.join(task_dir, ".rcc", "checks", "{}.json".format(job_id)), {}).get("clean_stop"))


def triage_rounds(task_dir, job_id):
    """How many triage fixes in a row led to this job: 0 for a job set up fresh (task folder, scan-1H-low/,
    checks/), 1 for the first fix (triage-1/), and so on. So the triage limit counts per job, not per
    task: a task that once used its rounds still gets triage for its next new calculation. A triage-<n>/ job
    that continued a clean stop before the time limit isn't a fix and doesn't count (2026-10-17)."""
    dirs, chain = submitted_dirs(task_dir), job_chain(task_dir, job_id)
    if job_id not in job_ids(task_dir):
        return 0
    rounds = 0
    for i, key in enumerate(chain):
        if not re.match(r"triage-\d+$", dirs.get(key, "")):
            break
        if i + 1 < len(chain) and clean_stop_of(task_dir, chain[i + 1]):
            continue                                    # a continuation, not a fix
        rounds += 1
    return rounds


def continuation_stop(task_dir, job_id, result, cfg):
    """For a job that stopped cleanly before its time limit: (clean stops in a row ending with it, why the task must
    wait for the user or None). Clean stops don't use triage rounds, so two safety stops keep a run that never converges
    from going on by itself: max_clean_stops in a row, and a continuation that lowered a relaxation's energy by less
    than min_progress_eV (VASP relaxations stopped by LSTOP alone, QE relaxations; not MD, not after LABORT)."""
    chain = job_chain(task_dir, job_id)
    n = 1
    for key in chain[1:]:
        if not clean_stop_of(task_dir, key):
            break
        n += 1
    if n >= cfg["max_clean_stops"]:
        return n, "{} clean stops in a row before the time limit without converging (the limit is {}); needs {}".format(
            n, cfg["max_clean_stops"], owner())
    if n == 1:
        return n, None
    dirs = submitted_dirs(task_dir)

    def by_name(check, sub):                            # calculation folder relative to the folder its job ran from
        return {c["dir"][len(sub) + 1:] if sub and c["dir"].startswith(sub + "/") else c["dir"]: c
                for c in check.get("calcs") or []}
    before = by_name(load_json(os.path.join(task_dir, ".rcc", "checks", "{}.json".format(chain[1])), {}), dirs.get(chain[1], ""))
    stuck = []
    for name, c in sorted(by_name(result, dirs.get(job_id, "")).items()):
        b = before.get(name) or {}
        if c.get("clean_stop") != "relax" or c.get("energy_eV") is None or b.get("energy_eV") is None \
                or "LABORT" in "{}{}".format(c.get("stopped_before_limit"), b.get("stopped_before_limit")):
            continue
        if c["energy_eV"] > b["energy_eV"] - cfg["min_progress_eV"]:
            stuck.append("{} {} eV after {} eV".format(name, c["energy_eV"], b["energy_eV"]))
    if stuck:
        return n, "the continuation didn't lower the energy by {:g} meV ({}); needs {}".format(
            1000 * cfg["min_progress_eV"], "; ".join(stuck), owner())
    return n, None


def batch_info(ids, info):
    """One sacct-like row for jobs approved together: COMPLETED only if every one is."""
    if len(ids) == 1:
        return info[ids[0]]
    bad = [j for j in ids if info[j]["state"] != "COMPLETED"]
    note = "{} jobs: {}".format(len(ids), "all COMPLETED" if not bad else "; ".join(
        "{} {} (exit {}){}".format(j, info[j]["state"], info[j]["exit"], ", " + info[j]["array"] if info[j].get("array") else "")
        for j in bad))
    return {"state": info[bad[0]]["state"] if bad else "COMPLETED", "exit": info[bad[0]]["exit"] if bad else "0:0",
            "elapsed": max((info[j]["elapsed"] for j in ids), key=seconds), "array": note}


def stage_back(task_dir, ids, sub, state):
    """After a job ends, in any state: copy back the outputs its own stage-out missed, then clear the RUNNING marker it
    left. At the time limit Slurm kills job.sh's EXIT trap 30 s after its TERM: one job got only XDATCAR
    back, OUTCAR, OSZICAR and CONTCAR stayed in scratch, RUNNING stayed, and the check said "No OUTCAR"
    (2026-10-02). rcc-stage out runs for the job's calculation folders, for files changed since the job was submitted (its
    own outputs, never an older run's), here on the login node (file copies only). The marker goes only when no other job
    of the task is still queued or running. Returns {"copied": [...], "running_removed": [...]} (plus "note" when rcc-stage
    failed), or None when there was nothing to do."""
    sent = []
    path = os.path.join(task_dir, ".rcc", "jobs.tsv")
    for line in open(path) if os.path.isfile(path) else []:
        parts = line.rstrip("\n").split("\t")
        if len(parts) > 1 and parts[0].strip() in ids:
            try:
                sent.append(time.mktime(time.strptime(parts[1].strip(), "%Y-%m-%dT%H:%M:%S")))
            except ValueError:
                pass
    work = os.path.join(task_dir, sub) if sub else task_dir
    dirs = [os.path.relpath(d, task_dir) for d in vasp_check.calc_dirs(work)] if os.path.isdir(work) else []
    done = {"copied": [], "running_removed": []}
    if sent and dirs:                                   # no sbatch time: never guess which scratch files are this job's
        try:
            out = subprocess.run([RCC_STAGE, "out", "--since", str(int(min(sent)) - 120), "--list"] + dirs, cwd=task_dir,
                                 env=dict(os.environ, SLURM_SUBMIT_DIR=task_dir), stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, universal_newlines=True, timeout=900)
            done["copied"] = [l.strip() for l in out.stdout.splitlines() if l.strip()]
            if out.returncode != 0:
                done["note"] = "rcc-stage out: " + " ".join(out.stderr.split())[-300:]
        except (OSError, subprocess.SubprocessError) as exc:
            done["note"] = "rcc-stage out: {}".format(exc)[:300]
    if not live_jobs(task_dir, state, skip=ids):
        for d in sorted({sub or "."} | set(dirs)):
            marker = os.path.normpath(os.path.join(task_dir, d, "RUNNING"))
            if os.path.isfile(marker):
                os.remove(marker)
                done["running_removed"].append(d)
    return done if done["copied"] or done["running_removed"] or done.get("note") else None


def live_jobs(task_dir, state, skip=()):
    """The task's jobs not handled and not ended, by the station's last sacct (a job sacct hasn't listed yet counts)."""
    return [j for j in job_ids(task_dir) if j not in skip and not state["jobs"].get(j, {}).get("handled")
            and state["jobs"].get(j, {}).get("state", "PENDING") not in TERMINAL]


def on_job_finished(task_dir, meta, job_id, info, state, cfg, others=()):
    """others: the jobs approved with job_id (one submit.txt), all ended; checked and routed as one. Outputs the
    job's stage-out missed are copied back first (stage_back)."""
    sub = submitted_dirs(task_dir).get(job_id, "")
    try:
        recovered = stage_back(task_dir, [job_id] + list(others), sub, state)
    except Exception as exc:                    # a failed repair must not stop the check
        recovered = {"copied": [], "running_removed": [], "note": "repair: {}".format(exc)[:300]}
    if recovered:
        event("stage_out_repaired" if not recovered.get("note") else "error", task=meta.get("id"), job=job_id,
              detail="; ".join(x for x in (
                  "copied back {}".format(", ".join(recovered["copied"])) if recovered["copied"] else "",
                  "removed stale RUNNING in {}".format(", ".join("the task folder" if d == "." else d for d in recovered["running_removed"]))
                  if recovered["running_removed"] else "",
                  recovered.get("note", "")) if x))
    result = vasp_check.check(task_dir, job_id, info["state"], info["exit"],
                              sub=sub, kind=meta.get("kind", ""), also=others, code=meta.get("code") or "")
    if recovered:
        result["recovered"] = recovered
    os.makedirs(os.path.join(task_dir, ".rcc", "checks"), exist_ok=True)
    save_json(os.path.join(task_dir, ".rcc", "checks", "{}.json".format(job_id)), result)
    for jid in [job_id] + list(others):
        try:                                    # the lab-wide ledger used to size future jobs
            if not others:
                usage.record(task_dir, jid, result)
                continue
            rows = usage.sacct_rows(jid)        # each job of a batch ran its own folders
            mine = set(usage.element_dirs(task_dir, jid, [c["dir"] for c in result["calcs"]], rows).values())
            if mine:
                usage.record(task_dir, jid, {"calcs": [c for c in result["calcs"] if c["dir"] in mine]}, rows)
        except Exception as exc:  # the ledger must never stop the station
            event("error", task=meta.get("id"), job=jid, detail="usage ledger: {}".format(exc))
    text = vasp_check.summary(result)
    event("job_finished", task=meta.get("id"), job=job_id, converged=result["converged"],
          detail=text)
    plan = meta.get("plan", {})
    ended = "{}, elapsed {}".format(info["state"], info["elapsed"])
    if info.get("array"):
        ended = "{}; longest element {}".format(info["array"], info["elapsed"])
    reason = "{} {} ended ({}). Station check: {}\nFull check: .rcc/checks/{}.json".format(
        "Jobs" if others else "Job", ", ".join([job_id] + list(others)), ended, text, job_id)
    if result["converged"]:
        step = plan.get("on_success")
    else:
        step = plan.get("on_failure")
        why = None
        if result.get("clean_stop"):                    # continue it; it doesn't use a triage round
            n, why = continuation_stop(task_dir, job_id, result, cfg)
            reason += ("\nIt stopped cleanly before its time limit (clean stop {} in a row; the task waits for {} at {}, "
                       "or when a continuation doesn't lower a relaxation's energy). Propose a continuation: it doesn't use "
                       "one of the {} triage rounds.".format(n, owner(), cfg["max_clean_stops"], cfg["max_triage_rounds"]))
        else:
            rounds = triage_rounds(task_dir, job_id)
            if rounds >= cfg["max_triage_rounds"]:
                why = "{} triage fixes of this job already failed; needs {}".format(rounds, owner())
        if step and why:
            meta["status"] = "waiting_owner"
            save_task(task_dir, meta)
            event("escalation", task=meta.get("id"), job=job_id, detail=why)
            return
    if step:
        state["queue"].append({"task": task_dir, "role": step["role"],
                               "instructions": step["instructions"], "reason": reason})
        meta["status"] = "queued"
    else:
        meta["status"] = "done" if result["converged"] else "waiting_owner"
    save_task(task_dir, meta)


# ---------- approvals from the hub ----------

def process_inbox(state):
    inbox = os.path.join(RUN, "inbox")
    for path in sorted(glob.glob(os.path.join(inbox, "*.json"))):
        item = load_json(path, {})
        verdict = "failed"
        try:
            if item.get("action") == "run":
                task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
                if not os.path.isfile(os.path.join(task_dir, ".rcc", "task.json")):
                    raise ValueError("no such task " + item["task"])
                if item.get("role") not in ("setup", "analysis", "triage"):
                    raise ValueError("unknown role {!r}".format(item.get("role")))
                state["queue"].append({"task": task_dir, "role": item["role"],
                                       "instructions": item["instructions"],
                                       "reason": "Follow-up requested by {}.".format(
                                           item.get("requested_by", owner()))})
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
                meta["status"] = "queued"
                save_task(task_dir, meta)
                event("follow_up_queued", task=item["task"], role=item["role"])
                verdict = "done"
                os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
                os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))
                continue
            if item.get("action") == "cancel":
                # The user stops a task: its running and pending jobs (marked handled, so the station never
                # treats them as failed and starts no triage) and any researcher run still queued for it.
                # A task with no jobs is simply closed (2026-12-03). The task waits as "cancelled";
                # a reply reopens it. Not while a researcher is working on it.
                task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
                if not os.path.isfile(os.path.join(task_dir, ".rcc", "task.json")):
                    raise ValueError("no such task " + item["task"])
                if run_state(task_dir) == "active":
                    raise ValueError("a researcher is working on it right now; cancel it when that step ends")
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
                live = [j for j in job_ids(task_dir) if not state["jobs"].get(j, {}).get("handled")]
                info = sacct(live)
                active = [j for j in live if info.get(j, {}).get("state", "PENDING") not in TERMINAL]
                if active:
                    out = subprocess.run(["scancel"] + active, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         universal_newlines=True)
                    if out.returncode != 0:
                        raise RuntimeError("scancel: " + out.stdout.strip()[:300])
                for jid in active:
                    state["jobs"].setdefault(jid, {"task": meta.get("id")}).update(
                        {"state": "CANCELLED", "handled": True, "cancelled_by": item.get("approved_by", "?")})
                queued = [q for q in state["queue"] if os.path.realpath(q.get("task", "")) == task_dir]
                state["queue"] = [q for q in state["queue"] if q not in queued]
                meta["status"] = "cancelled"
                meta["cancelled"] = {"time": stamp(), "by": item.get("approved_by", "?"), "jobs": active,
                                     "queued_runs": len(queued), "reason": item.get("reason", "")}
                save_task(task_dir, meta)
                save_json(os.path.join(RUN, "state.json"), state)
                event("cancelled", task=item["task"], jobs=active, queued_runs=len(queued), detail=item.get("reason", ""))
                verdict = "done"
                os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
                os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))
                continue
            if item.get("action") == "recheck":
                # The user asks for a task's last jobs to be checked again (its check broke, or its status is stuck at
                # "job running" after the jobs ended): the newest batch is unmarked, so the next cycle checks and
                # routes it as if it had just ended.
                task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
                if not os.path.isfile(os.path.join(task_dir, ".rcc", "task.json")):
                    raise ValueError("no such task " + item["task"])
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
                if meta.get("status") != "job_running":
                    raise ValueError("not waiting on a job (status {})".format(meta.get("status")))
                ids = job_ids(task_dir)
                if not ids:
                    raise ValueError("no jobs recorded for this task")
                batch = batches(task_dir).get(ids[-1], [ids[-1]])
                for jid in batch:
                    state["jobs"].setdefault(jid, {"task": meta.get("id")})["handled"] = False
                meta.pop("check_error", None)
                save_task(task_dir, meta)
                save_json(os.path.join(RUN, "state.json"), state)
                event("recheck", task=item["task"], jobs=batch)
                verdict = "done"
                os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
                os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))
                continue
            if item.get("action") in ("stop_frozen", "keep_frozen"):
                # The user's answer to a frozen job (mark_frozen): stop only the frozen jobs, so the next cycle checks
                # what they left and routes the task as after any failure (triage), or let them run and stop asking.
                task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
                jobs = (meta.get("frozen") or {}).get("jobs") or []
                if not jobs:
                    raise ValueError("no frozen job recorded for " + item["task"])
                if item["action"] == "stop_frozen":
                    out = subprocess.run(["scancel"] + jobs, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         universal_newlines=True)
                    if out.returncode != 0:
                        raise RuntimeError("scancel: " + out.stdout.strip()[:300])
                    meta["frozen"]["stopped"] = {"time": stamp(), "by": item.get("approved_by", "?")}
                else:
                    meta["frozen_kept"] = sorted(set(meta.get("frozen_kept") or []) | set(jobs))
                    meta.pop("frozen", None)
                save_task(task_dir, meta)
                event("frozen_stopped" if item["action"] == "stop_frozen" else "frozen_kept", task=item["task"], jobs=jobs)
                verdict = "done"
                os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
                os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))
                continue
            if item.get("action") == "allow_untested":
                # The user keeps a task running on a system that isn't converged; the hub stops flagging it.
                task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
                if not os.path.isfile(os.path.join(task_dir, ".rcc", "task.json")):
                    raise ValueError("no such task " + item["task"])
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
                meta["untested_system_ok"] = "{}, {}".format(item.get("approved_by", "?"), stamp())
                save_task(task_dir, meta)
                event("untested_system_ok", task=item["task"])
                verdict = "done"
                os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
                os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))
                continue
            if item.get("action") == "accept":
                task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
                if meta.get("status") != "waiting_owner":
                    raise ValueError("not waiting on {} (status {})".format(owner(), meta.get("status")))
                meta["status"] = "done"
                if meta.get("steps"):
                    meta["steps"][-1].update({"accepted": stamp(), "accepted_by": item.get("approved_by", "?")})
                save_task(task_dir, meta)
                event("accepted", task=item["task"])
                verdict = "done"
                os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
                os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))
                continue
            if item.get("action") not in ("submit", "rerun"):
                raise ValueError("unknown action {!r}".format(item.get("action")))
            task_dir = os.path.realpath(os.path.join(TASKS, item["task"]))
            meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
            last = (meta.get("steps") or [{}])[-1].get("role")
            sub = item.get("dir", ".")
            if item["action"] == "submit" and last in ("setup", "triage") and sub == ".":
                sub, why = prepared_dir(task_dir, meta) if os.path.isdir(task_dir) else (None, "no such task")
                if not sub:
                    raise ValueError(why)
            work = os.path.realpath(os.path.join(task_dir, sub))
            if not (task_dir.startswith(TASKS + os.sep) and
                    (work == task_dir or work.startswith(task_dir + os.sep))):
                raise ValueError("path outside the tasks folder")
            if not os.path.isfile(os.path.join(work, "job.sh")):
                raise ValueError("no job.sh in " + work)
            if os.path.exists(os.path.join(work, "RUNNING")):
                raise ValueError("RUNNING marker present in " + work)
            live = [j for j in job_ids(task_dir) if not state["jobs"].get(j, {}).get("handled")]
            if meta.get("status") in ("job_running", "working", "queued") or live:
                raise ValueError("already submitted or busy (status {}, active jobs {}); not submitting twice"
                                 .format(meta.get("status"), live or "none"))
            # An approval submits only what a setup or triage step just prepared. Running a
            # finished calculation again needs the explicit "rerun" action (hub/rcc rerun).
            if item["action"] == "submit" and (meta.get("status") != "waiting_owner" or last not in ("setup", "triage")):
                raise ValueError("nothing new to submit (last step {}, status {}); use rerun to repeat the job"
                                 .format(last, meta.get("status")))
            # Nor a folder whose job already ran with these inputs: the desk sends the folder its card
            # showed, and a card can predate that run (T023 triage-2/, 2026-10-16).
            rel = os.path.relpath(work, task_dir)
            ran = last_runs(task_dir).get("" if rel == "." else rel)
            if item["action"] == "submit" and ran and newest_input(task_dir, work) < ran:
                raise ValueError("{} already ran and nothing in it changed since; reply to the researcher, "
                                 "or use rerun to run it again".format("job.sh" if rel == "." else rel + "/job.sh"))
            # One sbatch, or one per line of submit.txt (parts of different sizes). Slurm checks every
            # line first (--test-only), so a bad one submits nothing.
            lines = submit_lines(work) or [[]]
            if len(lines) > 1 or lines[0]:
                for opts in lines:
                    sbatch(work, opts, test=True)
            ids, failed = [], None
            for opts in lines:
                try:
                    ids.append(sbatch(work, opts))
                except Exception as exc:                    # keep the ones already submitted on record
                    failed = "line {} of {}: {}".format(len(ids) + 1, len(lines), exc)
                    break
            script = os.path.relpath(os.path.join(work, "job.sh"), task_dir)
            with open(os.path.join(task_dir, ".rcc", "jobs.tsv"), "a") as f:
                for jid, opts in zip(ids, lines):
                    f.write("{}\t{}\tsbatch {}{} (approved by {}){}\n".format(
                        jid, stamp(), script, "".join(" " + o for o in opts), item.get("approved_by", "?"),
                        "\tbatch {}".format(ids[0]) if len(lines) > 1 else ""))
            if not ids:
                raise RuntimeError(failed)
            meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
            meta["status"] = "job_running"
            if item.get("allow_untested"):                       # The user approved it on a system that isn't converged
                meta["untested_system_ok"] = "{}, {}".format(item.get("approved_by", "?"), stamp())
            save_task(task_dir, meta)
            event("approval_executed", task=item["task"], job=",".join(ids), action=item["action"])
            if failed:
                event("error", task=item["task"], action=item["action"],
                      detail="submitted {} of {} jobs; {}. Submit the rest by hand.".format(len(ids), len(lines), failed))
            verdict = "done"
        except Exception as exc:  # report and keep going
            event("error", task=item.get("task"), action=item.get("action"), detail=str(exc))
        os.makedirs(os.path.join(inbox, verdict), exist_ok=True)
        os.replace(path, os.path.join(inbox, verdict, os.path.basename(path)))


# ---------- one cycle ----------

def researcher_finished(task_dir, meta, run, state, cfg):
    """Record how a researcher's step ended (run "finished" or "crashed") and set the task's status."""
    role = meta["steps"][-1]["role"] if meta.get("steps") else "?"
    status = "CRASHED" if run == "crashed" else \
        report_status(task_dir, role, since=(meta["steps"][-1] if meta.get("steps") else {}).get("started"))
    err = run_error(os.path.join(task_dir, ".rcc", "run.jsonl"), crashed=run == "crashed")
    if err and status == "NO_REPORT":
        status = "RUN_FAILED"                   # the run itself failed (sign-in, turn limit), not the researcher
    if err:
        meta["steps"][-1]["run_error"] = err
        if status not in ("RUN_FAILED", "CRASHED"):     # its report counts; say how the run ended
            meta["steps"][-1]["run_note"] = "report written, then the run stopped: " + err["text"]
        if err.get("sign_in"):
            claude_auth(cfg, force=True)        # the office warns now, not in 30 min
    meta["steps"][-1].update({"ended": stamp(), "report_status": status})
    if role == "analysis" and status == "READY":
        # Not done while its jobs run: the task waits on them and their end routes it (an analysis
        # follow-up once ended READY while its array's relax elements still ran, and the desk offered Accept).
        meta["status"] = "job_running" if live_jobs(task_dir, state) else "done"
    else:
        meta["status"] = "waiting_owner"
    save_task(task_dir, meta)
    event("researcher_finished", task=meta.get("id", os.path.basename(task_dir)), role=role, status=status)


def cycle(state, cfg):
    importlib.reload(qe_io)       # pick up deployed checker changes without a restart (QE parsers first)
    importlib.reload(vasp_check)
    importlib.reload(usage)
    heartbeat(cfg)
    process_inbox(state)
    try:
        claude_auth(cfg)                                    # cached; a failed check must never stop the cycle
    except Exception as exc:
        event("error", detail="claude auth check: {}".format(exc)[:300])

    active = 0
    watch = {}
    for task_dir, meta in all_tasks():
        name = meta.get("id", os.path.basename(task_dir))
        try:
            run = run_state(task_dir)
            if meta.get("status") == "working" and run in ("finished", "crashed"):
                researcher_finished(task_dir, meta, run, state, cfg)
            elif run == "active":
                active += 1
            if run != "active":                             # never while a researcher may be writing the summary
                try:
                    for old, new in fix_structures(task_dir):
                        event("structure_copied", task=name, detail="{} -> {} (the Mac fetches analysis/ only)".format(old, new))
                except Exception as exc:                    # a viewer file must never stop the cycle
                    event("error", task=name, detail="structure copy: {}".format(exc)[:300])
            if meta.get("frozen") and meta.get("status") != "job_running":   # its job ended (or was cancelled)
                meta.pop("frozen", None)
                save_task(task_dir, meta)
            if meta.get("status") == "new":
                state["queue"].append({"task": task_dir, "role": meta.get("first_role", "setup"),
                                       "instructions": "Work on BRIEF.md.",
                                       "reason": "New task assigned."})
                meta["status"] = "queued"
                save_task(task_dir, meta)
            for jid in job_ids(task_dir):
                if not state["jobs"].get(jid, {}).get("handled"):
                    watch[jid] = (task_dir, meta)
        except Exception as exc:
            event("error", task=name, detail="task scan: {}".format(exc))

    info = sacct(list(watch))
    group = {}
    for jid, (task_dir, _) in watch.items():
        if task_dir not in group:
            group[task_dir] = batches(task_dir)
    for jid, row in info.items():
        record = state["jobs"].setdefault(jid, {"task": watch[jid][1].get("id")})
        record["state"] = row["state"]
        if row.get("array"):
            record["array"] = row["array"]
    for jid in sorted(info):
        task_dir, meta = watch[jid]
        ids = [j for j in group[task_dir].get(jid, [jid]) if j in watch]
        if jid != ids[0] or not all(info.get(j, {}).get("state") in TERMINAL for j in ids):
            continue                            # a batch is checked once, when its last job ends
        try:
            on_job_finished(task_dir, meta, jid, batch_info(ids, info), state, cfg, others=ids[1:])
        except Exception as exc:
            # A check that breaks must not leave the task saying "job running" with nothing said
            # (2026-10-20): the task keeps the error and where it happened, the office shows it with Recheck.
            where = next((ln.strip() for ln in reversed(traceback.format_exc().splitlines()) if ln.strip().startswith("File ")), "")
            detail = "job check: {}{}".format(exc, " ({})".format(where.replace(os.path.dirname(os.path.abspath(__file__)) + "/", "")) if where else "")[:300]
            event("error", task=meta.get("id"), job=jid, detail=detail)
            try:
                meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), meta)
                meta["check_error"] = {"time": stamp(), "job": jid, "detail": detail}
                save_task(task_dir, meta)
            except Exception:
                pass
        for j in ids:
            state["jobs"][j]["handled"] = True

    found = {}                                          # frozen running jobs, per task (FROZEN_HOURS above)
    for jid, row in info.items():
        if row.get("state") == "RUNNING":
            task_dir = watch[jid][0]
            try:
                found.setdefault(task_dir, {}).update(frozen_jobs(task_dir, jid, row))
            except Exception as exc:                    # a frozen check must never stop the cycle
                event("error", task=watch[jid][1].get("id"), job=jid, detail="frozen check: {}".format(exc)[:300])
    for task_dir in {td for td, _ in watch.values()}:
        try:
            mark_frozen(task_dir, found.get(task_dir, {}))
        except Exception as exc:
            event("error", task=os.path.basename(task_dir), detail="frozen mark: {}".format(exc)[:300])

    waiting = []
    for item in state["queue"]:
        task_dir = item["task"]
        if active < cfg["max_concurrent"] and run_state(task_dir) != "active":
            meta = load_json(os.path.join(task_dir, ".rcc", "task.json"), {})
            if launch(task_dir, meta, item["role"], item["instructions"], item["reason"], cfg) is False:
                waiting.append(item)                    # a run is still active there: try again next cycle
            else:
                active += 1
        else:
            waiting.append(item)
    state["queue"] = waiting
    save_json(os.path.join(RUN, "state.json"), state)


# ---------- commands ----------

def cmd_run(args):
    hb = load_json(os.path.join(RUN, "heartbeat.json"), {})
    cfg = settings()
    fresh = time.time() - hb.get("epoch", 0) < 2 * 60 * cfg["poll_minutes"] + 60
    if fresh and hb.get("note") not in ("stopped", "once"):
        alive = hb.get("host") != HOST
        if not alive:
            try:
                os.kill(hb["pid"], 0)
                alive = True
            except OSError:
                pass
        if alive:
            sys.exit("A station is already running on {} (pid {}).".format(hb["host"], hb["pid"]))
    for flag in ("stop", "poke"):
        if os.path.exists(os.path.join(RUN, flag)):
            os.remove(os.path.join(RUN, flag))
    started = time.time()
    event("station_started", pid=os.getpid())
    state = load_json(os.path.join(RUN, "state.json"), {"jobs": {}, "queue": []})
    stop = os.path.join(RUN, "stop")
    # A stop request is for every station: each exits when the flag is newer than its own start, and none deletes it
    # (the next start does), so a second station can't survive a stop that the first one consumed.
    stop_asked = lambda: os.path.exists(stop) and os.path.getmtime(stop) >= started - 1
    while True:
        cfg = settings()
        other = other_station(started)
        if other:                                       # another station is running: this one steps aside
            event("station_stopped", detail="another station is running on {} (pid {}); this one ({} pid {}) exits".format(
                other[0], other[1], HOST, os.getpid()))
            return
        try:
            cycle(state, cfg)
        except Exception as exc:
            event("error", detail="cycle: {}".format(exc))
        deadline = time.time() + 60 * cfg["poll_minutes"]
        while time.time() < deadline:
            if stop_asked():
                heartbeat(cfg, note="stopped")
                event("station_stopped")
                return
            if os.path.exists(os.path.join(RUN, "poke")):
                os.remove(os.path.join(RUN, "poke"))
                break
            time.sleep(5)


def cmd_once(args):
    state = load_json(os.path.join(RUN, "state.json"), {"jobs": {}, "queue": []})
    cfg = settings()
    cycle(state, cfg)
    heartbeat(cfg, note="once")  # a one-off check is not a running station


def cmd_status(args):
    hb = load_json(os.path.join(RUN, "heartbeat.json"), {})
    cfg = settings()
    if hb:
        age = time.time() - hb.get("epoch", 0)
        alive = hb.get("note") not in ("stopped", "once") and age < 2 * 60 * cfg["poll_minutes"] + 60
        print("station   {} on {} (pid {}), last check {:.0f} s ago".format(
            "RUNNING" if alive else "NOT RUNNING", hb.get("host"), hb.get("pid"), age))
    else:
        print("station   never started")
    print("settings  check every {poll_minutes} min, up to {max_concurrent} researchers at once, "
          "{max_triage_rounds} triage rounds per job, {max_clean_stops} clean stops in a row".format(**cfg))
    for task_dir, meta in all_tasks():
        last = (meta.get("steps") or [{}])[-1]
        print("task      {:32} {:13} last step: {} {}{}".format(
            meta.get("id", "?"), meta.get("status", "?"), last.get("role", "-"),
            last.get("report_status", "(running)" if run_state(task_dir) == "active" else ""),
            " ({})".format(last["run_note"]) if last.get("run_note") else ""))
    state = load_json(os.path.join(RUN, "state.json"), {"jobs": {}, "queue": []})
    for jid, rec in sorted(job_records(state).items()):
        print("job       {} {:12} {}".format(jid, rec.get("state", "?"), rec.get("task", "")))
    for item in state["queue"]:
        print("queued    {} for {}".format(item["role"], os.path.basename(item["task"])))
    path = os.path.join(RUN, "events.jsonl")
    if os.path.isfile(path):
        print("recent events:")
        for line in open(path).readlines()[-args.events:]:
            e = json.loads(line)
            extra = e.get("status") or e.get("job") or ""
            print("  {} {:20} {} {} {}".format(e["time"], e["type"], e.get("task") or "",
                                               e.get("role") or "", extra))


def cmd_inbox(args):
    """Tasks that need the lab master's review or the user's action, as JSON lines."""
    for task_dir, meta in all_tasks():
        reports = sorted(glob.glob(os.path.join(task_dir, "REPORT-*.md")), key=os.path.getmtime)
        review = os.path.join(task_dir, "REVIEW-labmaster.md")
        latest = reports[-1] if reports else None
        needs_review = bool(latest) and (not os.path.exists(review) or
                                         os.path.getmtime(review) < os.path.getmtime(latest))
        status = meta.get("status")
        if needs_review or status == "waiting_owner" or args.all:
            print(json.dumps({"task": meta.get("id"), "title": meta.get("title"), "status": status,
                              "latest_report": os.path.basename(latest) if latest else None,
                              "report_status": report_status(task_dir, os.path.basename(latest)[7:-3])
                              if latest else None,
                              "needs_review": needs_review, "running": run_state(task_dir) == "active"}))


def resource_check(task_dir, sub):
    """plan.check_job for the approval card, cached until the job.sh, its inputs or the ledger change."""
    work = os.path.join(task_dir, sub) if sub and sub != "." else task_dir
    files = [os.path.join(work, "job.sh"), os.path.join(work, "submit.txt"), usage.LEDGER, plan.SPECS] + [
        m.__file__ for m in (plan, usage, vasp_check, qe_io)] + [os.path.join(d, f) for d in vasp_check.calc_dirs(work)
                                                                for f in ["INCAR", "POSCAR", "KPOINTS"] + [
                                                                    q[0] for q in vasp_check.qe_inputs(d)]]
    key = "{}|{}".format(sub, max(os.path.getmtime(f) for f in files if os.path.exists(f)))
    path = os.path.join(task_dir, ".rcc", "resources.json")
    cached = load_json(path, {})
    if cached.get("key") == key:
        return cached.get("check")
    try:
        check = plan.check_job(task_dir, sub)
    except Exception as exc:                            # a sizing problem must never hide the approval
        check = {"flags": [], "note": "resource check failed: {}".format(exc)[:200]}
    save_json(path, {"key": key, "check": check})
    return check


def cmd_json(args):
    """Everything the command-center UI shows for this cluster, as one JSON object."""
    hb = load_json(os.path.join(RUN, "heartbeat.json"), {})
    cfg = settings()
    age = time.time() - hb.get("epoch", 0) if hb else None
    running = bool(hb) and hb.get("note") not in ("stopped", "once") and \
        age < 2 * 60 * cfg["poll_minutes"] + 60
    errors = {}                                     # latest station error per task (e.g. a refused approval)
    path = os.path.join(RUN, "events.jsonl")
    if os.path.isfile(path):
        with open(path) as f:
            for line in f.readlines()[-400:]:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "error" and e.get("task"):
                    errors[e["task"]] = e
    tasks = []
    for task_dir, meta in all_tasks():
        steps = meta.get("steps") or [{}]
        reports = sorted(glob.glob(os.path.join(task_dir, "REPORT-*.md")), key=os.path.getmtime)
        review = os.path.join(task_dir, "REVIEW-labmaster.md")
        latest = reports[-1] if reports else None
        tasks.append({
            "id": meta.get("id"), "title": meta.get("title"), "status": meta.get("status"),
            "last_role": steps[-1].get("role"), "report_status": steps[-1].get("report_status"),
            "step": len(meta.get("steps") or []),         # lets the hub tell when a step it started has finished
            "researcher_active": run_state(task_dir) == "active",
            "needs_review": bool(latest) and (not os.path.exists(review) or
                                              os.path.getmtime(review) < os.path.getmtime(latest)),
            "fixes_only": fixes_since_review(task_dir, meta),   # what's newer is only his own report fixes
            "reviewed": os.path.exists(review),
            # The hub checks these against the system pages (approvals, jobs running outside the standards).
            "system": meta.get("system"), "kind": meta.get("kind"), "untested_system_ok": meta.get("untested_system_ok"),
            "code": meta.get("code"), "check_error": meta.get("check_error"), "frozen": meta.get("frozen"),
        })
        if meta.get("status") == "waiting_owner" and steps[-1].get("role") in ("setup", "triage"):
            tasks[-1]["submit_dir"], tasks[-1]["submit_why"] = prepared_dir(task_dir, meta)
            if tasks[-1]["submit_dir"]:                     # requested vs recommended resources, for the approval card
                tasks[-1]["resources"] = resource_check(task_dir, tasks[-1]["submit_dir"])
        if meta.get("status") == "waiting_owner" and steps[-1].get("report_status") in ("NO_REPORT", "RUN_FAILED", "CRASHED"):
            failed = failed_steps(task_dir, meta)               # the run itself failed: why, and Try again
            if failed:
                tasks[-1]["run_error"] = failed[-1][1]
                tasks[-1]["retry"] = {"role": steps[-1].get("role"), "steps": [s["n"] for s, _ in failed],
                                      "instructions": retry_brief(task_dir, failed)}
        err = errors.get(meta.get("id"))
        if err and err["time"] > steps[-1].get("started", ""):  # only errors since the current step began
            tasks[-1]["station_error"] = {"time": err["time"], "detail": (err.get("detail") or "")[:300]}
        if meta.get("status") == "waiting_owner" or tasks[-1]["needs_review"]:
            # Full text for the office UI, so the user can read reports without a terminal.
            read = lambda path: open(path, errors="replace").read()[:20000] if path and os.path.isfile(path) else None
            tasks[-1]["report_file"] = os.path.basename(latest) if latest else None
            tasks[-1]["report_text"] = read(latest)
            tasks[-1]["review_text"] = read(review)
    state = load_json(os.path.join(RUN, "state.json"), {"jobs": {}, "queue": []})
    jobs = [{"id": jid, "state": rec.get("state"), "task": rec.get("task")}
            for jid, rec in sorted(job_records(state).items())]
    print(json.dumps({"station": {"running": running, "host": hb.get("host"), "note": hb.get("note"),
                                  "last_check_s": round(age) if age is not None else None,
                                  "poll_minutes": cfg["poll_minutes"]},
                      "claude": {k: v for k, v in load_json(AUTH, {}).items() if k in ("signed_in", "time", "note")},
                      "tasks": tasks, "jobs": jobs,
                      "queue": [{"task": os.path.basename(q["task"]), "role": q["role"]}
                                for q in state["queue"]]}))


def cmd_auth(args):
    """Check now whether Claude is signed in here (the hub asks before Try again), and refresh the station's cache."""
    print(json.dumps({k: v for k, v in claude_auth(force=True).items() if k in ("signed_in", "time", "note")}))


def cmd_interval(args):
    path = os.path.join(RUN, "settings.json")
    data = load_json(path, {})
    data["poll_minutes"] = args.minutes
    save_json(path, data)
    open(os.path.join(RUN, "poke"), "w").close()
    print("Station will check every {} min (applies from the next check).".format(args.minutes))


def main():
    os.makedirs(os.path.join(RUN, "inbox"), exist_ok=True)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="run the station loop (use bin/rcc-station start)")
    sub.add_parser("once", help="run a single check cycle now")
    status = sub.add_parser("status", help="show station, tasks, jobs, recent events")
    status.add_argument("--events", type=int, default=10)
    inbox_p = sub.add_parser("inbox", help="tasks needing review or the owner's action (JSON lines)")
    inbox_p.add_argument("--all", action="store_true", help="list every task")
    sub.add_parser("json", help="station, tasks and jobs as one JSON object (for the UI)")
    sub.add_parser("auth", help="check now whether Claude is signed in on this cluster (JSON)")
    interval = sub.add_parser("interval", help="set minutes between checks")
    interval.add_argument("minutes", type=float)
    args = parser.parse_args()
    handlers = {"run": cmd_run, "once": cmd_once, "status": cmd_status, "interval": cmd_interval,
                "inbox": cmd_inbox, "json": cmd_json, "auth": cmd_auth}
    if args.command not in handlers:
        parser.print_help()
        sys.exit(1)
    handlers[args.command](args)


if __name__ == "__main__":
    main()
