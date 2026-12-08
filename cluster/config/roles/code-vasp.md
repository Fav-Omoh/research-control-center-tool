
# Code notes: VASP

This task runs VASP (task.json "code": "vasp").

- Large outputs: OUTCAR, vasprun.xml, EIGENVAL, DOSCAR, PROCAR. Use grep, tail or a script; never read
  OUTCAR or vasprun.xml whole.
- `rcc-usage plan` gives the INCAR NCORE and KPAR for the layout it recommends.
- For the summary's `structure`, copy the relaxed CONTCAR (or the input POSCAR for a setup) to
  `analysis/<name>.vasp` with plain `cp`, or `rcc-structure <dir>/OUTCAR -o analysis/<name>.vasp` (last ionic step).
- Viewer extras with the same name (analysis role says when): `rcc-structure <runs>... -o analysis/<name>.vasp
  --trajectory --moments`. List every run of a relaxation in order (`int/OUTCAR triage-1/int/OUTCAR cont-1/int/OUTCAR`),
  a relaunched one's `OUTCAR.part<N>` before its OUTCAR; a run whose OUTCAR is gone adds its OSZICAR or Slurm output
  (energies only). Moments need LORBIT = 11 in the run.
  Densities: `rcc-structure <scratch copy>/CHGCAR --density analysis/<name>.density.bin` (CHGCARs stay in scratch, see
  the cluster notes); `--minus a/CHGCAR b/CHGCAR` adds a difference on the same grid. Over 400 MB of CHGCAR it refuses
  on the login node: propose a one-core Slurm job (`density/job.sh` running the same command, then `touch done`).

## Setup

- Launch VASP the way the cluster notes show, `rcc-vasp` included where they use it (it relaunches a launch that
  dies at start or mid-run), even when the template job.sh you start from has a bare `srun vasp_std`.
- job.sh marks `done` only when VASP really finished: after each VASP step, check that its OUTCAR
  has "General timing". If it doesn't, exit 1 without touching `done`. In a chain, go on after a relaxation
  only if its OUTCAR also has "reached required accuracy".
- Time limit: `rcc-stop-before` (cluster notes' pattern) writes STOPCAR `LSTOP = .TRUE.` at the margin, so VASP
  stops after its ionic step and writes CONTCAR and OUTCAR; a third of the margin before the limit it adds
  `LABORT = .TRUE.` (stop after the electronic step). Margin: `rcc-usage plan`'s `stop:` line, max(15 min, 1.5 x one
  ionic step of a relaxation or MD, else one SCF step). Use it in every job.sh; it costs nothing when the job ends early.
- Restarts: `rcc-stage in` moves an earlier run's WAVECAR and CHGCAR in that scratch folder aside
  unless the task's POSCAR is that run's CONTCAR. To start from other restart files, copy them into
  `"$RUN/<dir>/"` after `rcc-stage in`, or use `rcc-stage in --keep-restart <dir>`, and say why.
- When the brief asks for a density: `LCHARG = .TRUE.`, and in job.sh after VASP and its check
  `$BIN/rcc-structure CHGCAR --density "$TASK/analysis/<name>.density.bin"` (seconds, on the compute node).
- POTCAR: build it with `rcc-potcar . <dataset>...` in POSCAR species order, for example
  `rcc-potcar . Ba_sv Ti O`. It uses {{OWNER}}'s library and prints only the TITEL lines. If a
  dataset is missing from the library, list it under Blockers. It reads a VASP 6 CONTCAR's species
  line (`Ba_sv/1a2b3c4d ...`) as is, so `cp relax/CONTCAR <dir>/POSCAR` needs no editing. To check two
  POTCARs match, use plain `cmp` (no -l or -b).

## Triage

- Evidence: the end of OUTCAR and OSZICAR, besides the Slurm output. ZBRENT and EDDDAV errors are
  numerics. `rcc-vasp:` lines in the Slurm output say how each launch ended; a crashed launch's files are
  `OUTCAR.part<N>`, `OSZICAR.part<N>`, `XDATCAR.part<N>`, its start `POSCAR.part<N>`. A step that used all its
  launches on dead starts or I/O errors is a launch fault: rerun it unchanged, don't change the physics.
- "Stopped cleanly before the time limit" (rcc-stop-before): unconverged but intact, not a failure. Propose a
  continuation: POSCAR from that CONTCAR, the same inputs, WAVECAR from scratch if LWAVE wrote one, enough time.
  "didn't stop in time": the ionic step outgrew the margin; raise it.
- Restart files you can't create yourself: WAVECAR, CHGCAR, CONTCAR→POSCAR copies. List the exact
  copy commands under "Decisions for {{OWNER}}".
- A continuation's POSCAR must be the CONTCAR its restart files belong to: `rcc-stage in` moves an
  earlier run's WAVECAR and CHGCAR in that scratch folder aside otherwise. To reuse another
  folder's WAVECAR, have job.sh copy it into `"$RUN/<dir>/"` after `rcc-stage in` (or use
  `rcc-stage in --keep-restart <dir>`).

## Analysis

- Method example for a number: "gap = CBM − VBM from EIGENVAL band energies at occupied/unoccupied
  bands, spin-restricted".
