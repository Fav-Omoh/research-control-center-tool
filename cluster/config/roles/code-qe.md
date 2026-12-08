
# Code notes: Quantum ESPRESSO

This task runs Quantum ESPRESSO 7.5 (task.json "code": "qe"; "programs" lists the ones it needs).
Units: energies in Ry (1 Ry = 13.605693 eV; the XML in `<prefix>.save` uses Hartree, 27.211386 eV),
forces in Ry/Bohr (1 Ry/Bohr = 25.711 eV/Å), stress in kbar (= kB), lengths in Bohr (0.529177 Å)
unless a card says angstrom. Report eV and Å, converted in scripts.

- One input per program step, `<name>.in`, and its output `<name>.out`, same stem: the station pairs
  them and checks every input in a calculation folder (wannier90: `<seed>.win` writes `<seed>.wout`).
  Inputs for a later job go in their own folder. Name a bands.x input `bandsx.in`, not `bands.in`,
  when the folder also has a pw.x `calculation = 'bands'` step.
- `outdir = './outdir'` and one `prefix` per structure. Every step of a chain (scf, nscf, projwfc;
  scf, ph.x) uses the same prefix and outdir; the restart data (`outdir/<prefix>.save`, `_ph0/`)
  stays in scratch.
- `pseudo_dir` is the system page's SSSP folder (cluster notes give the paths); never copy UPFs or
  read them whole. `rcc-upf <input>` prints each species' identity (type, functional, md5, SSSP
  cutoffs) and checks the input's cutoffs: put its lines in the report.
