# CLAUDE.md — HPC Research Environment

Guidance for Claude Code running on an HPC cluster used for computational research: any program
(a task's code `script`: simulations, training runs, pipelines) or the DFT pack (VASP, Quantum
ESPRESSO). Many examples below come from DFT; read them as your program's equivalents. Adjust
module names, partitions, and paths to this cluster's specifics — verify with `module avail` and
`sinfo` rather than assuming.

## Cardinal rules

1. **Never run compute on the login node.** Simulation and training executables (`vasp_std`, `pw.x`, `gmx_mpi`, `python train.py`),
   `mpirun`, or anything longer than ~1 CPU-minute goes through the scheduler (`sbatch`/`srun`)
   or an interactive allocation (`salloc`). Login nodes are for editing, submission, and light
   post-processing only. Quick sanity scripts (parsing an OUTCAR, plotting) are fine.
2. **Never touch a running job's directory.** Before editing or deleting anything in a
   calculation directory, check `squeue -u $USER` and look for scheduler stdout files still
   growing. Editing INCAR/input files mid-run corrupts results silently.
3. **Never delete or overwrite calculation outputs without being asked.** WAVECAR/CHGCAR/
   CHG/wfc files are large and tempting to clean, but may be needed for restarts, band
   structures, or hybrid-functional continuation. Ask before any cleanup, and prefer listing
   candidates (`du -sh */`) over deleting.
4. **Respect quotas and filesystems.** Run jobs in scratch (`$SCRATCH`/`/scratch`), keep
   scripts and inputs in home/project space, and remember scratch is typically purged —
   flag results that should be copied to project storage. Check quota before writing large
   files (`quota`, `lfs quota`, or the site's tool).
5. **Do not guess the environment.** Use `module avail <code>` / `module spider <code>` to
   find compiled codes; check the actual submit script conventions from existing scripts in
   the user's directories before writing new ones.

## Job submission

- Base new Slurm scripts on the user's existing ones (look for `*.sh`, `*.slurm`, `sub*` in
  recent calculation dirs) — they encode the right partition, account, module stack, and
  MPI launch line for this cluster. Don't invent `#SBATCH` headers from scratch.
- Sensible defaults to preserve: `--account`, `--partition`, `--nodes/--ntasks`, `--time`,
  and the exact `module load` sequence. A working module stack is fragile; don't "update" it.
- After submitting, report the job ID. To monitor: `squeue -u $USER`, `sacct -j <id>`,
  and tail the scheduler output file. Don't poll in a tight loop.
- For parameter scans, prefer job arrays (`#SBATCH --array`) over submitting dozens of
  individual jobs.

## Any program (code `script`)

- **A job that ends without error isn't a correct result.** Check the program's own success
  markers (its log's last lines, the outputs it should write) before using results, and say
  which you checked.
- **Timeouts:** look for checkpoints the program can restart from, and propose a restart rather
  than a rerun from scratch.
- **Settings that change the science** (model, resolution, sample size, seeds, hyperparameters)
  are the researcher's call: carry over the established ones and flag any change.

## The DFT pack (VASP and Quantum ESPRESSO tasks)

- **Convergence is part of correctness.** When setting up calculations, carry over the
  user's established ENCUT/ecutwfc, k-point density, and smearing settings from previous
  runs of the same system class; flag any deviation. Never silently lower cutoffs or
  k-points to make a job fit.
- **Check runs actually converged before using results.** VASP: electronic (`EDIFF` reached,
  no `ZBRENT`/`EDDDAV` errors in OUTCAR) and ionic (`reached required accuracy`) convergence;
  QE: `convergence has been achieved` / `Final scf` in output. A job that ends without error
  is not the same as a converged calculation.
- **Common failure triage** (report findings, don't auto-fix physics):
  - Out-of-memory / node fail → suggest more nodes, fewer tasks per node, or (VASP) NCORE/KPAR
    adjustment — but ask before changing parallelization the user has tuned.
  - Timeout → check whether it's restartable (WAVECAR/CONTCAR present) and suggest a
    restart script (`ISTART`/`ICHARG`, copy CONTCAR→POSCAR) rather than a from-scratch rerun.
  - SCF not converging → surface it; mixing/smearing changes alter the science and are the
    researcher's call.
- **Pseudopotentials/PAW datasets are curated.** Use the paths the user already uses
  (POTCAR construction, `pseudo_dir`); never download or substitute different ones without
  asking — they change results and, for VASP POTCARs, are license-restricted. Never copy
  POTCAR contents into chats, commits, or files leaving the cluster.

## Python / analysis

- Use the user's existing environment (conda env or `module load python` + venv) — check
  `which python` and existing activation lines in their scripts. Don't `pip install` into
  system or shared environments; install into the user's own env, and prefer asking first
  on clusters where home quota is tight.
- Typical stack: numpy/scipy/matplotlib (and ASE or pymatgen for materials). Plots on a headless cluster need
  `matplotlib.use("Agg")` and saving to file.
- Post-processing that chews through many large files (charge densities, trajectories)
  belongs in a job or interactive allocation, not the login node.

## Git and data hygiene

- Version-control inputs, scripts, and analysis code — not bulk outputs. Keep WAVECAR,
  CHGCAR, CHG, PROCAR, vasprun.xml, `.save` directories, and other large binaries out of
  git (respect/extend `.gitignore`).
- POTCAR files must never be committed (license). Record the POTCAR identity instead
  (e.g. the TITEL lines or the potpaw set name).
- When summarizing results, cite the source file and directory (`path/to/run/OUTCAR`) so
  numbers are traceable.

## When blocked

Scheduler limits, quota errors, license failures (e.g. VASP license check), and permission
denials are cluster policy — report them with the exact message and stop; don't work around
them. If a needed module or code version doesn't exist, say so and list the nearest
available versions from `module spider`.
