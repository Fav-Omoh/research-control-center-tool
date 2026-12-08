
# This cluster: Yale Bouchet

<!-- An example (hub/deploy.sh sends <cluster>.md to the cluster as the researchers' cluster notes): copy to
     bouchet.md and fill in your paths. -->

- Partition `day` (24 h max) unless the brief says otherwise; size jobs like the template.
- VASP 6.4.2: `module purge; module load VASP/6.4.2-iomkl-2022b-Wannier90`, then `mpirun vasp_std`.
  POTCARs: `rcc-potcar <dir> <datasets>`.
- Quantum ESPRESSO 7.5: `module purge; module load QuantumESPRESSO/7.5-foss-2024a`, then
  `mpirun -np $SLURM_NTASKS bash -c 'exec pw.x -nk <pools> -in scf.in' > scf.out 2>&1`; every QE program (ph.x,
  hp.x, neb.x, projwfc.x, wannier90.x, epw.x, gipaw.x, ...) the same way. Keep the `bash -c` wrapper: this module's
  Open MPI (5.0.x before 5.0.6) reads flags after the program as its own (`mpirun pw.x -nk 4` fails in seconds with
  "unrecognized option --nk"; seen in the first QE runs). Name each input `<name>.in` and its output `<name>.out`:
  the station's check pairs them. Pseudopotentials (UPF; don't copy them): SSSP 1.3.0 precision,
  `pseudo_dir = '/home/<netid>/project_<pi_group>/<netid>/pseudo/SSSP_1.3.0_PBE_precision'` (PBEsol:
  `.../pseudo/SSSP_1.3.0_PBEsol_precision`); the system page names the set.
- Task folders are in project space; run the calculation in scratch. job.sh stages with `rcc-stage` and stops the code
  before the time limit with `rcc-stop-before`, both in `/home/<netid>/project_<pi_group>/<netid>/rcc/bin`:
  ```
  BIN=/home/<netid>/project_<pi_group>/<netid>/rcc/bin
  TASK="$SLURM_SUBMIT_DIR"; touch "$TASK/RUNNING"; rm -f "$TASK/done"
  trap '$BIN/rcc-stage out scf bands; rm -f "$TASK/RUNNING"' EXIT   # set up first: copy back and clear RUNNING however the job ends
  RUN=$($BIN/rcc-stage in scf bands) || exit 1              # copies inputs, prints the scratch root; stop if that fails
  trap 'exit 143' TERM                                     # time limit: still copy results back
  STOP=$($BIN/rcc-stop-before 20 "$RUN/scf" "$RUN/bands")    # stop the code cleanly 20 min before the limit
  cd "$RUN/scf" && mpirun vasp_std; cd "$RUN"                 # mpirun in the foreground, never with &
  kill $STOP 2>/dev/null                                   # after the last program step
  ```
  The margin (20 here) is the `stop:` line of `rcc-usage plan`, at least 15 min (your code's notes say how the code stops).
  QE: the same lines, then `cd "$RUN/scf" && mpirun -np $SLURM_NTASKS bash -c 'exec pw.x -nk 4 -in scf.in' > scf.out 2>&1` (outdir
  `./outdir` stays in scratch).
  List every calculation folder in both calls (`.` for a task with no subfolders). Chain steps inside
  scratch (e.g. copy `$RUN/scf/CHGCAR` to `$RUN/bands/`). Only small outputs come back, always including CONTCAR and XDATCAR (OUTCAR, OSZICAR,
  EIGENVAL, vasprun.xml, *.out, ...); WAVECAR/CHGCAR and QE's outdir stay in `/nfs/roberts/scratch/<pi_group>/<netid>/rcc/<task>/`,
  which you can read. Scratch is purged after 30 days and not backed up: say in your report if a file
  there must be kept. 
- Quotas (home, project, scratch: used and limit): `getquota`. Quote it when a job fails on "Disk quota exceeded".
- Python for analysis: `rcc-py` (numpy, scipy, matplotlib).
- PDFs (e.g. papers in a task's `refs/`) can be read with the Read tool (pages parameter).
