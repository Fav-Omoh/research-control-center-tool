---
name: rcc-setup
description: Walk someone through setting up the Research Control Center (this repository) on their Mac and clusters and tailoring it to their own research - their name, clusters, programs and field. Use whenever someone has cloned this repo and wants to install, configure or try it; asks how to get the office, the hub, the agents or the cluster kit running; wants to add, change or drop a cluster; or asks whether and how the tool fits their kind of work (any simulation or analysis program on Slurm, DFT with VASP or Quantum ESPRESSO, no cluster yet). Not for planning, running or reviewing calculations in a lab that already works.
---

# Setting up the Research Control Center

You're helping someone make this tool theirs. It is a Mac app that shows a lab as a 3D office, a local hub, and AI
agents: on the Mac the lab master (plans and reviews), Fock (thinking partner) and Hartree (literature); on each Slurm
cluster a plain-Python station and Sonnet researchers that prepare, check and analyze jobs. Nothing that spends
compute runs until the user clicks Approve. Its author, an ab initio theorist, built it as a DFT lab; it now runs any
program (task code `script`), with VASP and Quantum ESPRESSO as a built-in DFT pack.

Read `README.md` before you start. `ARCHITECTURE.md` is the full map (open the section a step needs) and
`BOUNDARIES.md` says what agents may do alone. The code is the truth: when this skill and the code disagree, follow
the code and tell the person.

## How to work with them

- **Interview first, a few questions at a time.** People arrive with different goals and different comfort with
  terminals. Asking everything at once is tiring; asking nothing builds the wrong lab.
- **You edit; they do what needs their identity.** Logging in to a cluster (two-factor), signing Claude Code in on a
  cluster, and anything that asks for a password are theirs, in their own Terminal window. Never ask for a password
  or a token.
- **Ask before anything that spends or changes something outside this folder:** a Slurm job (even a 5-minute
  check), writing to a cluster (`hub/deploy.sh`), installing software, editing `~/.ssh/config`, writing to
  /Applications. Read-only commands on a cluster (`sinfo`, `module avail`, `sacctmgr show assoc`) are fine once
  they're logged in; say what you're running and why.
- **Keep it supervised.** The tool's central promise is that agents propose and a person approves every step that
  spends compute or changes results. If they ask to skip approvals or let agents submit on their own, explain what
  the gates protect (their allocation, their results, their license files) and leave them in place; loosening
  `BOUNDARIES.md` is their decision to make deliberately, not a setup step.
- **Their details stay on their Mac.** Names, usernames, group and allocation names and paths go in `site.env` and
  `cluster/config/clusters/<id>.*`, which `hub/tool_backup.py` never publishes (only the `cluster.example.*` templates
  leave that folder). Their account strings go in `RCC_PRIVATE` too, so a later publish refuses any file holding one.
- **Say what each step is for in a sentence before doing it.** Many researchers haven't met SSH multiplexing or
  Slurm accounting, and a step they understand is a step they can fix later.
- **Check each step before the next** (each step says how). A mistake here shows up weeks later as a puzzling
  desk card.

## 1. Learn what they want

Ask, and keep the answers for the later steps:

1. **Who the agents work for:** the name to be called, pronouns, one line about their research (field, systems,
   methods), and an email for Hartree's literature searches to identify the lab with. These become `RCC_OWNER`,
   `RCC_OWNER_PRONOUNS`, `RCC_OWNER_ABOUT` and `RCC_MAILTO`.
2. **What they compute:** which programs and versions, what kinds of jobs, roughly how large, and how they tell a run
   succeeded (an exit status, a line in the log, an output file).
3. **Where:** which clusters; whether they use Slurm; whether they can already `ssh` in, and with what two-factor;
   their account or allocation names; where their project and scratch space are. For VASP, where their licensed
   POTCARs are, on the cluster and on this Mac.
4. **What they want from it:** the whole lab (agents prepare and check jobs on clusters), or a part to start with
   (the office, Fock as a thinking partner, Hartree for literature).

Then pick a path, and tell them which and why:

