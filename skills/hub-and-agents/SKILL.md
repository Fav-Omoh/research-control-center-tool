---
name: hub-and-agents
description: Build the lab's hub and its agents. The hub is a small local server on the person's computer that keeps the lab's state, serves the office, takes their approvals and runs the agents: a planner, a thinking partner, a literature scout, plus the instructions for researchers on the clusters, each with limits held in code. Works with any agent tool that has a non-interactive mode. Use when someone wants the lab to do real work (tasks, desk cards, approvals, agent roles, the lab's memory), or wants to add, change or remove an agent.
---

# The hub and the lab's agents

Read `PLAN.md` (from `skills/plan-your-lab/`), `docs/supervision.md` and `docs/ideas.md` first. This skill describes
how my lab is put together and why; build the parts the person chose, in their language and their agent tool.

```
 the person's computer                                       each cluster
 ───────────────────────────────────────────                 ─────────────────────────────────
 the office (browser) ── polls state ──▶ hub                 station (plain code, every few min)
                      ── clicks ───────▶ │                      ▲ reads approvals from run/inbox/
                                         │ ── ssh: status ──────┤ checks jobs, starts researchers
                                         │ ── ssh: approvals ──▶│
                                         │ ◀─ rsync: reports ───┤ tasks/<id>/ (one folder per task)
                                         ├─ planner                researchers (agents), one per step
                                         ├─ thinking partner
                                         └─ literature scout
```

## 1. Settings in one place

One settings file holds everything personal: the person's name, pronouns and a line about their work; the clusters in
order (id, label, place, floor style, time zone, where the cluster kit lives); strings that must never be published
(usernames, group and account names). Agent prompts say `{{OWNER}}`, `{{CLUSTERS}}` and similar, filled in each time a
prompt is built; code reads the settings. Then no name or cluster is written into code or prompts, and the code could
be shared without the lab. Keep a filled-in example with made-up values beside it.

## 2. The hub

A small web server; the standard library of Python (or Node) is enough.
- **Local only:** bind to 127.0.0.1. Serve the office and the lab's small files on GET. Every POST (an action) needs a
  per-run token the page fetches from the hub, and a local `Origin`. Append every action to an action log.
- **The state document:** rebuild it every minute and right after any action, and replace the file in one step (write
  a temporary file, then rename). The office polls it (`skills/build-the-office/`, step 3). It gathers each cluster's
  status, the tasks, what waits on the person, and each agent's activity. A cluster that doesn't answer shows as
  offline; the rest of the lab keeps working.
- **One command line to the clusters** (mine is `rcc <cluster> status | approve | cancel | ...`) wrapping SSH, used by
  the hub's buttons and, for a safe subset, by the agents.
- **Agent slots:** one run per agent at a time, with a queue (the person's requests first, oldest first, then
  automatic work).
- **Banners** on the computer for news worth an interruption (results ready, something waits for you), and a list of
  them in the office.
- **A dry-run mode** for testing: the hub on another port, on copies of the state, printing cluster commands instead of
  running them. Use it for every change you can't test otherwise.
- **Edits without restarts** (optional, but my lab's best decision): keep the server shell tiny and reload the module
  holding the actions whenever it changes, keeping the last good version if a new one fails to load.

## 3. Tasks

A task's life in my lab, with the person's clicks in bold:

1. **Plan:** the person asks the planner; the planner writes a plain plan, then a draft (a folder with `BRIEF.md` and
   `task.json`: the program, cluster, method, and the steps).
2. **Create:** the hub checks the draft (its method is validated, or the person overrides), gives it an id
   (`<PROJECT><NNN>`, or `LAB<NNN>`), and copies it to the cluster.
3. **Setup:** the station starts a setup researcher, who writes inputs, the job script and a report.
4. **Approve:** the planner reviews the setup and writes the desk card; the hub sends an approval to the station,
   which submits the job.
5. **Check:** when the job ends, the station checks it in code (`skills/connect-a-cluster/`).
6. **Next:** success goes to an analysis researcher; failure to triage, which proposes a fix that waits for
   **approval**. After two failed fixes in a row, the task waits for the person.
7. **Close:** the planner reviews the analysis; the person **accepts** the result.

Statuses: `new`, `queued`, `working`, `job_running`, `waiting_owner`, `done`, `cancelled`. Every report starts with a
Status line, `READY`, `NEEDS_DECISION` or `BLOCKED`, which the hub and the station read.

## 4. The desk

A side panel beside the office (or, in a first version, the whole page): a card for each task that needs the person.
A card says what was done, what is asked, and the planner's verdict, and has the choices that fit: Approve, Reply (a
note to the next step), Review again, Accept, Cancel. On an approval card, show the resources asked for against what
similar past jobs used. Keep a timeline per task (who did what, newest first, one line each, the full text on a click).
Mark a card out of date when something happened after it was written (a job ended, a report arrived), with a button
to have it reviewed again.

