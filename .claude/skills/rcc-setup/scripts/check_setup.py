#!/usr/bin/env python3
"""Check a lab's settings before anything goes to a cluster: site.env, each cluster's files, the agents' instructions
as they'll be filled in, and what a later publish would refuse. Read-only; one line per check.

    python3 .claude/skills/rcc-setup/scripts/check_setup.py [<cluster id>...]

Lines: "ok"; "FAIL" (fix it before going on); "note" (works, but read it). Exit 1 on any FAIL.
Run it after steps 3, 5b and 6 of the setup, and after editing site.env or a cluster's files.
"""
import glob
import json
import os
import re
import subprocess
import sys

ROOT = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or os.getcwd()
if not os.path.isfile(os.path.join(ROOT, "hub", "site_config.py")):
    sys.exit("Run this inside the Research Control Center folder.")
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, "hub"))

fails = 0
PER_JOB = {"<task>", "<name>", "<program>", "<args>", "<pools>", "<dir>", "<datasets>", "<id>"}
CLUSTERS_DIR = os.path.join("cluster", "config", "clusters")


def say(kind, msg):
    global fails
    fails += kind == "FAIL"
    print("{:<5} {}".format(kind, msg))


def template_placeholders():
    """The setup placeholders in the cluster.example.* templates, less the ones a researcher fills in per job."""
    out = set()
    for path in glob.glob(os.path.join(CLUSTERS_DIR, "cluster.example.*")):
        out |= set(re.findall(r"<[A-Za-z][^<>\n]*>", open(path, encoding="utf-8").read()))
    return out - PER_JOB


def bash_ok(args):
    p = subprocess.run(["bash"] + args, capture_output=True, text=True)
    return p.returncode == 0, (p.stderr or p.stdout).strip().splitlines()[-1:] or [""]


# == site.env ========================================================================================================
print("== site.env")
if not os.path.isfile("site.env"):
    say("FAIL", "no site.env: cp site.example.env site.env, then fill it in (step 3)")
    sys.exit(1)
good, err = bash_ok(["-c", "set -eu; . ./site.env"])
say("ok" if good else "FAIL", "it sources in bash, as hub/rcc and hub/deploy.sh read it" + ("" if good else ": " + err[0]))

import site_config as sc  # noqa: E402  (reads site.env on import)

S = sc.SITE
example = {"RCC_OWNER": "Your Name", "RCC_MAILTO": "you@example.edu"}
for key, val in example.items():
    if S.get(key, "") in ("", val):
        say("FAIL", "{} is still {!r}: set it (step 1)".format(key, S.get(key, "")))
    else:
        say("ok", "{} = {}".format(key, S[key]))
for key in ("RCC_OWNER_PRONOUNS", "RCC_OWNER_ABOUT"):
    say("ok" if S.get(key) else "note", "{} = {}".format(key, S.get(key) or "(unset: the default is used)"))
if S.get("RCC_MAILTO") and not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+$", S["RCC_MAILTO"]):
    say("FAIL", "RCC_MAILTO doesn't look like an email address")

ids = list(sc.CLUSTERS)                                     # as the hub reads them: RCC_CLUSTERS, else every RCC_KIT_<ID>
if not ids:
    say("note", "no clusters: the office draws a placeholder floor. List the cluster they plan to use, or a "
                "placeholder id such as collab, with its RCC_KIT_ line")
elif not S.get("RCC_CLUSTERS", "").split():
    say("note", "RCC_CLUSTERS is empty, so the RCC_KIT_ lines make the list: {} (the first is the default)".format(" ".join(ids)))
for cid in ids:
    key = cid.upper().replace("-", "_")
    if cid in ("alpha", "beta"):
        say("FAIL", "cluster {!r} is the example's made-up id: put theirs".format(cid))
    if not re.match(r"[a-z0-9][a-z0-9-]*$", cid):
        say("FAIL", "cluster id {!r}: lowercase letters, digits and '-' only (it is also the SSH host alias)".format(cid))
    kit = S.get("RCC_KIT_" + key, "")
    if not kit or kit in ("path/to/rcc", "/path/to/rcc"):
        say("FAIL", "RCC_KIT_{} is {}: the kit folder on {} (backed-up project space)".format(key, repr(kit) if kit else "missing", cid))
    else:
        say("ok", "{}: kit folder {}".format(cid, kit))
    style = S.get("RCC_STYLE_" + key)
    if style and style not in sc.STYLES:
        say("FAIL", "RCC_STYLE_{} = {!r}: one of {}".format(key, style, ", ".join(sc.STYLES)))
    for k in ("RCC_PLACE_", "RCC_LABEL_"):
        if "Your " in S.get(k + key, ""):
            say("FAIL", "{}{} still has the example's text".format(k, key))
stray = sorted(k for k in S if re.match(r"RCC_KIT_", k) and k[8:].lower() not in ids and k[8:].lower().replace("_", "-") not in ids)
if stray:
    say("note", "{} set for a cluster not in RCC_CLUSTERS".format(", ".join(stray)))

