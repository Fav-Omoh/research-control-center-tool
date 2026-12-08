"""This lab's owner, accounts and places, from site.env at the project root (it stays on this Mac; see site.example.env).

    python3 hub/site_config.py render [file ...]     print the files (or stdin) with {{OWNER}} and friends filled in
    python3 hub/site_config.py get <KEY>             print one setting (shell scripts use the same file by sourcing it)
    python3 hub/site_config.py clusters              print the cluster ids, one per line, first = the default
    python3 hub/site_config.py settings <file>       print an agent's settings.json with its {{CLUSTER}} and {{PRIVATE_DIR}}
                                                     rules written once per cluster and per private folder

A project with no site.env yet reads site.example.env, so the tests and a first look at the office work before setup.
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(HERE, "site.env")
EXAMPLE = os.path.join(HERE, "site.example.env")


def load(path=None):
    """KEY="value" lines, as the shell scripts source them."""
    path = path or os.environ.get("RCC_SITE_ENV") or (PATH if os.path.isfile(PATH) else EXAMPLE)   # RCC_SITE_ENV: tests
    out = {}
    with open(path) as f:
        for line in f:
            m = re.match(r'^\s*([A-Z_][A-Z0-9_]*)="([^"]*)"', line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


SITE = load()
MAILTO = SITE.get("RCC_MAILTO", "")
OWNER = SITE.get("RCC_OWNER") or "PI"                        # the person the lab works for: their name in prompts and the office
PRONOUNS = SITE.get("RCC_OWNER_PRONOUNS") or "they/them"
OWNER_ABOUT = SITE.get("RCC_OWNER_ABOUT") or "a computational scientist running simulations on HPC clusters"


def _cluster_ids():
    """RCC_CLUSTERS (first = the default, and the floor just under HQ), else every RCC_KIT_<NAME> in file order."""
    listed = SITE.get("RCC_CLUSTERS", "").split()
    if listed:
        return [c.lower() for c in listed]
    return [k[len("RCC_KIT_"):].lower() for k in SITE if k.startswith("RCC_KIT_")]


STYLES = ("brick", "stucco")                                 # the two cluster-floor looks the office draws


def _cluster(cid, n):
    key = cid.upper().replace("-", "_")
    style = SITE.get("RCC_STYLE_" + key, "")
    return {"id": cid,
            "kit": SITE.get("RCC_KIT_" + key, "rcc"),                 # the kit folder on the cluster
            "name": SITE.get("RCC_LABEL_" + key) or cid[:1].upper() + cid[1:],
            "place": SITE.get("RCC_PLACE_" + key, ""),                # under the floor's name in the office
            "style": style if style in STYLES else STYLES[n % 2],
            "zone": SITE.get("RCC_TZ_" + key) or local_zone()}       # the station's clock (IANA name)


def local_zone():
    """This Mac's IANA zone (the stations' default clock)."""
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return os.environ.get("TZ") or time.tzname[0]


CLUSTER_LIST = [_cluster(c, n) for n, c in enumerate(_cluster_ids())]
CLUSTERS = {c["id"]: c["kit"] for c in CLUSTER_LIST}           # each cluster's kit folder, first = the default
DEFAULT_CLUSTER = CLUSTER_LIST[0]["id"] if CLUSTER_LIST else ""
PRIVATE_DIRS = (SITE.get("RCC_PRIVATE_DIRS") or "").split()   # folders on this Mac no agent reads (licensed files, keys)
THEME = (SITE.get("RCC_THEME") or "").strip().lower()      # "yale": the Yale touches in the office
ZONES = {c["id"]: c["zone"] for c in CLUSTER_LIST}


def cluster_names(joiner="and"):
    """'Alpha and Beta', for prompts and messages."""
    names = [c["name"] for c in CLUSTER_LIST]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " {} ".format(joiner) + names[-1] if names else ""


def public():
    """What the office needs to know (GET /api/site): no paths, no accounts."""
    return {"owner": OWNER, "pronouns": PRONOUNS,
            "clusters": [{k: c[k] for k in ("id", "name", "place", "style")} for c in CLUSTER_LIST],
            "default_cluster": DEFAULT_CLUSTER, "theme": THEME,
            "local": os.path.isfile(os.path.join(HERE, "ui", "local.js"))}      # the lab's own office touches


def settings(path):
    """An agent's settings.json with each permission rule that says {{CLUSTER}} written once per cluster in site.env
    (`hub/rcc <cluster> approve` and the like, denied by the lab's own cluster ids) and each that says {{PRIVATE_DIR}}
    once per folder in RCC_PRIVATE_DIRS (folders on this Mac no agent reads); with none, the rule goes."""
    fills = {"{{CLUSTER}}": list(CLUSTERS), "{{PRIVATE_DIR}}": PRIVATE_DIRS}
    with open(path) as f:
        s = json.load(f)
    for kind, rules in (s.get("permissions") or {}).items():
        if isinstance(rules, list):
            out = []
            for r in rules:
                key = next((k for k in fills if k in r), None)
                out += [r] if key is None else [r.replace(key, v) for v in fills[key]]
            s["permissions"][kind] = out
    return s


def settings_file(path, out):
    """settings(path), written to out (the run's own copy); returns out."""
    with open(out, "w") as f:
        json.dump(settings(path), f, indent=2)
    return out


def lab_note(name):
    """hub/lab/notes/<name>.md: the lab's own words for a spot in an agent's role (which cluster for what, the lab's
    validation series, ...). Lab data, so it stays on this Mac; a lab without the note gets nothing there."""
    lab = os.path.join(HERE, os.environ.get("RCC_LAB_DIR") or os.path.join("hub", "lab"))
    try:
        with open(os.path.join(lab, "notes", name + ".md")) as f:
            return f.read().strip("\n")
    except OSError:
        return ""


def render(text):
    """Agent prompts and instructions name the lab's owner and clusters through placeholders, filled in here:
    {{OWNER}}, {{PRONOUNS}}, {{OWNER_ABOUT}}, {{CLUSTERS}}, {{CLUSTER_IDS}}, {{DEFAULT_CLUSTER}} and
    {{LAB_NOTE:<name>}} (a line of its own that is only the placeholder goes away when the note doesn't exist)."""
    ids = [c["id"] for c in CLUSTER_LIST]
    fill = {"OWNER": OWNER, "PRONOUNS": PRONOUNS, "OWNER_ABOUT": OWNER_ABOUT,
            "CLUSTERS": cluster_names(), "CLUSTER_IDS": " or ".join("`{}`".format(i) for i in ids),
            "DEFAULT_CLUSTER": DEFAULT_CLUSTER}
    text = re.sub(r"(?m)^\{\{LAB_NOTE:([a-z0-9-]+)\}\}\n", lambda m: (lab_note(m.group(1)) + "\n").lstrip("\n"), text)
    text = re.sub(r"\{\{LAB_NOTE:([a-z0-9-]+)\}\}", lambda m: lab_note(m.group(1)), text)
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: fill.get(m.group(1), m.group(0)), text)


def main(argv):
    if argv[:1] == ["render"]:
        if argv[1:]:
            for path in argv[1:]:
                with open(path) as f:
                    sys.stdout.write(render(f.read()))
        else:
            sys.stdout.write(render(sys.stdin.read()))
    elif argv[:1] == ["get"] and len(argv) == 2:
        print({"RCC_OWNER": OWNER, "RCC_OWNER_PRONOUNS": PRONOUNS}.get(argv[1], SITE.get(argv[1], "")))
    elif argv[:1] == ["clusters"]:
        print("\n".join(CLUSTERS))
    elif argv[:1] == ["settings"] and len(argv) == 2:
        print(json.dumps(settings(argv[1]), indent=2))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
