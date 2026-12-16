# Research Control Center

Build your own lab of AI agents for computational research: a planner, a thinking partner, a literature scout, and
researchers on your clusters who set up, triage and analyse your jobs, drawn as a 3D office where every step that
spends compute waits for your click.

![The office: a building with a floor per cluster, researchers at desks, and the agents' offices on top](docs/images/overview.jpg)

## What this is

Not an app to install. It's a starting kit for building your own with an AI coding agent:

- **The office's models, sounds and music** (`assets/`): Kenney's 3D kits and sound effects, and two music tracks,
  all free to use.
- **A plan of the building** (`docs/layout.md`): floors, rooms, furniture, people, light and sound, in words and
  numbers, with pictures of it built.
- **Four skills** (`skills/`) your agent follows with you: plan your lab, build the office, build the hub and the
  agents, connect a cluster.
- **The rules that keep you in charge** (`docs/supervision.md`) and **a menu of what a lab like this can do**
  (`docs/ideas.md`).

There's no application code. Your agent writes it with you, for your research, your computers and your agent tool.

The lab you build doesn't run AI models itself: it starts your agent tool for each of its agents, and decides when
they run, what they may do and what waits for you.

## Why I built it, and why it's shared this way

I'm an ab initio theorist. I built a lab like this for my own work: density functional theory on two Slurm clusters,
with agents that plan calculations, set them up, check them, triage the failures and analyse the results, while I
approve every job. It's the way I work now, and I'd like scientists in any field to have one: molecular dynamics,
climate and fluid simulations, bioinformatics pipelines, machine-learning training, anything that runs as jobs.

My own copy grew around my research, my clusters and my habits, and yours should grow around yours. So instead of my
code, this repository shares what took longest to get right: the office's design, how the pieces fit together, where
the lines between agents and people sit, and what I learned building it. Your agent does the rest with you.

## Keep it supervised

This is not an autonomous lab, and please don't build one from it. The agents propose; you decide.

- A job reaches the scheduler only after you click Approve, and only a small program on the cluster submits it.
- Researchers can't submit jobs, write outside their task's folder or copy files over the network. The planner can't
  approve, rerun, accept or cancel anything. Those limits live in code, with tests, not only in prompts.
- Changes to the lab's standards and memory wait for your approval.

`docs/supervision.md` has the full list and how to hold it in code. The skills follow it.

## Getting started

```
git clone <this repository's URL> my-lab
cd my-lab
git remote rename origin upstream
git remote set-url --push upstream no-push
```

The last two lines keep your lab private: `git pull upstream main` still brings new versions of the skills, and a
`git push` fails instead of publishing your results.

Start your AI coding agent in that folder and tell it about your work, for example:

> Read skills/plan-your-lab/SKILL.md and help me build my own research control center. I run molecular dynamics of
> membrane proteins with GROMACS on my university's Slurm cluster, which I log in to with ssh and a two-factor
> prompt. Ask me what you need to know.

The skills are plain Markdown in the open `SKILL.md` format. Agents that support skills find them on their own
(`.agents/skills/` and `.claude/skills/` point to `skills/`), agents that read `AGENTS.md` or `CLAUDE.md` are pointed
to them, and any agent can simply be told to read one. The plan skill asks about your research, programs, clusters and
agent tool, agrees a small first version with you, and writes `PLAN.md`; then you build it piece by piece.

## What you'll need

- **A computer** for the hub and the office. I use a Mac; nothing here requires one.
- **An AI coding agent:** see "Which agent tool" below. The plan skill helps you choose, and weighs subscriptions
  against pay-per-use.
- **Somewhere to compute:** a Slurm cluster you reach by SSH is the common case; other schedulers, a workstation or the
  cloud work too.
- **Your programs** on it.

## Which agent tool

Any, not only Claude. You need one in two roles, and they can be different tools (build with Cursor, run the lab on
Codex):

- **To build the lab:** any coding agent that reads files and runs commands: Claude Code, Codex, Gemini CLI, Cursor
  and others.
- **To run the lab's own agents:** one that has a non-interactive mode the hub can start (for example `claude -p`,
  `codex exec` or `gemini -p`), and a way to limit what each agent may run. For the researchers, it must also be
  installed on your cluster, with network access. If your tool can't check each command before it runs, the lab still
  keeps you in charge: only the station submits jobs, and only after your click.

## What my lab looks like

| | |
|---|---|
| ![The top floor: your desk, the planner, the thinking partner and the literature scout](docs/images/floor-hq.jpg) | ![A cluster floor: researchers at desks, jobs on the racks](docs/images/floor-alpha.jpg) |
| ![The lobby, where researchers take a break while their jobs run](docs/images/floor-lobby.jpg) | ![The office at night](docs/images/night.jpg) |

The top floor holds my desk, the planner (my "lab master"), the thinking partner ("Fock") and the literature scout
("Hartree"), the task board and the lab's memory as a shelf of binders. Each cluster has a floor of eight researchers,
named after pioneers of my field, and a server room whose lights are the jobs. Researchers whose jobs are running go
down to the lobby to play ping-pong. `docs/ideas.md` lists everything it does.

## License

MIT (`LICENSE`) for the docs and skills: use them, change them and share them. The models, sounds and music in
`assets/` keep their own licenses (below).

## Credits

3D models and sound effects: [Kenney](https://www.kenney.nl) (CC0; the license is in each kit's folder). Music:
HoliznaCC0 and Kimiko Ishizaka (CC0); `assets/music/CREDITS.md` lists 67 more public-domain tracks and where to find
them.
