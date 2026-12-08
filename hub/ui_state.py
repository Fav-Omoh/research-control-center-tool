#!/usr/bin/env python3
"""Write ui/state.json: what the office UI shows, gathered from each cluster's station and the hub.

    python3 hub/ui_state.py            # once
    python3 hub/ui_state.py --every 60 # keep refreshing (the hub refreshes every minute itself)

Needs an open SSH connection per cluster (`ssh <cluster>`); a cluster without one shows as offline.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import time

import board
import projects
import systems
import deck as decks
import library
import questions
import readinglists
import timeline
import site_config
import memory
import taskid
import usage
import builder                 # the builder chat (hub/builder.py)
import importlib
importlib.reload(site_config)  # first: the helpers below read the owner and the clusters from it
importlib.reload(board)        # the hub reloads this file on every refresh; reload its helpers with it,
importlib.reload(projects)     # so an edit to them can never leave a half-updated hub
importlib.reload(systems)
importlib.reload(decks)
importlib.reload(library)
importlib.reload(questions)
importlib.reload(readinglists)
importlib.reload(timeline)
importlib.reload(memory)
importlib.reload(usage)
importlib.reload(builder)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLUSTERS = site_config.CLUSTERS              # each cluster's kit folder, from site.env
OUT = os.environ.get("RCC_STATE_FILE") or os.path.join(HERE, "ui", "state.json")   # override for a test server
last_answer = globals().get("last_answer", {})   # cluster -> (time, its last rcc-station json); kept across the hub's per-minute reload
RESULTS = timeline.RESULTS                     # results/, or RCC_RESULTS_DIR for a test server


def cluster_state(name, rcc):
    if rcc is None:
        return {"online": False, "reason": "no station yet", "tasks": [], "jobs": []}
    if subprocess.run(["ssh", "-O", "check", name], capture_output=True).returncode != 0:
        return {"online": False, "reason": "no SSH connection (VPN + `ssh {}`)".format(name),
                "tasks": [], "jobs": []}
    try:
        out = subprocess.run(["ssh", name, rcc + "/bin/rcc-station json"], capture_output=True,
                             text=True, timeout=60)
    except subprocess.TimeoutExpired:
        # A busy login node or a slow filesystem: its last answer, marked slow, so the other cluster and the
        # desk keep updating. Offline once that answer is 30 min old.
        when, text = last_answer.get(name, (0, None))
        if text is None or time.time() - when > 1800:
            return {"online": False, "reason": "{} didn't answer in 60 s".format(name.title()), "tasks": [], "jobs": []}
        data = waiting_now(json.loads(text))
        data["online"] = True
        data["slow"] = "slow to answer since " + time.strftime("%H:%M", time.localtime(when))
        return data
    if out.returncode != 0:
        return {"online": False, "reason": out.stderr.strip()[-200:], "tasks": [], "jobs": []}
    data = waiting_now(json.loads(out.stdout))
    data["online"] = True
    last_answer[name] = (time.time(), out.stdout)
    return data


def waiting_now(data):
    """A station from before the waiting_owner name reports its waiting tasks under an older waiting_* status."""
    for t in data.get("tasks", []):
        if str(t.get("status", "")).startswith("waiting_"):
            t["status"] = "waiting_owner"
    return data


def inbox_items(floors):
    """What lands on the user's desk: approvals, decisions, and plans the lab master drafted."""
    items = []
    for cluster, data in floors.items():
        for t in data.get("tasks", []):
            if t["status"] != "waiting_owner":
                continue
            err = t.get("run_error")                # the researcher's run itself failed (station.run_error)
            if err:
                kind = "decision"
                text = "{}: the researcher {}".format(t["id"], "couldn't start: Claude is signed out on " + cluster.title()
                                                      if err.get("sign_in") else "couldn't finish: " + err.get("text", "")[:120])
            elif t["last_role"] == "setup" and t["report_status"] == "READY":
                kind, text = "approval", "Approve submitting " + t["id"]
            elif t["last_role"] == "triage":
                kind, text = "approval", "Approve the proposed fix for " + t["id"]
            elif t["last_role"] == "analysis" and t["report_status"] != "BLOCKED":
                kind, text = "decision", "Results for {} are in, with a question for you".format(t["id"])
            else:
                kind, text = "decision", "{} needs a decision ({})".format(t["id"], t["report_status"])
            items.append({"cluster": cluster, "task": t["id"], "kind": kind, "text": text,
                          "report_status": t["report_status"], "role": t["last_role"]})
            if err:                                 # why, Try again, and whether Claude is signed in there now
                items[-1].update({"run_error": err, "retry": t.get("retry"),
                                  "signed_in": (data.get("claude") or {}).get("signed_in")})
            if t["last_role"] in ("setup", "triage"):       # the folder whose job.sh Approve submits
                items[-1].update({"submit_dir": t.get("submit_dir"), "submit_why": t.get("submit_why"), "resources": t.get("resources"),
                                  "gate": systems.task_gate(t)})   # an unconverged system: Approve needs the user's override
    for cluster, data in floors.items():          # jobs running outside the lab standards: the user cancels or keeps them
        for t in data.get("tasks", []):
            why = systems.task_gate(t) if t["status"] == "job_running" else None
            if why:
                items.append({"cluster": cluster, "task": t["id"], "kind": "guard", "role": t["last_role"],
                              "report_status": t["report_status"], "gate": why,
                              "text": "{} has a job running outside the lab standards".format(t["id"])})
    for cluster, data in floors.items():          # a running job the station thinks is frozen: the user stops it or keeps it
        for t in data.get("tasks", []):           # (station.py mark_frozen, 2026-12-06: a job sat 20 h after an OOM kill)
            fz = t.get("frozen") if t.get("status") == "job_running" else None
            if fz and not fz.get("stopped"):
                items.append({"cluster": cluster, "task": t["id"], "kind": "frozen", "role": t["last_role"],
                              "report_status": t["report_status"], "frozen": fz,
                              "text": "{} has a job that looks frozen".format(t["id"])})
    for cluster, data in floors.items():          # finished tasks whose reviewed card still has choices for the user stay on the desk
        for t in data.get("tasks", []):
            path = os.path.join(RESULTS, t["id"], "CARD.json")
            if t["status"] != "done" or (t.get("needs_review") and not t.get("fixes_only")) or not os.path.isfile(path):
                continue                                    # (his own report fixes since the review don't hide it)
            card = board.load(path, {})
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))
            chosen = board.decided(t["id"], stamp)
            if card.get("step", "analysis") == t["last_role"] and any(d.get("id") not in chosen for d in card.get("decisions") or []):
                items.append({"cluster": cluster, "task": t["id"], "kind": "decision", "done": True, "role": t["last_role"],
                              "report_status": t["report_status"], "text": "Choices for you on {}".format(t["id"])})
    drafts = os.path.join(HERE, "hub", "drafts")
    try:                                                    # system pages waiting for the user in the Memory window
        pages = {c.get("file"): c["id"] for c in memory.waiting() if c.get("kind") == "standards"}
    except Exception:
        pages = {}
    for name in sorted(os.listdir(drafts)) if os.path.isdir(drafts) else []:
        folder = os.path.join(drafts, name)
        if name not in ("pushed", "dismissed") and os.path.isfile(os.path.join(folder, "task.json")):
            try:
                meta = json.load(open(os.path.join(folder, "task.json")))
            except (OSError, ValueError):
                meta = {}
            brief = os.path.join(folder, "BRIEF.md")
            try:                                            # the card names its project's code, not the folder's first word
                code = (projects.load_index()["projects"].get(meta.get("project") or "") or {}).get("code")
            except Exception:
                code = None
            # The convergence task that will unblock it, if one is under way (2026-12-05: "what is this about?")
            conv = next(({"id": t["id"], "status": t.get("status"), "cluster": c} for c, d in floors.items() for t in d.get("tasks", [])
                         if t.get("system") == meta.get("system") and t.get("kind") == "convergence"
                         and t.get("status") not in ("done", "cancelled")), None)
            items.append({"cluster": "hub", "task": name, "kind": "plan", "project_code": code, "gate_task": conv,
                          "text": "Lab master drafted {}{}: create it?".format(
                              meta.get("title") or name, " on " + meta["cluster"].capitalize()
                              if meta.get("cluster") and meta["cluster"] not in (meta.get("title") or "").lower() else ""),
                          "draft_text": open(brief, errors="replace").read()[:20000] if os.path.isfile(brief) else None,
                          "gate": systems.gate(meta)[0],        # why new-task would refuse it, or None
                          "gate_override": systems.gate(meta)[1],  # an unconverged system: the user may create it anyway
                          "gate_card": pages.get("systems/{}.md".format(meta.get("system"))) if systems.gate(meta)[0] else None,
                          "draft_files": sorted(f for f in os.listdir(folder) if not f.startswith("."))})
    import outlines                                         # plans waiting for the user's choices (hub/outlines.py)
    for o in outlines.waiting():
        items.append({"cluster": "hub", "task": o["id"], "kind": "outline", "text": "Choices for the lab master's plan: " + o["title"],
                      "outline": {k: o.get(k) for k in ("title", "goal", "steps", "cost", "source", "slug", "request")},
                      "decisions": len(o["decisions"])})
    titles = {k: v["title"] for k, v in projects.load_index()["projects"].items()}
    for prop in projects.load_proposals():                  # searches the lab master suggests; the user sends them to Hartree
        if prop["status"] == "proposed":
            items.append({"cluster": "hub", "task": prop["id"], "kind": "search", "project": prop["project"],
                          "text": "Suggested search for {}".format(titles.get(prop["project"], prop["project"])),
                          "request": prop["request"], "why": prop["why"], "for_task": prop.get("task")})
    return items



