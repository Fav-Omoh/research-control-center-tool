---
name: connect-a-cluster
description: Connect the lab to a compute cluster, or any machine that runs the person's jobs. Covers an SSH connection that stays logged in through two-factor, the cluster's facts (partitions, limits, accounts, quotas, modules), a small program there (the station) that submits only approved jobs and checks them when they end, job scripts that stop cleanly before the time limit, and the researcher agents' instructions and guard. Slurm first, with notes for PBS, LSF, a workstation or the cloud. Use when someone adds, changes or drops a cluster, or wants deeper support for a program (checking its outputs, clean stops, sizing jobs from past runs).
---

# Connect a cluster

Read `PLAN.md` (from `skills/plan-your-lab/`) and `docs/supervision.md` first. The hub on the person's computer is
in `skills/hub-and-agents/`; this skill covers everything on the cluster side.

**On someone's cluster, ask first, every time:** before running anything there, before writing a file there, before
any job (even a tiny test). Start with read-only commands. The person logs in themselves; never ask for a password or
a two-factor code. Clusters have rules (login-node limits, fair use, export rules for licensed software): find them
in the cluster's documentation, or ask the person to.

## 1. A connection that stays logged in

One login, with its two-factor prompt, then every later ssh, scp and rsync reuses it. In `~/.ssh/config` on the
person's computer:

```
Host mycluster
  HostName <the cluster's login host>
  User <their username>
  ControlMaster auto
  ControlPath ~/.ssh/cm-%r@%h:%p
  ControlPersist 8h
```

The `Host` name becomes the cluster's id everywhere in the lab. The person runs `ssh mycluster` once in a terminal and
completes the login; `ssh -O check mycluster` then says whether the connection is up. When it drops, the hub says so
and the person logs in again; work on the cluster carries on meanwhile.

## 2. Learn the cluster

With the person's go-ahead, run read-only commands on the login node and write what you learn into the cluster's
notes (step 8: the researchers read them). For Slurm:

| To learn | Ask |
|---|---|
| Partitions, time limits, nodes, cores, memory, GPUs | `sinfo -o '%P %a %l %D %c %m %G'` (`*` marks the default partition) |
| Per-partition limits and who may use them | `scontrol show partition` |
| Their accounts and QOS | `sacctmgr -nP show assoc user=$USER format=account,partition,qos` |
| How long a job gets after its time limit's warning | `scontrol show config \| grep -E '^(KillWait\|OverTimeLimit) '` |
| Disk quotas | whichever exists: `quota`, `lfs quota`, `mmlsquota`, `myquota`, `getquota`; and `df -h $HOME` |
| Their programs | `module spider <program>` or `module avail <program>`, or their own builds |
| Tools the station needs | `python3 --version` (3.6 or newer is enough), `command -v rsync setsid` |
| The agent tool | whether it can be installed and signed in on the login node (researchers run there) |

Also find out (documentation or the person): the scratch folder and its purge policy, whether long-running processes
are allowed on login nodes, whether compute nodes reach the internet, and how a job launches their program (`srun`,
`mpirun`, a container). Then, with permission, a short interactive job to check the program starts.

## 3. Where the station runs

The station is a small program that does one cycle every few minutes (step 5). Pick where it lives with the person:

