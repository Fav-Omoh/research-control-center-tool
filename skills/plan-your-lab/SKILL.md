---
name: plan-your-lab
description: Start here to build your own Research Control Center, a lab of AI agents that plan, run and check computational research on your own computers and clusters, drawn as a 3D office, with a person approving every step that spends compute. Interviews the person about their research, programs, compute and agent tool, agrees a small first version with them, and writes PLAN.md, which says what to build, in what order, and which skill to follow for each part (build-the-office, hub-and-agents, connect-a-cluster). Use when someone has this repository and wants to set up, design, extend or rethink their own lab.
---

# Plan your lab

This repository is a starting kit, not an app. It holds the office's 3D models, sounds and music (`assets/`), a plan
of the building (`docs/layout.md`), the rules that keep a person in charge (`docs/supervision.md`), a menu of what a
lab like this can do (`docs/ideas.md`), and four skills. There is no code: you will write it with the person, for
their research, their computers and their agent tool.

Your job in this skill is to understand what they need and agree a plan, before anyone writes code. The person may be
a scientist in any field, at ease with a terminal or not. Talk to them plainly.

## Ground rules for the whole build

- **The lab stays supervised.** Whatever you build, agents propose and the person decides: every step that spends
  compute or changes results waits for their click (`docs/supervision.md`). Don't build a way around it, even if asked
  for "full autonomy"; explain why and offer a faster click instead.
- **Ask before** anything that spends compute, writes to a cluster, installs software, or changes files outside this
  folder. Never ask for a password, a token or a two-factor code: the person types those themselves.
- **Their lab is private.** Once built, this folder holds their results, names and accounts. Close the way out before
  anything is written (step 1).
- **Check, don't assume.** When a fact can be looked up (an installed version, a cluster's limits, an agent tool's
  flags), look it up or ask; when you're unsure how a tool behaves, read its documentation.

## 1. Make the folder theirs

If this folder is a clone, make pushing impossible before anything private goes in, and keep pulling possible (new
versions of these skills):

```
git remote rename origin upstream
git remote set-url --push upstream no-push
```

Then `git push` fails instead of publishing their lab. Suggest they commit their lab locally as it grows. If they would
rather build somewhere else, copy `assets/`, `docs/` and `skills/` into a new folder.

## 2. Learn about them

A conversation, not a form: a few questions at a time, following what they say. Skip what you can find out yourself.
Cover:

**Their research**
- Their field, and what one piece of computational work looks like: a single run, a parameter sweep, a pipeline, a
  training run.
- How they know a run finished well, and how they know the result is right. What "validating a method" means in their
  work (a convergence test, a benchmark against a known answer, a sample-size test).
- What a week of their work looks like now, and what they would most like help with.

**Their programs**
- Which programs, how they're launched (modules, containers, their own builds), how long runs take, how large the
  outputs are.
- How a program shows success or failure in its outputs, and whether it can stop cleanly before a time limit and
  continue later.
- Licensed files that must never leave the cluster.

**Their compute**
- Where jobs run: a Slurm cluster (most common), another scheduler (PBS, LSF, SGE), a workstation, the cloud. How many.
- How they log in (SSH keys, a two-factor prompt), and whether the cluster allows long-running processes on login
  nodes (many don't; the answer changes the design, `connect-a-cluster` step 3).
- Their allocation or budget, and scratch space rules (purges).

**Their computer and tools**
- Operating system; what's installed (Python, Node, git, a browser).
- Their agent tools. Two questions: which agent will help build the lab (you, probably), and which will run the lab's
  own agents. The second needs a non-interactive mode the hub can call (for example `claude -p`, `codex exec`,
  `gemini -p`), a way to limit what each agent may run, and, for researchers, an installation on the cluster. Ask how
  they pay (a subscription with usage limits, or an API key billed per use): it decides how many agents can run and
  how often.

**What they want from the lab**
- Read `docs/ideas.md` with them and ask which pieces they want now, later or never.
- The office: the 3D building now, or a plain page first and the building later. Names for the agents (I named
  mine after scientists in my field). A floor per cluster, or something else (a floor per project, per instrument).
- Their limits: go through the table in `docs/supervision.md` and fill in their calls.

## 3. Agree a first version

Propose the smallest lab that does real work for them, then grow it. For most people that is: settings in one place,
a hub with a desk page, one cluster with a station, setup and analysis researchers, approvals, and a planner. Say what
it will be able to do when it's done, and roughly how much work each part is.

Things to raise if they apply:
- **No cluster yet:** build against a workstation, or the station's dry-run mode, and connect a cluster later.
- **A login node that forbids background processes:** the station runs from the scheduler's cron (`scrontab`) or from
  the hub over SSH instead.
- **An agent tool without a way to block commands:** the hub and station must carry the limits (only the station
  submits; the researchers' allowed commands kept short), and say so in the plan.
- **API billing:** caps per day on automatic runs, and a usage display, from the start.

## 4. Write PLAN.md

Write `PLAN.md` at the top of their folder, in plain language, and show it to them before moving on:

```
# <Their lab's name>: plan

## Who and what
<their name as the agents should use it, pronouns, one line on their research>

## Decisions
- Computer: ...                      - Agent tool for building: ...
- Lab agents run on: ... (headless command, how limits are enforced, billing)
- Compute: <each cluster: id, scheduler, login, login-node policy, scratch>
- Programs: <each: launch, success marker, clean stop, licensed files>
- Validating a method means: ...
- The office: ...                    - Agent names: ...
- Limits: <their calls from docs/supervision.md>

## First version
1. <piece> (skill: <name>) - <what "done" means for it>
2. ...

## Later
- ...

## Open questions
- ...
```

## 5. Build, one piece at a time

Follow the skill for each piece in the plan's order, with them:

| Piece | Skill |
|---|---|
| The office | `skills/build-the-office/SKILL.md` |
| The hub, the desk, the agents and the lab's memory | `skills/hub-and-agents/SKILL.md` |
| A cluster, its station, job scripts and the researchers | `skills/connect-a-cluster/SKILL.md` |

After each piece: show them it working (a screenshot, a test that passes, a job that ran after their click), tick it
in PLAN.md, and ask before starting the next. When they come back later wanting more, start from PLAN.md.
