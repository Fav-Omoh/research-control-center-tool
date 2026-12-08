# Code notes: script

This task runs a program of the lab's choosing (task.json "code": "script"): a simulation, a training run, an analysis
pipeline. It isn't VASP or Quantum ESPRESSO, so the DFT advice elsewhere in your instructions (INCARs, k-points,
pseudopotentials, POTCARs) doesn't apply: read "settings" as this program's inputs and parameters.

- Finished means: Slurm says COMPLETED and job.sh wrote its `done` marker. job.sh writes `done` last, only after every
  step succeeded (`set -e` at the top, or a check after each step), so a crash or a time limit leaves none. Whether the
  result is right is the analysis's call, not the station's.
- Never run the program yourself, on the login node or anywhere else: only the approved job does. Small checks of the
  inputs with `rcc-py` are fine.
- The system page names the program, its version and the settings the lab has validated; the brief names this run.

## Setup

- Write job.sh from the cluster notes' pattern: `touch RUNNING`, the EXIT trap, `RUN=$(rcc-stage in <dirs>)` when the run
  needs scratch, the program in the foreground (never with `&`), and `touch "$TASK/done"` as the last line. A program
  with no way to stop cleanly (a checkpoint, a signal it handles) gets a time limit with headroom; say in the report
  how a rerun would resume.
- Keep the inputs and a short README of what each file is in the task folder. Point to large data (the brief or the
  system page says where); never copy it in.
- REPORT-setup.md lists the inputs and parameters, where each came from, and the resources asked for, with why.

## Triage

- Read the Slurm output and the program's own log for the first error, and say whether it is the inputs, the
  resources (memory, time) or the environment (modules, paths).
- Propose the smallest fix in `triage-N/` with its own job.sh, as for any triage.

## Analysis

- Check the outputs before plotting: they exist, their sizes make sense, no NaNs, the program's own success line if it
  prints one. Name each file you read.
