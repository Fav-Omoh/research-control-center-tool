#!/usr/bin/env python3
"""PreToolUse guard for Research Control Center researchers.

Claude Code sends each tool call as JSON on stdin. Exit 0 allows it. Exit 2 blocks it, and
stderr is shown to the agent. Any internal error blocks the call (fail closed).

Needs RCC_TASK_DIR: the only directory the agent may write to.
Keep this file compatible with Python 3.6 (some clusters' system python3).
"""
import json
import os
import re
import shlex
import sys
import time

BIG_FILE = 5 * 1024 * 1024


def owner():
    """RCC_OWNER from the kit's config/local.env (hub/deploy.sh adds it from site.env): who approves jobs."""
    try:                                       # UTF-8 whatever the locale: a name like Jiménez under LANG=C
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "local.env"),
                  encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r'\s*(?:export\s+)?RCC_OWNER="([^"]*)"', line)
                if m and m.group(1):
                    return m.group(1)
    except Exception:
        pass
    return "PI"


OWNER = owner()

MSG_DELETE = "Deleting, moving or overwriting files is not allowed. List candidates in REPORT.md instead."
MSG_COMPUTE = ("Submitting, cancelling or running compute is not allowed for you. Job submission "
               "goes through " + OWNER + "'s approval: put the exact sbatch command in REPORT.md.")
MSG_NETWORK = "Network transfers are not allowed in this role."
MSG_INDIRECT = "Interpreters and indirect commands are not allowed. Use the allowed tools directly."
MSG_PERMS = "Changing permissions or links is not allowed."
MSG_INSTALL = "Installing packages is not allowed. Note what you need in REPORT.md."
MSG_POTCAR = ("POTCAR contents are license-restricted and must not enter your context. Only "
              "identity lines are allowed, e.g. `grep TITEL POTCAR`.")
MSG_UPF = ("UPF pseudopotentials are thousands of lines. Use `rcc-upf <file.UPF or input.in>` for their identity "
           "(element, type, functional, cutoffs, md5), or grep/head for one field.")

# Quantum ESPRESSO 7.5's executables (the DFT pack): every
# one is compute (MPI or not). Any other command ending in ".x" is blocked too, so new QE builds are covered.
QE_PROGRAMS = """pw.x ph.x hp.x neb.x epw.x cp.x cppp.x manycp.x projwfc.x dos.x bands.x pp.x q2r.x matdyn.x dynmat.x
pw2wannier90.x wannier90.x postw90.x w90chk2chk.x wannier_ham.x wannier_plot.x merge_wann.x pw2bgw.x pw2critic.x pw2gt.x
pw2gw.x pw2qmcpack.x pw4gww.x pwcond.x turbo_davidson.x turbo_eels.x turbo_lanczos.x turbo_magnon.x turbo_spectrum.x
xspectra.x gipaw.x kcw.x kcwpp_interp.x kcwpp_sh.x simple.x simple_bse.x simple_ip.x bse_main.x gww.x gww_fit.x head.x
ld1.x d3hess.x alpha2f.x lambda.x fqha.x fd.x fd_ef.x fd_ifc.x postahc.x dvscf_q2r.x phcg.x q2qstar.x ZG.x epa.x
open_grid.x average.x plan_avg.x plotband.x plotproj.x plotrho.x pawplot.x ppacf.x sumpdos.x epsilon.x epsilon_Gaus.x
fermi_proj.x fermi_velocity.x fermi_int_0.x fermi_int_1.x fs.x ev.x kpoints.x path_interpolation.x initial_state.x
molecularpdos.x molecularnexafs.x projwfc_box.x wfck2r.x bands_unfold.x all_currents.x pioud.x disca.x pp_disca.x
pp_spctrlfn.x pprism.x nscf2supercond.x spectra_correction.x abcoeff_to_eps.x memory_pw4gww.x virtual_v2.x upfconv.x
casino2upf.x hgh2qe.x cell2ibrav.x ibrav2cell.x scan_ibrav.x dos_sp.x ef.x graph.x pmw.x qe_xc_infos.x wfdd.x
epw_pp.py""".split()

BLOCKED_CMDS = {}
for names, msg in [
    ("rm rmdir unlink mv shred truncate dd", MSG_DELETE),
    ("sbatch scancel srun salloc mpirun mpiexec vasp_std vasp_ncl vasp_gam cp2k.psmp rcc-stop-before rcc-vasp " + " ".join(QE_PROGRAMS),
     MSG_COMPUTE),
    ("curl wget scp sftp rsync ssh", MSG_NETWORK),
    ("eval xargs bash sh zsh source . exec nohup setsid sudo python python3 perl ruby "
     "timeout taskset numactl stdbuf chrt ionice watch parallel", MSG_INDIRECT),
    ("chmod chown chgrp ln", MSG_PERMS),
    ("pip pip3 conda mamba", MSG_INSTALL),
    ("tee", "Use the Write tool to create files."),
]:
    for name in names.split():
        BLOCKED_CMDS[name] = msg

