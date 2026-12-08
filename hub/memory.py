#!/usr/bin/env python3
"""The lab's memory: facts the lab master, Fock, Hartree and the researchers share (docs/lab-memory-design.md).

Plain code, no model. Agents only suggest. A change is written here only when the user approves its card in the Memory
window, or writes a fact themself (Remember this). Every change is logged with the files' text before and after, so
it can be undone. Decisions are refused in any agent's run (Claude Code marks every command it runs with CLAUDECODE).

  hub/lab/memory/
    facts/<name>.md     one fact: frontmatter (name, description, for, project, code, cluster, ...) and its text
    archive/<name>.md   archived facts: out of every index; deleted only when the user deletes one
    INDEX.md            every fact, one line each, rebuilt after each change (for reading; prompts use `index`)
    cluster/            the researchers' facts and index.json, rebuilt after each change; the hub copies the folder to
                        each cluster's config/memory/ (hub/rcc standards-sync), where rcc-run lists them per task
    suggestions.json    what agents suggested (new, proposed, approved, rejected, dismissed)
    cards.json          changes waiting for the user; they never expire
    log.jsonl           every decision and direct change: who, when, each file before and after
    reads.json          how each fact is used: runs that listed it (not the lab master's, who sees all), times an
                        agent opened it in full, the user's Keep; a fact unused for STALE_DAYS shows as "archive?"
    pages.json          project page edits the nightly run found (the lab master edits pages directly): Keep or Undo
    snapshots/projects/ each project page as the last nightly run saw it
    nightly.json        the nightly run: when it last ran, what it did, whether the seed was proposed (hub/nightly.py)

  python3 hub/memory.py index --for <agent> [--project <slug>|all] [--code script|vasp|qe] [--cluster <cluster>] [--tags]
      agents: all, labmaster, fock, hartree, researchers, setup, triage, analysis
  python3 hub/memory.py list [--archive]            every fact with its tags
  python3 hub/memory.py show <name>                 one fact in full (the archive too)
  python3 hub/memory.py suggest --by <agent> "<fact>" "<why>" [--task T###] [--project <slug>] [--thread <slug>] [--list L###]
  python3 hub/memory.py suggestions [--all]         what agents suggested (new ones by default)
  python3 hub/memory.py cards                       changes waiting for the user
  python3 hub/memory.py draft-page <page>           copy STANDARDS.md or systems/<slug>.md to hub/drafts/pages/ to edit
  python3 hub/memory.py propose-page <page> "<summary>" "<why>" --by <agent>   the edited draft becomes a card at once
  python3 hub/memory.py ingest                      researchers' "lessons" (SUMMARY-<role>.json) become suggestions
  python3 hub/memory.py cluster-copy                rebuild memory/cluster/ (the researchers' facts for the clusters)
  python3 hub/memory.py pages                       project page edits waiting for the user (Keep or Undo)
  Hub and builder only (refused in a lab agent's run; the builder's cards are marked "by builder"):
  python3 hub/memory.py file <proposal.json | ->    file a proposal's changes as cards (each one checked)
  The user only:
  python3 hub/memory.py approve <card> [--edit '<json>'] | reject <card> ["<note>"]
  python3 hub/memory.py remember "<description>" "<text>" [--for a,b] [--project p] [--code c] [--cluster c]
  python3 hub/memory.py archive <name> | restore <name> | delete <name> | undo <log id>
  python3 hub/memory.py page-keep <P####> | page-undo <P####>
  python3 hub/memory.py edit <name> '<json fields>' [--archived] | purge [<log id> ...]   (purge: rejected cards)
  python3 hub/memory.py keep <name>                 an "archive?" fact stays (asked again after KEEP_DAYS)
  Use tracking (the launchers call these; not decisions):
  python3 hub/memory.py seen --by <agent> [--project <slug>]   the facts this run's prompt lists
  python3 hub/memory.py opened-from-log <agent> <log>          the facts a run opened in full (its stream-json log)
"""
import argparse
import contextlib
import difflib
import fcntl
import glob
import hashlib
import json
import os
import re
import sys
import time
import site_config

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB = os.environ.get("RCC_LAB_DIR") or os.path.join(HERE, "hub", "lab")   # override for a test server
MEM = os.path.join(LAB, "memory")
FACTS = os.path.join(MEM, "facts")
ARCHIVE = os.path.join(MEM, "archive")
INDEX = os.path.join(MEM, "INDEX.md")
CLUSTER_COPY = os.path.join(MEM, "cluster")
SUGGESTIONS = os.path.join(MEM, "suggestions.json")
CARDS = os.path.join(MEM, "cards.json")
LOG = os.path.join(MEM, "log.jsonl")
READS = os.path.join(MEM, "reads.json")
PAGES = os.path.join(MEM, "pages.json")
SNAPSHOTS = os.path.join(MEM, "snapshots", "projects")
NIGHTLY = os.path.join(MEM, "nightly.json")
PROJECTS = os.path.join(LAB, "projects")

AGENTS = ("labmaster", "fock", "hartree", "researchers")
ROLES = ("setup", "triage", "analysis")              # a fact for one researcher role only
DEFAULT_FOR = ("labmaster", "fock", "researchers")   # no reader ticked; Hartree only reads facts that name him
WHO = {"labmaster": "lab master", "fock": "Fock", "hartree": "Hartree", "researchers": "researchers",
       "setup": "setup", "triage": "triage", "analysis": "analysis"}
CODES = ("script", "vasp", "qe")
CLUSTERS = tuple(site_config.CLUSTERS)                 # from site.env
KINDS = ("add", "merge", "rewrite", "archive", "restore", "standards")
FIELDS = ("name", "description", "for", "project", "code", "cluster", "created", "updated", "source")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")
SYSTEM_PAGE = re.compile(r"^systems/[a-z0-9-]+\.md$")
DRAFTS = os.environ.get("RCC_DRAFTS_DIR") or os.path.join(HERE, "hub", "drafts", "pages")   # page drafts to propose
RESULTS = os.environ.get("RCC_RESULTS_DIR") or os.path.join(HERE, "results")
DAILY_SUGGESTIONS = 8                                  # per agent (or researcher role) per day
STALE_DAYS = 60                                        # no run listed or opened a fact this long: "archive?"
KEEP_DAYS = 90                                         # The user kept an "archive?" fact: not asked again this long
OPENED = re.compile(r"(?:memory/facts|config/memory)/([a-z0-9][a-z0-9-]{1,58}[a-z0-9])\.md")