def decks_state():
    """Today's daily deck (built from local files) and the recent decks, for the slide viewer."""
    try:
        d = decks.ensure_daily()
    except Exception as exc:                            # a deck problem must never break the office
        print("daily deck:", exc)
        d = {}
    seen = board.load(os.path.join(decks.DECKS, "seen.json"), {}).get("daily")
    return {"daily": {"id": d.get("id"), "empty": d.get("empty", True), "narrative_status": d.get("narrative_status"),
                      "seen": seen == time.strftime("%Y-%m-%d")} if d else None,
            "recent": decks.recent()}

def literature_state():
    """Hartree's desk: what the literature researcher is doing, and the reading lists, newest first, with their threads
    (hub/readinglists.py). If that fails, the lists alone, so the office and the banners keep working."""
    try:
        return readinglists.office_state()
    except Exception as exc:
        print("literature state:", exc)
    base = readinglists.LIT
    act_file = os.path.join(base, "activity.json")
    act = {"activity": "idle"}
    if os.path.isfile(act_file):
        try:
            act = json.load(open(act_file))
            pid = int(act.get("pid") or 0)
            if pid <= 0:
                raise ValueError("no pid")
            os.kill(pid, 0)                                 # the launcher is still running
        except (OSError, ValueError):
            act = {"activity": "idle"}                      # stale file from a run that was killed
    lists = []
    for path in sorted(glob.glob(os.path.join(base, "L[0-9][0-9][0-9]-*", "list.json")), reverse=True)[:30]:
        try:
            d = json.load(open(path))
        except ValueError:
            continue
        html = os.path.join(HERE, "notebooks", "html", "literature", d["id"] + ".html")
        papers = d.get("papers", [])
        lists.append({"id": d["id"], "title": d.get("title") or "", "prompt": d.get("prompt", "")[:400], "count": len(papers),
                      "peer_reviewed": sum(1 for p in papers if p.get("peer_reviewed")),
                      "preprints": sum(1 for p in papers if p.get("peer_reviewed") is False),
                      "seeds": sum(1 for x in d.get("seeds", []) if x.get("id")),
                      "created": d.get("created"), "status": d.get("status"),
                      "reply": (d.get("reply") or "")[:3000],
                      "html": "/notebooks/html/literature/{}.html".format(d["id"]) if os.path.isfile(html) else None})
    return {**act, "lists": lists}