- **A loop on the login node** (my lab's choice): simplest, quick to react. Only where the cluster allows a light
  background process; keep it tiny (one scheduler query per cycle, no model calls) and let the hub restart it if it
  dies (at most every 15 minutes, never one stopped on purpose).
- **The scheduler's cron** (`scrontab` on Slurm), one cycle per run: for clusters that forbid background processes.
- **Driven from the hub** over SSH, one cycle a minute: nothing left running on the cluster, but work pauses while the
  person's computer sleeps or the connection is down.
- **A workstation with no scheduler:** the station runs approved jobs itself, one or a few at a time.

## 4. The kit on the cluster

One private folder (`chmod 700`), deployed from the person's computer by rsync (never with `--delete`), followed by a
station restart and the kit's self-tests:

```
<kit>/bin/       the station's command line and the researchers' tools
<kit>/station/   the station
<kit>/config/    the cluster's notes, the researchers' roles, the guard, settings
<kit>/run/       heartbeat, event log, state, inbox/ (approvals), usage ledger
<kit>/tasks/<id>/  one folder per task: BRIEF.md, reports, job script, runs, analysis/, .rcc/ (its records)
```

Write the station in the cluster's own Python with the standard library only: clusters' system Pythons are old and
installing packages there is a chore.

## 5. The station's cycle

1. Write a heartbeat (the hub shows a station that stopped).
2. Act on the inbox: submit, rerun, accept, cancel, recheck. **Approvals come only from the inbox**, which only the
   hub writes, after the person's click.
3. Notice researchers that finished, and queue new tasks for setup.
4. Ask the scheduler about every lab job in one call (`sacct` on Slurm).
5. For each job that ended: copy back what the job's own stage-out missed, check it in code (step 6), record what it
   used in the ledger, and queue the next step: analysis on success, triage on failure.
6. Start queued researchers, a few at a time, **never two on the same task**.

Also each cycle: flag frozen jobs (an out-of-memory kill in the log; silence after a crash; nothing written for hours
while the CPU time stops growing) for the person to stop or keep, and check that the agent tool on the cluster is still
signed in.

## 6. Checking a job in code

- **Any program:** the job finished when the scheduler says COMPLETED and the job script's last line wrote a `done`
  marker. Whether the result is right is for the analysis researcher, the planner and the person.
- **Deeper, per program:** read its outputs for its own signs of success (a convergence line, a final energy, an exit
  report), tell a clean stop (stopped on request before the limit, intact, can continue) from a failure, and keep the
  rule in plain code with tests made from real outputs.
- A check that crashes marks the task "check failed" with a Recheck button; it never passes silently.

## 7. Job scripts

Researchers write them; only the station submits them. The pattern my lab uses (write it into the cluster's notes):

1. `touch RUNNING`, and an EXIT trap that copies small outputs back from scratch and removes `RUNNING`, however the job
   ends.
2. Copy inputs to scratch and run there; the task folder stays in project space.
3. `trap 'exit 143' TERM`, so the scheduler's warning signal at the time limit still runs the EXIT trap.
4. For programs that can stop cleanly: a timer that asks the program to stop at a margin before the limit (the time
   left comes from the scheduler, not the script's own request). The margin: the larger of 15 minutes and 1.5 times the
   longest stretch the program runs before it can stop.
5. Run the program in the foreground, never with `&`.
6. `touch done` as the last line.

Try the pattern on the person's computer first, with a fake program that sleeps and writes a log.

## 8. The researchers

Agents started by the station in a task's folder, with the agent tool's non-interactive mode (installed and signed in
on the cluster), one per step:
- **Setup:** inputs and the job script, sized from the ledger (step 10), and a report.
- **Analysis:** plots, numbers and a report on a finished job.
- **Triage:** why a job failed, and a fix in a new folder (`triage-1/`, ...) for the person to approve. Two failed fixes
  in a row, and the task waits for the person.

Each prompt holds the role, the program's notes, the cluster's notes, the lab's standards, the method's page, the
facts in the lab's memory for this role, program and cluster, and the step's brief. Every report begins with its Status
line (`READY`, `NEEDS_DECISION`, `BLOCKED`).

**Their guard** (the third layer in `docs/supervision.md`, failing closed) refuses: submitting or launching jobs (`sbatch`,
`srun`, `salloc`, `mpirun`, and `qsub` or `bsub` elsewhere), running the heavy program itself on the login node,
copying over the network (`ssh`, `scp`, `rsync`, `curl`, `wget`), deleting or moving (`rm`, `mv`), writing outside the
task folder or into a folder with `RUNNING` in it, and reading licensed files whole. Test it on every deploy.

## 9. Talking to the hub

| What | How |
|---|---|
| The cluster's state for the office | `ssh <id> <kit>/bin/station json`, printed as JSON |
| Approvals and cancels | a small JSON file piped into `<kit>/run/inbox/`, then a "poke" file so the station acts at once |
| New tasks | rsync the draft folder, then its `task.json` |
| Results to the computer | rsync with an include list: reports, summaries, plots, small exports, the station's records. Never bulk outputs, never licensed files |
| The kit itself | rsync without `--delete`, restart the station, run the self-tests |

Times from the station are in the cluster's clock: keep its time zone in the lab's settings.

## 10. Sizing jobs from past runs

The ledger keeps, for every job, what it asked for and what it used (cores, nodes, time, memory, outcome) and what it
ran (the program, the system's size). The approval card shows the request against similar past runs, and warns
without blocking when something looks off (far more time than similar jobs took, no stop timer on a long run).

## 11. Try it end to end

With the person's approval at each step: the self-tests on the cluster, a throwaway task with a one-minute job, its
analysis, and the desk showing each step. Then a real task.

## Other schedulers and machines

- **PBS/Torque:** `qsub`, `qstat`, `qdel`, `qstat -x` for finished jobs. **LSF:** `bsub`, `bjobs`, `bkill`, `bhist`.
  **SGE:** `qsub`, `qstat`, `qacct`. Map each station step to these; the design doesn't change.
- **A workstation:** no scheduler; the station runs approved jobs itself with a limit on how many at once, and checks
  them the same way.
- **The cloud:** a batch service or a VM per job; budgets in money, not core-hours; approvals exactly the same.

## Deeper support for a program

My lab started as a density functional theory lab, so its station knows VASP and Quantum ESPRESSO well: it reads their
outputs to decide whether a run converged; stops them cleanly before the time limit (VASP's STOPCAR with
`LSTOP = .TRUE.`, Quantum ESPRESSO's `max_seconds` and its `<prefix>.EXIT` file), so a long relaxation continues where
it stopped; sizes new runs from past ones of similar systems; and keeps VASP's licensed POTCAR files on the cluster
(the researchers see only their titles). For the person's own programs, work out the same four things together: how
success shows in the outputs, how it stops cleanly, what predicts its cost, and which files must never leave.