class MemoryError_(Exception):
    """A change that can't be made; the message says why, for the user or the agent."""


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def agent_mark():
    marks = [k for k in ("CLAUDECODE", "RCC_LABMASTER", "RCC_FOCK_THREAD", "RCC_LIT_LIST", "RCC_TASK_DIR", "RCC_BUILD") if os.environ.get(k)]
    return marks[0] if marks else None


def owner_only(what, where="the Memory window"):
    """Decisions are the user's: refused in any run Claude Code started (lab master, Fock, Hartree, researchers, builder)."""
    if agent_mark():
        raise MemoryError_("{} is {owner}'s decision ({}); not from an agent's run ({}).".format(what, where, agent_mark(), owner=site_config.OWNER))


LAB_AGENT_MARKS = ("RCC_LABMASTER", "RCC_FOCK_THREAD", "RCC_LIT_LIST", "RCC_TASK_DIR", "RCC_NIGHTLY", "RCC_BUILD")


def builder():
    """The user's Claude Code session that builds the tool: Claude Code's mark without any lab agent's. It may file cards
    (proposals, marked "by builder"), never decide them."""
    return bool(os.environ.get("CLAUDECODE")) and not any(os.environ.get(k) for k in LAB_AGENT_MARKS)


def hub_only(what, builder_ok=False):
    if agent_mark() and not (builder_ok and builder()):
        raise MemoryError_("{} is the hub's job; agents suggest (suggest, propose-page) instead ({}).".format(what, agent_mark()))


# ---------- files ----------

def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_text(path, text):
    """Write atomically; None removes the file."""
    if text is None:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "{}.tmp-{}".format(path, os.getpid())
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def read_text(path):
    try:
        with open(path) as f:
            return f.read()
    except FileNotFoundError:
        return None


@contextlib.contextmanager
def locked():
    """One lock for the whole memory folder: a change can touch several files and the log."""
    os.makedirs(MEM, exist_ok=True)
    with open(os.path.join(MEM, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def save_json(path, data):
    write_text(path, json.dumps(data, indent=1, ensure_ascii=False) + "\n")


# ---------- facts ----------

def split(text):
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z_]+):\s*(.*)$", line)
        if not km:
            continue
        key, v = km.group(1), km.group(2).strip()
        if v.startswith("[") and v.endswith("]"):
            meta[key] = [unquote(x) for x in v[1:-1].split(",") if x.strip()]
        elif v in ("", "null", "~"):
            meta[key] = None
        else:
            meta[key] = unquote(v)
    return meta, text[m.end():]


def unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        try:
            return json.loads(v)
        except ValueError:
            return v[1:-1]
    return v


def yaml_value(v):
    if isinstance(v, list):
        return "[" + ", ".join(yaml_value(x) for x in v) + "]"
    v = str(v)
    plain = re.match(r"^[A-Za-z0-9][A-Za-z0-9 _./()+-]*$", v) and not re.match(r"^(true|false|yes|no|null|on|off|[0-9.]+)$", v, re.I)
    return v if plain else json.dumps(v, ensure_ascii=False)


def render(fact):
    keys = [k for k in FIELDS if fact.get(k) not in (None, "", [])]
    head = "\n".join("{}: {}".format(k, yaml_value(fact[k])) for k in keys)
    return "---\n" + head + "\n---\n\n" + fact["body"].strip() + "\n"


def fact_path(name, archived=False):
    return os.path.join(ARCHIVE if archived else FACTS, name + ".md")


def read_fact(name, archived=False):
    text = read_text(fact_path(name, archived))
    if text is None:
        return None
    meta, body = split(text)
    meta["body"] = body.strip()
    meta["name"] = name
    meta["for"] = meta.get("for") or list(DEFAULT_FOR)
    meta["archived"] = archived
    return meta


def all_facts(archived=False):
    folder = ARCHIVE if archived else FACTS
    names = sorted(f[:-3] for f in os.listdir(folder) if f.endswith(".md")) if os.path.isdir(folder) else []
    return [f for f in (read_fact(n, archived) for n in names) if f]