def fock_state():
    """Fock's corner: what he's doing, his question threads, open work orders, and the latest hand-overs to
    the lab master and reading lists brought to him (the office walks each new one over)."""
    try:
        return questions.office_state()
    except Exception as exc:                            # Fock's records must never break the office
        print("fock state:", exc)
        return {"activity": "idle", "threads": []}


def card_for(task, role, t, floors):
    """The desk card for a task's current step. The lab master's results/<task>/CARD.json when it covers the
    current report (it carries the one-click decisions); otherwise the researcher's brief from
    SUMMARY-<role>.json, whose proposed decisions are shown read-only until he has reviewed them."""
    folder = os.path.join(RESULTS, task)
    path, card = os.path.join(folder, "CARD.json"), None
    if os.path.isfile(path) and (not t.get("needs_review") or t.get("fixes_only")):   # his own fixes since don't void it
        try:
            c = json.load(open(path))
        except ValueError:
            c = None
        if isinstance(c, dict) and c.get("step", role) == role:
            # The file's save time identifies this version of the card (agents' own timestamps can be off).
            card = dict(c, source="lab master", stamp=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path))))
    if card is None:
        try:
            s = json.load(open(os.path.join(folder, "SUMMARY-{}.json".format(role))))
        except (OSError, ValueError):
            s = None
        if not isinstance(s, dict):
            return None
        fig = (s.get("figures") or [{}])[0]
        card = {"source": "researcher", "why": s.get("why") or s.get("question"), "result": s.get("headline"),
                "figure": {"file": fig.get("file"), "caption": fig.get("caption")} if fig.get("file") else None,
                "structure": s.get("structure"), "decisions": s.get("decisions") or [],
                "stale": bool(t.get("needs_review") and os.path.isfile(path))}
    card["task"] = task
    card["decided"] = board.decided(task, card.get("stamp")) if card["source"] == "lab master" else {}
    status = {x["id"]: x["status"] for d in floors.values() for x in d.get("tasks", [])}
    card["milestones"] = [{"title": m["title"], "done": sum(1 for x in m["tasks"] if status.get(x) == "done"),
                           "total": len(m["tasks"])}
                          for m in board.load_board().get("milestones", []) if task in m.get("tasks", []) and not m.get("reached")]
    cluster = next((c for c, d in floors.items() for x in d.get("tasks", []) if x["id"] == task), None)
    try:                                               # who said what on the task, and whether his card is out of date
        live = {j["id"]: j.get("state") for j in (floors.get(cluster) or {}).get("jobs", []) if j.get("task") == task}
        evs = timeline.events(task, cluster, t, live)
        card["timeline"] = timeline.for_office(evs)
        if card["source"] == "lab master":
            card["outdated"] = timeline.outdated(task, evs, t, card)
    except Exception as exc:                           # a timeline problem must never hide the card
        print("timeline {}: {}".format(task, exc))
    again = board.load(os.path.join(board.LAB, "card-reviews.json"), {})          # Review it again: waiting, or his run
    running = again.get("running") or {}
    card["again"] = "queued" if any(q.get("task") == task for q in again.get("queue") or []) else "running"         if running.get("task") == task and running.get("started", "") > time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 3600)) else None
    return card


