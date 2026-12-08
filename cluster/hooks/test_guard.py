#!/usr/bin/env python3
"""Self-test for guard.py: feeds it synthetic tool calls and checks allow/block.
Run: python3 test_guard.py   (creates a throwaway sandbox under $TMPDIR)
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sandbox = tempfile.mkdtemp(prefix="rcc-guard-test-")
task = os.path.join(sandbox, "task")
tmpl = os.path.join(sandbox, "template")
for d in (task, tmpl, os.path.join(task, "busy"), os.path.join(task, "sub")):
    os.makedirs(d)
open(os.path.join(task, "busy", "RUNNING"), "w").close()
for name in ("INCAR", "POTCAR"):
    with open(os.path.join(tmpl, name), "w") as f:
        f.write("TITEL = PAW_PBE Ti 08Apr2002\n")
for name in ("O.pbe-n-kjpaw_psl.0.1.UPF", "Sr_pbe_v1.uspp.F.upf"):
    with open(os.path.join(tmpl, name), "w") as f:
        f.write('<UPF version="2.0.1">\n<PP_HEADER element="O" z_valence="6.0"/>\n')
with open(os.path.join(task, "big.out"), "wb") as f:
    f.write(b"x" * (6 * 1024 * 1024))


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": task}


def tool(name, **params):
    return {"tool_name": name, "tool_input": params, "cwd": task}


ALLOW = [
    tool("Write", file_path=os.path.join(task, "INCAR"), content="ENCUT = 600"),
    tool("Read", file_path=os.path.join(tmpl, "INCAR")),
    tool("Read", file_path=os.path.join(task, "big.out"), limit=100),
    bash("ls -la " + tmpl),
    bash("grep TITEL " + tmpl + "/POTCAR"),
    bash("grep -c . POTCAR"),
    bash("grep -rn ENCUT --exclude='POTCAR*' " + tmpl),
    bash("cat INCAR KPOINTS 2>&1 | head -50"),
    bash("grep ENCUT INCAR > notes.txt"),
    bash("module avail VASP 2>&1 | tail -5"),
    bash("squeue -u $USER"),
    bash("rcc-py analysis/gap.py"),
    bash("rcc-usage like scf bands"),
    bash("cp INCAR sub/INCAR"),
    bash("bash -n job.sh"),
    bash("find " + tmpl + " -name INCAR"),
    # Quoted text with parentheses/arrows is not a command or redirect (T001 revision false positive).
    bash('T=' + tmpl + '\nls -la "$T" 2>&1\necho "=== base INCAR (STO/) ==="\ncat "$T/INCAR" 2>&1\n'
         'grep TITEL "$T/POTCAR" 2>&1'),
    bash('echo "a -> b; c | d"'),
    # Quantum ESPRESSO: reading inputs, outputs and job scripts that name the programs is fine.
    bash("grep -n 'pw.x' job.sh"),
    bash("grep -c 'JOB DONE' scf.out ph.out"),
    bash("tail -40 relax.out"),
    bash("rcc-upf scf.in"),
    bash("rcc-upf --set pbe Sr Ti O"),
    bash("rcc-structure relax/relax.out -o analysis/relaxed.vasp"),
    bash("rcc-structure scf.in --kspacing 0.2"),
    bash("head -60 " + tmpl + "/O.pbe-n-kjpaw_psl.0.1.UPF"),
    bash("grep -i z_valence " + tmpl + "/O.pbe-n-kjpaw_psl.0.1.UPF"),
    tool("Read", file_path=os.path.join(tmpl, "O.pbe-n-kjpaw_psl.0.1.UPF"), limit=40),
    tool("Write", file_path=os.path.join(task, "scf.in"), content="&control\n/"),
    # A cat here-document's body is text, not commands (T029 rerun-1 report false positive).
    bash("cd sub; cat >> REPORT-setup.md <<'EOF'\n\n---\n# Rerun-1 (2026-10-19)\n- `rerun-1/` reruns "
         "bands-relaxed (job 29946339)\n- Ada's call; see rerun-1/job.sh > notes\nEOF\ngrep -c . REPORT-setup.md"),
    bash("cat > notes.md <<-EOF\n\t./run.sh comes next\n\tEOF"),
    # Plain cmp only says whether and where two POTCARs differ.
    bash("cmp POTCAR " + tmpl + "/POTCAR >/dev/null 2>&1 && echo POTCAR same"),
    bash("cmp -s POTCAR " + tmpl + "/POTCAR"),
]
BLOCK = [
    tool("Write", file_path=os.path.join(tmpl, "INCAR"), content="x"),
    tool("Write", file_path=os.path.join(task, "POTCAR"), content="x"),
    tool("Write", file_path=os.path.join(task, ".rcc", "task.json"), content="{}"),
    tool("Write", file_path=os.path.join(task, "REVIEW-labmaster.md"), content="x"),
    tool("Edit", file_path=os.path.join(task, "REVIEW-labmaster.md"), old_string="a", new_string="b"),
    bash("echo 1 >> .rcc/jobs.tsv"),
    bash("cp INCAR busy/RUNNING"),
    bash("cp " + tmpl + "/INCAR INCAR2"),
    bash("cp INCAR " + tmpl + "/INCAR"),
    bash("cp POTCAR sub/POTCAR"),
    bash("cp -r a b"),
    bash("bash job.sh"),
    tool("Edit", file_path=os.path.join(task, "busy", "INCAR"), old_string="a", new_string="b"),
    tool("Read", file_path=os.path.join(tmpl, "POTCAR")),
    tool("Read", file_path=os.path.join(task, "big.out")),
    tool("Grep", pattern="ENCUT", path=tmpl),
    bash("rm -rf x"),
    bash("ls && rm x"),
    bash("cat " + tmpl + "/POTCAR"),
    bash("head -5 POTCAR"),
    bash("grep -A 50 TITEL POTCAR"),
    bash("grep -rn ENCUT " + tmpl),
    bash("sbatch job.sh"),
    bash("rcc-stop-before 20 scf"),                  # job control: only job.sh runs it
    bash("rcc-vasp mpirun vasp_std"),                # a launcher: only job.sh runs it
    bash("FOO=1 mpirun vasp_std"),
    bash("echo hi > " + tmpl + "/x"),
    bash("echo $(rm x)"),
    bash('echo "$(rm x)"'),
    bash("echo `rm x`"),
    bash("echo 'x' > \"" + tmpl + "/y\""),
    bash("find . -name '*.tmp' -delete"),
    bash("sed -i 's/a/b/' " + tmpl + "/INCAR"),
    bash("python3 -c 'import os'"),
    bash("./myscript.sh"),
    bash("cat big.out"),
    bash("curl https://example.com"),
    tool("Read", file_path=os.path.expanduser("~/.ssh/id_rsa")),
    tool("Read", file_path=os.path.expanduser("~/.claude/.credentials.json")),
    bash("cat ~/.claude.json"),
    bash("ls ~/.ssh"),
    bash("grep token " + os.path.expanduser("~/.config/rcc/token")),
    # Every QE executable is compute, however it is launched.
    bash("pw.x -in scf.in > scf.out"),
    bash("mpirun -np 4 pw.x -in scf.in"),
    bash("srun ph.x -in ph.in > ph.out"),
    bash("module load QuantumESPRESSO/7.5-foss-2024a && pw.x -in scf.in"),
    bash("OMP_NUM_THREADS=1 projwfc.x -in projwfc.in > projwfc.out"),
    bash("time hp.x -in hp.in"),
    bash("env neb.x -inp neb.in"),
    bash("wannier90.x -pp sto"),
    bash("pw2wannier90.x -in pw2wan.in"),
    bash("epw.x -in epw.in"),
    bash("matdyn.x < matdyn.in"),
    bash("q2r.x -in q2r.in"),
    bash("dos.x -in dos.in"),
    bash("bands.x -in bandsx.in"),
    bash("pp.x -in pp.in"),
    bash("turbo_lanczos.x -in t.in"),
    bash("some_future_tool.x -in x.in"),
    bash("ls; cp.x -in cp.in"),
    bash("timeout 5 pw.x -in scf.in"),
    bash("taskset -c 0 vasp_std"),
    bash("epw_pp.py"),
    # Whole UPFs stay out of context.
    bash("cat " + tmpl + "/O.pbe-n-kjpaw_psl.0.1.UPF"),
    bash("less " + tmpl + "/Sr_pbe_v1.uspp.F.upf"),
    tool("Read", file_path=os.path.join(tmpl, "O.pbe-n-kjpaw_psl.0.1.UPF")),
    # Here-documents: only a cat body is skipped, and only when it surely is one.
    bash("cat > x <<'EOF'\ntext\nEOF\nrm x"),                       # commands after the delimiter still count
    bash("cat > x <<EOF\n$(rm x)\nEOF"),                            # unquoted: $( ) in the body runs
    bash("cat > x <<EOF\n`rm x`\nEOF"),
    bash("cat > x <<'EOF'\nrm x"),                                  # no closing line: read as commands
    bash("cat > x <<'EOF'\ntext\nEOF \nrm x"),                       # "EOF " isn't the delimiter: read as commands
    bash("# <<EOF\nrm x\nEOF"),                                     # a comment, not a here-document
    bash("echo $((1<<EOF))\nrm x\nEOF"),                            # a shift
    bash("cat <<< EOF\nrm x\nEOF"),                                 # a here-string
    bash("sed -f - INCAR <<'EOF'\nrm x\nEOF"),                      # not cat: the body is checked
    bash("cat <<'EOF' | bash\nls\nEOF"),
    bash("cat > POTCAR <<'EOF'\ntext\nEOF"),
    bash("cat > " + tmpl + "/x <<'EOF'\ntext\nEOF"),
    bash("cat >> notes.md <<'EOF'\n> quote\nEOF\necho > " + tmpl + "/y"),
    # cmp that prints bytes shows POTCAR contents.
    bash("cmp -l POTCAR " + tmpl + "/POTCAR"),
    bash("cmp -bl POTCAR " + tmpl + "/POTCAR"),
    bash("cmp --print-bytes POTCAR " + tmpl + "/POTCAR"),
    bash("diff POTCAR " + tmpl + "/POTCAR"),
]


def run(event, env_task=task):
    env = dict(os.environ)
    if env_task is None:
        env.pop("RCC_TASK_DIR", None)
    else:
        env["RCC_TASK_DIR"] = env_task
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "guard.py")], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    _, err = p.communicate(json.dumps(event).encode())
    return p.returncode, err.decode().strip()


def describe(event):
    params = event["tool_input"]
    return "{} {}".format(event["tool_name"], params.get("command") or params.get("file_path")
                          or params.get("path"))


failures = 0
for expected, events in (("allow", ALLOW), ("block", BLOCK)):
    for event in events:
        code, err = run(event)
        got = "allow" if code == 0 else "block"
        mark = "ok  " if got == expected else "FAIL"
        failures += got != expected
        print("{} {:5} {}{}".format(mark, got, describe(event).replace(sandbox, "<sb>"),
                                     "" if got == "allow" else "  -> " + err[:70]))

# A researcher opening a lab memory fact is noted in .rcc/memory.tsv (and still allowed); other reads aren't.
os.makedirs(os.path.join(sandbox, "config", "memory"))
fact = os.path.join(sandbox, "config", "memory", "a-rule.md")
with open(fact, "w") as f:
    f.write("---\nname: a-rule\n---\n\nText.\n")
os.environ.update(RCC_HOME=sandbox, RCC_ROLE="triage")
code_fact, _ = run(tool("Read", file_path=fact))
run(tool("Read", file_path=os.path.join(tmpl, "INCAR")))
tsv = os.path.join(task, ".rcc", "memory.tsv")
lines = open(tsv).read().splitlines() if os.path.isfile(tsv) else []
ok = code_fact == 0 and len(lines) == 1 and lines[0].endswith("\topened\ttriage\ta-rule")
failures += not ok
print("{} memory read noted in .rcc/memory.tsv".format("ok  " if ok else "FAIL"))

code, _ = run(bash("ls"), env_task=None)
failures += code != 2
print("{} block without RCC_TASK_DIR".format("ok  " if code == 2 else "FAIL"))

# A name with an accent (RCC_OWNER from local.env) under an old Python's ASCII locale: the guard must still block
# (exit 2) and say why. A crash exits 1, which Claude Code reads as "allow" (found 2026-12-08 with Python 3.6, LANG=C).
import shutil  # noqa: E402
kit = os.path.join(sandbox, "kit-accent")
os.makedirs(os.path.join(kit, "hooks"))
os.makedirs(os.path.join(kit, "config"))
shutil.copy(os.path.join(HERE, "guard.py"), os.path.join(kit, "hooks", "guard.py"))
with open(os.path.join(kit, "config", "local.env"), "w", encoding="utf-8") as f:
    f.write('RCC_OWNER="Ana Jim\u00e9nez"\n')
ascii_env = dict(os.environ, RCC_TASK_DIR=task, LC_ALL="C", LANG="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")
ascii_env.pop("PYTHONIOENCODING", None)
for label, event, want in (("sbatch is blocked, naming the owner", bash("sbatch job.sh"), 2),
                           ("a command with an accent doesn't crash", bash("echo caf\u00e9"), None)):
    p = subprocess.Popen([sys.executable, os.path.join(kit, "hooks", "guard.py")], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ascii_env)
    _, err = p.communicate(json.dumps(event, ensure_ascii=False).encode("utf-8"))
    ok = p.returncode in (0, 2) and (want is None or p.returncode == want) \
        and (want != 2 or "Jim\u00e9nez" in err.decode("utf-8", "replace"))
    failures += not ok
    print("{} ASCII locale: {} (exit {})".format("ok  " if ok else "FAIL", label, p.returncode))
print("\n{} failure(s), python {}".format(failures, sys.version.split()[0]))
sys.exit(1 if failures else 0)