def slugify(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    s = ""
    for w in words:
        if len(s) + len(w) + 1 > 50:
            break
        s = (s + "-" + w) if s else w
    return s or "fact"


def check_fact(fact, existing_ok=None):
    """Validate and normalize a fact proposed by a card or by the user. existing_ok: a name it may replace."""
    f = {k: fact.get(k) for k in FIELDS + ("body",)}
    desc = " ".join(str(f.get("description") or "").split())
    if not desc:
        raise MemoryError_("a fact needs a one-line description")
    if len(desc) > 200:
        raise MemoryError_("the description is {} characters; keep it to one line (200 at most)".format(len(desc)))
    f["description"] = desc
    f["body"] = str(f.get("body") or "").strip() or desc
    f["name"] = str(f.get("name") or slugify(desc)).strip()
    if not SLUG.match(f["name"]):
        raise MemoryError_("name {!r}: lowercase letters, digits and dashes, 3 to 60 characters".format(f["name"]))
    who = f.get("for") or list(DEFAULT_FOR)
    if isinstance(who, str):
        who = [w.strip() for w in who.split(",") if w.strip()]
    bad = [w for w in who if w not in AGENTS + ROLES]
    if bad:
        raise MemoryError_("unknown reader(s) {}; use {}".format(", ".join(bad), ", ".join(AGENTS + ROLES)))
    f["for"] = [w for w in AGENTS + ROLES if w in who]
    for key, allowed in (("code", CODES), ("cluster", CLUSTERS)):
        v = (f.get(key) or "").strip().lower() or None
        if v and v not in allowed:
            raise MemoryError_("{} {!r}: one of {} or none".format(key, v, ", ".join(allowed)))
        f[key] = v
    p = (f.get("project") or "").strip() or None
    if p and not SLUG.match(p):
        raise MemoryError_("project {!r} isn't a project slug".format(p))
    f["project"] = p
    if f["name"] != existing_ok and (os.path.exists(fact_path(f["name"])) or os.path.exists(fact_path(f["name"], True))):
        raise MemoryError_("a fact named {} already exists (merge or rewrite it instead)".format(f["name"]))
    return f


def tags(fact):
    t = []
    if fact.get("code"):
        t.append({"vasp": "VASP", "qe": "QE"}.get(fact["code"], fact["code"].capitalize()))
    if fact.get("cluster"):
        t.append(fact["cluster"].capitalize())
    t.append("for " + ", ".join(WHO[w] for w in fact["for"]))
    return "; ".join(t)


# ---------- indexes ----------

def reads_for(agent, fact):
    if agent == "all":
        return True
    if agent in AGENTS[:3]:
        return agent in fact["for"]
    if agent == "researchers":                       # the cluster copy keeps every researcher fact, roles included
        return any(w in fact["for"] for w in ("researchers",) + ROLES)
    return "researchers" in fact["for"] or agent in fact["for"]       # one role


def select(agent, project=None, code=None, cluster=None):
    """The facts one agent sees: lab-wide ones, plus one project's (or every project's with project='all')."""
    out = []
    for f in all_facts():
        if not reads_for(agent, f):
            continue
        if f.get("project") and project != "all" and f["project"] != project:
            continue
        if code and f.get("code") and f["code"] != code:
            continue
        if cluster and f.get("cluster") and f["cluster"] != cluster:
            continue
        out.append(f)
    return out


def index_lines(facts, with_tags=False):
    lab = [f for f in facts if not f.get("project")]
    lines = []
    for title, group in [("Lab-wide", lab)] + [("Project " + p, [f for f in facts if f.get("project") == p])
                                              for p in sorted({f["project"] for f in facts if f.get("project")})]:
        if not group:
            continue
        lines.append("## " + title)
        for f in group:
            lines.append("- {}: {}{}".format(f["name"], f["description"], " ({})".format(tags(f)) if with_tags else ""))
        lines.append("")
    return "\n".join(lines).rstrip() + ("\n" if lines else "")


def rebuild_index():
    facts, arch = all_facts(), all_facts(archived=True)
    text = ("# Lab memory\n\nEvery fact, one line each, rebuilt by hub/memory.py after each change. {} facts, {} archived.\n"
            "Each fact is hub/lab/memory/facts/<name>.md.\n\n").format(len(facts), len(arch)) + index_lines(facts, True)
    write_text(INDEX, text)
    cluster_copy(facts)


def cluster_copy(facts=None):
    """The researchers' facts, as the clusters get them: one file each and index.json (cluster/station/lab_memory.py
    filters it by role, code, cluster and project for each run). Facts for other agents stay on this Mac."""
    keep = [f for f in (all_facts() if facts is None else facts) if reads_for("researchers", f)]
    for f in keep:
        write_text(os.path.join(CLUSTER_COPY, f["name"] + ".md"), read_text(fact_path(f["name"])))
    names = {f["name"] + ".md" for f in keep}
    for old in os.listdir(CLUSTER_COPY) if os.path.isdir(CLUSTER_COPY) else []:
        if old.endswith(".md") and old not in names:
            os.remove(os.path.join(CLUSTER_COPY, old))
    index = [{k: f.get(k) for k in ("name", "description", "for", "code", "cluster", "project")} for f in keep]
    write_text(os.path.join(CLUSTER_COPY, "index.json"), json.dumps({"facts": index}, indent=1, ensure_ascii=False) + "\n")


# ---------- the log ----------

def log_change(action, files, by=site_config.OWNER, **extra):
    """Append one entry: files is [(path, before, after)] with texts (None = absent). Returns its id."""
    n = len(read_log())
    entry = {"id": "M{:04d}".format(n + 1), "at": stamp(), "by": by, "action": action,
             "files": [{"path": os.path.relpath(p, LAB), "before": b, "after": a} for p, b, a in files]}
    entry.update({k: v for k, v in extra.items() if v not in (None, "", [])})
    os.makedirs(MEM, exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry["id"]


def read_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG) as f:
        return [json.loads(l) for l in f if l.strip()]


def apply_files(files):
    for path, _before, after in files:
        write_text(path, after)


# ---------- suggestions (agents) ----------

def suggest(by, fact, why="", task="", project="", thread="", list_id="", key=""):
    """An agent's suggestion: changes nothing; the nightly run reads it. Returns its id."""
    fact = " ".join(str(fact).split())
    if not fact:
        raise MemoryError_("say the fact in one or two sentences")
    if len(fact) > 600:
        raise MemoryError_("keep a suggestion under 600 characters; the nightly run writes the full fact")
    if by not in AGENTS + ROLES:
        raise MemoryError_("--by must be one of " + ", ".join(AGENTS + ROLES))
    with locked():
        data = load(SUGGESTIONS, {"next": 1, "items": []})
        today = time.strftime("%Y-%m-%d")
        if sum(1 for s in data["items"] if s["by"] == by and s["at"].startswith(today)) >= DAILY_SUGGESTIONS:
            raise MemoryError_("{} suggestions from {} today already; keep the ones that matter most for tomorrow".format(
                DAILY_SUGGESTIONS, by))
        sid = "S{:04d}".format(data["next"])
        data["next"] += 1
        item = {"id": sid, "at": stamp(), "by": by, "fact": fact, "why": " ".join(str(why).split()), "status": "new"}
        item.update({k: v for k, v in (("task", task), ("project", project), ("thread", thread), ("list", list_id), ("key", key)) if v})
        data["items"].append(item)
        save_json(SUGGESTIONS, data)
    return sid


def set_suggestions(ids, status, card=None):
    if not ids:
        return
    data = load(SUGGESTIONS, {"next": 1, "items": []})
    for s in data["items"]:
        if s["id"] in ids:
            s["status"] = status
            if card:
                s["card"] = card
    save_json(SUGGESTIONS, data)


# ---------- cards (the nightly proposal) ----------

def lab_file(rel):
    if rel != "STANDARDS.md" and not SYSTEM_PAGE.match(rel or ""):
        raise MemoryError_("a standards card changes STANDARDS.md or systems/<slug>.md, not {!r}".format(rel))
    return os.path.join(LAB, rel)


def dated(f, card, created=None):
    today = time.strftime("%Y-%m-%d")
    f["created"] = created or f.get("created") or today
    f["updated"] = today
    if not f.get("source") and card.get("sources"):
        f["source"] = "; ".join(str(x) for x in card["sources"])
    return f


def no_archived(name):
    if os.path.exists(fact_path(name, True)):
        raise MemoryError_("the archive already holds a fact named {}; restore or delete that one first".format(name))


def plan(card):
    """The files a card would change, [(path, before, after)], checked against the folder as it is now."""
    kind = card.get("kind")
    if kind == "add":
        f = dated(check_fact(card.get("fact") or {}), card)
        return [(fact_path(f["name"]), None, render(f))]
    if kind in ("rewrite", "archive", "restore"):
        name = card.get("name") or ""
        archived = kind == "restore"
        old = read_text(fact_path(name, archived))
        if old is None:
            raise MemoryError_("no {}fact named {!r}".format("archived " if archived else "", name))
        if kind == "rewrite":
            meta, body = split(old)
            new = dict(meta, body=body)
            new.update({k: v for k, v in (card.get("fact") or {}).items() if k in FIELDS + ("body",)})
            new["name"] = name
            f = dated(check_fact(new, existing_ok=name), card, created=meta.get("created"))
            return [(fact_path(name), old, render(f))]
        if kind == "archive":
            no_archived(name)
            return [(fact_path(name), old, None), (fact_path(name, True), None, old)]
        if os.path.exists(fact_path(name)):
            raise MemoryError_("a fact named {} is in memory already".format(name))
        return [(fact_path(name, True), old, None), (fact_path(name), None, old)]
    if kind == "merge":
        names = card.get("names") or []
        if len(names) < 2:
            raise MemoryError_("a merge names at least two facts")
        olds = [(n, read_text(fact_path(n))) for n in names]
        missing = [n for n, t in olds if t is None]
        if missing:
            raise MemoryError_("no fact named " + ", ".join(missing))
        for n in names:
            no_archived(n)
        new = dict(card.get("fact") or {})
        f = dated(check_fact(new, existing_ok=new.get("name") if new.get("name") in names else None), card)
        files = [(fact_path(n), t, None) for n, t in olds if n != f["name"]]
        files += [(fact_path(n, True), None, t) for n, t in olds]                 # the old texts, kept in the archive
        before = dict(olds).get(f["name"])
        files.append((fact_path(f["name"]), before, render(f)))
        return files
    if kind == "standards" and card.get("section"):   # one "## " section added or replaced, on the page as it is
        path = lab_file(card.get("file"))
        current = read_text(path)
        if current is None:
            raise MemoryError_("{} doesn't exist".format(card.get("file")))
        new = with_section(current, card["section"], card.get("text") or "")
        if new == current:
            raise MemoryError_("{} already has this section as written".format(card["file"]))
        return [(path, current, new)]
    if kind == "standards":                           # STANDARDS.md or a system page, as its whole new text
        path = lab_file(card.get("file"))
        current, new = read_text(path), card.get("text") or ""
        if not new.strip():
            raise MemoryError_("a page card holds the page's new text")
        if card.get("base") == "new":
            if current is not None:
                raise MemoryError_("{} exists now; propose a change to it instead".format(card["file"]))
        elif current is None:
            raise MemoryError_("{} doesn't exist".format(card.get("file")))
        elif digest(current) != card.get("base"):
            raise MemoryError_("{} changed after this card was drafted; draft the change again".format(card["file"]))
        if new == current:
            raise MemoryError_("the draft is the same as {}".format(card["file"]))
        return [(path, current, new if new.endswith("\n") else new + "\n")]
    raise MemoryError_("unknown kind {!r}; one of {}".format(kind, ", ".join(KINDS)))


def digest(text):
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def with_section(text, heading, body):
    """The page with one "## " section replaced (same heading) or added at the end."""
    heading = "## " + str(heading).strip().lstrip("#").strip()
    body = str(body).strip()
    if heading == "## " or not body:
        raise MemoryError_("a section card names its heading and holds the section's text")
    lines = text.rstrip("\n").split("\n")
    block = [heading, ""] + body.split("\n")
    if heading not in lines:
        return "\n".join(lines + [""] + block) + "\n"
    i = lines.index(heading)
    j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
    return "\n".join(lines[:i] + block + ([""] + lines[j:] if j < len(lines) else [])) + "\n"


def check_card(card):
    """Keep only a card's known fields; raise if it can't apply as it stands."""
    keep = ("kind", "fact", "name", "names", "file", "base", "text", "summary", "why", "by", "sources", "suggestions", "night",
            "seed", "section")
    c = {k: card[k] for k in keep if card.get(k) not in (None, "", [])}
    if not c.get("why"):
        raise MemoryError_("every card says why")
    plan(c)
    return c


def same_change(a, b):
    return fingerprint(a) == fingerprint(b)


def fingerprint(card):
    """What a change is, as a short hash: a purged rejection keeps only this, so it's never proposed again."""
    if card.get("fingerprint"):
        return card["fingerprint"]
    return digest(json.dumps({k: card.get(k) for k in ("kind", "fact", "name", "names", "file", "section", "text")},
                             sort_keys=True))


def file_proposal(proposal):
    """File a nightly proposal (written by the consolidation run) as cards. Returns (filed ids, problems)."""
    hub_only("Filing cards", builder_ok=True)
    by = "builder" if agent_mark() else None             # the builder's cards say so; the nightly run's don't
    night = proposal.get("night") or time.strftime("%Y-%m-%d")
    filed, problems = [], []
    with locked():
        data = load(CARDS, {"next": 1, "cards": []})
        rejected = [e["card"] for e in read_log() if e.get("action") == "reject" and e.get("card")]   # purged: fingerprint only
        for i, raw in enumerate(proposal.get("cards") or []):
            try:
                c = check_card(dict(raw, night=night))
            except MemoryError_ as e:
                problems.append("card {}: {}".format(i + 1, e))
                continue
            if any(same_change(c, r) for r in rejected):
                problems.append("card {}: {owner} rejected this exact change before; not filed".format(i + 1, owner=site_config.OWNER))
                continue
            if any(same_change(c, w) for w in data["cards"]):
                problems.append("card {}: already waiting".format(i + 1))
                continue
            c["id"] = "C{:04d}".format(data["next"])
            c["filed"] = stamp()
            if by:
                c["by"] = by
            data["next"] += 1
            data["cards"].append(c)
            filed.append(c["id"])
            set_suggestions(c.get("suggestions"), "proposed", c["id"])
        for d in proposal.get("dismissed") or []:
            if isinstance(d, dict) and d.get("id"):
                sdata = load(SUGGESTIONS, {"next": 1, "items": []})
                for s in sdata["items"]:
                    if s["id"] == d["id"] and s["status"] == "new":
                        s.update(status="dismissed", note=d.get("why", ""))
                save_json(SUGGESTIONS, sdata)
        save_json(CARDS, data)
    return filed, problems


def waiting():
    return load(CARDS, {"next": 1, "cards": []})["cards"]


def draft_page(rel):
    """Copy a page to hub/drafts/pages/<rel> to edit, starting from a change already waiting for it, if any.
    Returns (draft path, what it started from)."""
    path = lab_file(rel)
    draft = os.path.join(DRAFTS, rel)
    pending = next((c for c in waiting() if c["kind"] == "standards" and c.get("file") == rel), None)
    start, origin = (pending["text"], "the change waiting for {owner} ({})".format(pending["id"], owner=site_config.OWNER)) if pending else \
        (read_text(path), "the page as it is")
    if start is None:
        raise MemoryError_("no page {}; for a new system page, Write {} and propose it".format(rel, draft))
    current = read_text(draft)
    if current is not None and current != start:
        raise MemoryError_("{} already holds an unproposed draft; edit it and propose it, or ask {owner} to clear it".format(draft, owner=site_config.OWNER))
    write_text(draft, start)
    return draft, origin


def propose_page(rel, summary, why, by):
    """The edited draft of a page becomes a card at once (replacing a waiting change to the same page)."""
    if by not in AGENTS:
        raise MemoryError_("--by must be one of " + ", ".join(AGENTS))
    if not summary.strip() or not why.strip():
        raise MemoryError_('say what the change is and why: propose-page <page> "<summary>" "<why>"')
    path = lab_file(rel)
    draft = os.path.join(DRAFTS, rel)
    text = read_text(draft)
    if text is None:
        raise MemoryError_("no draft {}; run draft-page {} first".format(draft, rel))
    current = read_text(path)
    with locked():
        data = load(CARDS, {"next": 1, "cards": []})
        old = [c for c in data["cards"] if c["kind"] == "standards" and c.get("file") == rel]
        card = {"kind": "standards", "file": rel, "base": digest(current) if current is not None else "new", "text": text,
                "summary": " ".join(summary.split()), "why": " ".join(why.split()), "by": by,
                "night": time.strftime("%Y-%m-%d")}
        card = check_card(card)
        data["cards"] = [c for c in data["cards"] if c not in old]
        card["id"] = "C{:04d}".format(data["next"])
        card["filed"] = stamp()
        if old:
            card["replaces"] = [c["id"] for c in old]
        data["next"] += 1
        data["cards"].append(card)
        save_json(CARDS, data)
        write_text(draft, None)
    return card["id"]


TASK_DIR = re.compile(r"^(?:[A-Z]{2,5}\d{3}|T\d{3}[a-z]?)-[a-z0-9][a-z0-9-]*$")   # as hub/taskid.py FULL


def ingest():
    """Researchers' SUMMARY-<role>.json "lessons" become suggestions, each once. Returns the new ids."""
    data = load(SUGGESTIONS, {"next": 1, "items": []})
    seen = {s.get("key") for s in data["items"]}
    new = []
    for path in sorted(glob.glob(os.path.join(RESULTS, "*", "SUMMARY-*.json"))):   # every task name: LAB###, BTO###, T###
        role = os.path.basename(path)[len("SUMMARY-"):-len(".json")]
        task = os.path.basename(os.path.dirname(path))
        if role not in ROLES or not TASK_DIR.match(task):
            continue
        summary = load(path, {})
        lessons = summary.get("lessons") if isinstance(summary, dict) else None
        for lesson in lessons if isinstance(lessons, list) else []:
            text = lesson.get("lesson") if isinstance(lesson, dict) else lesson
            why = lesson.get("why", "") if isinstance(lesson, dict) else ""
            if not isinstance(text, str) or not text.strip():
                continue
            key = "{}:{}:{}".format(task, role, digest(" ".join(text.split())))
            if key in seen:
                continue
            seen.add(key)
            try:
                new.append(suggest(role, text[:600], why, task=task.split("-")[0], key=key))
            except MemoryError_:
                continue                               # the daily cap: it waits for tomorrow's refresh
    return new


def take_card(data, card_id):
    for i, c in enumerate(data["cards"]):
        if c["id"] == card_id:
            return data["cards"].pop(i)
    raise MemoryError_("no waiting card {}".format(card_id))


def approve(card_id, edit=None):
    """The user approves a card, optionally edited first. Returns the log id."""
    owner_only("Approving a memory card")
    with locked():
        data = load(CARDS, {"next": 1, "cards": []})
        card = take_card(data, card_id)
        if edit:
            if "fact" in edit:
                card["fact"] = dict(card.get("fact") or {}, **edit["fact"])
            card.update({k: v for k, v in edit.items() if k in ("text", "name", "names")})
        files = plan(card)                            # raises if it no longer applies; the card stays waiting
        apply_files(files)
        lid = log_change("approve", files, card=card, edited=bool(edit))
        save_json(CARDS, data)
        set_suggestions(card.get("suggestions"), "approved", card_id)
        rebuild_index()
    return lid


def reject(card_id, note=""):
    owner_only("Rejecting a memory card")
    with locked():
        data = load(CARDS, {"next": 1, "cards": []})
        card = take_card(data, card_id)
        lid = log_change("reject", [], card=card, note=note)
        save_json(CARDS, data)
        set_suggestions(card.get("suggestions"), "rejected", card_id)
    return lid


# ---------- the user's direct changes ----------

def edit_fact(name, fields, archived=False):
    """The user edits a fact in memory (or in the archive) at once; logged, so History can undo it."""
    owner_only("Editing a fact")
    with locked():
        old = read_text(fact_path(name, archived))
        if old is None:
            raise MemoryError_("no {}fact named {!r}".format("archived " if archived else "", name))
        meta, body = split(old)
        new = dict(meta, body=body)
        new.update({k: v for k, v in (fields or {}).items() if k in ("description", "body", "for", "project", "code", "cluster")})
        new["name"] = name
        f = dated(check_fact(new, existing_ok=name), {}, created=meta.get("created"))
        files = [(fact_path(name, archived), old, render(f))]
        if files[0][1] == files[0][2]:
            raise MemoryError_("nothing changed")
        apply_files(files)
        lid = log_change("edit", files, name=name)
        rebuild_index()
    return lid


def purge_rejected(ids=None):
    """The user clears rejected cards: each keeps only its card id, kind and fingerprint (never proposed again); the
    text and note are gone from the log. ids: log ids (M####), or None for every rejection. Returns how many."""
    owner_only("Purging rejected cards")
    with locked():
        log, n = read_log(), 0
        for e in log:
            if e.get("action") != "reject" or e.get("purged") or (ids is not None and e["id"] not in ids):
                continue
            card = e.get("card") or {}
            e["card"] = {"id": card.get("id"), "kind": card.get("kind"), "fingerprint": fingerprint(card)}
            e.pop("note", None)
            e["purged"] = stamp()
            n += 1
        if n:
            write_text(LOG, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in log))
    return n

