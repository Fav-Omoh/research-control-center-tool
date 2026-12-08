"""Stop and Edit in conversations with Fock and Hartree (2026-12-04: "if I send a prompt I need to wait until
they respond; I cannot interrupt or edit").

Works on one thread dict (hub/questions.py and hub/readinglists.py call these inside their own locked edits):
- Each message the user sends that waits for a turn gets an id ("mid"), in the message and its pending entry.
- take_turn records which mids a turn took (turn_mids), so a stopped turn knows what it was answering.
- Stop: the hub ends the run (actions.stop_tree); stopped() adds a card and flags the thread, and the agent's next
  turn starts with a line saying it was stopped (what it changed stays changed).
- Edit: the user takes back a message the agent hasn't answered (still waiting, or in a turn that was stopped; the hub
  stops a turn that is answering it first). It leaves the thread and goes back into the user's message box; if the agent
  had already started on it, the next turn is told to ignore it."""
import uuid
import site_config


def new_mid():
    return uuid.uuid4().hex[:10]


def editable(t, agent):
    """The mids of the user's messages after the agent's last answer: the ones Edit can take back."""
    out = []
    for m in reversed(t.get("messages") or []):
        if m.get("who") == agent:
            break
        if m.get("who") == site_config.OWNER and m.get("mid"):
            out.append(m["mid"])
    return out[::-1]


def turn_note(t):
    """The line that opens the next turn after a stop (and clears the flags), or ""."""
    if not t.pop("stopped_turn", None):
        t.pop("took_back", None)
        return ""
    note = f"({site_config.OWNER} stopped your previous turn before you finished. What you changed during it stays changed."
    if t.pop("took_back", None):
        note += " They took back the message that turn was answering: ignore it."
    return note + ")"


def stopped(t, agent):
    """After the hub ended a turn the user stopped: a card in the thread, and the next turn is told."""
    t.setdefault("messages", []).append({"who": "hub", "kind": "stopped", "time": _now(),
                                        "text": "You stopped {} before he answered.".format(agent)})
    t["stopped_turn"] = True


def take_back(t, mid, agent):
    """Remove the user's unanswered message `mid` from the thread and its queue; returns its text. The caller has
    stopped a turn that was answering it."""
    if mid not in editable(t, agent):
        raise ValueError("{} has already answered that message; send a new one instead.".format(agent))
    msg = next(m for m in t["messages"] if m.get("mid") == mid)
    queued = [p for p in t.get("pending") or [] if p.get("mid") == mid]
    if not queued and t.get("status") == "replying":
        raise ValueError("{} is answering it; stop him first.".format(agent))
    t["messages"] = [m for m in t["messages"] if m.get("mid") != mid]
    t["pending"] = [p for p in t.get("pending") or [] if p.get("mid") != mid]
    if not queued:                                      # a stopped turn had already read it
        t["took_back"] = True
    if t.get("status") == "queued" and not any(not p.get("silent") for p in t["pending"]):
        t["status"] = "idle"
    return msg.get("text") or ""


def _now():
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S")
