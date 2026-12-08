# Adapting the tool to other research

For someone whose work isn't DFT with VASP or Quantum ESPRESSO: another simulation code, a different kind of
computation (molecular dynamics, machine-learning training, a custom analysis pipeline), or both. Read this with them
before changing anything, so they decide what to adapt with the cost in view.

The short version: the lab around the calculations (the office, the hub, desk cards, approvals, threads, memory, Fock,
Hartree, the station's life cycle on Slurm) works for any field. Deciding whether a job succeeded, stopping it before
the time limit, sizing it and fencing what researchers may run are written for VASP and QE, and need an equivalent
for their code. The files below are where. Open each one and confirm what it does before you change it: this map is a
guide, the code is the truth.

## What carries over as it is

- **The app and the office** (`app/`, `ui/`): one floor per cluster, one desk per task. The 3D crystal viewer
  (`ui/structure.js`) only matters for materials; unused, it stays out of the way.
- **The hub** (`hub/server.py`, `hub/actions.py`, `hub/ui_state.py`, `hub/timeline.py`): desk cards, approvals,
  threads, the user's board, the lab's memory (`hub/memory.py`), the nightly digest, slide decks and notebooks.
- **Fock and Hartree:** a thinking partner and a literature finder (arXiv, Crossref, OpenAlex) for any field. Update
  `RCC_OWNER_ABOUT` in `site.env` and the `fock-codes` lab note. COD structure search is crystallography; ignore it
  otherwise.
- **The station's life cycle** (`cluster/station/station.py`): inbox actions from the hub, one `sacct` per cycle,
  `sbatch` only after an approval, researchers queued and started (at most 6 at once), triage rounds, frozen-job
  detection, the Claude sign-in check. It is Slurm-specific, not code-specific, except where it calls the checker
  (below).
- **The plumbing:** `cluster/bin/rcc-run` (starts a researcher with its role, notes and memory), `rcc-stage`
  (inputs to scratch, small outputs back), `hub/deploy.sh`, `hub/rcc`, and the guards' structure.

## What is tied to VASP and QE, and where to change it

| What | Where | What to do |
|---|---|---|
| The codes the lab knows | `hub/systems.py` (`CODES`, `PROGRAMS`); `hub/push_task.py` refuses a task whose `"code"` isn't listed. `hub/memory.py` has its own `CODES` and a label map in `tags()` | Add theirs in all three: an id of lowercase letters and digits only (`cluster/bin/rcc-run` falls back to the VASP notes for anything else) and its executables |
| The standards gate | `hub/systems.py`: a "system" is one code, one functional and one pseudopotential set, and must be converged before tasks run on it | Decide with them what "validated" means in their work (a benchmarked model, an equilibrated force field) and adapt the gate. It is a safety rail: change it on purpose, not to get past it |
| Did the job succeed? | `cluster/station/vasp_check.py` (`check`, `calc_dirs`, `summary`, the clean-stop rules); `station.py` routes on its verdict: converged goes to analysis, not converged to triage | Write the equivalent for their code, returning the same shape. The station calls `vasp_check` for every task today, so add a dispatch on the task's code. Note: a job folder with its own `job.sh`, a `done` marker and no VASP or QE inputs already passes as post-processing; that is a quick start for generic jobs |
| Stopping before the time limit | `cluster/bin/rcc-stop-before` (writes VASP's STOPCAR and QE's `<prefix>.EXIT`); covered by `cluster/station/test_stage.py` | Use their code's stop or checkpoint mechanism (a stop file, a signal). With none, size jobs with headroom and restart from checkpoints |
| Restart data | `cluster/bin/rcc-stage` (moves aside WAVECAR, CHGCAR and `.save` folders from another structure) | Add their code's restart files, or leave it |
| Job sizing | `cluster/station/plan.py`, `usage.py`, `rcc-usage plan` (QE pools, k-points) | Keep the record-based parts; replace or drop the code-specific rules |
| What researchers may not run | `cluster/hooks/guard.py` (blocks `sbatch`, `srun`, `mpirun`, VASP and every QE program; POTCAR rules); tests in `cluster/hooks/test_guard.py` | Add their code's executables, so researchers can't run them on the login node. Keep the POTCAR rules only for VASP |
| The researchers' code notes | `cluster/config/roles/code-vasp.md`, `code-qe.md`; `rcc-run` adds `code-<code>.md` for the task's code | Write `code-<theirs>.md` in the same shape (a section per role) |
| The researchers' roles | `cluster/config/roles/setup.md`, `triage.md`, `analysis.md` | Read them; reword the DFT-specific advice |
| Job scripts | each cluster's `<id>.md` holds the job.sh pattern | Their code's modules and launch line; keep `rcc-stage` and the stop timer |
| The Mac agents' roles | `hub/lab/ROLE.md`, `hub/lab/fock/ROLE.md`, `hub/literature/ROLE.md`, `hub/lab/nightly/ROLE.md` | Reword DFT vocabulary where it would mislead; put lab-specific facts in `hub/lab/notes/`, not in the roles |
| What comes back to the Mac | `hub/notebooks.py` (the results rsync's include list) | Add their summaries and plots if they aren't covered |
| Cardinal rules | `hpc-dft/CLAUDE.md`, which `BOUNDARIES.md` cites | Write their field's equivalent |

Materials-only extras (`rcc-structure`, `rcc-potcar`, `rcc-upf`, `rcc-context`'s QE parts, COD search) can stay;
nothing calls them unless a task does.

## An order that works

1. **Plumbing first, unchanged.** Do the setup for one cluster as if they ran DFT (steps 2 to 7 of the skill) and
   see the station's heartbeat and the floor in the office. Then every later problem is in the adaptation.
2. **Register the code** in `hub/systems.py` and decide the gate with them.
3. **The checker**, with a test beside the existing ones (`cluster/station/test_qe.py` shows the style).
4. **The guard**, then `python3 cluster/hooks/test_guard.py`.
5. **The researchers' code notes, the job.sh pattern, stopping and restarts.**
6. **Sizing.**
7. **One small real task end to end**, watching each status on its desk card, before anything large.
8. **The roles' wording**, once the mechanics work.

After each step, run the tests (the loop in step 2 of the skill) and commit in their local repository, so any step
can be undone alone.

## Constraints to respect

- The station and the kit run on the cluster's `python3`, which can be as old as 3.6: standard library only, no
  dataclasses, no `subprocess.run(capture_output=...)`, no walrus operator. `hub/deploy.sh` runs the kit's self-tests
  there and prints one line for each; a failure doesn't stop the deploy, so read them.
- Only the station submits, and only after the user's approval. Keep it that way in any change; it's the tool's
  central promise (`BOUNDARIES.md`).
- Researchers' guards fail closed. When a legitimate command is blocked, widen the rule narrowly and add a test, rather
  than switching the check off.