def remember(description, body="", who=None, project=None, code=None, cluster=None):
    """Remember this: the user's own fact, written at once."""
    owner_only("Remember this")
    with locked():
        f = check_fact({"description": description, "body": body, "for": who, "project": project, "code": code,
                        "cluster": cluster, "created": time.strftime("%Y-%m-%d"), "source": f"{site_config.OWNER} (Remember this)"})
        files = [(fact_path(f["name"]), None, render(f))]
        apply_files(files)
        lid = log_change("remember", files)
        rebuild_index()
    return f["name"], lid


def direct(kind, name):
    """Archive, restore or delete one fact at once (the user, from the window)."""
    owner_only(kind.capitalize() + " a fact")
    with locked():
        if kind == "delete":                          # only from the archive
            old = read_text(fact_path(name, True))
            if old is None:
                raise MemoryError_("only archived facts can be deleted; archive {} first".format(name))
            files = [(fact_path(name, True), old, None)]
        else:
            files = plan({"kind": kind, "name": name})
        apply_files(files)
        lid = log_change(kind, files)
        rebuild_index()
    return lid


def undo(log_id):
    """Put the files of one logged change back, if nobody changed them since."""
    owner_only("Undo")
    with locked():
        entry = next((e for e in read_log() if e["id"] == log_id), None)
        if not entry or not entry.get("files"):
            raise MemoryError_("no change {} to undo".format(log_id))
        files = []
        for f in entry["files"]:
            path = os.path.join(LAB, f["path"])
            if read_text(path) != f["after"]:
                raise MemoryError_("{} changed after {}; undo it by hand or with a newer entry".format(f["path"], log_id))
            files.append((path, f["after"], f["before"]))
        apply_files(files)
        lid = log_change("undo", files, undoes=log_id)
        rebuild_index()
    return lid


