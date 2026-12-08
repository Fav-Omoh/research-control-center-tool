#!/usr/bin/env python3
"""PreToolUse hook for the lab master (hub/lab/settings.json, passed by hub/labmaster): he never approves,
reruns, accepts, cancels or overrides the standards. Each Bash call is read the way the shell would run it,
and running
    hub/rcc <cluster> approve | rerun | accept | cancel | allow-untested | stop-frozen | keep-frozen
is blocked in any spelling: ./hub/rcc or a full path, a short task id, env prefixes and wrappers (env, nohup,
timeout, ...), bash -c, eval, $(...) and backticks, a script run with bash or source, a heredoc or pipe fed to
a shell, or interpreter code that would run it. Text that only mentions the command (a review, an open item,
a quoted argument, a heredoc written to a file) is fine. new-task is the user's too: blocked in headless runs (he
drafts, the user clicks Create); in the terminal session (RCC_LABMASTER=terminal) Claude Code asks the user first.

Hooks run before permission rules, so this is the fence (exit 2 blocks, and the message goes back to him). It
fails closed: a command it can't read, or hub/rcc whose command could come from a variable or substitution, is
blocked. It never allows anything itself; his permission rules decide the rest. hub/rcc refuses the same
commands when RCC_LABMASTER is set, for anything that gets past this file.

    python3 hub/lab/test_guard.py        # its tests
"""
import json
import os
import re
import sys
import warnings

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RCC = os.path.realpath(os.path.join(HERE, "hub", "rcc"))


