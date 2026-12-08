# Research Control Center

A Mac app that runs a small computational research lab with AI agents. An Opus **lab master** plans and reviews
work; **Fock** is a thinking partner for research questions; **Hartree** finds and checks literature; Sonnet
**researchers** set up, triage and analyze jobs on your HPC clusters through Slurm. The lab is drawn as a 3D office:
each cluster is a floor, desks are tasks, and every step that spends compute waits for your click.

## Why I built it

I'm an ab initio theorist. I built this as a DFT lab run with AI agents, and density functional theory is still
where it's most developed: it ships with a DFT pack for VASP and Quantum ESPRESSO. But the setup itself (a planner,
a thinking partner, a literature scout, researchers on your clusters, and a desk where nothing runs without your
say) isn't specific to DFT. I'd like scientists across fields to use it and adapt it: molecular dynamics, climate
and fluid simulations, bioinformatics pipelines, machine-learning training, anything that runs as Slurm jobs.

## Keep it supervised

This is not an autonomous lab, and please don't turn it into one. The agents propose; you decide.

- A researcher's job reaches Slurm only when you click Approve on its desk card; only the station submits it. The
  Builder chat (Claude Code in the office, for the tool itself and for reports) asks before each command in its
  default mode; its auto mode lets Claude Code's safety check pass routine steps, so use the default mode for anything
  that touches a cluster.
- Researchers can't run `sbatch`, `srun` or `mpirun`, can't write outside their task's folder, and can't copy files
  over the network. The lab master can't approve, rerun, accept or cancel anything. Guards enforce this in code, and
  their tests check it (`hub/lab/guard.py`, `cluster/hooks/guard.py`).
- Changes to the lab's standards and memory wait for your approval.

When you adapt the tool, keep every step that spends compute or changes results waiting for a person.
`BOUNDARIES.md` lists what agents may do on their own, what they must ask about, and what they never do.

This repository is the tool only. Your lab's knowledge (standards, system pages, projects, questions, results,
reading lists, decisions) and your accounts, paths and name stay on your Mac.

## What's in here