- **A. Any program on Slurm** (molecular dynamics, CFD, climate, bioinformatics, machine learning, their own code).
  Tasks use code `script`: the station counts a job finished when Slurm says COMPLETED and its job.sh wrote a `done`
  marker last; the researchers and the lab master judge the result. Steps 2 to 9.
- **B. DFT with VASP or Quantum ESPRESSO on Slurm.** The DFT pack fits as it is (codes `vasp` and `qe`). Steps 2 to 9,
  including 5c.
- **C. Deeper support for their own code** (a check that reads its outputs, clean stops before the time limit, sizing
  from past runs). Do A first and run real tasks; then `references/adapting.md` maps the changes. It's careful work,
  done one piece at a time with tests, so set it up as a later project, not part of setup.
- **D. No cluster yet, or just looking.** Steps 2, 3, 7 and 8 (see "Trying it without a cluster" in step 7). The
  cluster steps can come later.

## 2. The Mac

Check, and fix what's missing (ask before installing anything):

```bash
uname -m            # arm64; app/build.sh targets Apple silicon (on Intel, change its -target arm64-... to x86_64-...)
python3 --version   # 3.9 or newer; the hub needs no packages (PowerPoint export only: pip install python-pptx pillow)
xcode-select -p     # the Command Line Tools (swiftc) build the app: xcode-select --install
claude --version    # Claude Code, signed in with a subscription; every agent runs on it
```

Run the tests once before changing anything, so a later failure is clearly from a change:

```bash
for t in hub/test_*.py hub/lab/test_guard.py cluster/hooks/test_guard.py cluster/station/test_*.py; do
  python3 "$t" >/dev/null 2>&1 </dev/null && echo "ok   $t" || echo "FAIL $t"; done
```

All should say ok (the station tests take about half a minute). Run a failing one alone (`python3 <file>`) to see why.

## 3. Their name and clusters: `site.env`

`cp site.example.env site.env`, then fill it in from step 1. The file explains each line; the ones that matter:

- `RCC_OWNER`, `RCC_OWNER_PRONOUNS`, `RCC_OWNER_ABOUT`: the agents' instructions say `{{OWNER}}` and so on, filled in
  from here whenever a prompt is built (`hub/site_config.py render`).
- `RCC_MAILTO`: their email, sent with Hartree's searches to Crossref and OpenAlex.
- `RCC_CLUSTERS`: cluster ids, the default first, replacing the example's made-up `alpha beta`. Each id is also the
  cluster's SSH host name (step 4), lowercase. One cluster is fine.