def discussions():
    """The user's conversations with the lab master about a task (hub/lab/discuss/<task>.json), last 14 days."""
    folder, out = os.path.join(board.LAB, "discuss"), {}
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        path = os.path.join(folder, name)
        if name.endswith(".json") and time.time() - os.path.getmtime(path) < 14 * 86400:
            try:
                out[name[:-5]] = json.load(open(path))["messages"][-30:]
            except (OSError, ValueError, KeyError):
                pass
    return out


def task_brief(tid):
    """Headline, why, figure and structure for a task, from its card or its latest summary."""
    folder = os.path.join(RESULTS, tid)
    card, summ = board.load(os.path.join(folder, "CARD.json"), {}), {}
    for role in ("analysis", "triage", "setup"):
        summ = board.load(os.path.join(folder, "SUMMARY-{}.json".format(role)), {})
        if summ:
            break
    url = lambda f: "/results/{}/{}".format(tid, f) if f and os.path.isfile(os.path.join(folder, f)) else None
    fig = (card.get("figure") or {}).get("file") or ((summ.get("figures") or [{}])[0]).get("file")
    struct = (card.get("structure") or {}).get("file") or (summ.get("structure") or {}).get("file")
    return {"headline": card.get("result") or summ.get("headline"), "why": card.get("why") or summ.get("why"),
            "title": card.get("title") or summ.get("title"), "figure": url(fig), "structure": url(struct), "card": card}


def task_links(ledger):
    """What each task built on, from its own record: folders it reused as inputs (task.json context_dirs)
    and earlier tasks its brief names. Read from the pushed drafts on this Mac."""
    full = {taskid.short(tid): tid for tid in ledger}
    out = {}
    for folder in [f for f in glob.glob(os.path.join(HERE, "hub", "drafts", "pushed", "*")) if taskid.FULL.match(os.path.basename(f))]:
        tid = os.path.basename(folder)
        meta = board.load(os.path.join(folder, "task.json"), {})
        inputs = {full.get(taskid.short(str(c).split("/")[0])) for c in meta.get("context_dirs") or []} - {None, tid}
        brief = os.path.join(folder, "BRIEF.md")
        named = set(taskid.TASK_ID.findall(open(brief, errors="replace").read())) if os.path.isfile(brief) else set()
        mentions = {full.get(n) for n in named} - {None, tid} - inputs
        out[tid] = [{"id": x, "kind": "inputs"} for x in sorted(inputs)] + [{"id": x, "kind": "mentions"} for x in sorted(mentions)]
    return out