| Folder | What it is |
|---|---|
| `app/` | The Mac app (Swift, WebKit): starts the hub and shows the office |
| `hub/` | The hub (`server.py` shell, `actions.py` reloaded on edit) on 127.0.0.1:8765; the agents' launchers (`labmaster`, `fock`, `hartree`); `rcc`, the command line to the clusters; `site_config.py`, which reads your `site.env` |
| `hub/lab/`, `hub/literature/` | Agent roles, permissions and guards (your lab's own data is created next to them as you work) |
| `ui/` | The office (three.js) and its windows: desk cards, Fock, Hartree, the builder, library, slides, projects |
| `cluster/` | The kit deployed to each cluster: the station (Python 3.6, standard library only, checks every 3 min), tools (`rcc-run`, `rcc-stage`, `rcc-usage`, ...), the researchers' guard and instructions, the DFT pack, and a cluster config template |
| `assets/` | The office's 3D models (Kenney kits) and sounds, and two music tracks: all CC0 or public domain |
| `setup/` | Setting it up: `GUIDE.md`, which any AI coding agent (or you) can follow, its checks in `scripts/`, `cluster-check.sh` for each cluster, and `adapting.md` for deeper support of your own code. `AGENTS.md` and a Claude Code skill (`/rcc-setup`) point agents to the guide |
| `ARCHITECTURE.md` | How it all fits together: components, a task's life, where state lives, fences |
| `BOUNDARIES.md` | What agents may do on their own, what they must ask about, and what they never do |

## Your kind of research

Each task names a **code**, which tells the station how to judge its job:

- **`script`: any program.** A simulation, a training run, an analysis pipeline. The job counts as finished when Slurm
  says COMPLETED and its job script wrote a `done` marker as its last line. Whether the result is right is for the
  analysis researcher, the lab master and you to judge. The office, approvals, Fock, Hartree and the lab's memory all
  work the same for any field.
- **The DFT pack: `vasp` and `qe`.** The station reads VASP and Quantum ESPRESSO outputs to decide whether a run
  converged, stops them cleanly before the time limit, and sizes jobs from past runs. Researchers get
  pseudopotential tools, structure exports and a 3D structure viewer. Labs that don't run DFT never call these.

Every task also names a **system**: the method and settings the lab has validated (for DFT, a code, a functional and
a pseudopotential set). Until a system's validation task is done, other tasks on it need your override. For your own
code, the validation might be a resolution or sample-size test, or a benchmark against a known answer.

For deeper support of your own code (a check that reads its outputs, clean stops, sizing from past runs),
`setup/adapting.md` maps the pieces to change and the order to change them in.

## What it needs

- macOS (Apple silicon), Python 3.9 or newer, the Command Line Tools (`xcode-select --install`), and Claude Code
  (`claude`) signed in with a subscription, on your Mac and on each cluster (the researchers run there).
- SSH to each cluster with a ControlMaster connection, so one two-factor login stays open, for example in
  `~/.ssh/config`:
  ```
  Host mycluster
    HostName <the cluster's login host>
    User <your username>
    ControlMaster auto
    ControlPath ~/.ssh/cm-%r@%h:%p
    ControlPersist 8h
  ```
  The `Host` name is the cluster's id everywhere in the tool (`hub/rcc mycluster status`).
- Your programs on the cluster, as modules or in your own folders. For the DFT pack: VASP (your own license and
  POTCARs) and/or Quantum ESPRESSO.

## Setting it up with an AI coding agent

`setup/GUIDE.md` walks an AI coding agent through setting the tool up with you: Claude Code, Codex, Gemini CLI,
Cursor, or any other that can read files and run commands. The agent asks about your research, your programs and your
clusters, fills in the settings with you, and goes through the steps one at a time, checking each with the scripts in
`setup/scripts/`. The guide tells it to ask before anything that spends compute, writes to a cluster or installs
software, and to leave logins and passwords with you.

```
git clone <this repository's URL> research-control-center
cd research-control-center
```

Start your agent in that folder and tell it your situation, for example:

> Read setup/GUIDE.md and help me set up the Research Control Center for my research. I run molecular dynamics of
> membrane proteins with GROMACS on my university's Slurm cluster, which I log in to with ssh and a two-factor
> prompt. Ask me what you need to know.

Agents that read `AGENTS.md` find the guide on their own, and in Claude Code `/rcc-setup` starts it. It also helps
later: adding a cluster, or giving your own code deeper support. Whichever agent sets it up, the lab's own agents run
on Claude Code (see "What it needs").

## Setting it up by hand

`setup/GUIDE.md` works as a checklist for you as well. In short:

1. **Clone** this repository anywhere on your Mac, and check the Mac: `bash setup/scripts/check_mac.sh --tests`.
2. **Your name and clusters:** copy `site.example.env` to `site.env` and fill it in.
   - `RCC_OWNER` is the name the agents call you and the office shows (with `RCC_OWNER_PRONOUNS` and a one-line
     `RCC_OWNER_ABOUT` they read about your work).
   - `RCC_CLUSTERS` lists your clusters, the default first. Each needs `RCC_KIT_<CLUSTER>` (where the kit lives on
     the cluster), and may set a label, a place, a floor style (`brick` or `stucco`) and a time zone. One cluster is
     fine, and so are three; the office draws a floor for each.
   - `RCC_PRIVATE` lists strings (usernames, group and allocation names) that must never be published.

   Check it: `python3 setup/scripts/check_setup.py`.
3. **Check a cluster** is ready: run `setup/cluster-check.sh` there (login node, then in a short interactive job).
   It also prints the facts step 4 needs: partitions and limits, your accounts, quota and module commands.
4. **Each cluster's settings:** in `cluster/config/clusters/`, copy the three `cluster.example.*` files to `<id>.env`
   (paths, Python, the sandbox), `<id>.md` (what the researchers need to know: account, partitions, modules, how to
   launch your programs, the job script pattern) and `<id>.resources.json` (partitions and billing, for job sizing),
   and fill in the `<placeholders>`. Check them with `python3 setup/scripts/check_setup.py <id>`, and try the job
   script pattern on your Mac first: `python3 setup/scripts/try_job.py <id> --fake <your program>`.
5. **Deploy the kit:** `ssh <cluster>` once in Terminal (log in), then `hub/deploy.sh <cluster>`. It copies the kit,
   fills your name into the researchers' instructions, runs the kit's self-tests there (read their lines) and
   restarts a running station. The first time, start it: `hub/rcc <cluster> start`.
6. **Build the app:** `app/build.sh` puts *Research Command Center.app* in /Applications, pointing at this folder.
   Open it: it starts the hub and shows the office. (Without the app: `python3 hub/server.py`, then open
   http://127.0.0.1:8765/ui/office.html.)
7. **Standards and a first system:** a new lab has no `hub/lab/STANDARDS.md` and no system pages, and every task
   names a system. Write a short STANDARDS.md (what a system is in your work, how you validate one, your defaults),
   then ask the lab master for a first system page and its validation task.

Then talk to the lab master from the side panel, or `hub/labmaster` in Terminal.

## Making it yours

- **Your lab's specifics for the agents:** the roles in `hub/lab/` are generic; put what is particular to your lab
  in `hub/lab/notes/` (which cluster for what, budgets, validation habits; see its README). Standards and system
  pages are written as you work (`hub/lab/STANDARDS.md`, `hub/lab/systems/`).
- **Limits:** `BOUNDARIES.md` lists what agents may do; the guards (`hub/lab/guard.py`, `cluster/hooks/guard.py`)
  enforce it.
- **Music:** two tracks ship. `assets/music/CREDITS.md` lists 67 more public-domain tracks and where to download
  them; drop them (or any audio file) into `assets/music/`, or into `assets/music/lofi/`, `piano/` or `jazz/` for one
  mode. The office plays what it finds.
- **The office:** `RCC_THEME="yale"` in `site.env` adds Yale touches (Handsome Dan, Harkness Tower, pennants;
  `ui/yale.js`). Your own touches go in `ui/local.js`, which the office loads if it exists and which is never
  published (see ARCHITECTURE.md).

## Keeping your copy private

Once it's set up, this folder holds your lab: results, threads, memory, standards and `site.env`. If you cloned it
from GitHub, close the way out before you fill anything in:

```
git remote rename origin upstream
git remote set-url --push upstream no-push
```

`git pull upstream main` still brings tool updates, and a `git push` fails instead of sending your lab anywhere.
Commit your lab locally as you work.

`hub/tool_backup.py` publishes the tool part of a working lab to a GitHub repository like this one: only committed
tool files and the office's assets, never `site.env`, your cluster configs or the lab's records, and it refuses any
file holding a key, a token, your name or a string from `RCC_PRIVATE`.

## License

MIT (`LICENSE`): use it, change it and share it; keep the license notice in copies. The models, sounds and music in
`assets/` and the libraries in `ui/vendor/` keep their own licenses (below).

## Credits

3D models and sounds: [Kenney](https://www.kenney.nl) (CC0). Music: HoliznaCC0, Kimiko Ishizaka and others, CC0 or
public domain (`assets/music/CREDITS.md`). Rendering: [three.js](https://threejs.org) and
[KaTeX](https://katex.org) (MIT, `ui/vendor/`).
