#!/usr/bin/env python3
"""A desk card's timeline (who said what on the task) and its out-of-date marker, from what the hub already has.

    python3 hub/timeline.py <task> [cluster]     # print a task's timeline, newest first

Sources, all on this Mac:
- the station's records, pulled into results/<task>/.rcc/ with the results (hub/notebooks.py): task.json
  (researcher steps, accept, cancel, the user's overrides), jobs.tsv (each sbatch and who approved it),
  checks/<job>.json (the station's check of each finished job), steps/ (each step's brief) and reports/
  (each step's report and summary, kept when the next step started);
- results/<task>/: the current reports and REVIEW-labmaster.md (one pass per top-level heading);
- hub/lab/: card-history.jsonl (every version of each desk card, logged here from 2026-10-16), decisions.jsonl
  (the user's choices on cards), actions.log (replies and other desk clicks; the reviews he started on his own, whose
  passes and cards show as "Lab master (auto)") and discuss/<task>.json.

Out of date: a lab master card is out of date when, after the card was saved, a job of the task was submitted
or ended, a researcher step ran, a report or summary changed, a review pass was added (more than 30 min after
the card; his own run writes both), or Approve would now send a folder the card never names.

Times: file save times are exact. The stations stamp their records with their own clock, read in each
cluster's zone (ZONES). Older review passes carry only a date, so they sit just after the step they name.
"""
import datetime
import glob
import json
import os
import re
import sys
import time
import zoneinfo

import board
import site_config

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.environ.get("RCC_RESULTS_DIR") or os.path.join(HERE, "results")   # override for a test server
CARDS = os.path.join(board.LAB, "card-history.jsonl")
ZONES = site_config.ZONES                  # the stations' clocks (site.env RCC_TZ_<CLUSTER>)
REVIEW_GRACE = 1800          # a review saved within 30 min after its card came from the same run
ROLES = ("setup", "triage", "analysis")
LIVE = {"PENDING", "RUNNING", "SUBMITTED", "CONFIGURING", "COMPLETING", "REQUEUED", "SUSPENDED"}


# ---------- small helpers ----------