def projects_state(floors, lists):
    """Each project with its tasks, decisions, reading lists and open ends, for the project room."""
    tasks = {t["id"]: dict(t, cluster=c) for c, d in floors.items() for t in d.get("tasks", [])}
    ledger = {}
    path = os.path.join(HERE, "hub", "lab", "task-ids.txt")
    for line in open(path) if os.path.isfile(path) else []:
        parts = line.rstrip("\n").split("\t")
        if len(parts) >= 3:
            ledger[parts[0]] = (parts[1], parts[2][:10])
    decisions, items, lists = board.load_decisions(), board.load_items(), {l["id"]: l for l in lists}
    links = task_links(ledger)
    home = {t: slug for slug, p in projects.load_index()["projects"].items() for t in p["tasks"]}
    out = []
    for slug, p in projects.load_index()["projects"].items():
        page_file = projects.page_path(slug)
        page = open(page_file, errors="replace").read() if os.path.isfile(page_file) else ""
        sec = projects.sections(page)
        rows, open_ends = [], []
        for tid in p["tasks"]:
            t, b = tasks.get(tid, {}), task_brief(tid)
            rows.append({"id": tid, "title": t.get("title") or b["title"] or tid, "status": t.get("status", "unknown"),
                         "cluster": t.get("cluster") or ledger.get(tid, ("?",))[0], "date": ledger.get(tid, ("", ""))[1],
                         "headline": b["headline"], "why": b["why"], "figure": b["figure"], "structure": b["structure"],
                         "notebook": "/notebooks/html/tasks/{}.html".format(tid), "uses": links.get(tid, [])})
            chosen = {d["decision"] for d in decisions if d["task"] == tid}
            if t.get("status") != "done":
                for d in b["card"].get("decisions") or []:
                    if d.get("id") not in chosen:
                        open_ends.append({"kind": "decision", "text": d.get("question", ""), "task": tid})
        open_ends += [{"kind": "item", "text": i["text"][:200], "task": i.get("task")} for i in items
                      if i["status"] in ("open", "sent") and i.get("task") in p["tasks"]]
        open_ends += [{"kind": "search", "text": x["request"][:200], "task": x.get("task")} for x in projects.load_proposals()
                      if x["status"] == "proposed" and x["project"] == slug]
        titles = {k: v["title"] for k, v in projects.load_index()["projects"].items()}
        related = [{"slug": k, "title": titles[k], "text": l.lstrip("-* ").split(":", 1)[-1].strip()}
                   for l in (sec.get("related") or "").splitlines() for k in titles
                   if k != slug and l.strip().startswith(("-", "*")) and l.lstrip("-* ").startswith(k)]
        data_links = {}                                                          # this project's work that built on another project's
        for tid in p["tasks"]:
            for u in links.get(tid, []):
                other = home.get(u["id"])
                if other and other != slug:
                    data_links.setdefault(other, []).append("{} {} {}".format(taskid.short(tid), "reused" if u["kind"] == "inputs" else "built on", taskid.short(u["id"])))
        mp = board.load(projects.map_path(slug), None)                             # the metro map, kept by the lab master
        map_errors = projects.check_map(slug, mp) if isinstance(mp, dict) else []
        out.append({"slug": slug, "title": p["title"], "goal": p["goal"], "status": p["status"], "related": related, "code": p.get("code"),
                    "map": mp if isinstance(mp, dict) and mp.get("stations") and not map_errors else None,
                    "map_errors": map_errors[:5],
                    "data_links": [{"slug": k, "title": titles.get(k, k), "via": v} for k, v in data_links.items()],
                    "question": next((l for l in (sec.get("current question") or "").splitlines() if l.strip() and not l.startswith("(")), ""),
                    "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(page_file))) if page else "",
                    "page": page[:20000], "next": [l.lstrip("-* ").strip() for l in (sec.get("next") or "").splitlines() if l.strip().startswith(("-", "*"))],
                    "tasks": rows, "decisions": [d for d in decisions if d["task"] in p["tasks"]],
                    "lists": [{"id": lid, "prompt": lists[lid]["prompt"], "count": lists[lid]["count"], "html": lists[lid]["html"]}
                              for lid in p["lists"] if lid in lists],
                    "open": open_ends,
                    "systems": [{k: s[k] for k in ("slug", "title", "status")} for s in systems.load().values() if slug in s["projects"]]})
    return out


