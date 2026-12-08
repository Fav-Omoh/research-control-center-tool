
# This cluster: SDSC Expanse

<!-- An example (hub/deploy.sh sends <cluster>.md to the cluster as the researchers' cluster notes): copy to
     expanse.md and fill in your allocation and paths. -->

- Allocation: every job needs `#SBATCH --account=<allocation>`. Service units (SUs) are shared
  with the group and limited, so size jobs frugally: `--partition=shared` (charged per core),
  the fewest cores that fit (8–32 for bulk cells), about 2 GB of memory per core (asking for more
  memory is billed as extra cores), and a realistic `-t` (queue time is not charged, run time is).
  Use `--partition=debug` (30 min max) for quick tests. Avoid `compute` (bills a whole 128-core
  node). State the SU estimate (cores × hours) in your report.
- Launch MPI programs with `srun` (not mpirun). Set `export OMP_NUM_THREADS=1`.
- VASP 6.1.1: `module purge; module load slurm cpu/0.15.4 gcc/9.2.0 openmpi/3.1.6 vasp/6.1.1-openblas`
  then `srun vasp_std` (also vasp_gam, vasp_ncl). POTCARs: `rcc-potcar <dir> <datasets>`.
- Quantum ESPRESSO 7.5: `module purge; module load slurm cpu/0.21.2a gcc/13.3.0/t46rsdv openmpi/4.1.8/4lddjgq quantum-espresso/7.5/ttgzcf7`
  then `srun pw.x -nk <pools> -in scf.in > scf.out 2>&1`; every QE program (ph.x, hp.x, neb.x, projwfc.x,
  wannier90.x, epw.x, ...) the same way; no gipaw.x here. Older modules have QE 7.0
  (`cpu/0.17.3b gcc/10.2.0/npcyll4 openmpi/4.1.3/oq3qvsv quantum-espresso/7.0/zl3kj67`); use 7.5. Name each
  input `<name>.in` and its output `<name>.out`: the station's check pairs them. Pseudopotentials (UPF;
  don't copy them): SSSP 1.3.0 precision, `pseudo_dir =
  '/expanse/lustre/projects/<project>/<username>/pseudo/SSSP_1.3.0_PBE_precision'` (PBEsol:
  `.../pseudo/SSSP_1.3.0_PBEsol_precision`); the system page names the set. Set `outdir = './outdir'`.
- Task folders are in project space; run the calculation in scratch. job.sh stages with `rcc-stage` and stops the code
  before the time limit with `rcc-stop-before`, both in `/expanse/lustre/projects/<project>/<username>/rcc/bin`:
  ```
  BIN=/expanse/lustre/projects/<project>/<username>/rcc/bin
  TASK="$SLURM_SUBMIT_DIR"; touch "$TASK/RUNNING"; rm -f "$TASK/done"
  trap '$BIN/rcc-stage out scf bands; rm -f "$TASK/RUNNING"' EXIT   # set up first: copy back and clear RUNNING however the job ends
  RUN=$($BIN/rcc-stage in scf bands) || exit 1              # copies inputs, prints the scratch root; stop if that fails
  trap 'exit 143' TERM                                     # time limit: still copy results back
  STOP=$($BIN/rcc-stop-before 20 "$RUN/scf" "$RUN/bands")    # stop the code cleanly 20 min before the limit
  cd "$RUN/scf" && srun vasp_std; cd "$RUN"                 # srun in the foreground, never with &
  kill $STOP 2>/dev/null                                   # after the last program step
  ```
  The margin (20 here) is the `stop:` line of `rcc-usage plan`, at least 15 min (your code's notes say how the code stops).
  QE: the same lines, then `cd "$RUN/scf" && srun pw.x -nk 4 -in scf.in > scf.out 2>&1`.
  List every calculation folder in both calls. Chain steps inside scratch (e.g. copy
  `$RUN/scf/CHGCAR` to `$RUN/bands/`). Only small outputs come back, always including CONTCAR and XDATCAR (OUTCAR, OSZICAR, EIGENVAL,
  vasprun.xml, *.out, ...); WAVECAR/CHGCAR/.save stay in `/expanse/lustre/scratch/<username>/temp_project/rcc/<task>/`,
  which you can read. Scratch is purged eventually; say in your report if something there must be kept.
- Quotas: `lfs quota -h -u $USER /expanse/lustre/projects` and `lfs quota -h -u $USER /expanse/lustre/scratch`.
  Quote them when a job fails on "Disk quota exceeded".
- Python for analysis: `rcc-py` (Python 3.8, numpy 1.20, matplotlib 3.4; no scipy).
- PDFs (e.g. papers in a task's `refs/`) can be read with the Read tool (pages parameter).
- Memory use: Expanse's Slurm accounting doesn't measure memory (`sacct` MaxRSS shows a few MB for a real VASP run). Use VASP's own "Maximum memory used" in OUTCAR, or QE's RAM estimate, which is what `rcc-usage` records.