def owner():
    """The lab's owner as site.env names them (hub/site_config.py), for the messages; never fails the guard."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("site_config", os.path.join(HERE, "hub", "site_config.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.OWNER
    except Exception:
        return "PI"


OWNER = owner()
FORBIDDEN = ("approve", "rerun", "accept", "cancel", "allow-untested", "stop-frozen", "keep-frozen")
MEMORY_DECISIONS = ("approve", "reject", "remember", "archive", "restore", "delete", "undo", "file", "page-keep",
                    "page-undo", "edit", "purge", "keep")                                                                    # hub/memory.py
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "mksh", "fish", "tcsh", "csh"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}     # a command follows
SKIPS = {"for", "select", "case", "[[", "fi", "done", "esac", "}", "function"}   # their words aren't commands
WRAPPERS = {"command", "builtin", "nohup", "nice", "time", "timeout", "gtimeout", "caffeinate", "stdbuf", "sudo", "doas",
            "chronic", "unbuffer", "arch", "exec", "setsid", "taskset", "ionice", "chrt", "script"}   # run their arguments
TAKES_VALUE = {"nice": {"-n"}, "timeout": {"-k", "-s"}, "gtimeout": {"-k", "-s"}, "caffeinate": {"-t", "-w"},
               "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U"}, "exec": {"-a"}, "arch": {"-e"},
               "stdbuf": {"-i", "-o", "-e"}, "ionice": {"-c", "-n", "-p"}, "chrt": {"-p"}}
POSITIONAL = {"timeout": 1, "gtimeout": 1, "script": 1, "chrt": 1, "taskset": 1}   # a duration, a file, a priority, a mask
RUNNERS = {"xargs", "parallel", "watch", "entr", "flock", "ssh", "open", "launchctl", "at", "batch", "crontab",
           "screen", "tmux"}                                            # run commands they get as arguments
FINDERS = {"find": ("-exec", "-execdir", "-ok", "-okdir"), "fd": ("-x", "-X", "--exec", "--exec-batch")}
INTERPRETER = re.compile(r"^(python[\d.]*|pypy3?|perl|ruby|node|deno|osascript|php|Rscript|lua|tclsh|expect|swift|"
                         r"g?awk|nawk|jshell|julia)$")
CODE_FLAGS = {"-c", "-e", "-E", "--eval", "-p", "--command"}                 # their value is code
VALUE_FLAGS = {"-W", "-X", "-I", "-r", "-M", "-l", "-v", "-F", "-f"}      # their value is not the script
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^]]*\])?\+?=")
RUNS_RCC = re.compile(r"\brcc\b")
SUBCOMMANDS = re.compile(r"\b(approve|rerun|accept|cancel|allow-untested|stop-frozen|keep-frozen|new-task)\b")

NOT_YOURS = ("hub/rcc {} is " + OWNER.replace("{", "").replace("}", "") + "'s: they approve, rerun, accept, cancel and override the standards themselves, on the "
             "desk. Put the exact command in your review or card for them instead.")
NEW_TASK = ("Creating tasks is " + OWNER + "'s: leave the draft in hub/drafts/ and end with the exact "
            "`hub/rcc <cluster> new-task <draft>` command; they click Create.")
UNCLEAR = "spell out hub/rcc's cluster and command plainly (no variables, globs or substitutions), so the guard can check them."
UNCLEAR_NAME = "the command's name comes from a variable or substitution, which the guard can't check; spell the command out."
INDIRECT = "run hub/rcc directly, not through {}."
PIPED = "commands piped into {} can't be checked; run them directly."
CODE = "code that runs hub/rcc approve, rerun, accept, cancel, allow-untested, stop-frozen, keep-frozen or new-task isn't allowed in your runs."
MARKER = "RCC_LABMASTER marks your runs for hub/rcc; leave it alone."
ENV_RESET = "env -i or -u and exec -c drop the environment hub/rcc checks; they aren't allowed in your runs."
DIARY = ("hub/lab/.agent-state.md, the old diary, has stopped: \"Your last few runs\" at the end of your prompt says what "
         "your recent runs did, and this run's state file is named under This run there.")
TALK = "Talk/ holds " + OWNER + "'s own talks, which no agent reads (2026-12-03)."
TALK_PATH = re.compile(r"(?:^|[\s'\"=/])(?:\./)?Talk(?:/|(?=[\s'\";|&)]|$))")   # Talk as a path, in any spelling


class Block(Exception):
    pass


class Ask(Exception):
    pass


# ---------- reading a command line the way the shell does ----------

class Word:
    """One word after quote removal. dyn: some of it comes from an expansion ($var, $(...), a glob); split: an
    unquoted expansion or glob, which can turn into several words."""
    def __init__(self):
        self.parts, self.dyn, self.split, self.quoted = [], False, False, False

    @property
    def text(self):
        return "".join(self.parts)


class Parser:
    """Splits a command line into simple commands: words, the heredoc or here-string it reads, whether a pipe
    feeds it. Commands inside $(...), backticks, <(...), subshells and unquoted heredocs are collected too."""
    def __init__(self, src, depth=0):
        if depth > 8:
            raise ValueError("nested too deeply")
        self.src, self.i, self.n, self.depth, self.cmds = src, 0, len(src), depth, []

    def peek(self, k=0):
        return self.src[self.i + k] if self.i + k < self.n else ""

    def parse(self):
        self.parse_list(None)
        return self.cmds

    def parse_list(self, stop):
        """Commands until the end, or until the `)` that closes this $(, (, <( or >(."""
        cmd, pending, nest, cases = self.new(False), [], 0, 0
        while self.i < self.n:
            c = self.peek()
            if c in " \t":
                self.i += 1
            elif c == "\\" and self.peek(1) == "\n":
                self.i += 2
            elif c == "#" and (self.i == 0 or self.src[self.i - 1] in " \t\n;&|()"):
                while self.i < self.n and self.peek() != "\n":
                    self.i += 1
            elif c == "\n":
                self.i += 1
                cmd = self.end(cmd, False)
                for h in pending:
                    self.heredoc(*h)
                pending = []
            elif self.src.startswith(("<(", ">("), self.i):
                self.i += 2
                self.parse_list(")")
                w = Word()
                w.dyn = True
                cmd["words"].append(w)
            elif re.match(r"\d*(<<<|<<-|<<|<>|<&|>&|>>|>\||&>>|&>|<|>)", self.src[self.i:]) and not \
                    re.match(r"\d+[^\d<>&]", self.src[self.i:]):
                op = re.match(r"\d*(<<<|<<-|<<|<>|<&|>&|>>|>\||&>>|&>|<|>)", self.src[self.i:])
                self.i += op.end()
                while self.peek() in (" ", "\t"):
                    self.i += 1
                target = self.word()
                if op.group(1) in ("<<", "<<-"):
                    pending.append((target.text, op.group(1) == "<<-", target.quoted, cmd))
                elif op.group(1) == "<<<":
                    cmd["stdin"] = (cmd["stdin"] or "") + target.text
            elif self.src.startswith(("&&", "||", ";;", ";&", "|&"), self.i):
                piped = self.src.startswith("|&", self.i)
                self.i += 2
                cmd = self.end(cmd, piped)
            elif c in ";&|":
                self.i += 1
                cmd = self.end(cmd, c == "|")
            elif c == "(":
                self.i += 1
                cmd = self.end(cmd, False)
                nest += 1
            elif c == ")":
                self.i += 1
                cmd = self.end(cmd, False)
                if nest:
                    nest -= 1
                elif cases:
                    pass                                    # a case pattern's `)`
                elif stop == ")":
                    return
                else:
                    raise ValueError("unmatched )")
            else:
                w = self.word()
                if not cmd["words"] and w.text == "case" and not w.quoted:
                    cases += 1
                elif w.text == "esac" and not w.quoted and cases:
                    cases -= 1
                cmd["words"].append(w)
        if stop:
            raise ValueError("unclosed (")
        self.end(cmd, False)

    def new(self, piped):
        return {"words": [], "stdin": None, "piped": piped}

    def end(self, cmd, piped):
        if cmd["words"] or cmd["stdin"] is not None:
            self.cmds.append(cmd)
        return self.new(piped)

    def heredoc(self, delim, strip, quoted, cmd):
        """A heredoc's body (after the newline that ends its command line): fed to the command's stdin. An unquoted
        delimiter means $(...) and backticks in it run."""
        lines, end = [], self.n
        while self.i < self.n:
            j = self.src.find("\n", self.i)
            j = self.n if j < 0 else j
            line = self.src[self.i:j]
            self.i = min(j + 1, self.n)
            if (line.lstrip("\t") if strip else line) == delim:
                end = j
                break
            lines.append(line)
        body = "\n".join(lines)
        cmd["stdin"] = (cmd["stdin"] or "") + body
        if not quoted:
            self.expansions(body)
        return end

    def expansions(self, text):
        """The commands $(...) and backticks run inside text the shell expands (an unquoted heredoc)."""
        k = 0
        while k < len(text):
            if text[k] == "\\":
                k += 2
            elif text.startswith("$(", k) or text[k] == "`" or text.startswith("${", k):
                sub = Parser(text, self.depth + 1)
                sub.i = k
                sub.expansion(Word(), quoted=True)          # quotes in a heredoc body are plain text
                self.cmds += sub.cmds
                k = max(sub.i, k + 1)
            else:
                k += 1

    def word(self):
        w = Word()
        while self.i < self.n:
            c = self.peek()
            if c in " \t\n;&|()<>":
                break
            if c == "\\":
                if self.peek(1) != "\n":
                    w.parts.append(self.peek(1))
                    w.quoted = True
                self.i += 2
            elif c == "'":
                j = self.src.find("'", self.i + 1)
                if j < 0:
                    raise ValueError("unclosed '")
                w.parts.append(self.src[self.i + 1:j])
                w.quoted, self.i = True, j + 1
            elif c == '"' or self.src.startswith('$"', self.i):
                self.i += 1 if c == '"' else 2
                self.dquote(w)
                w.quoted = True
            elif self.src.startswith("$'", self.i):
                w.parts.append(self.ansi_c())
                w.quoted = True
            elif c == "$" or c == "`":
                self.expansion(w, quoted=False)
            else:
                rest = self.src[self.i:]
                if c in "*?" or (c == "[" and re.match(r"\[[^\s;&|()<>]*\]", rest)) or \
                        (c == "{" and re.match(r"\{[^{}\s]*(,|\.\.)[^{}\s]*\}", rest)):
                    w.dyn = w.split = True                 # a glob or brace expansion: the shell picks the words
                if c == "~" and not w.parts:
                    c = os.path.expanduser("~")
                w.parts.append(c)
                self.i += 1
        return w

    def dquote(self, w):
        while self.i < self.n:
            c = self.peek()
            if c == '"':
                self.i += 1
                return
            if c == "\\" and self.peek(1) in ('"', "\\", "$", "`", "\n"):
                if self.peek(1) != "\n":
                    w.parts.append(self.peek(1))
                self.i += 2
            elif c in "$`":
                self.expansion(w, quoted=True)
            else:
                w.parts.append(c)
                self.i += 1
        raise ValueError('unclosed "')

    def expansion(self, w, quoted):
        """$(...), $((...)), ${...}, $name or `...`: its commands are collected; the word's value is unknown."""
        start = self.i
        if self.src.startswith("$(", self.i):
            self.i += 2
            self.parse_list(")")
        elif self.peek() == "`":
            j, body = self.i + 1, []
            while j < self.n and self.src[j] != "`":
                if self.src[j] == "\\" and j + 1 < self.n and self.src[j + 1] in "\\`$":
                    j += 1
                body.append(self.src[j])
                j += 1
            if j >= self.n:
                raise ValueError("unclosed `")
            self.cmds += Parser("".join(body), self.depth + 1).parse()
            self.i = j + 1
        elif self.src.startswith("${", self.i):
            self.i += 2
            depth = 1
            while self.i < self.n and depth:
                c = self.peek()
                if c == "\\":
                    self.i += 2
                elif c == "'" and not quoted:
                    j = self.src.find("'", self.i + 1)
                    self.i = self.n if j < 0 else j + 1
                elif self.src.startswith("$(", self.i) or c == "`" or self.src.startswith("${", self.i):
                    self.expansion(Word(), quoted)
                elif c == "}":
                    depth -= 1
                    self.i += 1
                else:
                    self.i += 1
            if depth:
                raise ValueError("unclosed ${")
        else:
            m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-])", self.src[self.i:])
            if not m:                                       # a lone $ is just a character
                w.parts.append("$")
                self.i += 1
                return
            self.i += m.end()
        w.dyn = True
        w.split = w.split or not quoted
        w.parts.append(self.src[start:self.i])

    def ansi_c(self):
        """$'...' with its escapes decoded ($'\\x68ub/rcc' is hub/rcc)."""
        j, raw = self.i + 2, []
        while j < self.n and self.src[j] != "'":
            if self.src[j] == "\\" and j + 1 < self.n:
                raw.append(self.src[j:j + 2])
                j += 2
            else:
                raw.append(self.src[j])
                j += 1
        if j >= self.n:
            raise ValueError("unclosed $'")
        self.i = j + 1
        text = "".join(raw)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")             # bash escapes Python doesn't know (\cX, \E) stay as written
                return text.encode("latin-1", "backslashreplace").decode("unicode_escape")
        except (UnicodeError, ValueError):
            raise ValueError("unreadable $'...'")


# ---------- what the commands would run ----------

def is_rcc(text, cwd):
    if not text:
        return False
    if os.path.basename(text.rstrip("/")) == "rcc":
        return True
    return "/" in text and os.path.realpath(os.path.join(cwd, os.path.expanduser(text))) == RCC


def read_script(text, cwd):
    """A script's text (bash x.sh, source x, python3 x.py), or None if there's no such file."""
    path = os.path.join(cwd, os.path.expanduser(text))
    if not os.path.isfile(path):
        return None
    with open(path, errors="replace") as f:
        return f.read(2 * 1024 * 1024)


def check_text(text, cwd, depth):
    for cmd in Parser(text, depth).parse():
        check_command(cmd["words"], cmd["stdin"], cmd["piped"], cwd, depth)


def runs_something(text):
    """An argument of xargs, find -exec and the like that could make them run hub/rcc: rcc itself, a shell, an
    interpreter or a wrapper (their input or found files can supply the rest), or one of the commands."""
    name = os.path.basename(text)
    return bool(RUNS_RCC.search(text)) or name in SHELLS or name in WRAPPERS or name in ("env", "eval", "source", ".") \
        or bool(INTERPRETER.match(name)) or text in FORBIDDEN or text == "new-task"


def check_code(text):
    if text and RUNS_RCC.search(text) and SUBCOMMANDS.search(text):
        raise Block(CODE)


def check_rcc(args):
    """hub/rcc's arguments: <cluster> <command> ..."""
    if len(args) < 2:
        if args and args[0].split:
            raise Block(UNCLEAR)
        return
    cluster, sub = args[0], args[1]
    if sub.dyn or cluster.split:
        raise Block(UNCLEAR)
    if cluster.text == "lab":
        if sub.text == "project" and len(args) > 2 and (args[2].dyn or args[2].text == "code"):
            raise Block("a project's code is " + OWNER + "'s to change (in its project room); suggest one with "
                        "hub/rcc lab project new <slug> \"<title>\" \"<goal>\" --code <CODE>.")
        if sub.text == "memory" and len(args) > 2 and (args[2].dyn or args[2].text in MEMORY_DECISIONS):
            raise Block("the lab's memory changes only when " + OWNER + " approves a card in the Memory window; you suggest "
                        "(hub/rcc lab memory suggest) and propose page changes (draft-page, propose-page).")
        return
    if sub.text in FORBIDDEN:
        raise Block(NOT_YOURS.format(sub.text))
    if sub.text == "new-task":
        if os.environ.get("RCC_LABMASTER") == "terminal":
            raise Ask("Creating a task (hub/rcc {} new-task {}): allow it only if {} asked for it.".format(
                cluster.text, " ".join(a.text for a in args[2:]), OWNER))
        raise Block(NEW_TASK)


def check_command(words, stdin, piped, cwd, depth):
    """One simple command: what it runs, and whether that is hub/rcc with a command that isn't his."""
    words = list(words)
    while words and not words[0].quoted and ASSIGN.match(words[0].text):
        if words[0].text.startswith("RCC_LABMASTER"):
            raise Block(MARKER)
        words.pop(0)
    if not words:
        return
    first, args = words[0], words[1:]
    name = os.path.basename(first.text)
    if first.text in KEYWORDS and not first.quoted:
        return check_command(args, stdin, piped, cwd, depth)
    if first.text in SKIPS and not first.quoted:
        return                                              # (a $(...) in them was collected on its own)
    if first.dyn:
        raise Block(UNCLEAR_NAME)
    if is_rcc(first.text, cwd):
        return check_rcc(args)
    if name == "env":
        return check_env(args, stdin, piped, cwd, depth)
    if name in WRAPPERS:
        if name == "exec" and any(re.match(r"^-[a-z]*c", a.text) for a in args[:2]):
            raise Block(ENV_RESET)
        k, values, positional = 0, TAKES_VALUE.get(name, set()), POSITIONAL.get(name, 0)
        while k < len(args):
            a = args[k].text
            if a == "--":
                k += 1
                break
            if a.startswith("-") and len(a) > 1:
                k += 2 if a in values else 1
            elif positional:
                positional -= 1
                k += 1
            else:
                break
        return check_command(args[k:], stdin, piped, cwd, depth)
    if name in SHELLS:
        return check_shell(name, args, stdin, piped, cwd, depth)
    if name in ("source", "."):
        if not args:
            return
        if args[0].dyn:
            raise Block(UNCLEAR)
        if is_rcc(args[0].text, cwd):
            return check_rcc(args[1:])
        text = read_script(args[0].text, cwd)
        return check_text(text, cwd, depth + 1) if text else None
    if name == "eval":
        if any(a.dyn for a in args):
            raise Block(UNCLEAR)
        return check_text(" ".join(a.text for a in args), cwd, depth + 1)
    if name == "alias":
        for a in args:
            if "=" in a.text:
                check_text(a.text.split("=", 1)[1], cwd, depth + 1)
        return
    if name in RUNNERS or name in FINDERS:
        execs = [k for k, a in enumerate(args) if a.text in FINDERS.get(name, ())]
        if name in FINDERS and not execs:
            return
        if any(runs_something(a.text) for a in args[execs[0] if execs else 0:]):
            raise Block(INDIRECT.format(name + (" " + args[execs[0]].text if execs else "")))
        return
    if INTERPRETER.match(name):
        return check_interpreter(name, args, stdin, piped, cwd)


def check_env(args, stdin, piped, cwd, depth):
    """env [options] [NAME=value ...] command: -i and -u (dropping RCC_LABMASTER) are blocked; -S splits a string."""
    k = 0
    while k < len(args):
        a = args[k].text
        if a == "-" or re.match(r"^-[a-zA-Z0-9]*[iu]", a) or a.startswith(("--ignore-environment", "--unset")):
            raise Block(ENV_RESET)
        if a in ("-S", "--split-string") or a.startswith(("-S", "--split-string=")):
            first = [] if a in ("-S", "--split-string") else [a.split("=", 1)[1] if a.startswith("--") else a[2:]]
            return check_text(" ".join(first + [x.text for x in args[k + 1:]]), cwd, depth + 1)
        if a in ("-C", "--chdir", "-P"):
            k += 2
        elif a.startswith("-"):
            k += 1
        elif ASSIGN.match(a):
            if a.startswith("RCC_LABMASTER"):
                raise Block(MARKER)
            k += 1
        else:
            break
    return check_command(args[k:], stdin, piped, cwd, depth)


def check_shell(name, args, stdin, piped, cwd, depth):
    """bash -c "<code>", bash <script> (hub/rcc itself, or a file the guard reads), or commands from stdin."""
    k, short = 0, ""
    while k < len(args):
        a = args[k].text
        if a in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file") or re.match(r"^[-+][a-zA-Z]*[oO]$", a):
            short += a[1:] if not a.startswith("--") else ""
            k += 2
        elif a in ("--", "-"):
            k += 1
            break
        elif a.startswith("--"):
            k += 1
        elif a.startswith(("-", "+")) and len(a) > 1:
            short += a[1:]
            if "c" in a[1:]:
                if k + 1 >= len(args):
                    return
                if args[k + 1].dyn:
                    raise Block(UNCLEAR)
                return check_text(args[k + 1].text, cwd, depth + 1)
            k += 1
        else:
            break
    if k < len(args):                                       # a script, with its arguments
        script = args[k]
        if script.dyn:
            raise Block(UNCLEAR)
        if is_rcc(script.text, cwd):
            return check_rcc(args[k + 1:])
        if "n" in short:                                    # bash -n: a syntax check, nothing runs
            return
        text = read_script(script.text, cwd)
        return check_text(text, cwd, depth + 1) if text else None
    if stdin is not None:                                   # bash <<EOF ... EOF
        return check_text(stdin, cwd, depth + 1)
    if piped:
        raise Block(PIPED.format(name))


def check_interpreter(name, args, stdin, piped, cwd):
    """python3 -c, perl -e, osascript -e, awk '<program>', a script file, or code on stdin: none of it may run hub/rcc
    with a command that isn't his (judged from the text: it names rcc and the command)."""
    if name.startswith("python") and args[:1] and args[0].text == "-m":
        return                                              # a module (python3 -m json.tool)
    check_code(" ".join(a.text for a in args))
    awk = name in ("awk", "gawk", "nawk")
    code = any(a.text in CODE_FLAGS for a in args) and not awk
    script, k = None, 0
    while k < len(args):
        a = args[k].text
        if a in CODE_FLAGS and not awk or a in VALUE_FLAGS:
            if a == "-f" and awk and k + 1 < len(args):
                script = args[k + 1].text
            k += 2
        elif a.startswith("-") and a != "-":
            k += 1
        else:
            if not awk and not code and a != "-":
                script = a
            break
    if awk and not script:
        return                                              # the program is an argument, checked above
    if script:
        return check_code(read_script(script, cwd))
    if not code:                                            # the code comes from stdin
        if stdin is not None:
            check_code(stdin)
        elif piped:
            raise Block(PIPED.format(name))


def check_bash(command, cwd):
    if "RCC_LABMASTER" in command:
        raise Block(MARKER)
    if ".agent-state.md" in command:
        raise Block(DIARY)
    if TALK_PATH.search(command):
        raise Block(TALK)
    try:
        check_text(command, cwd, 0)
    except ValueError as exc:
        raise Block("the guard couldn't read this command ({}); write it more simply.".format(exc))


def main():
    try:
        call = json.load(sys.stdin)
        if call.get("tool_name") == "Bash":
            check_bash(str((call.get("tool_input") or {}).get("command") or ""), call.get("cwd") or HERE)
    except Ask as exc:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": str(exc)}}))
        sys.exit(0)
    except Block as exc:
        sys.stderr.write("BLOCKED: {}\n".format(exc))
        sys.exit(2)
    except Exception as exc:                                # fail closed
        sys.stderr.write("BLOCKED: the guard failed on this call ({}: {}).\n".format(type(exc).__name__, exc))
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