theme = (S.get("RCC_THEME") or "").strip().lower()
if theme not in ("", "yale"):
    say("FAIL", "RCC_THEME = {!r}: leave it unset, or \"yale\"".format(theme))
for d in (S.get("RCC_PRIVATE_DIRS") or "").split():
    say("ok" if os.path.isdir(os.path.expanduser(d)) else "note",
        "RCC_PRIVATE_DIRS {}: {}".format(d, "agents may not read it" if os.path.isdir(os.path.expanduser(d))
                                          else "no such folder on this Mac (a typo? agents are denied it anyway)"))

# == What a publish would refuse ======================================================================================
print("== Private strings (hub/tool_backup.py refuses any tool file holding one)")
import tool_backup as tb  # noqa: E402

private = [t for t in S.get("RCC_PRIVATE", "").split("|") if t]
if not private:
    say("note", "RCC_PRIVATE is empty: list their usernames, group and allocation names")
for t in private:
    if t.startswith("your-"):
        say("FAIL", "RCC_PRIVATE still has the example's {!r}".format(t))
terms = [t for t in private if not t.startswith("your-")]
if S.get("RCC_OWNER") and sc.OWNER not in ("Your Name", "PI"):
    terms.append(sc.OWNER)
try:
    files = tb.tool_files() + tb.asset_files()
except Exception as exc:                                   # no commit yet, or no assets folder
    files = []
    say("note", "couldn't list the publishable files ({}); the private-string check is skipped".format(exc))
texts = []
for path in files:
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        continue
    if path.lower().endswith(tb.BINARY) or b"\0" in data[:8192]:
        continue
    texts.append((path, data.decode("utf-8", "replace").lower()))
for t in terms:
    hits = [p for p, text in texts if t.lower() in text]
    what = "RCC_OWNER" if t == sc.OWNER and t not in private else "RCC_PRIVATE"
    if hits:
        say("FAIL", "{} {!r} appears in {} tool file(s), e.g. {}: every publish would stop. Use a more distinctive "
                    "string{}".format(what, t, len(hits), hits[0],
                                      " (or a fuller name)" if what == "RCC_OWNER" else ""))
    elif len(t) < 4:
        say("note", "{} {!r} is short: it may match ordinary text in a later tool file".format(what, t))
    else:
        say("ok", "{} {!r}: no tool file holds it".format(what, t))
lab = ["site.env"] + glob.glob(os.path.join(CLUSTERS_DIR, "*")) + glob.glob("hub/lab/notes/*.md") + ["hub/lab/STANDARDS.md"]
leaks = [p for p in lab if os.path.exists(p) and "cluster.example." not in p and not p.endswith("notes/README.md") and tb.is_tool(p)]
say("FAIL" if leaks else "ok", "lab files stay on this Mac" + (": these would be published: " + ", ".join(leaks) if leaks else ""))

