# Research Control Center

A Mac app that runs a small computational materials lab with AI agents. An Opus **lab master** plans and
reviews work; **Fock** is a thinking partner for research questions; **Hartree** finds and checks literature;
Sonnet **researchers** set up, triage and analyze DFT calculations (VASP and Quantum ESPRESSO) on your HPC
clusters through Slurm. The lab is drawn as a 3D office: each cluster is a floor, desks are tasks, and every
step that spends compute waits for your click.

This repository is the tool only. Your lab's knowledge (standards, system pages, projects, questions, results,
reading lists, decisions) and your accounts, paths and name stay on your Mac.

## What's in here

| Folder | What it is |
|---|---|
| `app/` | The Mac app (Swift, WebKit): starts the hub and shows the office |
| `hub/` | The hub (`server.py` shell, `actions.py` reloaded on edit) on 127.0.0.1:8765; the agents' launchers (`labmaster`, `fock`, `hartree`); `rcc`, the command line to the clusters; `site_config.py`, which reads your `site.env` |
| `hub/lab/`, `hub/literature/` | Agent roles, permissions and guards (your lab's own data is created next to them as you work) |
| `ui/` | The office (three.js) and its windows: desk cards, Fock, library, slides, projects |
| `cluster/` | The kit deployed to each cluster: the station (Python 3.6 stdlib, checks every 3 min), tools (`rcc-run`, `rcc-stage`, `rcc-context`, `rcc-upf`, `rcc-structure`, ...), the researchers' guard and instructions, and example cluster configs |
| `assets/` | The office's 3D models (Kenney kits) and sounds, and two music tracks: all CC0 or public domain |
| `ARCHITECTURE.md` | How it all fits together: components, a task's life, where state lives, fences |
| `BOUNDARIES.md` | What agents may do on their own, what they must ask about, and what they never do |

## What it needs

- macOS (Apple silicon), Python 3, the Command Line Tools (`xcode-select --install`), and Claude Code (`claude`)
  logged in with a subscription, on your Mac and on each cluster (the researchers run there).
- SSH to each cluster with a ControlMaster connection, so one two-factor login stays open, for example in
  `~/.ssh/config`:
  ```
  Host bouchet
    HostName <the cluster's login host>
    User <your username>
    ControlMaster auto
    ControlPath ~/.ssh/cm-%r@%h:%p
    ControlPersist 8h
  ```
  The `Host` name is the cluster's id everywhere in the tool (`hub/rcc bouchet status`).
- VASP (your own license and POTCARs) and/or Quantum ESPRESSO as modules on the cluster.

## Setting it up

1. **Clone** this repository anywhere on your Mac.
2. **Your name and clusters:** copy `site.example.env` to `site.env` and fill it in.
   - `RCC_OWNER` is the name the agents call you and the office shows (with `RCC_OWNER_PRONOUNS` and a one-line
     `RCC_OWNER_ABOUT` they read about your work).
   - `RCC_CLUSTERS` lists your clusters, first the default. Each needs `RCC_KIT_<CLUSTER>` (where the kit lives
     on the cluster), and may set a label, a place, a floor style (`brick` or `stucco`) and a time zone.
     One cluster is fine, and so are three; the office draws a floor for each.
   - `RCC_PRIVATE` lists strings (usernames, group and allocation names) that must never be published.
3. **Each cluster's settings:** in `cluster/config/clusters/`, make `<cluster>.env` (paths, Python, pseudopotentials),
   `<cluster>.md` (what the researchers need to know: modules, partitions, allocation, how to launch the codes) and
   `<cluster>.resources.json` (partitions and billing, for job sizing). `bouchet.example.*` (Yale's Bouchet) and
   `expanse.example.*` (SDSC Expanse) are working examples to copy; replace the `<netid>`-style placeholders.
4. **Check a cluster** is ready: run `setup/cluster-check.sh` there (login node, then in a short interactive job).
5. **Deploy the kit:** `ssh <cluster>` once in Terminal (log in), then `hub/deploy.sh <cluster>`. It copies the kit,
   fills your name into the researchers' instructions, runs the kit's self-tests there and (re)starts the station.
6. **Build the app:** `app/build.sh` puts *Research Command Center.app* in /Applications, pointing at this folder.
   Open it: it starts the hub and shows the office. (Without the app: `python3 hub/server.py`, then open
   http://127.0.0.1:8765/ui/office.html.)

Then talk to the lab master from the side panel, or `hub/labmaster` in Terminal.

## Making it yours

- **Your lab's specifics for the agents:** the roles in `hub/lab/` are generic; put what is particular to your lab
  in `hub/lab/notes/` (which cluster for what, budgets, validation series; see its README). Standards and system
  pages are written as you work (`hub/lab/STANDARDS.md`, `hub/lab/systems/`).
- **Limits:** `BOUNDARIES.md` lists what agents may do; the guards (`hub/lab/guard.py`, `cluster/hooks/guard.py`)
  enforce it.
- **Music:** two tracks ship. `assets/music/CREDITS.md` lists 67 more public-domain tracks and where to download
  them; drop them (or any audio file) into `assets/music/`, or into `assets/music/lofi/`, `piano/` or `jazz/` for one
  mode. The office plays what it finds.
- **The office:** Yale touches (Handsome Dan, Harkness, pennants; `ui/yale.js`) come with it.

## Keeping your copy private

`hub/tool_backup.py` publishes the tool part of a working lab to a GitHub repository like this one: only committed
tool files and the office's assets, never `site.env`, your cluster configs or the lab's records, and it refuses any
file holding a key, a token, your name or a string from `RCC_PRIVATE`. Keep the lab's full history in a local git
repository that is never pushed.

## Credits

3D models and sounds: [Kenney](https://www.kenney.nl) (CC0). Music: HoliznaCC0, Kimiko Ishizaka and others, CC0 or
public domain (`assets/music/CREDITS.md`). Rendering: [three.js](https://threejs.org) (MIT, `ui/vendor/`).
