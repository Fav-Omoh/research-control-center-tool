# Agent Boundaries

Fill in the **Your call** column with `allow`, `ask`, or `never` (plus any limits). Blank means the
default applies. Defaults come from the cardinal rules in `hpc-dft/CLAUDE.md`.

These become enforced permission rules and hooks, not just instructions. `ask` shows up as an
approval card in the command center inbox.

## Files

| Action | Default | Your call |
|---|---|---|
| Read anything under project/scratch dirs | allow | |
| Create/edit files in the agent's own task directory | allow | |
| Edit input files (INCAR, pw.in, …) in an existing calculation dir | ask | |
| Touch a directory with a running job | never | |
| Delete or overwrite outputs (WAVECAR, CHGCAR, OUTCAR, .save, …) | never | |
| Copy results scratch → project storage | allow | |
| Copy data between clusters | ask | |

## Scheduler and allocation

| Action | Default | Your call |
|---|---|---|
| `squeue` / `sacct` / read job output | allow | |
| `sbatch` new job | ask | |
| Max nodes per job | — | |
| Max walltime per job | — | |
| Max jobs (or array size) per task | — | |
| Allowed partitions (per cluster) | — | |
| Allocation account(s) agents may charge | — | |
| SU / core-hour budget per task | — | |
| Resubmit a failed job with an unchanged restart (CONTCAR → POSCAR) | ask | |
| `scancel` a job the agent itself submitted | allow | |
| `scancel` any other job | never | |

## Physics decisions (per CLAUDE.md, these are yours by default)

| Action | Default | Your call |
|---|---|---|
| Reuse your established ENCUT / k-points / smearing for a system class | allow | |
| Deviate from them (incl. convergence tests that change them) | ask | |
| Change mixing / smearing / parallelization (NCORE, KPAR) to fix a failure | ask | |
| Choose functional / pseudopotentials for a new system | ask | |

## Environment and network

| Action | Default | Your call |
|---|---|---|
| `module load` from existing scripts | allow | |
| `pip`/`conda` install into your own agent env | ask | |
| Web search / fetch for literature | allow | |
| Pull structures from Materials Project / COD / arXiv APIs | allow | |
| Download pseudopotentials / POTCARs | never | |

## Git and outputs

| Action | Default | Your call |
|---|---|---|
| Commit scripts/inputs/analysis to a local repo | allow | |
| `git push` anywhere | ask | |
| Anything leaving the cluster that contains POTCAR content | never | |

## Escalation

| Situation | Goes to |
|---|---|
| Researcher stuck after 3 attempts (sonnet/SKILL.md) | Lab master |
| Lab master can't resolve, or any `ask` item above | You (the lab's owner) |
| Scheduler/quota/license error | You (report and stop) |
