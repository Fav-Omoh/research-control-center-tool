# Deeper support for your own code

Any program already runs as a `script` task: the station counts its job finished when Slurm says COMPLETED and
job.sh wrote its `done` marker last, and the researchers and the lab master judge the result. This guide is for the
next step, when a lab wants what the DFT pack gives VASP and Quantum ESPRESSO: a check that reads the program's own
outputs (converged or not, and why), a clean stop before the time limit, restarts, sizing from past runs, and
researcher notes written for that code. Read it with the person before changing anything, so they decide what to add
with the cost in view, and do it after their lab has run real `script` tasks: those show what the check must catch.

The files below are where. Open each one and confirm what it does before you change it: this map is a guide, the
code is the truth.

## What already works for any code

- **The app and the office** (`app/`, `ui/`): one floor per cluster, one desk per task. The 3D structure viewer
  (`ui/structure.js`) is for crystals; unused, it stays out of the way.
- **The hub** (`hub/server.py`, `hub/actions.py`, `hub/ui_state.py`, `hub/timeline.py`): desk cards, approvals,
  threads, the user's board, the lab's memory (`hub/memory.py`), the nightly digest, slide decks and notebooks.
- **Fock and Hartree:** a thinking partner and a literature finder (arXiv, Crossref, OpenAlex) for any field.
- **The station's life cycle** (`cluster/station/station.py`): inbox actions from the hub, one `sacct` per cycle,
  `sbatch` only after an approval, researchers queued and started (at most 6 at once), triage rounds, frozen-job
  detection, the Claude sign-in check.
- **The plumbing:** `cluster/bin/rcc-run` (starts a researcher with its role, notes and memory), `rcc-stage`
  (inputs to scratch, small outputs back), `hub/deploy.sh`, `hub/rcc`, and the guards.

## Where a code gets its own support

| What | Where | What to do |
|---|---|---|
| The codes the lab knows | `hub/systems.py` (`CODES`, `PROGRAMS`); `hub/push_task.py` refuses a task whose `"code"` isn't listed; `hub/memory.py` has its own `CODES` | Add theirs in both: an id of lowercase letters and digits only (`cluster/bin/rcc-run` falls back to the VASP notes for anything else) and its executables (`None` accepts any) |
| Did the job succeed? | `cluster/station/vasp_check.py`: `check()` takes the task's code (the station passes it) and uses `check_script` for `script`, the VASP and QE checks otherwise | Add a branch for their code that reads its outputs and returns the same shape (`calc_type`, `reasons`, `notes`; empty reasons means converged). `check_script` is the simplest example; `check_qe_dir` a full one |
| The standards gate | `hub/systems.py`: a task's system must be validated (its `"kind": "convergence"` task done) before other tasks run on it | Decide with them what validated means for their code and write it in STANDARDS.md. It is a safety rail: change it on purpose, not to get past it |
| Stopping before the time limit | `cluster/bin/rcc-stop-before` (writes VASP's STOPCAR and QE's `<prefix>.EXIT`); covered by `cluster/station/test_stage.py` | Use their code's stop or checkpoint mechanism (a stop file, a signal). With none, size jobs with headroom and restart from checkpoints |
| Restart data | `cluster/bin/rcc-stage` (moves aside WAVECAR, CHGCAR and `.save` folders from another structure) | Add their code's restart files, or leave it |
| Job sizing | `cluster/station/plan.py`, `usage.py`, `rcc-usage plan` (VASP layouts, QE pools, k-points) | Keep the record-based parts; add rules for their code, or rely on the cluster notes |
| What researchers may not run | `cluster/hooks/guard.py` (blocks `sbatch`, `srun`, `mpirun`, VASP and every QE program; POTCAR rules); tests in `cluster/hooks/test_guard.py` | Add their code's executables, so researchers can't run them on the login node |
| The researchers' code notes | `cluster/config/roles/code-script.md`, `code-vasp.md`, `code-qe.md`; `rcc-run` adds `code-<code>.md` for the task's code | Write `code-<theirs>.md` in the same shape (a section per role: Setup, Triage, Analysis) |
| Job scripts | each cluster's `<id>.md` holds the job.sh pattern | Their code's modules and launch line; keep `rcc-stage`, the `RUNNING` marker and the `done` marker |
| What comes back to the Mac | `hub/notebooks.py` (the results rsync's include list) | Add their summaries and plots if they aren't covered |
| HPC rules for the agents | `hpc-dft/CLAUDE.md` (the DFT pack's), which `BOUNDARIES.md` cites | Write their field's equivalent |

The DFT pack's extras (`rcc-structure`, `rcc-potcar`, `rcc-upf`, `rcc-context`'s QE parts, COD search, the structure
viewer) can stay; nothing calls them unless a task does.

## An order that works

1. **`script` first.** Run a few real tasks as `script`, with the lab master and researchers judging results. Note
   what the analysis keeps checking by hand: that is the check to automate.
2. **Register the code** in `hub/systems.py` and `hub/memory.py`.
3. **The check**, as a branch in `vasp_check.check`, with a test beside the existing ones (`cluster/station/test_qe.py`
   has the script and QE cases).
4. **The guard**, then `python3 cluster/hooks/test_guard.py`.
5. **The researchers' code notes, the job.sh pattern, stopping and restarts.**
6. **Sizing**, if their jobs vary enough to need it.
7. **One small real task end to end**, watching each status on its desk card, before anything large.

After each step, run the tests (`bash setup/scripts/check_mac.sh --tests`, step 2 of `setup/GUIDE.md`) and commit in their local repository, so any step
can be undone alone.

## Constraints to respect

- The station and the kit run on the cluster's `python3`, which can be as old as 3.6: standard library only, no
  dataclasses, no `subprocess.run(capture_output=...)`, no walrus operator. `hub/deploy.sh` runs the kit's self-tests
  there and prints one line for each; a failure doesn't stop the deploy, so read them.
- Only the station submits, and only after the user's approval. Keep it that way in any change; it's the tool's
  central promise (`BOUNDARIES.md`).
- Researchers' guards fail closed. When a legitimate command is blocked, widen the rule narrowly and add a test, rather
  than switching the check off.