def board_state(floors):
    """The user's board, with each sent to-do's latest answer: the lab master's saved reply, or the report of the
    researcher step the send started (known from the station's step count, so cluster clocks don't matter)."""
    data = board.load_board()
    tasks = {t["id"]: t for d in floors.values() for t in d.get("tasks", [])}
    for todo in data.get("todos", []):
        last = (todo.get("sent") or [None])[-1]
        if not last:
            continue
        if last["to"] == "lab master":
            ans = next((a for a in reversed(todo.get("answers") or []) if a["time"] >= last["time"]), None)
            path = os.path.join(HERE, ans["file"]) if ans else None
            todo["answer"] = {"by": "lab master", "time": ans["time"], "text": open(path, errors="replace").read()[-12000:]} \
                if path and os.path.isfile(path) else {"by": "lab master", "pending": True}
        elif last.get("task"):
            t = tasks.get(last["task"])
            done = t and last.get("after_step") is not None and t.get("step", 0) > last["after_step"] \
                and not t.get("researcher_active") and t.get("report_status")
            todo["answer"] = {"by": last["to"], "status": t["report_status"], "task": t["id"]} if done \
                else {"by": last["to"], "pending": True, "offline": t is None}
    return data


def lab_history(n=12):
    """His latest plans and reviews, newest first (each finished run is kept in hub/lab/history/; -review-auto.md
    is one he started on his own)."""
    folder = os.path.join(board.LAB, "history")
    rows = []
    for name in sorted(os.listdir(folder), reverse=True)[:n] if os.path.isdir(folder) else []:
        m = re.match(r"(\d{8})-(\d{6})-(\w+?)(-auto)?\.md$", name)
        if m:
            d, t = m.group(1), m.group(2)
            rows.append({"kind": m.group(3), "auto": bool(m.group(4)), "time": "{}-{}-{} {}:{}".format(d[:4], d[4:6], d[6:], t[:2], t[2:4]),
                         "text": open(os.path.join(folder, name), errors="replace").read()[-8000:]})
    return rows


def auto_review_state():
    """Auto-review's switch and status for the lab master's section (hub/actions.py keeps hub/lab/auto-review.json).
    None until the hub has written it, so the switch shows only once the running hub does auto-review."""
    a = board.load(os.path.join(board.LAB, "auto-review.json"), None)
    if not isinstance(a, dict):
        return None
    today = time.strftime("%Y-%m-%d")
    count = a.get("count", 0) if a.get("day") == today else 0
    return {"on": a.get("on", True), "count": count, "cap": a.get("cap"), "delay_min": round((a.get("delay") or 300) / 60),
            "waiting": a.get("waiting") or [], "due": a.get("due"), "capped": a.get("capped") == today and count >= (a.get("cap") or 12),
            "last": a.get("last")}


# A task at "job on the cluster" whose jobs are no longer live is stuck once the station has had time to check them:
# right after an approval its jobs are SUBMITTED, and right after they end the station picks them up within its 3-min
# cycle, so neither is a failure (2026-12-06: a task showed "job check failed" just after approval). Stuck: the
# station kept a check error, or no live job for STUCK_AFTER. The first-seen times survive the hub's per-minute reload.
STUCK_AFTER = 600
STUCK_SEEN = globals().get("STUCK_SEEN", {})


def mark_stuck(floors):
    now, seen = time.time(), set()
    for d in floors.values():
        live = {j.get("task") for j in d.get("jobs") or [] if not j.get("state") or j.get("state") in timeline.LIVE}
        queued = {q.get("task") for q in d.get("queue") or [] if isinstance(q, dict)}
        for t in d.get("tasks") or []:
            if t.get("status") != "job_running":
                continue
            idle = t.get("id") not in live and t.get("id") not in queued
            if idle:
                seen.add(t["id"])
                first = STUCK_SEEN.setdefault(t["id"], now)
            t["stuck"] = bool(t.get("check_error")) or (idle and now - first > STUCK_AFTER)
    for k in [k for k in STUCK_SEEN if k not in seen]:
        del STUCK_SEEN[k]


