# What my lab does: a menu

Everything my own lab does, one piece at a time, with what each needs. Nobody needs all of it. Pick what helps your
work, start small, and add the rest when you miss it. The skills in `skills/` say how to build each piece.

## A first version

A lab worth using can be small:

- **A desk:** one page that lists tasks and their status, with an Approve button.
- **One cluster** with a station (a small program there) that submits a job only after you approve, and checks it
  when it ends.
- **Researchers:** an agent that sets up a task's input files and job script, and one that analyses the results.
- **A planner** you can ask for a task, who writes the draft you create with a click.

The 3D office, the thinking partner, the literature scout and the lab's memory can come later; they're the parts
that make the lab pleasant to live in.

## The pieces

### The office
A 3D building you look into (`docs/layout.md`): a floor per cluster, people at desks for tasks, lights on server
racks for jobs, a top floor for the agents who live on your computer. It shows the lab's state at a glance and makes
it fun to keep open.
*Needs:* the state document from the hub; a browser.

### The desk
A side panel with a card for each task that needs you: what was done, what is asked, the reviewer's verdict, and
buttons (Approve, Reply, Review again, Accept, Cancel). The approval card has a resource check: what the job asks for
against what similar past runs used. A timeline on each card lists who did what, newest first. A card says when it's
out of date (a job ended or a report arrived after it was written).
*Needs:* the hub.

### The planner (my "lab master")
Plans work in two steps (a short plain-language plan first, then drafts), writes task drafts you create with a click,
reviews every researcher's report, and writes the desk cards. Reviews reports on its own a few minutes after they
arrive (with a daily cap), and can write the story for a daily slide deck. Can't approve anything.
*Needs:* the hub; your strongest model.

### The thinking partner (my "Fock")
Talks a research question through with you before it becomes work: what is known, what is assumed, which program and
cluster it needs. Keeps one note per question (Markdown with a header of fields, so the notes could become an
Obsidian vault). When you click Make it work, the note goes to the planner, who drafts tasks from it. Writes only its
notes; starts nothing.
*Needs:* the hub; a chat window; your strongest model.

### The literature scout (my "Hartree")
Builds reading lists with you, refining each list in a conversation. Checks every paper against Crossref, OpenAlex or
arXiv before adding it, so nothing on a list is made up. Fetches open-access PDFs into the lab's library and writes a
note on each paper you ask about.
*Needs:* the hub; web access for the scout; a library folder.

### Researchers on the cluster
Agents started on the cluster by the station, one per step of a task, in the task's folder: setup (inputs and the job
script), analysis (plots, numbers, a report) and triage (why a job failed, and a proposed fix for you to approve).
Each writes a report whose first line says READY, NEEDS_DECISION or BLOCKED.
*Needs:* the station; your agent tool installed and signed in on the cluster; a cheaper model is fine.

### The station
A small program on each cluster, in plain code with no model: every few minutes it reads your approvals, asks the
scheduler about every job in one call, checks finished jobs with code, and starts the next step (analysis on success,
triage on failure). It notices frozen jobs (out of memory, silence, no CPU), stops programs cleanly before the time
limit so a long run can continue, and keeps a ledger of what every job used, so new jobs can be sized from past ones.
*Needs:* SSH to the cluster; the cluster's Python.

### The lab's memory
The lab's standards (how you work, your defaults) and a page per validated method, shown in the office as binders on a
shelf. Agents propose changes; you approve them. Each agent also gets the short facts that concern its role, program
and cluster. A gate keeps tasks off a method until its validation task is done, unless you override.
*Needs:* the hub; your approval in the desk.

### Notebooks, slides and a library
Each task's small results copied to your computer and turned into a notebook page; a lab notebook; a daily slide deck
of what happened, exportable to PDF or PowerPoint; a library of the papers you picked, with notes.
*Needs:* the hub; Jupyter for notebooks.

### A builder chat
An agent chat inside the office for changing the lab itself (a new button, a fix), asking before each command.
*Needs:* the hub; an agent tool with an interactive mode you can drive from a page.

### Usage
How much of your agent plan's limits the lab has used, so you see it before you hit them.
*Needs:* a way to ask your agent tool for its usage.

### Small pleasures
Night mode that follows your computer, music (lofi, piano, jazz), sound effects, an office dog that brings news,
researchers playing ping-pong while their jobs run, a delivery truck for good news. None of it is needed. All of it
makes the lab a place you like to open.