# == Each cluster's files =============================================================================================
PLACE = template_placeholders()
for cid in sys.argv[1:] or ids:
    print("== {}: cluster/config/clusters/{}.*".format(cid, cid))
    base = os.path.join(CLUSTERS_DIR, cid)
    have = [ext for ext in (".env", ".md", ".resources.json") if os.path.isfile(base + ext)]
    if not have:
        say("note", "no files yet (step 5b): fine while nothing runs there; hub/deploy.sh {} needs all three".format(cid))
        continue
    for ext in (".env", ".md", ".resources.json"):
        if ext not in have:
            say("FAIL", "{}{} is missing: copy cluster.example{} and fill it in".format(cid, ext, ext))
    for ext in have:
        text = open(base + ext, encoding="utf-8").read()
        lines = [l for l in text.splitlines() if not (ext == ".env" and l.lstrip().startswith("#"))]
        body = re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.S)
        left = sorted(set(re.findall(r"<[A-Za-z][^<>\n]*>", body)) & PLACE)
        if left:
            say("FAIL", "{}{}: template placeholders left: {}".format(cid, ext, ", ".join(left[:8])))
        else:
            say("ok", "{}{}: no template placeholder left".format(cid, ext))
    if ".env" in have:
        good, err = bash_ok(["-n", base + ".env"])
        if not good:
            say("FAIL", "{}.env doesn't parse in bash: {}".format(cid, err[0]))
    if ".md" in have:
        md = open(base + ".md", encoding="utf-8").read()
        blocks = [b for b in re.findall(r"```[a-z]*\n(.*?)```", md, re.S) if "rcc-stage in" in b]
        if not blocks:
            say("FAIL", "{}.md: no job.sh pattern with rcc-stage in it (keep the template's)".format(cid))
        for b in blocks:
            code = [re.sub(r"\s+#.*$", "", l).strip() for l in b.splitlines()]
            code = [l for l in code if l and not l.startswith("#")]
            dft = re.search(r"\b(vasp_std|vasp_gam|vasp_ncl|pw\.x)\b", b)   # the DFT pack: code-vasp.md / code-qe.md say when done is written
            need = {"rcc-stage in": "rcc-stage in", "rcc-stage out": "rcc-stage out (in the EXIT trap)",
                    "RUNNING": "the RUNNING marker"}
            if not dft:
                need['touch "$TASK/done"'] = 'touch "$TASK/done"'
            missing = [why for key, why in need.items() if not any(key in l for l in code)]
            if missing:
                say("FAIL", "{}.md job.sh pattern lacks {}: the station's checks depend on it".format(cid, ", ".join(missing)))
            elif not dft and 'touch "$TASK/done"' not in code[-1]:
                say("FAIL", '{}.md job.sh pattern: touch "$TASK/done" must be its last line (now: {!r})'.format(cid, code[-1][:60]))
            else:
                say("ok", "{}.md job.sh pattern keeps rcc-stage and RUNNING{}".format(
                    cid, " (VASP/QE: their code notes say when done is written)" if dft else " and writes done last"))
            if any(re.match(r"kill \$STOP", l) and "|| true" not in l for l in code) and "set -e" in b:
                say("FAIL", "{}.md: `kill $STOP` under set -e needs `|| true`, or a timer that already ended stops the "
                            "job before done".format(cid))
        if "--account" not in md:
            say("note", "{}.md never mentions #SBATCH --account: fine only if their jobs need no account".format(cid))
    if ".resources.json" in have:
        try:
            r = json.load(open(base + ".resources.json", encoding="utf-8"))
        except ValueError as exc:
            say("FAIL", "{}.resources.json isn't valid JSON: {}".format(cid, exc))
            continue
        parts = r.get("partitions") or {}
        if not parts:
            say("FAIL", "{}.resources.json has no partitions".format(cid))
        for name, p in parts.items():
            bad = [k for k in ("cores_per_node", "mem_per_node_gb", "max_hours") if not isinstance(p.get(k), (int, float))]
            if bad:
                say("FAIL", "{}.resources.json partition {!r}: needs a number for {}".format(cid, name, ", ".join(bad)))
        if parts and r.get("default") not in parts:
            say("FAIL", "{}.resources.json: \"default\" ({!r}) isn't one of its partitions".format(cid, r.get("default")))
        elif parts:
            say("ok", "{}.resources.json: {} (default {})".format(
                cid, ", ".join("{} {}h".format(n, p.get("max_hours")) for n, p in parts.items()), r["default"]))
        skipped = [n for n in parts if n in ("debug", "devel")]
        if skipped:
            say("note", "rcc-usage plan never sizes jobs for {} (debug partitions); tests ask for it by name".format(", ".join(skipped)))

# == The agents' instructions, filled in ==============================================================================
print("== The agents' instructions, as site.env fills them in")
roles = subprocess.run(["git", "ls-files", "hub/*ROLE.md", "hub/*CHAT.md", "cluster/config/roles/*.md"],
                       capture_output=True, text=True).stdout.split()
roles += [os.path.join(CLUSTERS_DIR, c + ".md") for c in ids if os.path.isfile(os.path.join(CLUSTERS_DIR, c + ".md"))]
left = {}
for path in roles:
    for m in re.findall(r"\{\{[^}\n]*\}\}", sc.render(open(path, encoding="utf-8").read())):
        left.setdefault(path, []).append(m)
for path, ms in sorted(left.items()):
    say("FAIL", "{}: {} left after filling in".format(path, ", ".join(sorted(set(ms))[:4])))
if not left:
    say("ok", "{} role files: every {{{{...}}}} filled in".format(len(roles)))
for path in subprocess.run(["git", "ls-files", "*settings.json"], capture_output=True, text=True).stdout.split():
    if path.startswith("hub/"):
        try:
            rules = sc.settings(path)
        except Exception as exc:
            say("FAIL", "{}: {}".format(path, exc))
            continue
        if "{{" in json.dumps(rules):
            say("FAIL", "{}: a {{{{...}}}} rule is left after filling in".format(path))
spots = sorted(set(re.findall(r"\{\{LAB_NOTE:([a-z0-9-]+)\}\}", " ".join(open(p, encoding="utf-8").read() for p in roles))))
have_notes = [s for s in spots if os.path.isfile(os.path.join("hub", "lab", "notes", s + ".md"))]
say("ok" if len(have_notes) == len(spots) else "note", "lab notes written: {} of {}{}".format(
    len(have_notes), len(spots), "" if len(have_notes) == len(spots) else
    " (missing: {}; step 6)".format(", ".join(s for s in spots if s not in have_notes))))
if os.path.isfile("hub/lab/STANDARDS.md"):
    if "{{" in open("hub/lab/STANDARDS.md", encoding="utf-8").read():
        say("FAIL", "hub/lab/STANDARDS.md has a {{...}}: it isn't filled in, so write the words themselves")
    else:
        say("ok", "hub/lab/STANDARDS.md exists")
else:
    say("note", "no hub/lab/STANDARDS.md yet (step 8)")

print("\n{} problem(s)".format(fails))
sys.exit(1 if fails else 0)