# ---------- project pages (direct edits, listed nightly with Keep and Undo) ----------

def scan_pages(night=None):
    """The nightly run: each project page that changed since the last scan becomes an entry the user keeps or undoes.
    The first scan only takes the snapshots. Returns the new entry ids."""
    hub_only("Listing project page changes")
    night = night or time.strftime("%Y-%m-%d")
    new = []
    with locked():
        data = load(PAGES, {"next": 1, "items": []})
        for path in sorted(glob.glob(os.path.join(PROJECTS, "*.md"))):
            slug = os.path.basename(path)[:-3]
            now, snap = read_text(path), os.path.join(SNAPSHOTS, slug + ".md")
            before = read_text(snap)
            if before is not None and now != before:
                pid = "P{:04d}".format(data["next"])
                data["next"] += 1
                data["items"].append({"id": pid, "slug": slug, "night": night, "at": stamp(), "before": before,
                                      "after": now, "status": "waiting"})
                new.append(pid)
            if now != before:
                write_text(snap, now)
        save_json(PAGES, data)
    return new


def waiting_pages():
    return [p for p in load(PAGES, {"items": []})["items"] if p["status"] == "waiting"]


def take_page(data, pid):
    item = next((p for p in data["items"] if p["id"] == pid and p["status"] == "waiting"), None)
    if not item:
        raise MemoryError_("no waiting page change {}".format(pid))
    return item


