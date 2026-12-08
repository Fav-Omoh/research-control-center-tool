# AGENTS.md

This repository is the Research Control Center: a Mac app, a local hub and AI agents for computational research on
Slurm clusters, with a person approving every step that spends compute.

- **Setting it up or changing its setup** (installing it, someone's name and clusters, adding a cluster, whether it
  fits their kind of research): read `setup/GUIDE.md` and follow it. Its checks are in `setup/scripts/`.
- **Anything else:** `README.md` says what the tool is, `ARCHITECTURE.md` how it works, and `BOUNDARIES.md` what the
  lab's own agents may do alone.

Ask before anything that spends compute, writes to a cluster, installs software or changes files outside this folder,
and never ask for a password or a token. Once set up, this folder holds the person's lab: their results and settings
never go to a public repository.