## 5. Running an agent, whatever the tool

Each agent is a launcher script the hub calls:
1. Build the system prompt for this run: the role file, the lab's settings filled in, and only the memory and pages
   this kind of run needs (a lean prompt is a better prompt).
2. Start the agent tool in its non-interactive mode in the right folder, with this role's permissions, and an
   environment variable that marks the process as this agent (the guards and the command line read it).
3. Keep a log per run; stream the output for agents the person chats with; keep the session id so a conversation
   resumes.
4. When it ends, record what it did (files written, tasks touched) for the next run's prompt.

Examples of non-interactive commands are `claude -p`, `codex exec` and `gemini -p`. Read the tool's own documentation
for its permission settings, its output formats, how to resume a session and whether it can run a check before each
command; don't guess flags. Switching tools later should mean changing the launchers, nothing else.

Use the strongest model the person has for planning and thinking, and a cheaper one for routine researcher steps.

## 6. The agents

Write each role as a short, concrete file: what the agent is for, what it reads, what it writes, what it may run, what
it never does, and what good output looks like. Share one writing rule across all of them (plain words, short
sentences, numbers with units, no hype). Name them; I named mine after scientists in my field.

The agents below are my lab's, not a required set. Ask the person what help they want, leave out what they don't need,
and invent roles my lab doesn't have (an agent that curates a dataset, watches an instrument, or drafts papers), each
with its own role file and limits under the same rules.

**The planner** (my "lab master")
- Plans what the person asks: a short plan first, then drafts. Reviews every researcher report and writes the desk
  card. Can review new reports on its own a few minutes after they arrive (cap it per day). Can write the story for a
  daily slide deck.
- Reads anything in the lab; edits drafts, its reviews and cards, project pages, notes.
- Never approves, reruns, accepts or cancels: the command line refuses those when it carries the planner's mark, and
  its guard blocks them.

**The thinking partner** (my "Fock")
- One conversation thread per research question; talks it through (known against assumed, which program and cluster),
  and keeps a note per question (Markdown with a header of fields: title, status, project, programs, cluster, dates,
  links).
- When the person clicks Make it work, the hub hands the note to the planner, who drafts the work. The thinking partner
  writes only its notes and starts nothing.

**The literature scout** (my "Hartree")
- Builds reading lists with the person, one thread per list. Every paper is checked against Crossref, OpenAlex or
  arXiv before it's added. Fetches open-access PDFs into the library (a few a day, politely) and writes notes on papers
  when asked.
- Runs only the lab's literature command; changes only the list it's working on.

**The researchers** run on the clusters. Their instructions (setup, analysis, triage) are written here with the
person, kept with the cluster kit, and deployed with it (`skills/connect-a-cluster/`, step 8).

**A builder** (optional): an agent chat in the office for changing the lab itself, asking before each command.

## 7. Limits, in code

Follow `docs/supervision.md`: the agent tool's permissions for each role, a guard before each command where the tool
allows one (failing closed), the command line refusing approvals from an agent's environment, and tests of the guards
with tricky spellings. If the person's agent tool can't run a check before each command, say so plainly, keep that
agent's allowed commands to a short list, and rely on the architecture: only the station submits, on approvals only
the hub writes.

## 8. The lab's memory

- **Standards:** how the lab works (defaults, validation habits), one page.
- **Method pages:** one per validated method (in my lab, a code, a functional and a pseudopotential set), with its
  settings and its validation task. Tasks on a method without a finished validation need the person's override.
- **Facts:** short lines, tagged by role, program, cluster and project, so each agent's prompt gets only the ones that
  concern it.
- **Changes are proposed, not made:** agents suggest a change, the person approves it in the desk. In the office, the
  memory is a shelf of binders, and a proposal waiting is a loose page on top.

## 9. Check it

- Tests for the guards, the state builder and each action, run before every change goes live.
- The dry-run hub with a made-up lab for anything visual; screenshots of the office and the desk.
- One real task end to end on a tiny job, with the person clicking each step.

## Lessons from my lab

- One agent per task at a time, checked by the process, not by a log line.
- A stopped run leaves a clear mark ("you stopped this"), and the next run is told.
- Check uploads (images, PDFs) by their bytes, not their names.
- When a cluster is offline, the hub keeps going and the floor says so.
- When something fails, the desk says why, with a Try again. Agents' errors (signed out, turn limit) are reasons too.
- Caps on everything automatic: reviews per day, fixes in a row, papers fetched per day.
