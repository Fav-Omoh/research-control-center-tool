# This cluster: <cluster name>

<!-- An example: copy to <id>.md and fill it in. hub/deploy.sh sends it to the cluster as the researchers' cluster notes,
     so write what a researcher needs to set up a job here, and nothing else. -->

- Account: every job needs `#SBATCH --account=<allocation>`. <how usage is charged, and how frugal to be>
- Partitions: `<default>` (<limits>) unless the brief says otherwise; `<debug>` for tests under <minutes> minutes; `<big>` only
  for jobs that fill whole nodes. Per-partition limits are in `<id>.resources.json`; size jobs with `rcc-usage plan`.
- Launching MPI programs: `srun <program>`, or `mpirun -np $SLURM_NTASKS <program>` (say which works here). Set
  `export OMP_NUM_THREADS=1` unless the program is threaded.
- Your programs: `module purge; module load <modules>`, then `<launcher> <program> <args>`. One line per program the
  lab runs (code "script" tasks), with its version.
- Task folders are in project space; run in scratch. job.sh stages with `rcc-stage` (and, for programs that can stop
  cleanly, `rcc-stop-before`), both in `<kit folder>/bin`:
  ```
  BIN=<kit folder>/bin
  TASK="$SLURM_SUBMIT_DIR"; touch "$TASK/RUNNING"; rm -f "$TASK/done"
  trap '$BIN/rcc-stage out run; rm -f "$TASK/RUNNING"' EXIT   # set up first: copy back and clear RUNNING however the job ends
  RUN=$($BIN/rcc-stage in run) || exit 1                   # copies inputs, prints the scratch root; stop if that fails
  trap 'exit 143' TERM                                     # time limit: still copy results back
  set -e
  cd "$RUN/run" && <launcher> <program> <args>; cd "$RUN"   # in the foreground, never with &
  touch "$TASK/done"                                       # last: the station counts the job finished
  ```
  List every folder the job runs in both rcc-stage calls. Only small outputs come back; large ones stay in
  `<scratch>/<username>/rcc/<task>/`, which researchers can read. Say how long scratch keeps files.
- Quotas: `<the quota command here>`. Quote it when a job fails on "Disk quota exceeded".
- Python for analysis: `rcc-py` (<its Python and package versions>).

## The DFT pack (only if you run VASP or Quantum ESPRESSO)

- VASP <version>: `module purge; module load <modules>`, then `<launcher> vasp_std` (also vasp_gam, vasp_ncl).
  POTCARs: `rcc-potcar <dir> <datasets>`.
- Quantum ESPRESSO <version>: `module purge; module load <modules>`, then
  `<launcher> pw.x -nk <pools> -in scf.in > scf.out 2>&1`; every QE program the same way. Name each input `<name>.in`
  and its output `<name>.out`: the station's check pairs them. Pseudopotentials (don't copy them): `pseudo_dir =
  '<path to the SSSP set>'`; the system page names the set. If this module's MPI reads flags after the program as its
  own, wrap it: `mpirun -np $SLURM_NTASKS bash -c 'exec pw.x -nk 4 -in scf.in'`.
- For VASP and QE, job.sh also stops the code before the time limit, after RUN=...:
  `STOP=$($BIN/rcc-stop-before 20 "$RUN/scf")` before the program and `kill $STOP 2>/dev/null || true` after the last step (`|| true`: under `set -e`, a timer that
  already ended would otherwise stop the job before it writes `done`).
  The margin (20 here) is the `stop:` line of `rcc-usage plan`, at least 15 min. Steps of a DFT job write `done` the
  same way, last.
