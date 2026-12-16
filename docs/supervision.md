# Keeping a person in charge

The lab's agents propose; a person decides. Whatever you build from this repository, keep every step that spends
compute, changes results or changes what the lab treats as true waiting for a person's click. This page says where
that line sits in my lab and how it's held in code, so you can draw your own.

## The line

**Agents may do on their own:** read, search, think, plan, write drafts, set up input files in a task's own folder,
analyse finished results, write reports, review reports, and propose changes.

**A person decides:** creating a task, submitting a job (and every resubmission or fix), accepting a result,
cancelling, changing the lab's standards or the pages that say which methods are validated, spending past a budget,
installing software, and anything that leaves the lab.

**Nobody does:** an agent submitting a job directly, an agent approving its own work, copying licensed files (some
programs' data files may never leave the cluster) or the lab's records anywhere public, deleting outputs, touching a
folder while a job runs in it.

Where to draw your own lines: go through this table with the person and fill in the last column (allow, ask, never,
or a limit). Blank keeps the default.

| Action | Default | Your call |
|---|---|---|
| Read anything in the lab's folders and the person's project and scratch space | allow | |
| Create or edit files in the agent's own task folder | allow | |
| Edit input files in a calculation that already ran | ask | |
| Touch a folder with a job running in it | never | |
| Delete or overwrite outputs | never | |
| Query the scheduler, read job output | allow | |
| Submit a job | ask (a click on the desk) | |
| Resubmit a failed job unchanged, or with a fix | ask | |
| Cancel a job | ask | |
| Largest job (nodes, hours), partitions, accounts, a budget per task | | |
| Keep a method's validated settings for a new task | allow | |
| Change those settings, or choose a method for a new kind of problem | ask | |
| Install packages into an agent's own environment | ask | |
| Search the web and literature databases | allow | |
| Download licensed data (pseudopotentials, proprietary datasets) | never | |
| Commit to the lab's local git history | allow | |
| Push anywhere | ask | |

## Holding it in code, not in prompts

An instruction in a prompt is a request. Hold each line in at least two of these layers, so that one slip doesn't get
through:

1. **The architecture.** Only one component submits jobs: a small program on the cluster (the station) that reads
   approvals from an inbox only the hub writes, and the hub writes one only when the person clicks. Agents never
   hold a path to submit.
2. **The agent tool's own permissions.** Most agent tools take an allow list or a sandbox: give each agent only the
   commands and folders its role needs.
3. **A guard on every command** (where the agent tool can run a check before each command): it reads the command and
   refuses what the role must never do, whatever the spelling (a full path, `env` or other prefixes, `bash -c`,
   `eval`, substitutions, pipes into a shell or an interpreter, heredocs, scripts it just wrote). When it can't tell,
   it refuses: it fails closed.
4. **The tools themselves.** The command line the hub uses to approve refuses when it finds an agent's mark in its
   environment (a variable set when an agent is started), so an agent that reaches it anyway is turned away.
5. **Tests for the guards,** with the tricky spellings above, run on every deploy.

Be honest about what a guard on words can't see (a command that hides its words and runs in a fresh environment),
and keep the allow lists narrow enough that such commands aren't available.

## Loops that stop

- **Fixes:** after two failed automatic fixes in a row, a task waits for the person.
- **Reviews:** automatic reviews have a daily cap and don't repeat when nothing new has arrived.
- **One agent per task** at a time, checked by process, not by a log line.
- **Clean stops count separately:** a job stopped cleanly before its time limit isn't a failure; continuing it is
  allowed, but several continuations in a row with no progress go to the person.

## Gates

- **Validated methods.** Each task names its method (in my lab, a code, a functional and a set of pseudopotentials).
  Until that method's validation task is done, other tasks on it need the person's override.
- **Memory changes.** The lab's standards and method pages change only through proposals the person approves. Agents
  can add facts to their own notes; what the whole lab treats as true is the person's call.

## What stays private

- The lab's records (tasks, results, threads, memory, decisions) and its settings (the person's name, accounts,
  paths, cluster names) stay on their computer and clusters. Nothing ships them to a public repository.
- The hub listens on the local machine only, and every action needs its per-run token.
- Only small result files come back to the computer; bulk outputs stay on the cluster.