def page_keep(pid):
    owner_only("Keeping a page change")
    with locked():
        data = load(PAGES, {"next": 1, "items": []})
        take_page(data, pid).update(status="kept", decided=stamp())
        save_json(PAGES, data)


def page_undo(pid):
    """Put a project page back as it was before the change, if it hasn't changed again since."""
    owner_only("Undoing a page change")
    with locked():
        data = load(PAGES, {"next": 1, "items": []})
        item = take_page(data, pid)
        path = os.path.join(PROJECTS, item["slug"] + ".md")
        if read_text(path) != item["after"]:
            raise MemoryError_("projects/{}.md changed again after this; undo the newer change first, or edit the page"
                               .format(item["slug"]))
        files = [(path, item["after"], item["before"])]
        apply_files(files)
        write_text(os.path.join(SNAPSHOTS, item["slug"] + ".md"), item["before"])
        lid = log_change("page-undo", files, page=pid)
        item.update(status="undone", decided=stamp(), log=lid)
        save_json(PAGES, data)
    return lid


# ---------- the nightly run's state (hub/nightly.py writes it) ----------

def nightly_state():
    return load(NIGHTLY, {})


def seed_done():
    """The notebook's facts moved into memory: the seed was proposed and the user decided every seed card."""
    return bool(nightly_state().get("seeded")) and not any(c.get("seed") for c in waiting())


# ---------- what the Memory window shows ----------

def diff_lines(before, after, context=2, limit=400):
    out = []
    for line in difflib.unified_diff((before or "").splitlines(), (after or "").splitlines(), lineterm="", n=context):
        if line.startswith(("---", "+++")):
            continue
        out.append({"t": "@" if line.startswith("@@") else line[:1], "line": line if line.startswith("@@") else line[1:]})
    return out[:limit]


def words(text):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 3}


def similar(fact, facts, skip=(), n=3):
    mine = words((fact or {}).get("description", "") + " " + (fact or {}).get("body", ""))
    scored = []
    for f in facts:
        if f["name"] in skip:
            continue
        theirs = words(f["description"] + " " + f["body"])
        score = len(mine & theirs) / (len(mine | theirs) or 1)
        if score >= 0.12:
            scored.append((score, f))
    return [{"name": f["name"], "description": f["description"]} for _, f in sorted(scored, key=lambda x: -x[0])[:n]]


def public(f, reads=None):
    out = {k: f.get(k) for k in FIELDS + ("body", "archived") if f.get(k) not in (None, "")} | {"tags": tags(f)}
    if reads is not None:
        out["use"] = usage(f, reads)
    return out