def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def read(path):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def rows(path):
    """A JSON-lines file as a list (bad lines skipped)."""
    out = []
    for line in read(path).splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def clock(text, zone=None):
    """'2026-10-16T10:39:31' as epoch seconds, read in a station's zone (None: this Mac's clock)."""
    try:
        dt = datetime.datetime.strptime(str(text or "")[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return (dt.replace(tzinfo=zoneinfo.ZoneInfo(zone)) if zone else dt).timestamp()


def local(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t)) if t else ""


def plain(line):
    """One line of markdown as plain text."""
    line = re.sub(r"^\s*(#+|[-*>]|\d+\.)\s+", "", line).replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", line).strip()


def clip(text, n):
    text = text or ""
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def hours(elapsed):
    """Slurm [D-]HH:MM:SS as '3 h 16 min' or '5 min'."""
    days, _, rest = str(elapsed or "").rpartition("-")
    try:
        s = 0
        for part in rest.split(":"):
            s = s * 60 + int(part)
        s += 86400 * int(days or 0)
    except ValueError:
        return ""
    h, m = divmod(int(round(s / 60.0)), 60)
    return "{} h {} min".format(h, m) if h else "{} min".format(max(m, 1))


def gist(text):
    """A report's status and point: its last Status line (appended sections add their own) and the line after."""
    lines = text.splitlines()
    marks = [i for i, l in enumerate(lines) if re.match(r"\s*\**Status:", l)]
    status = None
    if marks:
        m = re.match(r"\s*\**Status:\**\s*\**\s*([A-Z_]+)", lines[marks[-1]])
        status = m.group(1) if m else None
    for line in lines[marks[-1] + 1 if marks else 0:]:
        if line.strip() and not line.lstrip().startswith(("#", "|", "```")):
            return status, plain(line)
    return status, ""


def event(t, who, label, head, kind, **extra):
    return dict(extra, t=t or 0, who=who, label=label, head=clip(head, 300), kind=kind)


# ---------- the sources ----------

def steps(folder, meta, zone, active):
    """One line per researcher step: its status and point, the brief that started it, and its report."""
    out, all_steps = [], meta.get("steps") or []
    for s in all_steps:
        n, role = s.get("n") or 0, s.get("role") or "?"
        brief = os.path.join(folder, ".rcc", "steps", "{:02d}-{}.md".format(n, role))
        start = mtime(brief) or clock(s.get("started"), zone)
        latest = n == max(x.get("n") or 0 for x in all_steps if x.get("role") == role)

        def own(copy, current):
            """The step's own copy, kept when the next step started; for a role's latest step, the current
            file if it was saved after the step began."""
            if os.path.isfile(os.path.join(folder, copy)):
                return copy
            saved = mtime(os.path.join(folder, current))
            return current if latest and saved and (not start or saved >= start - 60) else None
        report = own(".rcc/reports/{}-step{}.md".format(role, n), "REPORT-{}.md".format(role))
        summary = own(".rcc/reports/{}-step{}.json".format(role, n), "SUMMARY-{}.json".format(role))
        status, point = gist(read(os.path.join(folder, report))) if report else (None, "")
        if summary:
            point = plain(str(board.load(os.path.join(folder, summary), {}).get("headline") or "")) or point
        working = latest and n == len(all_steps) and active and not s.get("ended")
        status = "working" if working else s.get("report_status") or status or "no report"
        why = read(brief).split("## Your job", 1)
        asked = why[1].strip() if len(why) > 1 and (s.get("reason") or "").startswith("Follow-up") else ""
        text = "**Started:** {}".format(clip((s.get("reason") or "").strip(), 700)) + \
               ("\n\n**Asked:** {}".format(clip(asked, 1500)) if asked else "") + \
               ("" if report or working else "\n\nIts report isn't on file: a later {} step rewrote it.".format(role))
        t = mtime(os.path.join(folder, report)) if report and not working else None
        out.append(event(t or clock(s.get("ended"), zone) or start, "researcher", role.title(),
                         "{}, step {}{}".format(status, n, ": " + point if point else ""), "step", step=n, role=role, text=text,
                         tip="{} researcher, step {}".format(role.title(), n),
                         file=report, file_label="REPORT-{}.md as of step {}".format(role, n) if report else None))
    return out


def jobs(folder, meta, zone, live):
    """Each approval the station submitted (jobs.tsv) and its check of each finished job (checks/)."""
    elapsed = {}                                            # job id -> Slurm elapsed, from the station's step reasons
    for s in meta.get("steps") or []:
        m = re.match(r"Jobs? ([\d, ]+) ended \((.*?)\)\. Station check:", s.get("reason") or "", re.S)
        if m:
            e = re.search(r"(?:longest element|elapsed) ([\d:-]+)", m.group(2))
            for jid in re.findall(r"\d+", m.group(1)):
                elapsed[jid] = e.group(1) if e else None
    checked, out, batches = set(), [], {}
    for path in glob.glob(os.path.join(folder, ".rcc", "checks", "*.json")):
        c = board.load(path, {})
        ids = [str(j) for j in c.get("jobs") or [c.get("job") or os.path.basename(path)[:-5]]]
        checked.update(ids)
        why = [r for r in c.get("reasons") or [] if not r.startswith("Slurm state is")]
        took = hours(c.get("elapsed") or elapsed.get(ids[0]))
        su = c.get("su")                                     # not recorded by the stations yet
        rec = c.get("recovered") or {}                       # outputs the station copied back after a cut-off stage-out
        head = "{} {}: {}{}{}{}".format("Job " + ids[0] if len(ids) == 1 else "{} jobs ({} to {})".format(len(ids), ids[0], ids[-1]),
                                        c.get("sacct_state") or "?",
                                        "converged" if c.get("converged") else "not converged ({})".format(why[0]) if why else "not converged",
                                        " · " + took if took else "", " · {:,.0f} SU".format(su) if isinstance(su, (int, float)) else "",
                                        " · station recovered {} file(s)".format(len(rec["copied"])) if rec.get("copied") else "")
        lines = []
        for r in c.get("calcs") or []:
            bits = [r.get("calc_type") or ""]
            if r.get("ionic_steps") is not None:
                bits.append("{} ionic steps".format(r["ionic_steps"]))
            if r.get("scf_steps_last") is not None:
                bits.append("last SCF {} of NELM {}".format(r["scf_steps_last"], r.get("nelm")))
            if r.get("energy_eV") is not None:
                bits.append("E {} eV".format(r["energy_eV"]))
            lines.append("- {}: {}{}".format(r.get("dir"), ", ".join(b for b in bits if b),
                                             "; " + "; ".join(r["reasons"]) if r.get("reasons") else ""))
        lines += ["- Slurm: " + e for e in c.get("slurm_errors") or []]
        if rec.get("copied"):
            lines.append("- Station copied back what the job's stage-out missed: " + ", ".join(rec["copied"]))
        if rec.get("running_removed"):
            lines.append("- Station removed a stale RUNNING marker in " + ", ".join(
                "the task folder" if d == "." else d for d in rec["running_removed"]))
        if rec.get("note"):
            lines.append("- Station repair: " + rec["note"])
        out.append(event(mtime(path), "station", "Station", head, "job", jobs=ids,
                         text="Slurm {} (exit {}){}.\n\n{}".format(c.get("sacct_state"), c.get("exit_code"),
                                                                   ", elapsed " + str(elapsed.get(ids[0])) if elapsed.get(ids[0]) else "",
                                                                   "\n".join(lines))))
    for line in read(os.path.join(folder, ".rcc", "jobs.tsv")).splitlines():
        f = line.split("\t")
        if len(f) < 3 or not f[0].strip().isdigit():
            continue
        m = re.match(r"sbatch (\S+)(.*?)\s*\(approved by ([^)]*)\)", f[2])
        key = re.sub(r"^batch ", "", f[3].strip()) if len(f) > 3 and f[3].strip() else f[0].strip()
        b = batches.setdefault(key, {"ids": [], "t": clock(f[1].strip(), zone), "script": m.group(1) if m else f[2],
                                     "by": m.group(3) if m else "?", "lines": []})
        b["ids"].append(f[0].strip())
        b["lines"].append(f[2])
    for b in batches.values():
        states = sorted({live.get(j) for j in b["ids"] if j not in checked and live.get(j)})
        now = " · " + ", ".join(states).lower() if states else ""
        head = "Approved {}: {}{}".format(b["script"], "job {}".format(b["ids"][0]) if len(b["ids"]) == 1 else
                                          "{} jobs ({} to {})".format(len(b["ids"]), b["ids"][0], b["ids"][-1]), now)
        out.append(event(b["t"], "you" if b["by"] == site_config.OWNER else "station", "You" if b["by"] == site_config.OWNER else b["by"].title(),
                         head, "approve", jobs=b["ids"], text="Submitted by the station:\n" + "\n".join("- " + x for x in b["lines"])))
    return out


def review_passes(folder, step_times):
    """REVIEW-labmaster.md, one line per pass (top-level heading), newest first. The newest pass gets the file's
    save time; an older one the time in its heading, else just after the report of the step (or the latest step
    of the role) it names, else its date."""
    path = os.path.join(folder, "REVIEW-labmaster.md")
    passes, fence = [], False
    for line in read(path).splitlines():
        fence = not fence if line.startswith("```") else fence
        if (not fence and line.startswith("# ")) or not passes:
            passes.append({"head": plain(line) if line.startswith("# ") else "Review", "lines": [] if line.startswith("# ") else [line]})
        else:
            passes[-1]["lines"].append(line)
    passes = [p for p in passes if p["head"] != "Review" or any(x.strip() for x in p["lines"])]
    if not passes:
        return []
    date = lambda p: re.search(r"(\d{4}-\d{2}-\d{2})(?:[ T,]+(\d{1,2}:\d{2}))?", p["head"])
    first, last = date(passes[0]), date(passes[-1])
    if first and last and first.group(1) < last.group(1):     # the early reviews put the newest pass last
        passes.reverse()
    out, newer = [], (mtime(path) or 0) + 1
    for k, p in enumerate(passes):
        d, rough, t = date(p), True, None
        if k == 0:
            t, rough = newer - 1, False
        elif d and d.group(2):
            t, rough = clock("{}T{}:00".format(d.group(1), d.group(2).zfill(5))), False
        else:
            head = p["head"].lower()
            n = re.search(r"\bsteps? (\d+)(?:\s*(?:–|-|to)\s*(\d+))?", head)
            role = next((r for r in ROLES if re.search(r"\b" + r, head)), None)
            if n and (step_times.get(int(n.group(2) or n.group(1))) or (0, 0))[1]:
                t = step_times[int(n.group(2) or n.group(1))][1] + 1
            elif role:
                t = max([x[1] + 1 for x in step_times.values() if x[0] == role and x[1] and x[1] < newer - 1] or [0]) or None
            if t is None and d:
                t = clock(d.group(1) + "T23:59:00")
        t = min(t or newer - 1, newer - 1)
        newer = t
        verdict = ""
        for i, line in enumerate(p["lines"]):
            m = re.match(r"\s*(?:#+\s*|\*\*)?Verdict\b\**[:.]?\**\s*(.*)", line)
            if m:
                verdict = plain(m.group(1)) or next((plain(x) for x in p["lines"][i + 1:] if x.strip()), "")
                break
        out.append(event(t, "lab master", "Lab master", "Review: " + (verdict or p["head"]), "review", rough=rough,
                         text=clip("# {}\n{}".format(p["head"], re.sub(r"\n-{3,}\s*$", "", "\n".join(p["lines"]).strip())), 6000)))
    return out


def cards(task, folder):
    """Each version of the desk card the hub logged, and the current one."""
    seen, out = set(), []
    path = os.path.join(folder, "CARD.json")
    now = board.load(path, None) if os.path.isfile(path) else None
    versions = [r for r in rows(CARDS) if r.get("task") == task]
    if isinstance(now, dict):
        versions.append(dict(now, stamp=local(mtime(path))))
    for c in versions:
        if c.get("stamp") in seen:
            continue
        seen.add(c.get("stamp"))
        v = c.get("verdict") or {}
        mark = "✓" if (v.get("level") or "ok") == "ok" else "!"
        out.append(event(clock(c.get("stamp")), "lab master", "Lab master",
                         "Card: {} {}".format(mark, v.get("text") or c.get("title") or ""), "card", tip="Desk card for the {} step".format(c.get("step") or "?"),
                         text="**{}** ({} step)\n\n{}".format(c.get("title") or "", c.get("step") or "?", "\n".join(
                             x for x in [c.get("result") or ""] + ["- " + p for p in c.get("points") or []] if x))))
    return out


def owner(task, meta, zone):
    """The user's decisions: choices on cards, desk replies and requests, and what the station recorded."""
    out = []
    for r in board.load_decisions():
        if r.get("task") == task:
            out.append(event(clock(r.get("time")), "you", "You", "Chose \"{}\": {}".format(r.get("choice"), r.get("question")),
                             "decision", text=r.get("result") or ""))
    said = {"reply": "Replied to the researcher", "review-send": "Sent the lab master's corrections to the researcher",
            "review-card": "Asked the lab master to review this card again"}
    for r in rows(os.path.join(board.LAB, "actions.log")):
        if r.get("task") == task and r.get("ok") and r.get("action") in said:
            out.append(event(clock(r.get("time")), "you", "You", said[r["action"]] + (": " + plain(r["text"]) if r.get("text") else ""),
                             "action", text=r.get("text") or ""))
    for s in meta.get("steps") or []:
        if s.get("accepted"):
            out.append(event(clock(s["accepted"], zone), "you", "You" if s.get("accepted_by") in (None, site_config.OWNER) else s["accepted_by"],
                             "Accepted the results (step {})".format(s.get("n")), "accept"))
    c = meta.get("cancelled")
    if isinstance(c, dict):
        out.append(event(clock(c.get("time"), zone), "you", "You", "Cancelled {}{}".format(
            ", ".join(c.get("jobs") or []) or "its jobs", ": " + c["reason"] if c.get("reason") else ""), "cancel"))
    ok = str(meta.get("untested_system_ok") or "")
    if ok:
        by, _, when = ok.partition(", ")
        out.append(event(clock(when, zone), "you", "You" if by == site_config.OWNER else by,
                         "Let it run on a system that isn't converged yet", "keep"))
    if meta.get("created"):
        out.append(event(clock(meta["created"]), "lab master", "Lab master", "Drafted the task; it was created", "created"))
    return out


def auto_runs():
    """When the lab master reviewed on his own (auto-review, hub/actions.py): (start, end) epoch pairs from
    actions.log, with 5 min after each for the review's upload. A run with no end logged counts 3 h."""
    log = rows(os.path.join(board.LAB, "actions.log"))
    ends = {r.get("started"): clock(r.get("time")) for r in log if r.get("action") == "auto-review-done" and r.get("auto")}
    out = []
    for r in log:
        start = clock(r.get("started")) if r.get("action") == "auto-review" and r.get("auto") else None
        if start:
            out.append((start, (ends.get(r["started"]) or start + 3 * 3600) + 300))
    return out


def discussion(task):
    thread = board.load(os.path.join(board.LAB, "discuss", task + ".json"), {})
    return [event(clock(m.get("time")), "you" if m.get("who") == site_config.OWNER else "lab master",
                  "You" if m.get("who") == site_config.OWNER else "Lab master", "Discuss: " + plain((m.get("text") or "").split("\n")[0]),
                  "discuss", text=clip(m.get("text") or "", 4000)) for m in thread.get("messages") or []]


# ---------- what the office gets ----------

def events(task, cluster, t=None, live_jobs=None):
    """Every line of the task's timeline, newest first (internal: with epoch times)."""
    folder, zone = os.path.join(RESULTS, task), ZONES.get(cluster)
    meta = board.load(os.path.join(folder, ".rcc", "task.json"), {})
    out = steps(folder, meta, zone, bool((t or {}).get("researcher_active")))
    step_times = {e["step"]: (e["role"], e["t"]) for e in out}
    out += jobs(folder, meta, zone, live_jobs or {}) + review_passes(folder, step_times) + cards(task, folder) + \
        owner(task, meta, zone) + discussion(task)
    auto = auto_runs()
    for e in out:                                   # his passes and cards from a review he started on his own
        if e["kind"] in ("review", "card") and not e.get("rough") and any(a <= e["t"] <= b for a, b in auto):
            e["label"] = "Lab master (auto)"
    return sorted(out, key=lambda e: e["t"], reverse=True)


def outdated(task, evs, t=None, card=None):
    """What happened after the lab master saved the card, or None (rule in the module docstring)."""
    folder = os.path.join(RESULTS, task)
    since = mtime(os.path.join(folder, "CARD.json"))
    if not since:
        return None
    later = [e for e in evs if e["t"] > since]
    job_ids = sorted({j for e in later if e["kind"] in ("approve", "job") for j in e.get("jobs") or []})
    step_ns = sorted({e["step"] for e in later if e["kind"] == "step"})
    reviews = [e for e in later if e["kind"] == "review" and e["t"] > since + REVIEW_GRACE]
    files = [] if step_ns else sorted(
        os.path.relpath(p, folder) for p in glob.glob(os.path.join(folder, "REPORT-*.md")) + glob.glob(os.path.join(folder, "SUMMARY-*.json")) +
        glob.glob(os.path.join(folder, "BRIEF.md")) + glob.glob(os.path.join(folder, "analysis", "*")) if (mtime(p) or 0) > since)
    sub, t = None, t or {}
    if t.get("status") == "waiting_owner" and t.get("submit_dir") not in (None, ".") and (card or {}).get("primary") == "approve":
        said = json.dumps({k: (card or {}).get(k) for k in ("title", "result", "verdict", "points", "decisions")}, ensure_ascii=False)
        sub = t["submit_dir"].strip("/") if t["submit_dir"].strip("/") not in said else None
    parts = []
    if job_ids:
        parts.append("{} job{}".format(len(job_ids), "" if len(job_ids) == 1 else "s"))
    if step_ns:
        parts.append("{} researcher step{}".format(len(step_ns), "" if len(step_ns) == 1 else "s"))
    if reviews:
        parts.append("a newer review")
    if files:
        parts.append("{} changed".format(", ".join(files[:2]) + (" and {} more".format(len(files) - 2) if len(files) > 2 else "")))
    if not parts and not sub:
        return None
    text = ", ".join(parts) + " since" if parts else ""
    if sub:
        text += ("; " if text else "") + "Approve now sends {}/job.sh, which the card doesn't mention".format(sub)
    seen = "; ".join("{} {}: {}".format(local(e["t"])[:16].replace("T", " "), e["label"], e["head"].rstrip("."))
                     for e in reversed(later) if e["kind"] in ("approve", "job", "step", "review"))
    brief = "Card saved {}. Since then: {}.{}{}".format(local(since)[:16].replace("T", " "), clip(seen, 1800) or "nothing the hub could place",
                                                       " Files changed: {}.".format(", ".join(files[:8])) if files else "",
                                                       " Approve now sends {}/job.sh.".format(sub) if sub else "")
    return {"written": local(since), "text": text, "jobs": job_ids, "steps": step_ns, "brief": brief}


def for_office(evs, limit=60):
    """The timeline as the office shows it: local times, newest first."""
    return [{k: v for k, v in dict(e, id="{}-{}".format(e["kind"], n), time=local(e["t"])).items()
             if k not in ("t", "jobs", "role") and v not in (None, "")} for n, e in enumerate(evs[:limit])]


def log_cards():
    """Keep each new version of every desk card in hub/lab/card-history.jsonl: CARD.json holds only the latest."""
    seen = {(r.get("task"), r.get("stamp")) for r in rows(CARDS)}
    new = []
    for path in sorted(glob.glob(os.path.join(RESULTS, "*", "CARD.json"))):
        task, stamp = os.path.basename(os.path.dirname(path)), local(mtime(path))
        c = board.load(path, None) if (os.path.basename(os.path.dirname(path)), stamp) not in seen else None
        if isinstance(c, dict):
            new.append({"task": task, "stamp": stamp, "logged": local(time.time()), "step": c.get("step"), "title": c.get("title"),
                        "result": c.get("result"), "verdict": c.get("verdict"), "points": c.get("points"), "primary": c.get("primary")})
    if new:
        with open(CARDS, "a") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(new)


if __name__ == "__main__":
    tid = board.resolve_task(sys.argv[1])[0] if len(sys.argv) > 1 else sys.exit("usage: hub/timeline.py <task> [cluster]")
    for e in events(tid, sys.argv[2] if len(sys.argv) > 2 else board.resolve_task(tid)[1]):
        print("{}{}  {:28} {}".format(local(e["t"])[:16].replace("T", " "), "~" if e.get("rough") else " ", e["label"], e["head"]))