- For each cluster `RCC_KIT_<ID>` (required: the folder on the cluster for the kit and every task folder; use
  backed-up project space, not scratch that gets purged), and optionally `RCC_LABEL_<ID>`, `RCC_PLACE_<ID>`,
  `RCC_STYLE_<ID>` (`brick` or `stucco`, the floor's look) and `RCC_TZ_<ID>`. `<ID>` is the id in capitals, with
  `-` written as `_`.
- `RCC_PRIVATE`: strings that must never be published, separated by `|`: their usernames, group and allocation
  names. A publish looks for them anywhere, ignoring case, so list distinctive strings (`pi_smith`, `dr123`), not
  short or common words: `smith` alone matches text inside the bundled libraries and would block every publish.
- `RCC_PRIVATE_DIRS` (optional): folders on this Mac no agent may read, separated by spaces, such as a local copy of
  licensed POTCARs. Every agent's settings deny them when it starts.
- `RCC_THEME="yale"` (optional): the office's Yale touches (Handsome Dan, Harkness Tower, pennants). Without it the
  office is plain.
- `RCC_BUNDLE_ID` (optional): the app's identifier, such as `edu.<school>.<name>.rcc`. Keep it once chosen; the app's
  settings are stored under it.

Check: `python3 hub/site_config.py clusters` lists the ids; `python3 hub/site_config.py get RCC_OWNER` prints the name.

## 4. SSH to each cluster

The Mac talks to a cluster only through one shared SSH connection, so they log in once a day (with two-factor) and
every later command reuses it. Show them this block for `~/.ssh/config` and add it with their OK, keeping what is
already there:

```
Host <id>
  HostName <the cluster's login host>
  User <their username>
  ControlMaster auto
  ControlPath ~/.ssh/cm-%r@%h:%p
  ControlPersist 8h
```

Then they run `ssh <id>` in their own Terminal window and log in. Check from here: `ssh -O check <id>` says
"Master running". If a cluster forbids multiplexing, stop and tell them; the hub needs it.

## 5. Get each cluster ready

**a. Can agents run there?** Copy the read-only check over and run it on the login node:

```bash
scp setup/cluster-check.sh <id>:
ssh <id> bash cluster-check.sh
```

It reports outbound HTTPS (the researchers need `api.anthropic.com` from the login node), the tools (`claude`,
`python3`, `sbatch`, `module`) and free home space. Its header has the `srun` line to run it once more inside a short
job; that spends a few minutes of allocation, so ask first and fill in a debug partition and their account.

- `claude` missing on the cluster: install Claude Code in their home with its official installer (ask first), then
  they sign in there in Terminal (`ssh <id>`, `claude`, `/login`).
- HTTPS blocked from the login node: stop and tell them. Researchers can't run there until their HPC staff allow
  it (some centers do through a proxy or a particular node).
- The sandbox: researchers' Python scripts run jailed (`cluster/bin/rcc-py`), with bubblewrap by default. Check
  `ssh <id> 'bwrap --ro-bind / / true && echo bwrap works'`. Where it fails (user namespaces are off), use the
  Singularity or Apptainer settings in `cluster.example.env` if the cluster has either; with neither, researchers
  can't run scripts there, so tell them.

**b. Its settings.** In `cluster/config/clusters/`, copy the three templates and fill them in:

- `cluster.example.env` to `<id>.env`: where jobs run in scratch, the Python for researchers' scripts, folders
  researchers may read, the sandbox, and (DFT pack only) the POTCAR library and QE pseudopotentials.
- `cluster.example.md` to `<id>.md`: the researchers' cluster notes, namely the account line, partitions, modules,
  how to launch each of their programs, and the job.sh pattern. Keep the pattern's `rcc-stage` lines, the `RUNNING`
  marker and `touch "$TASK/done"` as the last line: the station's checks depend on them. Fill in their launcher
  (`srun` or `mpirun`) and the `BIN=` path to `<their kit folder>/bin`. Keep the DFT pack section only if they run
  VASP or QE. If their jobs must name an account, keep the `#SBATCH --account=` line: nothing else adds it.
- `cluster.example.resources.json` to `<id>.resources.json`: partitions, cores and memory per node, time limits and
  how usage is charged. Jobs are sized from it.

Read the facts off the cluster instead of guessing: `sinfo -s`, `scontrol show partition`,
`sacctmgr -nP show assoc user=$USER format=account,partition,qos`, `module spider <program>` (names vary), and the
quota command their center documents. When done, `grep -nE '<[A-Za-z][^<>]*>' cluster/config/clusters/<id>.*` should
show only placeholders the researchers fill per job (`<task>`, `<name>`, `<program>`, `<args>`, `<pools>`, `<dir>`,
`<datasets>`).

**c. Pseudopotentials (DFT pack only).** VASP POTCARs come with their VASP license: point `RCC_POTCAR_LIB` at their
copy on the cluster, never bring them to the Mac, and put any copy already on the Mac in `RCC_PRIVATE_DIRS`. For
Quantum ESPRESSO the template uses SSSP 1.3.0 precision (Materials Cloud); if they have no set on the cluster, offer
to download one there.

**d. Deploy.** With the SSH connection open, and their OK (it writes to the cluster and starts the station):
`hub/deploy.sh <id>`. It copies the kit, fills in their name and the cluster's id, and runs the kit's self-tests on
the cluster, one line each. Read those lines: a failure doesn't stop the deploy. Deploy restarts a station that is
already running but doesn't start a new one, so the first time, `hub/rcc <id> start`. Check: `hub/rcc <id> status`
shows a fresh heartbeat; `hub/rcc <id> auth` says Claude is signed in there.

## 6. What the agents should know about their lab: `hub/lab/notes/`

The agents' roles are generic. Each `{{LAB_NOTE:<name>}}` spot in a role is filled from `hub/lab/notes/<name>.md`,
the lab's own words (the folder's README lists them). Find the spots with `grep -rn 'LAB_NOTE' hub/lab`, then write
each note from the interview: which cluster for what, budgets and limits, their programs and when to use which, how
they validate a method. A short, factual note beats a long one: the agents read it on every run. Check with
`python3 hub/site_config.py render hub/lab/ROLE.md`, which prints the lab master's role with everything filled in.