def review_progress(activity):
    """A running review's progress, from its log (2026-12-06: the panel said "reviewing PRC001" for a whole
    six-task run). Done: tasks whose CARD.json he wrote in this run (he finishes one task before the next). Current:
    the unfinished task his latest action named. Sets activity["done"] and activity["current"]."""
    tasks = activity.get("tasks") or []
    if activity.get("activity") != "reviewing" or not tasks:
        return
    logs = [p for p in glob.glob(os.path.join(board.LAB, "logs", "*.jsonl")) if not p.endswith("-discuss.jsonl")]
    if not logs:
        return
    path = max(logs, key=os.path.getmtime)
    if time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path))) < (activity.get("since") or ""):
        return                                          # the run hasn't written its log yet
    done, last = [], {}
    n = 0
    with open(path, errors="replace") as f:
        for line in f:
            if '"tool_use"' not in line:
                continue
            try:
                content = (json.loads(line).get("message") or {}).get("content") or []
            except ValueError:
                continue
            for c in content:
                if c.get("type") != "tool_use":
                    continue
                n += 1
                text = json.dumps(c.get("input") or {})
                for t in tasks:
                    if t in text:
                        last[t] = n
                        target = str((c.get("input") or {}).get("file_path") or "")     # the file written, not one it names
                        if c.get("name") in ("Write", "Edit") and target.endswith(t + "/CARD.json") and t not in done:
                            done.append(t)
    left = [t for t in tasks if t not in done and t in last]
    activity["done"] = [t for t in tasks if t in done]
    activity["current"] = max(left, key=lambda t: last[t]) if left else None


def lab_queue(floors, fock, decks_now):
    """What waits for the lab master, in the order he takes it (hub/actions.py lab_next), each with who it's from and
    since when (2026-12-06: "how do i see what is waiting on labmaster and from who?"): the user's asks and Fock's
    Make it work hand-overs, oldest first; then reports the researchers finished; then the daily slides' story, which
    he writes only when nothing else waits. (Library notes are Hartree's since 2026-12-06.)"""
    def stamp(t):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t)) if t else None
    asks = [{"from": "Fock", "what": "Make it work: " + (h.get("title") or h.get("thread") or ""), "since": h.get("time"),
             "kind": "handover"} for h in fock.get("handovers") or [] if h.get("status") == "queued"]
    for q in board.load(os.path.join(board.LAB, "card-reviews.json"), {}).get("queue") or []:
        asks.append({"from": "You", "what": "Review it again: the {} card".format(q.get("task", "").split("-")[0]) +
                     (" ({})".format(q["why"]) if q.get("why") else ""), "since": q.get("asked"), "kind": "card"})
    for q in board.load(os.path.join(board.LAB, "requests.json"), {}).get("queue") or []:
        asks.append({"from": "You", "what": q.get("shown") or "A request", "since": q.get("asked"), "kind": "request"})
    asks.sort(key=lambda a: a["since"] or "")
    seen = (board.load(os.path.join(board.LAB, "auto-review.json"), {}) or {}).get("seen") or {}
    reports = []
    for cluster, d in floors.items():
        for t in d.get("tasks") or []:
            if t.get("needs_review"):
                first = seen.get(t["id"]) or [None, None]
                reports.append({"from": "{} researcher".format(cluster.capitalize()), "kind": "review", "task": t["id"],
                                "what": "{} {} report: {}".format(t["id"].split("-")[0], t.get("last_role") or "", t.get("title") or ""),
                                "since": stamp(first[1]), "later": bool(t.get("researcher_active"))})
    reports.sort(key=lambda a: a["since"] or "")
    rest = []
    daily = (decks_now or {}).get("daily") or {}
    if daily.get("id") and not daily.get("empty") and daily.get("narrative_status") == "pending":
        rest.append({"from": "The hub", "what": "The story for today's slides", "since": None, "kind": "deck"})
    return asks + reports + rest


def memory_state():
    """What the office shows of the lab's memory: the binder shelf in HQ (a binder per system page) and the side
    panel's link."""
    cards, night = memory.waiting(), memory.nightly_state()
    return {"cards": len(cards), "seed": sum(1 for c in cards if c.get("seed")), "pages": len(memory.waiting_pages()),
            "systems": sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(systems.DIR, "*.md"))),
            "suggestions": sum(1 for s in memory.load(memory.SUGGESTIONS, {"items": []})["items"] if s["status"] == "new"),
            "facts": len(memory.all_facts()),
            "nightly": {k: night.get(k) for k in ("last", "status", "finished", "summary")}}


def usage_state():
    try:
        return usage.state()
    except Exception as exc:                    # never let the usage line stop a refresh
        return {"windows": [], "error": str(exc)}