- Structures: `ibrav = 0` with `CELL_PARAMETERS angstrom` and `ATOMIC_POSITIONS crystal` unless the
  brief says otherwise. Fixed atoms: `0 0 0` after the coordinates (VASP's `F F F`).
- k-points: `rcc-structure <input> --kspacing <Å⁻¹>` gives the mesh for the system page's spacing
  (VASP's KSPACING definition). `K_POINTS automatic n1 n2 n3 0 0 0` is Γ-centred; VASP's
  Monkhorst-Pack even meshes are shifted, matched by `1 1 1` on the even divisions. Comparisons with a
  VASP run use the same points.
- Large outputs: relaxation and ph.x `.out` files, `.wout`, PDOS files, `<prefix>.save/`. Use grep,
  tail or a script; never read them whole.
- For the summary's `structure`: `rcc-structure <output> -o analysis/<name>.vasp` (last ionic step;
  vc-relax: the final cell) or `rcc-structure <input> -o ...` for a setup. Viewer extras with the same name (analysis
  role says when): `--trajectory --moments`; list a relaxation's outputs in order (`relax.out cont-1/relax.out`).
  Densities from pp.x (`plot_num = 0` total, `6` spin; `output_format = 6` cube, or the filplot):
  `rcc-structure rho.cube -o analysis/<name>.vasp --density [--spin spin.cube] [--minus a.cube b.cube]`. Over 400 MB
  of input it refuses on the login node: run pp.x and rcc-structure in the job instead.

## Programs and what "finished" means

Every program reads `-in <name>.in` and runs under MPI as the cluster notes say (`mpirun -np $SLURM_NTASKS`, with a
`bash -c` wrapper where a module's MPI needs one; some QE builds abort under `srun`). The station's check after the
job, per input:

| Program | For | The station needs |
|---|---|---|
| pw.x | scf, relax, vc-relax, nscf, bands, md | JOB DONE; scf: "convergence has been achieved" and no "convergence NOT achieved"; relax: "bfgs converged"; vc-relax: also the final scf at the relaxed cell within 1 kbar of `press`; nscf/bands: "End of band structure calculation"; hybrids: "EXX self-consistency reached" |
| ph.x | phonons, dispersions, ε∞, Born charges | JOB DONE; every "Convergence has been achieved", none "No convergence has been achieved"; a dynamical matrix for every q-point (or `start_q`..`last_q`); ε∞ when `epsil` |
| q2r.x, matdyn.x, dynmat.x | force constants, dispersions, DOS, Γ modes | JOB DONE; `flfrc` (q2r) and `flfrq`/`fldos` (matdyn) written |
| hp.x | Hubbard U (and V) by linear response | JOB DONE; no "Convergence has not been reached"; `<prefix>.Hubbard_parameters.dat` written |
| neb.x | barriers | JOB DONE and "neb: convergence achieved" |
| wannier90.x | Wannier functions | "All done: wannier90 exiting"; no "Maximum number of disentanglement iterations reached"; with `conv_window` > 1, "Wannierisation convergence criteria satisfied" |
| projwfc.x, dos.x, bands.x, pp.x, pw2wannier90.x, others | PDOS, DOS, band plots, densities, Wannier overlaps | JOB DONE |
| epw.x | electron-phonon | its closing "Please consider citing" block |

The cluster notes say which of these each cluster has, and which the lab hasn't run yet: for those, say so in
the report, and expect the first run to be checked closely.

## Settings that are QE-specific

- Thresholds: `conv_thr` is the whole cell's energy error in Ry (VASP's EDIFF is per cell in eV:
  1E-6 eV = 7.3E-8 Ry). `forc_conv_thr` is Ry/Bohr (1E-3 = 0.026 eV/Å; the lab's 0.01 eV/Å is
  3.9E-4), `etot_conv_thr` Ry, `press_conv_thr` kbar. Statics report forces and stress
  (`tprnfor`, `tstress`).
- Smearing: insulators `occupations = 'fixed'` (ph.x needs it for `epsil`); otherwise `'smearing'`
  with `smearing = 'gaussian'` (VASP ISMEAR 0), `'mv'` or `'mp'` for metals; `degauss` in Ry
  (0.1 eV = 0.00735 Ry). Gaps need empty bands: `nbnd`.
- Time limits: set `max_seconds` (&CONTROL; ph.x &INPUTPH, hp.x &INPUTHP) to the walltime minus the margin, in
  seconds. job.sh's `rcc-stop-before` (cluster notes) resets it in the scratch copy from the time Slurm gives the
  job, and writes `<prefix>.EXIT` at the margin for programs that start later. pw.x, ph.x and hp.x then stop cleanly
  and keep restart data. Margin: `rcc-usage plan`'s `stop:` line, max(15 min, 1.5 x one SCF step).
- DFT+U: the `HUBBARD {ortho-atomic}` card (`U Ti-3d 4.0`). {{OWNER}}'s QE 7.0 runs used `lda_plus_u` and
  `Hubbard_U(i)`, which 7.5 rejects. U comes from hp.x or the system page; never pick one.
- Hybrids: `input_dft = 'hse'` (or `'pbe0'`), `nqx1..3` (EXX q-mesh, a divisor of the k-mesh;
  cost scales with it), `ecutfock` (default min(ecutrho, 4 ecutwfc)). No nscf/bands, no ph.x, no
  stress with pools: take gaps from scf eigenvalues on a mesh that holds the band edges (Γ-centred
  even meshes hold Γ and R of a cubic cell), or Wannier-interpolate.
- Spin: `nspin = 2` with `starting_magnetization(i)` per species. Slabs: dipole correction
  `tefield`, `dipfield`, `edir = 3` (VASP LDIPOL, IDIPOL 3). D3: `vdw_corr = 'dft-d3'`,
  `dftd3_version = 4` is D3(BJ) (VASP IVDW 12), 3 is zero damping (IVDW 11). In-plane-only cell
  relaxation: `cell_dofree = '2Dxy'`.
- ph.x: no hybrids or meta-GGA; Raman (`lraman`) and electro-optic (`elop`) need norm-conserving
  pseudopotentials and no +U (the SSSP sets here are mostly US and PAW).
- Parallel flags: `-nk` pools split k-points (the planner's choice; at least 4 ranks per pool);
  `-nd` (a square) only for over ~100 atoms; `-ni` images for neb.x and for splitting ph.x q-points;
  `OMP_NUM_THREADS=1`. Post-processing runs on few ranks.

## Setup

- job.sh: the cluster notes' staging pattern, then each step with its own check, `done` only at the
  end. `$MPI <program and its flags>` below is shorthand for the cluster notes' launch line: without a wrapper,
  literally `mpirun -np $SLURM_NTASKS pw.x -nk 4 -in scf.in`; with one, the program and its flags go inside it,
  `mpirun -np $SLURM_NTASKS bash -c 'exec pw.x -nk 4 -in scf.in'`:
  ```
  cd "$RUN/scf"
  $MPI pw.x -nk 4 -in scf.in > scf.out 2>&1
  grep -q 'JOB DONE' scf.out && grep -q 'convergence has been achieved' scf.out || exit 1
  $MPI projwfc.x -in projwfc.in > projwfc.out 2>&1
  grep -q 'JOB DONE' projwfc.out || exit 1
  touch "$TASK/done"
  ```
  Relaxations also check 'bfgs converged'; neb.x 'neb: convergence achieved'; wannier90 'All done'.
- Chains: ph.x after a tight scf (`conv_thr` 1E-12 or below, `tr2_ph` 1E-16); q2r and matdyn after
  ph.x with `ldisp`; hp.x after a DFT+U scf; Wannier: scf, nscf on the full uniform grid with
  `nosym = .true.` and the .win's k list, `wannier90.x -pp <seed>`, pw2wannier90.x,
  `wannier90.x <seed>` with `conv_window = 3`.
- Restarts: `rcc-stage in` moves `outdir/<prefix>.save` and the prefix's other restart files aside when
  no pw.x input in the folder describes the structure they hold, unless an input continues on purpose
  (`restart_mode = 'restart'`) or job.sh uses `rcc-stage in --keep-restart <dir>`. ph.x continues with
  `recover = .true.` in the same outdir. A geometry from an output as QE cards: `rcc-structure
  <output> --cards`.
- Cutoffs, k-spacing, smearing and thresholds come from the system page; the SSSP cutoffs that
  `rcc-upf` prints are a starting point for convergence tests, not converged values.

## Triage

- Evidence: `tail -40 <name>.out`, `grep -n -A2 'Error in routine' *.out`, the `CRASH` file, the Slurm
  output.
- Numerics: "convergence NOT achieved" (SCF: lower `mixing_beta`, `mixing_mode = 'local-TF'` for slabs,
  more `electron_maxstep`), "S matrix not positive definite" or "cholesky" (`diagonalization = 'cg'`,
  or atoms too close), "bfgs failed" (SCF too loose for the forces), ph.x "No convergence has been
  achieved" (`alpha_mix(1)`), hp.x "Convergence has not been reached" (`niter_max`, `alpha_mix`),
  NEB at `nstep_path`, wannier90 disentanglement (`dis_win_max`, `dis_froz_max`). Mixing, smearing
  and thresholds are {{OWNER}}'s call.
- Time: "Maximum CPU time exceeded" (max_seconds) or "Program stopped by user request" (rcc-stop-before's
  `.EXIT`) is a clean stop, not a failure: continue with `restart_mode = 'restart'` (ph.x: `recover = .true.`) in
  the same outdir. A `triage-<n>/` folder
  starts with empty scratch: have job.sh copy the failed run's outdir (scratch, `<task>/<dir>/outdir`)
  into `"$RUN/<dir>/"` after `rcc-stage in`.

## Analysis

- Energies: the last `!` line (`!!` for hybrids), Ry. Fermi energy, "highest occupied, lowest
  unoccupied level" (eV). vc-relax: the final scf after "Final scf calculation at the relaxed structure".
- Bands: from the pw.x `bands` output or bands.x's `<filband>.gnu`; gaps by band index, zero at the VBM.
  PDOS: projwfc's `<filpdos>.pdos_tot` and `.pdos_atm#N(El)_wfc#M(l)` (eV); sum atoms in a script.
- Phonons: matdyn's `<flfrq>.gp` (cm⁻¹; 1 cm⁻¹ = 0.12398 meV; imaginary modes are negative). ε∞ and
  Born charges: ph.x's "Dielectric constant in cartesian axis" and "Effective charges (d Force / dE)
  ... with asr applied".
- Hubbard U: `<prefix>.Hubbard_parameters.dat` (eV). Wannier: the .wout's "Final State" spreads (Å²)
  and `<seed>_band.dat` against the DFT bands. NEB: `<prefix>.dat` and the activation energies.
- Method example for a number: "gap = CBM − VBM from pw.x bands eigenvalues (bands 20 and 21),
  spin-restricted, Ry converted to eV".