## 7. The app

With their OK, `app/build.sh` builds *Research Command Center.app* into /Applications
(`RCC_APP_DIR=~/Applications app/build.sh` puts it elsewhere), pointing at this folder. Opening it starts the hub and
shows the office. Without the app: `python3 hub/server.py`, then open http://127.0.0.1:8765/ui/office.html.

**Trying it without a cluster.** The office and the Mac-side agents start without any cluster deployed: list the
cluster they plan to use in `site.env` and its floor appears, with nothing running there until step 5. A `site.env`
with no clusters at all hasn't been tried; keep one listed.

Their own touches for the office (a portrait, a plant, a poster on a floor) go in `ui/local.js`, which the office
loads when it exists and which is never published; ARCHITECTURE.md says how.

## 8. Standards, a first system, a first task

Open the office and show them where things are: the side panel to talk to the lab master, Fock and Hartree, the
desks (one per task), the floors (one per cluster).

A new lab has no `hub/lab/STANDARDS.md` and no system pages (`hub/lab/systems/`), and the lab master leans on both.
Every task names a system, the method the lab has validated: with no page for it, `new-task` refuses the task
outright, and until the system's validation task (`"kind": "convergence"`) is done, only that task runs without
their override (ARCHITECTURE.md "Fences", `hub/systems.py`). So, with a cluster ready:

1. **Standards.** Write a starter `hub/lab/STANDARDS.md` with them, in their words: what a system is in their work
   (a program and its validated settings; for DFT a code, a functional and a pseudopotential set), what a validation
   task tests and when a value passes (their tolerances), when a task counts as done, how jobs are sized, defaults,
   and method rules. Give a section that is about one DFT code only a `(VASP)` or `(QE)` at the end of its `##` title;
   researchers then see only their own code's. Keep it short: it grows as they work, and `hub/deploy.sh` (or
   `hub/rcc <id> standards-sync`) copies it to the clusters.
2. **A first system.** In the side panel, ask the lab master for a system page for something they know well, and its
   validation task. A system page's `- Code:` line names the code (`script`, `vasp` or `qe`).
3. **A first task**, cheap, on that system. Explain its life before it starts (ARCHITECTURE.md, "A task's life"):
   1. The lab master drafts a plan; they click Create.
   2. A researcher on the cluster writes the inputs and `job.sh`; the lab master reviews them.
   3. They click Approve. Only then does the job go to Slurm.
   4. The station checks the finished job (for `script`, the `done` marker; for VASP and QE, their outputs);
      analysis follows, or triage if it failed.
   5. They read the result and accept it.

`BOUNDARIES.md` is where to loosen or tighten what agents do alone. Music: two tracks ship, and
`assets/music/CREDITS.md` lists more and how to add them.

## 9. Keep their lab private

From now on this folder holds their lab: results, threads, memory, standards, `site.env`. Lab files never go to
GitHub:

- If they cloned the public repo, `git remote rename origin upstream`. They can still `git pull upstream main` for
  tool updates, and a stray `git push` has nowhere to go. Commit their lab locally as they work.
- To share their own improvements to the tool, `hub/tool_backup.py` (read its docstring first) publishes only the
  tool to a separate repo, and refuses any file holding their name, their home path or an `RCC_PRIVATE` string.

## When something fails

- App log: `~/Library/Logs/ResearchCommandCenter.log`.
- Hub logs: `hub/lab/server.log`, `hub/lab/actions.log`.
- Agent logs: `hub/lab/logs/`, `hub/lab/fock/logs/`, `hub/literature/logs/`.
- A station: `hub/rcc <id> status`, and `<kit>/run/events.jsonl` on the cluster.
- A lost SSH connection: log in again in Terminal.

"Operating it" in ARCHITECTURE.md has the rest.