def window():
    """Everything the Memory window shows, in one reply."""
    facts, arch = all_facts(), all_facts(archived=True)
    cards = []
    for c in waiting():
        c, files = dict(c), []
        try:
            files = plan(c)
        except MemoryError_ as e:
            c["problem"] = str(e)
        if c["kind"] == "standards":
            c["diff"] = diff_lines(files[0][1], files[0][2]) if files else \
                diff_lines(read_text(lab_file(c["file"])) or "", c.get("text", ""))
        names = c.get("names") or ([c["name"]] if c.get("name") else [])
        if names:
            c["old"] = [public(f) for f in (read_fact(n) or read_fact(n, True) for n in names) if f]
        if c.get("fact"):
            c["similar"] = similar(c["fact"], facts, skip=names)
        cards.append(c)
    pages = []
    for p in waiting_pages():
        now = read_text(os.path.join(PROJECTS, p["slug"] + ".md"))
        pages.append({k: p[k] for k in ("id", "slug", "night", "at")} | {"diff": diff_lines(p["before"], p["after"]),
                                                                          "stale": now != p["after"]})
    log = read_log()
    undone = {e.get("undoes") for e in log}
    history = []
    for e in reversed([e for e in log if not e.get("purged")][-80:]):
        card = e.get("card") or {}
        what = (card.get("fact") or {}).get("description") or card.get("summary") or card.get("name") or e.get("name") or \
            ", ".join(os.path.basename(f["path"])[:-3] for f in e.get("files", []) if f["path"].endswith(".md"))
        ok = bool(e.get("files")) and e["id"] not in undone and all(
            read_text(os.path.join(LAB, f["path"])) == f["after"] for f in e["files"])
        history.append({"id": e["id"], "at": e["at"], "by": e["by"], "action": e["action"], "what": what,
                        "kind": card.get("kind"), "note": e.get("note"), "edited": e.get("edited"), "undoable": ok})
    rejected = [h for h in history if h["action"] == "reject"]
    projects = sorted({f["project"] for f in facts + arch if f.get("project")} |
                      {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(PROJECTS, "*.md"))})
    sugg = [s for s in load(SUGGESTIONS, {"items": []})["items"] if s["status"] == "new"]
    agents = {a: index_lines(select(a, "all"), with_tags=(a == "labmaster")) for a in AGENTS}
    agents["labmaster"] = index_lines(select("all", "all"), with_tags=True)
    reads = load_reads()
    return {"cards": cards, "pages": pages, "facts": [public(f, reads) for f in facts], "archive": [public(f) for f in arch],
            "stale_days": STALE_DAYS, "keep_days": KEEP_DAYS,
            "history": history, "rejected": rejected, "suggestions": sugg, "agents": agents, "projects": projects,
            "nightly": nightly_state(), "seed_done": seed_done(), "readers": list(AGENTS + ROLES),
            "codes": list(CODES), "clusters": list(CLUSTERS)}


# ---------- use (for "archive?") ----------

def load_reads():
    data = load(READS, {})
    for name, r in list(data.items()):                 # the first format kept only full reads
        if not name.startswith("_") and "count" in r and "opened" not in r:
            data[name] = {"opened": {"count": r["count"], "last": r.get("last", ""), "by": r.get("by", "")}}
    return data


def record_reads(rows, kind="opened"):
    """rows: [(name, agent, time)]. kind: "opened" (read in full) or "seen" (listed in a run's prompt)."""
    if not rows:
        return
    with locked():
        data = load_reads()
        for name, by, at in rows:
            r = data.setdefault(name, {}).setdefault(kind, {"count": 0, "last": ""})
            r["count"] += 1
            if kind == "seen":
                r.setdefault("by", {})
                r["by"][by] = r["by"].get(by, 0) + 1
            if at >= r.get("last", ""):
                r["last"] = at
                if kind == "opened":
                    r["by"] = by
        save_json(READS, data)


def mark_seen(agent, project=None):
    """The facts a run's prompt lists for this agent (Fock, Hartree; researchers report theirs from the clusters)."""
    names = [f["name"] for f in select(agent, project)]
    record_reads([(n, agent, stamp()) for n in names], "seen")
    return names


def opened_from_log(agent, path):
    """The facts a run opened in full: Read calls on a fact file, or `memory show <name>`, in its stream-json log."""
    rows = []
    for line in (read_text(path) or "").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") != "assistant":
            continue
        for b in e.get("message", {}).get("content", []) or []:
            if b.get("type") != "tool_use":
                continue
            i = b.get("input") or {}
            text = (i.get("file_path") or "") + " " + (i.get("command") or "")
            names = set(OPENED.findall(text)) | set(re.findall(r"memory show ([a-z0-9][a-z0-9-]+)", text))
            rows += [(n, agent, stamp()) for n in names if os.path.exists(fact_path(n)) or os.path.exists(fact_path(n, True))]
    record_reads(rows)
    return [r[0] for r in rows]


def ingest_reads():
    """Researchers' use, from each task's .rcc/memory.tsv (written on the cluster by rcc-run and the guard, fetched
    with the results): "time, listed|opened, role, name" per line. Each line is counted once."""
    rows = {"seen": [], "opened": []}
    data = load_reads()
    cursors = data.get("_cursors", {})
    for path in sorted(glob.glob(os.path.join(RESULTS, "T*", ".rcc", "memory.tsv"))):
        key = os.path.basename(os.path.dirname(os.path.dirname(path)))
        lines = (read_text(path) or "").splitlines()
        for line in lines[cursors.get(key, 0):]:
            parts = line.split("\t")
            if len(parts) == 4 and parts[1] in ("listed", "opened") and SLUG.match(parts[3]):
                rows["seen" if parts[1] == "listed" else "opened"].append((parts[3], parts[2] or "researchers", parts[0]))
        cursors[key] = len(lines)
    record_reads(rows["seen"], "seen")
    record_reads(rows["opened"])
    with locked():
        data = load_reads()
        data["_cursors"] = cursors
        save_json(READS, data)
    return len(rows["seen"]) + len(rows["opened"])


def days_ago(n):
    return time.strftime("%Y-%m-%d", time.localtime(time.time() - n * 86400))


def usage(fact, reads=None):
    """How a fact is used, and whether it's an "archive?" candidate: at least STALE_DAYS old, no run listed or opened
    it in STALE_DAYS (the lab master's runs list every fact, so they don't count), and not kept in KEEP_DAYS."""
    r = (load_reads() if reads is None else reads).get(fact["name"], {})
    last = max((r.get("seen") or {}).get("last", ""), (r.get("opened") or {}).get("last", ""))
    stale = (fact.get("created") or "9999") <= days_ago(STALE_DAYS) and last[:10] < days_ago(STALE_DAYS) and \
        (r.get("kept") or "") < days_ago(KEEP_DAYS)
    return {"seen": r.get("seen"), "opened": r.get("opened"), "kept": r.get("kept"), "last": last or None, "stale": stale}


def keep_fact(name):
    """The user keeps an "archive?" fact: it isn't asked about again for KEEP_DAYS."""
    owner_only("Keeping a fact")
    if not os.path.exists(fact_path(name)):
        raise MemoryError_("no fact named {!r}".format(name))
    with locked():
        data = load_reads()
        data.setdefault(name, {})["kept"] = time.strftime("%Y-%m-%d")
        save_json(READS, data)
        lid = log_change("keep", [], name=name)
    return lid


