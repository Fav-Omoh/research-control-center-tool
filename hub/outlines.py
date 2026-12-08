#!/usr/bin/env python3
"""Plans in two steps (2026-12-03: "every plan", the user drives): the lab master first returns an outline, only
the decisions the plan needs (structure, cell, method, what is varied, jobs, cost), each with options and his
recommendation. The user decides each on a desk card (the Plan window). A second run drafts exactly that, and flags
what nobody decided instead of choosing it. Plain code; the lab master writes the outline as a JSON block at the
end of his answer, and the hub keeps it here.

  hub/lab/outlines/O###.json   {id, title, goal, steps, decisions, settled, cost, notes, source, request, slug,
                                project, status: waiting|drafting|drafted|dropped, choices, note, created, ...}

  python3 hub/outlines.py list             waiting outlines
  python3 hub/outlines.py prompt <O###>    the drafting instructions for one decided outline (hub/labmaster draft)
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
import site_config  # noqa: E402

LAB = board.LAB
DIR = os.path.join(LAB, "outlines")
ID = re.compile(r"^O\d{3,}$")


class OutlineError(Exception):
    pass


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def path(oid):
    if not ID.match(oid or ""):
        raise OutlineError("no outline {!r}".format(oid))
    return os.path.join(DIR, oid + ".json")


def load(oid):
    o = board.load(path(oid), None)
    if not o:
        raise OutlineError("no outline {}".format(oid))
    return o


def save(o):
    os.makedirs(DIR, exist_ok=True)
    tmp = path(o["id"]) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(o, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path(o["id"]))


def all_outlines():
    out = []
    for f in sorted(os.listdir(DIR)) if os.path.isdir(DIR) else []:
        if f.endswith(".json"):
            o = board.load(os.path.join(DIR, f), None)
            if o:
                out.append(o)
    return out


def waiting():
    return [o for o in all_outlines() if o.get("status") == "waiting"]


def parse(text):
    """The outline in the lab master's answer: the last ```json block (or bare object) holding "outline"."""
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text or "", re.S)
    if not blocks:
        start = (text or "").rfind('{"outline"')
        blocks = [text[start:text.rfind("}") + 1]] if start >= 0 else []
    for raw in reversed(blocks):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        o = data.get("outline") if isinstance(data, dict) else None
        if isinstance(o, dict):
            return check(o)
    return None


def check(o):
    title = " ".join(str(o.get("title") or "").split())[:120]
    if not title:
        raise OutlineError("an outline needs a title")
    decisions = []
    for n, d in enumerate(o.get("decisions") or [], 1):
        opts = [{"label": " ".join(str(x.get("label") if isinstance(x, dict) else x).split())[:200],
                 "detail": " ".join(str(x.get("detail", "") if isinstance(x, dict) else "").split())[:600]}
                for x in d.get("options") or []]
        opts = [x for x in opts if x["label"]]
        q = " ".join(str(d.get("question") or "").split())[:300]
        if not q or len(opts) < 2:
            raise OutlineError("decision {} needs a question and at least two options".format(n))
        rec = d.get("recommend")
        decisions.append({"id": "d{}".format(n), "question": q, "options": opts[:5],
                          "recommend": rec if isinstance(rec, int) and 0 <= rec < len(opts[:5]) else None,
                          "why": " ".join(str(d.get("why") or "").split())[:800]})
    clean = lambda xs: [" ".join(str(x).split())[:400] for x in (xs or []) if str(x).strip()][:20]
    return {"title": title, "goal": " ".join(str(o.get("goal") or "").split())[:600], "steps": clean(o.get("steps")),
            "decisions": decisions, "settled": clean(o.get("settled")), "cost": " ".join(str(o.get("cost") or "").split())[:300],
            "notes": " ".join(str(o.get("notes") or "").split())[:1500]}


def create(outline, source, request="", slug=None, project=None, plan=None):
    with board.editing(os.path.join(LAB, "outlines.ids.json"), {"next": 1}) as ids:
        oid = "O{:03d}".format(ids["next"])
        ids["next"] += 1
    o = dict(outline, id=oid, source=source, request=request[:4000], slug=slug, project=project, plan=plan,
             status="waiting", created=now())
    save(o)
    return oid


def decide(oid, choices, note=""):
    """The user's choices: {decision id: {"option": n} or {"other": "text"}}, every decision answered."""
    o = load(oid)
    if o.get("status") != "waiting":
        raise OutlineError("{} is {} already".format(oid, o.get("status")))
    picked = {}
    for d in o["decisions"]:
        c = (choices or {}).get(d["id"]) or {}
        other = " ".join(str(c.get("other") or "").split())[:800]
        opt = c.get("option")
        if other:
            picked[d["id"]] = {"other": other}
        elif isinstance(opt, int) and 0 <= opt < len(d["options"]):
            picked[d["id"]] = {"option": opt}
        else:
            raise OutlineError("decide every choice first ({} is open)".format(d["question"][:60]))
    o.update(choices=picked, note=" ".join(str(note or "").split())[:2000], decided=now(), status="drafting")
    save(o)
    return o


def set_status(oid, status, **extra):
    o = load(oid)
    o.update(status=status, **extra)
    save(o)
    return o


def draft_prompt(oid):
    o = load(oid)
    lines = ["Plan {}: {}".format(o["id"], o["title"])]
    if o.get("goal"):
        lines.append("Goal: " + o["goal"])
    if o.get("steps"):
        lines.append("Steps you outlined: " + " ".join(o["steps"]))
    lines.append(f"{site_config.OWNER}'s decisions:")
    for d in o["decisions"]:
        c = (o.get("choices") or {}).get(d["id"], {})
        if "other" in c:
            answer = f"{site_config.OWNER}'s own answer: " + c["other"]
        else:
            x = d["options"][c.get("option", 0)]
            answer = x["label"] + (" ({})".format(x["detail"]) if x.get("detail") else "")
        lines.append("- {} -> {}".format(d["question"], answer))
    if o.get("settled"):
        lines.append("Already settled by the lab (not asked): " + "; ".join(o["settled"]))
    if o.get("note"):
        lines.append(f"{site_config.OWNER}'s note: " + o["note"])
    if o.get("cost"):
        lines.append("Your cost estimate: " + o["cost"])
    if o.get("slug"):
        lines.append('It answers Fock\'s question {0}: put "question": "{0}" in each task.json.'.format(o["slug"]))
    if o.get("project"):
        lines.append('Project {0}: put "project": "{0}" in each task.json.'.format(o["project"]))
    return "\n".join(lines)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "list":
        for o in waiting():
            print("{} {} ({} decisions)".format(o["id"], o["title"], len(o["decisions"])))
    elif len(sys.argv) == 3 and sys.argv[1] == "prompt":
        print(draft_prompt(sys.argv[2]))
    else:
        sys.exit(__doc__.strip())


if __name__ == "__main__":
    main()