def build():
    floors = {name: cluster_state(name, rcc) for name, rcc in CLUSTERS.items()}
    try:
        mark_stuck(floors)
    except Exception as exc:                    # never let the flag stop a refresh
        print("stuck tasks:", exc)
    notebook = os.path.join(HERE, "hub", "lab", "NOTEBOOK.md")
    entries = sum(1 for line in open(notebook) if line.startswith("- ")) if os.path.isfile(notebook) else 0
    needs_review = [t["id"] for d in floors.values() for t in d.get("tasks", []) if t.get("needs_review")]
    activity_file = os.path.join(board.LAB, "activity.json")
    activity = json.load(open(activity_file)) if os.path.isfile(activity_file) else {"activity": "idle", "tasks": []}
    where = {t["id"]: c for c, d in floors.items() for t in d.get("tasks", [])}
    activity["floors"] = {task: where.get(task) for task in activity.get("tasks", [])}
    try:
        review_progress(activity)
    except Exception as exc:                    # never let it stop a refresh
        print("review progress:", exc)
    for key, name in (("last_plan", "last-plan.txt"), ("last_review", "last-review.txt"), ("last_request", "last-request.txt")):
        path = os.path.join(board.LAB, name)
        if os.path.isfile(path):
            text = open(path, errors="replace").read()
            # An outline run ends with its decisions as a JSON block the hub turns into a Plan card: show where they
            # went instead of the raw block (the user's note showed a cut-off piece of it, 2026-12-05).
            block = re.compile(r"```(?:json)?\s*\{.*?\"outline\".*?\}\s*```", re.S)
            if key == "last_plan" and block.search(text):
                text = block.sub("*The decisions are on your desk as a Plan card.*", text)
                activity["last_plan_outline"] = True
            activity[key] = text if len(text) <= 8000 else text[:8000].rstrip() + "\n\n(cut here; the full text is in hub/lab/{})".format(name)
            activity[key + "_time"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))
    try:
        timeline.log_cards()                    # every version of each desk card, for its timeline
    except Exception as exc:
        print("card history:", exc)
    inbox = inbox_items(floors)
    lit = literature_state()
    tasks = {t["id"]: t for d in floors.values() for t in d.get("tasks", [])}
    for item in inbox:
        if item["cluster"] != "hub" and item["task"] in tasks:
            item["card"] = card_for(item["task"], item.get("role") or "analysis", tasks[item["task"]], floors)
    fock, decks_now = fock_state(), decks_state()
    try:
        queue = lab_queue(floors, fock, decks_now)
    except Exception as exc:                    # never let the list stop a refresh
        print("lab queue:", exc)
        queue = []
    state = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "site": site_config.public(),              # the owner's name and the clusters, for ui/site.js without the hub
        "floors": floors,
        "inbox": inbox,
        "discussions": discussions(),
        "notifications": board.active_notifications(),
        "decks": decks_now,
        "library": {"papers": sorted(library.load().values(), key=lambda p: p.get("added", ""), reverse=True)},
        "lab_master": {"needs_review": needs_review, **activity, "history": lab_history(), "auto_review": auto_review_state(),
                       "queue": queue},
        "literature": lit,
        "fock": fock,                              # The user's thinking partner (hub/questions.py)
        "projects": projects_state(floors, lit.get("lists", [])),
        "board": board_state(floors),              # The user's to-dos and milestones
        "open_items": board.visible_items(),      # the lab master's corrections, checks and decisions
        "memory": memory_state(),                  # the lab's memory (hub/memory.py): cards waiting for the user
        "usage": usage_state(),                    # Claude usage limits (hub/usage.py), for the side panel
        "builds": board.load(os.path.join(board.LAB, "builds.json"), {}),   # the builder's changes (hub/build.py)
        "builder": builder.summary(),              # the builder chat: approvals waiting, chats at work, items with a chat
        "notebook": {"entries": entries,
                     "updated": time.strftime("%Y-%m-%d %H:%M",
                                              time.localtime(os.path.getmtime(notebook)))
                     if os.path.isfile(notebook) else None},
    }
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, OUT)
    return state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--every", type=float, help="refresh interval in seconds")
    args = parser.parse_args()
    while True:
        try:
            s = build()
            print("{}  inbox {}  to review {}".format(s["generated"], len(s["inbox"]),
                                                      len(s["lab_master"]["needs_review"])))
        except Exception as exc:  # keep the loop alive; the page keeps the last good state
            print("ui_state error:", exc)
        if not args.every:
            break
        time.sleep(args.every)


if __name__ == "__main__":
    main()