# ---------- command line ----------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("cluster-copy")
    p = sub.add_parser("index")
    p.add_argument("--for", dest="agent", required=True, choices=("all",) + AGENTS + ROLES)
    p.add_argument("--project")
    p.add_argument("--code", choices=CODES)
    p.add_argument("--cluster", choices=CLUSTERS)
    p.add_argument("--tags", action="store_true")
    p = sub.add_parser("list")
    p.add_argument("--archive", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("name")
    p = sub.add_parser("suggest")
    p.add_argument("--by", required=True)
    p.add_argument("fact")
    p.add_argument("why", nargs="?", default="")
    for opt in ("--task", "--project", "--thread", "--list"):
        p.add_argument(opt, default="")
    p = sub.add_parser("suggestions")
    p.add_argument("--all", action="store_true")
    sub.add_parser("cards")
    sub.add_parser("draft-page").add_argument("page")
    p = sub.add_parser("propose-page")
    p.add_argument("page")
    p.add_argument("summary")
    p.add_argument("why")
    p.add_argument("--by", required=True)
    sub.add_parser("ingest")
    p = sub.add_parser("file")
    p.add_argument("proposal")
    p = sub.add_parser("approve")
    p.add_argument("card")
    p.add_argument("--edit", default="")
    p = sub.add_parser("reject")
    p.add_argument("card")
    p.add_argument("note", nargs="?", default="")
    p = sub.add_parser("remember")
    p.add_argument("description")
    p.add_argument("text", nargs="?", default="")
    p.add_argument("--for", dest="who", default="")
    for opt in ("--project", "--code", "--cluster"):
        p.add_argument(opt, default="")
    for name in ("archive", "restore", "delete"):
        sub.add_parser(name).add_argument("name")
    sub.add_parser("undo").add_argument("log_id")
    sub.add_parser("pages")
    sub.add_parser("page-keep").add_argument("pid")
    sub.add_parser("page-undo").add_argument("pid")
    p = sub.add_parser("edit")
    p.add_argument("name")
    p.add_argument("fields")
    p.add_argument("--archived", action="store_true")
    sub.add_parser("purge").add_argument("ids", nargs="*")
    sub.add_parser("keep").add_argument("name")
    p = sub.add_parser("seen")
    p.add_argument("--by", required=True, choices=("fock", "hartree"))
    p.add_argument("--project")
    p = sub.add_parser("opened-from-log")
    p.add_argument("agent", choices=AGENTS)
    p.add_argument("log")
    a = ap.parse_args()
    try:
        if a.cmd == "cluster-copy":
            with locked():
                cluster_copy()
            print("Rebuilt {}".format(os.path.relpath(CLUSTER_COPY, HERE)))
        elif a.cmd == "index":
            sys.stdout.write(index_lines(select(a.agent, a.project, a.code, a.cluster), a.tags))
        elif a.cmd == "list":
            for f in all_facts(a.archive):
                print("{}{}: {} ({})".format(f["name"], " [" + f["project"] + "]" if f.get("project") else "", f["description"], tags(f)))
        elif a.cmd == "show":
            f = read_fact(a.name) or read_fact(a.name, True)
            if not f:
                raise MemoryError_("no fact named {!r}".format(a.name))
            print("# {}{}\n{}\n\n{}".format(f["description"], " (archived)" if f["archived"] else "", tags(f), f["body"]))
        elif a.cmd == "suggest":
            print("Suggested as {}; {owner} sees it in the next nightly proposal.".format(
                suggest(a.by, a.fact, a.why, a.task, a.project, a.thread, a.list), owner=site_config.OWNER))
        elif a.cmd == "suggestions":
            for s in load(SUGGESTIONS, {"items": []})["items"]:
                if a.all or s["status"] == "new":
                    print("{} {} {} {}: {}".format(s["id"], s["at"][:10], s["status"], s["by"], s["fact"]))
        elif a.cmd == "cards":
            for c in waiting():
                what = (c.get("fact") or {}).get("description") or c.get("summary") or c.get("name") or ""
                print("{} {} {}: {}".format(c["id"], c.get("night", ""), c["kind"], what))
        elif a.cmd == "draft-page":
            draft, origin = draft_page(a.page)
            print("Edit {} (copied from {}), then: propose-page {} \"<summary>\" \"<why>\"".format(
                os.path.relpath(draft, HERE), origin, a.page))
        elif a.cmd == "propose-page":
            print("Filed {}: {owner} sees the change in the Memory window; {} changes only when they approve it.".format(
                propose_page(a.page, a.summary, a.why, a.by), a.page, owner=site_config.OWNER))
        elif a.cmd == "ingest":
            ids = ingest()
            print("{} new suggestion(s) from researchers{}".format(len(ids), ": " + ", ".join(ids) if ids else ""))
        elif a.cmd == "file":
            if a.proposal == "-":
                proposal = json.load(sys.stdin)
            else:
                with open(a.proposal) as f:
                    proposal = json.load(f)
            filed, problems = file_proposal(proposal)
            print("Filed {} card(s){}".format(len(filed), ": " + ", ".join(filed) if filed else ""))
            for line in problems:
                print("Not filed, " + line)
        elif a.cmd == "approve":
            print("Approved {} ({})".format(a.card, approve(a.card, json.loads(a.edit) if a.edit else None)))
        elif a.cmd == "reject":
            print("Rejected {} ({})".format(a.card, reject(a.card, a.note)))
        elif a.cmd == "remember":
            name, lid = remember(a.description, a.text, a.who or None, a.project or None, a.code or None, a.cluster or None)
            print("Remembered {} ({})".format(name, lid))
        elif a.cmd in ("archive", "restore", "delete"):
            print("{} {} ({})".format(a.cmd.capitalize(), a.name, direct(a.cmd, a.name)))
        elif a.cmd == "undo":
            print("Undid {} ({})".format(a.log_id, undo(a.log_id)))
        elif a.cmd == "pages":
            for pg in waiting_pages():
                print("{} {} projects/{}.md".format(pg["id"], pg["night"], pg["slug"]))
        elif a.cmd == "page-keep":
            page_keep(a.pid)
            print("Kept " + a.pid)
        elif a.cmd == "page-undo":
            print("Undid {} ({})".format(a.pid, page_undo(a.pid)))
        elif a.cmd == "edit":
            print("Edited {} ({})".format(a.name, edit_fact(a.name, json.loads(a.fields), a.archived)))
        elif a.cmd == "purge":
            print("Purged {} rejected card(s)".format(purge_rejected(a.ids or None)))
        elif a.cmd == "keep":
            print("Kept {} ({})".format(a.name, keep_fact(a.name)))
        elif a.cmd == "seen":
            print("{} fact(s) listed for {}".format(len(mark_seen(a.by, a.project)), a.by))
        elif a.cmd == "opened-from-log":
            print("Opened: " + (", ".join(opened_from_log(a.agent, a.log)) or "none"))
    except MemoryError_ as e:
        sys.exit("memory: {}".format(e))


if __name__ == "__main__":
    main()
