"""The Images window (2026-12-04): every image or PDF the user attached to a message
(hub/lab/uploads/<kind>/<id>/<file>), where each was sent, and deleting them for good.

Where an image was sent comes from the conversations that carry its "[image: <path>]" line: Fock's threads
(hub/lab/fock/threads/), Hartree's (hub/literature/L###-*/thread.json), the lab master's discussions
(hub/lab/discuss/) and the lab's other files that keep the user's words (requests, open items, decisions); the line is "[pdf: <path>]" for a PDF.
Deleting removes the file only; the messages keep their line, and their thumbnail says the image was deleted.
An image is kept while an agent hasn't answered the message that carries it yet."""
import glob
import json
import os
import re
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB = os.environ.get("RCC_LAB_DIR") or os.path.join(HERE, "hub", "lab")
LIT = os.path.join(HERE, "hub", "literature")
UPLOADS = os.path.join(LAB, "uploads")
EXTS = (".png", ".jpg", ".gif", ".webp", ".pdf")
REF = re.compile(r"\[(?:image|pdf): (hub/lab/uploads/[\w./-]+?\.(?:png|jpg|gif|webp|pdf))\]")
STAMP = re.compile(r"^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})-")
OTHER = {"requests.json": "a request to the lab master", "open-items.json": "an open item",
         "decisions.jsonl": "a decision", "card-history.jsonl": "a desk card"}


class GalleryError(Exception):
    pass


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _paths(text):
    return REF.findall(text) if isinstance(text, str) and ("[image: " in text or "[pdf: " in text) else []


def _rel(path):
    return os.path.relpath(path, HERE)


def uses():
    """{image path: [where it was sent]}. Each use: {"where": label, "fock"/"hartree": id to open, "busy": the agent
    hasn't answered it yet}."""
    found = {}

    def add(path, use):
        lst = found.setdefault(path, [])
        old = next((u for u in lst if u["where"] == use["where"]), None)
        if old:
            old["busy"] = old.get("busy") or use.get("busy")
        else:
            lst.append(use)

    for f in sorted(glob.glob(os.path.join(LAB, "fock", "threads", "*.json"))):
        t = _load(f)
        slug = t.get("slug") or os.path.basename(f)[:-5]
        title = t.get("title") or slug
        waiting = " ".join(p.get("text", "") for p in t.get("pending") or [] if isinstance(p, dict))
        replying = t.get("status") == "replying" and str(t.get("last_prompt") or "")
        for m in t.get("messages") or []:
            for p in _paths(m.get("text")):
                add(p, {"where": "Fock · " + title, "fock": slug,
                        "busy": p in waiting or bool(replying and p in replying)})
    for f in sorted(glob.glob(os.path.join(LIT, "L[0-9]*", "thread.json"))):
        t = _load(f)
        lid = os.path.basename(os.path.dirname(f))
        title = _load(os.path.join(os.path.dirname(f), "list.json")).get("title") or lid
        waiting = " ".join(p.get("text", "") for p in t.get("pending") or [] if isinstance(p, dict))
        replying = t.get("status") == "replying" and str(t.get("last_prompt") or "")
        for m in t.get("messages") or []:
            for p in _paths(m.get("text")):
                add(p, {"where": "Hartree · {} {}".format(lid.split("-")[0], title), "hartree": lid.split("-")[0],
                        "busy": p in waiting or bool(replying and p in replying)})
    for f in sorted(glob.glob(os.path.join(LAB, "discuss", "*.json"))):
        key = os.path.basename(f)[:-5]
        what = ("project " + key[8:] if key.startswith("project-") else
                "memory card " + key[7:] if key.startswith("memory-") else key.split("-")[0])
        writing = os.path.isfile(f[:-5] + ".part")
        msgs = _load(f).get("messages") or []
        for i, m in enumerate(msgs):
            for p in _paths(m.get("text")):
                add(p, {"where": "Lab master · " + what, "busy": writing and i == len(msgs) - 1})
    for name, label in OTHER.items():
        f = os.path.join(LAB, name)
        try:
            with open(f, errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        for p in set(_paths(text)):
            add(p, {"where": "Lab master · " + label, "busy": name == "requests.json"})
    return found


def images():
    """Every uploaded image, newest first: path, url, size, when, where it was sent."""
    used = uses()
    out = []
    for root, _dirs, files in os.walk(UPLOADS):
        for name in files:
            if not name.lower().endswith(EXTS):
                continue
            full = os.path.join(root, name)
            rel = _rel(full)
            m = STAMP.match(name)
            when = ("{}-{}-{}T{}:{}:{}".format(*m.groups()) if m else
                    time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(full))))
            out.append({"path": rel, "url": "/" + rel, "name": name, "bytes": os.path.getsize(full), "when": when,
                        "kind": "pdf" if name.lower().endswith(".pdf") else "image", "uses": used.get(rel, [])})
    out.sort(key=lambda i: i["when"], reverse=True)
    return out


def _target(path):
    """The upload a path names, or GalleryError: only image files under hub/lab/uploads/."""
    if not isinstance(path, str) or not REF.fullmatch("[image: {}]".format(path)) or ".." in path.split("/"):
        raise GalleryError("That isn't one of your attached files.")
    full = os.path.realpath(os.path.join(HERE, path))
    if not full.startswith(os.path.realpath(UPLOADS) + os.sep) or not os.path.isfile(full):
        raise GalleryError("{} is already gone.".format(os.path.basename(path)))
    return full


def delete(paths):
    """Delete these images for good. Refuses the lot if any is in a message an agent hasn't answered yet.
    Returns a sentence for the user."""
    if isinstance(paths, str):
        paths = [paths]
    if not paths:
        raise GalleryError("Pick a file first.")
    used = uses()
    fulls = []
    for p in paths:
        fulls.append(_target(p))
        busy = [u["where"] for u in used.get(p, []) if u.get("busy")]
        if busy:
            raise GalleryError("{} is in a message that hasn't been answered yet ({}). Delete it once the answer is in."
                               .format(os.path.basename(p), busy[0]))
    for full in fulls:
        os.remove(full)
        folder = os.path.dirname(full)
        while folder != os.path.realpath(UPLOADS) and not os.listdir(folder):   # empty <kind>/<id>/ folders go too
            os.rmdir(folder)
            folder = os.path.dirname(folder)
    return "Deleted {}.".format("1 file" if len(fulls) == 1 else "{} files".format(len(fulls)))