WRAPPERS = {"command", "builtin", "time", "nice", "env"}
POTCAR_READERS = {"cat", "head", "tail", "less", "more", "sed", "awk", "cut", "sort", "uniq",
                  "strings", "od", "xxd", "hexdump", "base64", "tac", "nl", "paste", "diff",
                  "cmp", "vi", "vim", "nano", "emacs"}
POTCAR_ID = re.compile(r"TITEL|VRHFIN|ZVAL|ENMAX|PAW_")
HOME = os.path.expanduser("~")
SECRETS = [os.path.join(HOME, p) for p in (".ssh", ".claude", ".claude.json", ".netrc",
                                             ".bash_history", ".config", ".Xauthority", ".vnc")]
MSG_SECRET = "That path holds credentials or private history. Researchers never read it."


def is_secret(path, cwd):
    full = os.path.realpath(os.path.join(cwd, os.path.expandvars(os.path.expanduser(path))))
    return any(full == s or full.startswith(s + os.sep) for s in map(os.path.realpath, SECRETS))
REDIRECT = re.compile(r"(?:^|[^<>&])(?:\d|&)?>>?\s*([^\s;&|()<>]+)")


def segments(command):
    """Split a shell command into simple commands, respecting quotes.

    Separators inside quotes are literal, except $( and backticks inside double quotes,
    which still run commands.
    """
    out, buf, quote, i, n = [], [], None, 0, len(command)

    def cut():
        out.append("".join(buf))
        del buf[:]

    while i < n:
        ch = command[i]
        if quote == "'":
            quote = None if ch == "'" else quote
            buf.append(ch)
            i += 1
        elif ch == "\\" and i + 1 < n:
            buf.append(command[i:i + 2])
            i += 2
        elif command.startswith("$(", i) or ch == "`":
            cut()
            i += 2 if ch == "$" else 1
        elif quote == '"':
            quote = None if ch == '"' else quote
            buf.append(ch)
            i += 1
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
            i += 1
        elif command[i:i + 2] in ("&&", "||"):
            cut()
            i += 2
        elif ch in ";|\n()" or (ch == "&" and command[i - 1:i] != ">"
                                and command[i + 1:i + 2] not in (">", "")
                                and not command[i + 1:i + 2].isdigit()):
            cut()
            i += 1
        else:
            buf.append(ch)
            i += 1
    cut()
    return out


def neutralize_quotes(command):
    """Replace shell operators inside quotes with '_' so quoted text can't look like a redirect."""
    out, quote = [], None
    for ch in command:
        if quote:
            if ch == quote:
                quote = None
            elif ch in "<>|;&()":
                ch = "_"
        elif ch in "'\"":
            quote = ch
        out.append(ch)
    return "".join(out)


HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2(?![\w'\"])")


def strip_heredocs(command):
    """Drop the bodies of `cat` here-documents: text, not commands, so a report appended with
    `cat >> REPORT-setup.md <<'EOF'` isn't read as code. Kept, and checked line by line as before, when
    unsure: an unquoted delimiter whose body has $( or backticks (those still run), a delimiter line that
    never comes, a line with (( where << may be a shift, or any other command reading the body."""
    lines, out, i = command.split("\n"), [], 0
    while i < len(lines):
        out.append(lines[i])
        code = re.split(r"(?:^|(?<=[\s;&|]))#", neutralize_quotes(lines[i]), maxsplit=1)[0]   # not in a comment
        i += 1
        if "((" in code:
            continue
        for m in HEREDOC.finditer(code):
            dash, quote, word = m.groups()
            if first_command(split_words(re.split(r"[;&|()]", code[:m.start()])[-1]))[0] != "cat":
                break
            end = i
            while end < len(lines) and (lines[end].lstrip("\t") if dash else lines[end]) != word:
                end += 1
            if end == len(lines):
                break
            if not quote and any("$(" in b or "`" in b for b in lines[i:end]):
                out.extend(lines[i:end])
            i = end + 1
    return "\n".join(out)


def inside(path, root):
    real = os.path.realpath(path)
    return real == root or real.startswith(root + os.sep)


def check_write_target(path, root):
    if not inside(path, root):
        return "You can only write inside your task directory ({}).".format(root)
    if inside(path, os.path.join(root, ".rcc")):
        return "The .rcc/ folder is the station's record of this task. Researchers don't write there."
    if os.path.basename(path).startswith("POTCAR"):
        return "Don't write POTCAR files by hand. Build one with `rcc-potcar . <dataset>...`."
    if os.path.basename(path).startswith("REVIEW-") or os.path.basename(path) == "CARD.json":
        return "Reviews and cards are the lab master's. Put your answer to his corrections in your own REPORT."
    if os.path.exists(os.path.join(os.path.dirname(os.path.realpath(path)), "RUNNING")):
        return "That directory has a RUNNING marker, so a job may be using it. Don't touch it."
    return None


def split_words(segment):
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def first_command(words):
    """Return (raw command word, its arguments), skipping VAR=value prefixes and wrappers."""
    for i, word in enumerate(words):
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", word) or word in WRAPPERS:
            continue
        return word, words[i + 1:]
    return None, []


def check_bash(command, cwd, root):
    command = strip_heredocs(command)
    for target in REDIRECT.findall(neutralize_quotes(command)):
        target = target.strip("'\"")
        if target == "/dev/null":
            continue
        path = target if os.path.isabs(target) else os.path.join(cwd, target)
        problem = check_write_target(path, root)
        if problem:
            return "Redirect to {}: {}".format(target, problem)

    for segment in segments(command):
        words = split_words(segment.strip())
        raw, args = first_command(words)
        if not raw:
            continue
        if "/" in raw:
            return "Running scripts or programs by path is not allowed yet. Note what you'd run in REPORT.md."
        cmd = raw
        if any(is_secret(a, cwd) for a in args if not a.startswith("-")):
            return MSG_SECRET
        if cmd == "bash" and len(args) == 2 and args[0] == "-n":
            continue                      # syntax check only; nothing runs
        if cmd in BLOCKED_CMDS:
            return "`{}`: {}".format(cmd, BLOCKED_CMDS[cmd])
        if cmd.endswith(".x"):                    # any other QE (or similar) executable
            return "`{}`: {}".format(cmd, MSG_COMPUTE)
        if cmd in ("sed", "perl") and any(a.startswith("-i") for a in args):
            return "In-place edits via {} are not allowed. Use the Edit tool.".format(cmd)
        if cmd == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint")
                                 for a in args):
            return "`find` with -delete/-exec is not allowed. Use plain `find` to list files."
        if cmd == "cp":
            # Plain cp only (Claude Code refuses cp with flags when unattended); the guard supplies
            # the safety: inside the task folder, no POTCARs, and never overwrite an existing file.
            paths = [a for a in args if not a.startswith("-")]
            if len(paths) != len(args) or len(paths) < 2:
                return "Use plain `cp <source>... <dest>` (no options), inside your task folder."
            for a in paths:
                full = a if os.path.isabs(a) else os.path.join(cwd, a)
                if not inside(full, root) or inside(full, os.path.join(root, ".rcc")):
                    return "cp only works inside your task folder (not .rcc/)."
                if "POTCAR" in os.path.basename(a):
                    return "Don't copy POTCARs. Build one with `rcc-potcar <dir> <dataset>...`."
            dest = paths[-1] if os.path.isabs(paths[-1]) else os.path.join(cwd, paths[-1])
            targets = [os.path.join(dest, os.path.basename(p)) for p in paths[:-1]] if os.path.isdir(dest) else [dest]
            if any(os.path.exists(t) for t in targets):
                return "cp would overwrite an existing file. Copy to a new name, or record what you need in your report."
        if cmd == "git" and args[:1] == ["push"]:
            return "`git push` needs " + OWNER + "'s approval. Note it in REPORT.md."

        if any("POTCAR" in a and not a.startswith("--exclude") for a in args):
            if cmd == "cmp" and not any(re.match(r"^-[a-zA-Z]*[bl]", a) or a.startswith(("--verbose", "--print-bytes"))
                                        for a in args):
                pass                              # plain cmp says only whether and where two files differ
            elif cmd in POTCAR_READERS:
                return MSG_POTCAR
            if cmd in ("grep", "egrep", "zgrep"):
                context = any(re.match(r"^-[ABC]", a) or a.startswith("--context")
                              or a.startswith("--after") or a.startswith("--before") for a in args)
                counts = any(a in ("-c", "-l", "-L", "--count") for a in args)
                if context or not (counts or POTCAR_ID.search(segment)):
                    return MSG_POTCAR
        recursive = any(re.match(r"^-[a-zA-Z]*[rR]", a) or a == "--recursive" for a in args)
        if cmd in ("grep", "egrep") and recursive \
                and not any("POTCAR" in a and a.startswith("--exclude") for a in args):
            return "Recursive grep must skip POTCARs: add --exclude='POTCAR*'."
        if cmd in ("cat", "less", "more", "tac", "nl") and any(a.lower().endswith(".upf") for a in args):
            return MSG_UPF
        if cmd == "cat":
            for a in args:
                full = a if os.path.isabs(a) else os.path.join(cwd, a)
                if os.path.isfile(full) and os.path.getsize(full) > BIG_FILE:
                    return ("{} is {:.0f} MB. Use grep/tail or a helper script instead of cat."
                            .format(a, os.path.getsize(full) / 1e6))
    return None


def check(event, root):
    tool = event.get("tool_name", "")
    params = event.get("tool_input", {}) or {}
    cwd = event.get("cwd") or os.getcwd()

    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = params.get("file_path") or params.get("notebook_path") or ""
        return check_write_target(path, root)
    if tool == "Read":
        path = params.get("file_path", "")
        if is_secret(path, cwd):
            return MSG_SECRET
        if os.path.basename(path).startswith("POTCAR"):
            return MSG_POTCAR
        if path.lower().endswith(".upf") and not params.get("limit"):
            return MSG_UPF
        if os.path.isfile(path) and os.path.getsize(path) > BIG_FILE and not params.get("limit"):
            return ("{} is {:.0f} MB. Read a slice (offset/limit) or use grep/tail."
                    .format(path, os.path.getsize(path) / 1e6))
        return None
    if tool == "Bash":
        return check_bash(params.get("command", ""), cwd, root)
    if tool == "Grep":
        return "Use `grep` in Bash (with --exclude='POTCAR*' when recursive) instead of the Grep tool."
    return None


def log(root, decision, tool, detail):
    try:
        os.makedirs(os.path.join(root, ".rcc"), exist_ok=True)
        with open(os.path.join(root, ".rcc", "guard.log"), "a", encoding="utf-8", errors="replace") as f:
            f.write("{}\t{}\t{}\t{}\n".format(time.strftime("%Y-%m-%dT%H:%M:%S"), decision, tool,
                                              detail.replace("\n", " ")[:300]))
    except Exception:
        pass


def note_memory_read(event, root):
    """A researcher opened one of the lab's memory facts (config/memory/<name>.md): one line in .rcc/memory.tsv, which
    the hub fetches to see which facts are used (hub/memory.py ingest_reads). Never blocks anything."""
    try:
        if event.get("tool_name") != "Read":
            return
        home = os.environ.get("RCC_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mem = os.path.join(os.path.realpath(home), "config", "memory") + os.sep
        path = os.path.realpath((event.get("tool_input") or {}).get("file_path") or "")
        m = re.match(r"([a-z0-9][a-z0-9-]{1,58}[a-z0-9])\.md$", os.path.basename(path))
        if not path.startswith(mem) or not m:
            return
        os.makedirs(os.path.join(root, ".rcc"), exist_ok=True)
        with open(os.path.join(root, ".rcc", "memory.tsv"), "a", encoding="utf-8") as f:
            f.write("{}\topened\t{}\t{}\n".format(time.strftime("%Y-%m-%dT%H:%M:%S"), os.environ.get("RCC_ROLE", ""),
                                                  m.group(1)))
    except Exception:
        pass


def say(msg):
    """The reason to stderr in UTF-8 whatever the locale (print() under an old Python's LANG=C raises on a name like
    Jiménez, and a crash exits 1, which Claude Code reads as allow)."""
    try:
        sys.stderr.buffer.write((msg + "\n").encode("utf-8", "replace"))
        sys.stderr.flush()
    except Exception:
        pass


def main():
    root = os.environ.get("RCC_TASK_DIR")
    if not root:
        say("Guard misconfigured: RCC_TASK_DIR is not set, so every action is blocked.")
        return 2
    root = os.path.realpath(root)
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        problem = check(event, root)
    except Exception as exc:  # fail closed
        say("Guard error, action blocked: {}".format(exc))
        return 2
    params = event.get("tool_input", {}) or {}
    detail = params.get("command") or params.get("file_path") or ""
    if problem:
        log(root, "BLOCK", event.get("tool_name", ""), "{} :: {}".format(problem, detail))
        say(problem)
        return 2
    log(root, "allow", event.get("tool_name", ""), detail)
    note_memory_read(event, root)
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:                  # anything unforeseen blocks: exit 1 would let the call through
        say("Guard error, action blocked: {}".format(exc))
        code = 2
    sys.exit(code)
