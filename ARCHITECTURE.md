# Architecture

How the Research Control Center is put together: what runs where, how the pieces talk, where state
lives, and what keeps agents inside their limits. A lab can keep an illustrated guide beside it in `docs/guide/`
(not part of the shared tool).

## In one paragraph

A Mac app shows the lab as a 3D office. Behind it, a small local web server (the hub) builds the
lab's state every minute and runs the agents that live on the Mac: the **lab master** (Opus), who plans,
reviews and writes, **Hartree** (Opus), who finds papers and refines each reading list with the user, and **Fock** (Opus), the user's thinking
partner, who talks research questions through before they become work. On each cluster (listed in
`site.env`) a plain-Python **station** watches the control center's tasks and Slurm jobs, checks finished
jobs with code (no model), and starts **researchers** (Sonnet, headless Claude Code) for setup,
triage and analysis. Nothing is submitted to Slurm until the user approves it on the desk. The Mac and the
clusters talk only over one shared SSH connection per cluster.

```
 Mac                                                         each cluster (login node)    
 ──────────────────────────────────────────────              ─────────────────────────────────────────
 Research Command Center.app  (WKWebView window)             station.py  (every 3 min, no model)
        │ http://127.0.0.1:8765                                 │ reads run/inbox/  (approvals, cancels)
        ▼                                                       │ one sacct call per cycle
 hub/server.py ──────────── ui/state.json ◀── ui_state.py       │ vasp_check: did the job converge?
   │  every 60 s ─────────────── ssh rcc-station json ────────▶ │ queues the next step (task.json plan)
   │                         rsync results (small files) ◀───── │
   │  approvals ─────── ssh "cat > run/inbox/<x>.json" ───────▶ │──▶ rcc-run: researcher (Sonnet,
   │                                                            │      guard hook) writes inputs,
   ├─ hub/labmaster  (Opus: plan, review, discuss, decks)       │      reports, analysis; never sbatch
   ├─ hub/hartree    (Opus: literature, hub/lit only)           │──▶ sbatch job.sh (station, after
   ├─ notebooks.py   (Jupyter pages from results/)              │      approval) ──▶ Slurm ──▶ VASP / QE
   ├─ deck.py, export.py  (slides, PDF, PowerPoint)             │      rcc-stage: inputs to scratch,
   ├─ library.py     (papers, PDFs, notes)                      │      small outputs back
   └─ hub/fock       (Opus: thinking partner, question notes)   ▼
                                   ssh master socket            tasks/<ID>/  (one folder per task)
 ~/.ssh/cm-*  ◀════════════════ (one 2FA login, 8 h) ═════════▶
```

### One lab's names, set in one place

Nothing in the code depends on a person's or a cluster's name. `site.env` (`hub/site_config.py`) gives the owner's name,
pronouns and a one-line description, and the clusters in order (the first is the default and the floor just under
HQ). Agent instructions say `{{OWNER}}`, `{{PRONOUNS}}`, `{{OWNER_ABOUT}}`, `{{CLUSTERS}}`, `{{CLUSTER_IDS}}` and
`{{DEFAULT_CLUSTER}}`; `hub/site_config.py render` fills them in whenever a prompt is built (`hub/labprompt.py`,
`hub/fock`, `hub/hartree`, `hub/nightly.py`) and `hub/deploy.sh` fills in the researchers' roles and the cluster notes
it copies. `{{LAB_NOTE:<name>}}` brings in `hub/lab/notes/<name>.md`, the lab's own words (which cluster for what, its
validation series), kept out of the shared tool. Messages in threads carry the owner's name as `who`; the office reads
the name and the clusters from `GET /api/site` (`ui/site.js`) and draws one floor per cluster (style `brick` or
`stucco`). The stations name the owner from `RCC_OWNER` in their `config/local.env`, which `hub/deploy.sh` adds.

The office's look: `RCC_THEME="yale"` in site.env adds Yale touches (`ui/yale.js`: Harkness Tower, Handsome Dan, banners
and pennants); without it the office is plain. A lab's own touches go in `ui/local.js` (an ES module whose
`floor(g, f, { put })` dresses a cluster's floor), which the office loads when it exists and `hub/tool_backup.py` never
publishes. The lab master's permission rules name clusters as `{{CLUSTER}}`, written out for each cluster when
`hub/labmaster` starts (`hub/site_config.py settings`).

### Codes: any program, and the DFT pack

A task's `"code"` says how the station judges its job. `script` is any program (a simulation, a training run, a
pipeline): the job finished when Slurm says COMPLETED and job.sh wrote its `done` marker as its last line; whether the
result is right is the analysis's call (`vasp_check.check_script`; researchers' notes `cluster/config/roles/code-script.md`).
The DFT pack is `vasp` and `qe`: the station reads their outputs to decide converged or not, stops them cleanly before
the time limit (`rcc-stop-before`), sizes them from past runs (`plan.py`, `usage.py`), and the researchers get their code
notes (`code-vasp.md`, `code-qe.md`), the pseudopotential tools (`rcc-potcar`, `rcc-upf`), the structure exports and 3D
viewer (`rcc-structure`, `ui/structure.js`) and the HPC rules in `hpc-dft/CLAUDE.md`. A lab that doesn't run DFT never
calls them. Codes are registered in `hub/systems.py` (`CODES`, `PROGRAMS`) and `hub/memory.py` (`CODES`).

## The pieces

### Mac app (`app/`)
- `app/RCC.swift`, built by `app/build.sh` into `/Applications/Research Command Center.app`. One
  window around `ui/office.html`, plus a Notebook window (⌘2) for local pages. Outside links (DOI,
  arXiv) open in the browser.
- At launch it reuses a hub already answering on `127.0.0.1:8765`. If there is none, it starts
  `hub/server.py` in a login shell, so PATH has python3, ssh, rsync, claude and jupyter. On quit it
  stops the hub only if it started it.
- It checks the hub every 10 s; three misses show a "hub stopped" page.
- Night and day: the office's web view follows the Mac's Light or Dark setting live (`followSystemAppearance`,
  watching `NSApp.effectiveAppearance`; the window stays dark for its title bar, notebooks stay light). The page reads
  it as `prefers-color-scheme`; the night switch at the foot of the side panel (🌗 auto, 🌙 on, ☀️ off; `rcc-night` in localStorage)
  overrides it, and `?theme=day|night` overrides both (the guide's screenshots use day). At night `ui/office.js` sets
  `body.night` and fades the scene (moonlight, street lamps and the building's lamps on; a night sky in
  `ui/office.html`). Each floor is lit by lamps you can see (`lamp()`, `WALL_LAMPS`): wall lamps on the back walls
  and the floor and table lamps, whose shades glow with a soft halo; the wall lamps and the two reading lamps carry
  real lights, the desk lamps only glow. HQ has an office each behind glass partitions with doors that open as
  someone comes near (`glassWall`, `stepDoors`): Fock front left, Hartree front right, the lab master back right,
  the lounge and kitchenette back left, your desk, the task board and the binder shelf in the shared middle. Every
  walk on HQ goes door to door along a walkway (`hqPath`, `HQ_ROOMS`, `HQ_DOORS`, `HQ_HALL`). When free, Fock and
  Hartree take short breaks in the lounge (`HQ_BREAKS`: the coffee bar, the window, the sofa); work calls them
  straight back (`goBack`). The lab master, when idle, takes his break there too. When agents hand each other
  something they meet and talk in speech bubbles (`converse`, `say`): Fock walks each new work order to Hartree,
  Hartree brings the list back, Fock brings a Make it work note to the lab master, the lab master brings a note
  back that isn't ready, and the lab master has a word with the researcher whose work he reviews. The view turns:
  drag to orbit, scroll or pinch to zoom, double-click or "Reset view" to go back (`orbit`, `updateCamera`); the
  back walls, what hangs on them and the houses on the camera's side are hidden as it turns (`hideWalls`). `ui/night.css` holds every night colour for the side panel and the windows: the editorial theme's
  variables (Fock, Hartree, Memory, Plan, Library, Images, usage, slides) plus each window's own colours (project
  room and metro map, structure viewer, projects in 3D, a to-do's answer). Each rule starts with `body.night`, so it
  outranks the day rule it replaces; figures keep a light backing. The structure viewer picks its 3D background by
  `body.night` when it opens.
- Log: `~/Library/Logs/ResearchCommandCenter.log`.
- `build.sh` also builds two helper tools:
  - `hub/tools/webpdf`: WebKit page-to-PDF, used for slide exports;
  - `hub/tools/webshot`: WebKit screenshots, used for the guide. It is read-only and never posts anything.

### Hub (`hub/server.py`, `hub/actions.py`)
- **Two parts:** `hub/server.py` is the shell: the HTTP server, its three loops (refresh, banners, Fock's queue),
  the locks, and the registry of running agents and click guards, so they outlive a reload. What the buttons
  do, the queues and the ticks are `hub/actions.py`, loaded again whenever it changes (checked on every request
  and tick; each loop calls the current version). A version that doesn't load (a syntax error, a failing import)
  is logged in `server.log` with a banner, and the last good one keeps running. `ui_state.py`, `notebooks.py` and
  their helpers reload too, so only an edit to `server.py` needs a restart.
- **Server:** a threaded HTTP server bound to 127.0.0.1 only.
  - GET serves the project folder statically (`/ui/`, `/results/`, `/notebooks/html/`, ...).
  - POST `/api/action` and `/api/upload` need the per-run token from `/api/session` and a local
    `Origin`. Every action is appended to `hub/lab/actions.log`.
  - Images and PDFs in messages (`ui/attach.js`): a box marked `data-attach` (Fock, Hartree, the lab master's Ask and
    Discuss boxes, a project's Ask box) gets a 📎 Attach button and takes pasted or dropped files.
    `/api/upload?image=1&to=<where>` checks the file's signature (PNG, JPEG, GIF, WebP up to 10 MB; PDF up to 50 MB)
    and saves it in `hub/lab/uploads/<kind>/<id>/` (git-ignored). The message carries `[image: <path>]`, shown as a
    thumbnail, or `[pdf: <path>]`, shown as a link;
    each agent's ROLE says to Read it first. Hartree's guard allows Read only for images under `hub/lab/uploads/` and the
    library's PDFs and notes (`hub/library/papers/*.pdf`, `hub/library/notes/*.md`).
    The Mac app's open panel offers these image types besides PDF.
  - The Images window (`ui/gallery.js`, `hub/gallery.py`): `GET /api/images` lists every upload (images and PDFs)
    with where its `[image: ...]` or `[pdf: ...]` line appears (Fock threads, Hartree threads, `hub/lab/discuss/`, requests, open items, decisions,
    card history). `img-delete` removes files under `hub/lab/uploads/` only (and their empty folders), all or none,
    refusing an image in a message not answered yet (pending, replying, or a discussion's `.part`). Messages keep
    their line; the thumbnail reads "(image deleted)".
  - Claude usage (`hub/usage.py`, `ui/usage.js`): `local_tick` runs `claude -p /usage --no-session-persistence`
    every 5 minutes (a local command: no model call, $0) and keeps it in `hub/lab/usage.json` (git-ignored; a
    `.running` marker stops overlapping checks). `ui_state` adds `usage`: each "Current ...: N% used · resets ..."
    line, with the session's number replaced by the newest `rate_limit_event` in the Mac's agent logs when that is
    newer. `usage-check` (Check now) runs it at once; `notify_usage` banners once per limit past 90%.
  - Stop and Edit (`hub/takeback.py`, `actions.stop_tree`, `lab_stop_act`): Stop ends an agent's run (the launcher,
    Claude and every tool process under it: SIGTERM, so the launcher's EXIT trap frees the thread, then SIGKILL for
    what's left) and marks the Popen `rcc_stopped`. Fock and Hartree (`fock-stop`, `hartree-stop`): the thread gets a
    "You stopped ..." card and `stopped_turn`, and the next turn opens with a line saying so (what it changed stays).
    A stopped Hartree search goes back to the list's status before the turn; a stopped work order fails with that
    reason. Each message the user sends for a turn has a `mid`; Edit (`fock-edit`, `hartree-edit`) takes back an
    unanswered one (`takeback.editable`): still queued, or in a stopped turn (a turn answering it is stopped first),
    and returns its text for the message box; if the agent had read it, the next turn is told to ignore it. Lab
    master (`lab-stop`): any run, from his card or a Discuss thread; a stopped note goes back to "not asked", a stopped
    review keeps its reports covered (no auto-review restart). `discuss-edit` takes back the last unanswered Discuss
    message (desk card, project room), stopping his answer first; discussion files are rewritten under `hub.lab_lock`.
    Runs a previous hub started are found by the pid in Fock's or Hartree's activity file (`PidProc`).
- **Refresh:** every 60 s, or right after any action, `ui_state.build()` writes `ui/state.json`, and
  `notebooks.build()` fetches results and renders pages. The office polls `ui/state.json` every 20 s
  and reloads itself when its code changes.
- **Agent slots:** one each for the lab master, Hartree and Fock.
  - The lab master's queue (`lab_next`) starts, when he's free: the user's asks first, oldest first (Make it work,
    Review it again, requests typed while he was busy, kept in `hub/lab/requests.json`), then auto-review, then
    the daily deck's narrative.
  - Fock's queue (`fock_tick`, every 2 s) starts his turns, and Hartree's (`hartree_next`: work orders, list turns
    and library notes, oldest first), as their slots free up. A
    Make it work left "planning" by a hub restart fails, and the thread says so (the user clicks Make it work again).
  - Hartree's queue: Fock's work orders and every reading-list thread with something waiting (the user's new searches,
    replies, Search now, Try again) take turns by age, oldest first.
- **Auto-review:** while the app is open, the lab master reviews waiting reports (`needs_review`) on his own,
  5 min after the newest one arrives (reports that finish together make one review), in the Review button's
  slot, with its banner and history.
  - A review that ends with the same reports still waiting isn't repeated until something new arrives; at most
    12 a day (a banner says when the cap stops one).
  - The user's switch is in the lab master's section (`hub/lab/auto-review.json`, on by default).
  - Each one is logged in `actions.log` and kept as `history/<time>-review-auto.md`; its review passes and
    cards show as "Lab master (auto)" in the timeline. `RCC_AUTO_REVIEW_DELAY` and `RCC_AUTO_REVIEW_CAP`
    (seconds, reviews a day) change the trigger for a test hub.
  - After every lab master run, the hub uploads reviews he finished but didn't send (`hub/reviewsend.py`): the
    station still lists the task as waiting, the local copy of its newest report matches the cluster's (read
    fresh), and `REVIEW-labmaster.md` and `CARD.json` were both saved after it. A review that runs out of turns
    (or breaks off) is tried once more 2 min later for what still waits, whatever the switch and the cap say; a
    second cut-off stops there. The banner says what was sent and whether he tries again.
  - A review waits while its task's researcher runs (`hub/reviewhold.py`): `put-review` asks the station
    and, during a run, holds the upload in `hub/lab/review-hold.json`; each refresh sends the held ones whose run
    ended (every 10 min at most per task if a try fails). Uploads keep the review's own time (`scp -p`), so a
    review written during step 8 leaves step 8's report waiting for its own review. `fetch` keeps a local review
    newer than the cluster's (`--update`) and says whether it is held or still to upload. `put-review` refuses
    (exit 3, naming the reports) when the review's time would cover a report the last fetch didn't copy: the same
    SSH call lists the task's report times, compared with the fetched copies in whole seconds. It drops any
    hold then, and the banner says the review stayed here; the report keeps waiting for his next review.
- **Cluster checks:** it restarts a station that died (at most once per 15 min, never one stopped on
  purpose). When `STANDARDS.md`, a system page or the researchers' memory changes, it syncs them to both clusters.

### Lab master (`hub/labmaster`, `hub/lab/`)
- **Runs:** Claude Code headless, Opus at effort xhigh (high for one card again, medium for decks).
- **System prompt:** built every run by `hub/labprompt.py` from what the run's mode needs: `opus/SKILL.md`, the
  sections of `hub/lab/ROLE.md` the mode uses, the writing rule, `NOTEBOOK.md` (until the user has decided every seed
  card), the lab's memory index (lab-wide and
  the run's projects), and per mode `STANDARDS.md` and the systems, the run's project pages, open items, decisions,
  milestones, library, projects, Hartree's suggestions and his last few runs (the table in
  `docs/lab-memory-design.md`). The terminal session loads everything.
- **State:** the diary (`hub/lab/.agent-state.md`) stopped (settings and guard block it; the file is kept). Each run
  gets its own protocol state file, `hub/lab/state/<run>.md`, removed when it ends. After each headless run
  `hub/labprompt.py record` reads its log into `hub/lab/runs.jsonl` (mode, tasks, items filed and closed, drafts,
  page proposals, files written, the reply's start); "Your last few runs" shows the last six.
- **What waits for him** (`hub/ui_state.py` `lab_queue`, the panel's "Waiting for him" list): the user's typed requests
  and Review it again cards and Fock's Make it work hand-overs, oldest first; then the researchers' reports; then the
  daily slides' story and library notes. Each with who it's from and since when, in `hub/actions.py` `lab_next` order.
- **Modes:**
  - a request: plans, and writes drafts to `hub/drafts/` only;
  - `review`: one task at a time (review uploaded and card written before the next task), open items, lessons and
    page proposals last; up to 20 + 12 turns per task (at most 80), other modes 40 (2026-12-06);
  - `card <task> <cluster>`: reviews one out-of-date desk card again (below);
  - `discuss <task>` and `discuss-project <slug>`;
  - `deck <id>`: writes a slide narrative;
- **Permissions** (`hub/lab/settings.json`, fenced by `hub/lab/guard.py`, fails closed):
  - Read and search anywhere; `hub/rcc` except approve, rerun, accept, cancel and allow-untested, and new-task
    outside his terminal session (see Fences); web search.
  - Edit only drafts, results, projects, decks and library notes (NOTEBOOK.md stopped growing: its facts move into
    the lab's memory). STANDARDS.md and system pages change only
    through page proposals the user approves (Lab memory, below).
  - No ssh, scp, rsync or rm; no POTCARs; no `~/.ssh`.
- **Writes:**
  - `results/<task>/REVIEW-labmaster.md` (pushed to the cluster) and `CARD.json`, the desk card;
  - drafts, project pages (each nightly run lists his edits for the user to keep or undo), page proposals;
  - open items, through `hub/rcc lab item`.

### Lab memory (`hub/memory.py`, `hub/lab/memory/`; design and status: `docs/lab-memory-design.md`)
- **What:** one memory shared by the lab master, Fock, Hartree and the researchers: lessons, the user's preferences and
  lasting decisions, one fact per file (`facts/<name>.md`, tagged with who reads it, project, code, cluster).
  Plain code keeps it; no model writes it.
- **Agents suggest:** `hub/rcc lab memory suggest` (lab master), `hub/fock remember`, `hub/lit remember`, and
  researchers' `lessons` in SUMMARY-<role>.json (collected after each refresh). Suggestions change nothing.
- **The user decides:** changes wait as cards (`cards.json`, never expire) until the user approves, edits or rejects each;
  STANDARDS.md and system page changes are cards too (the lab master's `draft-page` and `propose-page`). Every change
  is logged with the text before and after (`log.jsonl`) and can be undone. Decisions refuse to run in any agent's run.
- **Who sees what:** each agent's prompt lists the facts kept for it (lab-wide and its run's project). The
  researchers' facts are copied to `memory/cluster/` after each change and mirrored to each cluster's
  `config/memory/` with standards-sync (the only `rsync --delete`); `rcc-run` lists the ones for the run's role, code,
  cluster and project (`cluster/station/lab_memory.py`).
- **Nightly run** (`hub/nightly.py`, role and settings `hub/lab/nightly/`): about 3 am while the app is open,
  otherwise at the next launch (`nightly_check` in the hub's 10 s tick; state `memory/nightly.json`, logs
  `memory/runs/`). Plain code lists the lab master's project page edits since the last run (`pages.json`, Keep or
  Undo) and builds a digest: the facts, the archive, waiting cards, new suggestions, the user's desk choices and memory
  decisions since the last run, and open items closed since then that a fact names. With nothing new it stops there. Otherwise one Opus run (effort high; Read, Glob,
  Grep only) writes a proposal as JSON, and the hub checks and files each card (`file_proposal`); a failed run is
  kept, and its suggestions wait for the next night. The first run also proposes the seed: NOTEBOOK.md's
  Preferences and Lab-wide facts as facts, the user's VASP and QE conventions as STANDARDS.md sections (cards marked
  `seed`). A banner says how many cards wait.
- **Where a card came from** (2026-12-04; `card_origin` and `memory_ask` in `hub/actions.py`): each waiting
  card lists the suggestions behind it (who, when, in which conversation or task) with Ask. Fock and Hartree get the
  question in the thread or list conversation the suggestion came from and answer there; the lab master answers for
  his own suggestions and page cards, for researchers' lessons (one-off runs) and for the nightly review, in
  `hub/lab/discuss/memory-<card>.json` (`hub/labmaster discuss-memory`), shown under the card.
- **Memory window** (`ui/memory.js`; `GET /api/memory`, the `mem-` actions in `memory_act`): waiting cards one by
  one (Approve, Edit, Reject with a note, Later; no Approve all), project page edits (Keep, Undo), Remember this,
  lab-wide and per-project facts (Edit, Archive), today's suggestions, what each agent sees, the archive (Edit,
  Restore, Delete), rejected cards (Purge: the text and note go, a fingerprint stays so the change is never
  proposed again) and the history (Undo). A fact with no reader ticked reaches the lab master, Fock and the
  researchers; Hartree reads only facts that name him. Use is counted in `reads.json` (runs that listed a fact,
  times it was opened in full; researchers report theirs in `.rcc/memory.tsv`), and a fact unused for 60 days shows
  as "archive?" (Keep silences it for 90 days). Opened from the side panel's Lab memory link, the binder shelf in
  HQ (a binder for the standards and one per system page; each card waiting for the user is a loose page on top; today's
  suggestions are index cards in its tray) and the notification.

### Plans in two steps (`hub/outlines.py`, `ui/outline.js`; 2026-12-03)
- **Outline:** every plan request (typed, a choice on a desk card, a shared to-do, Make it work) runs the lab master
  in `outline` mode: he returns only the decisions the plan needs (options, his recommendation and why, what the
  lab already settles, cost) as a JSON block, and drafts nothing. The hub keeps it as `hub/lab/outlines/O###.json`
  and puts a Plan card on the desk. Replies to his latest plan or review run as before.
- **The user decides:** the Plan window shows each decision; the user picks an option or writes their own, adds a note,
  and clicks Draft it with my choices (every decision needed), or Drop. For a plan from a Fock note, Ask Fock
  sends the outline and the current choices to the question's thread as the user's message.
- **Draft:** `hub/labmaster draft O###` drafts exactly the decided plan; what nobody decided goes in the brief as
  "Not decided" instead of being chosen. Drafts land on the desk as before, for Create.
- **Make it work** is refused (and greyed out) until Fock sets the note's `status: ready`, which his role allows only
  once the user has stated the question, what each result would mean and the assumptions in their own words, and
  explained the plan back.

### The builder chat (`hub/builder.py`, `ui/builder.js`, role and settings `hub/lab/builder/CHAT.md`, `chat-settings.json`)
- **What:** Claude Code itself, in the office (2026-12-07), so the owner needn't open a terminal. The 🛠️ button in
  the side panel opens the Builder window; **Send to builder** on any open item starts a chat whose first message is
  the item. Each chat is one Claude Code session started in the project folder with the owner's own settings and
  auto memory (no `RCC_*` agent markers), plus `CHAT.md` (appended to the system prompt) and `chat-settings.json`
  (commits allowed without asking; push, the board, POTCARs and keys denied). It works on the live code and commits
  its own changes; never pushes.
- **The host:** `python3 hub/builder.py host <chat>`, started by the hub detached (`start_new_session`), so a hub
  restart doesn't end a session. It runs `claude -p` with stream-json in and out and `--permission-prompt-tool
  stdio`: the owner's messages go in (attached images as images), replies, tool calls, background tasks
  (`background_tasks_changed`, `task_notification`) and the context used come out. A tool call that needs the
  owner's OK arrives as a `can_use_tool` request and waits for **Approve**, **Approve for this chat** (the CLI's
  suggested rules, kept to the session) or **Deny** (with an optional note it reads). Stop (or Esc) sends
  `interrupt` and declines what waits; mode and model change live (`set_permission_mode`, `set_model`); the effort is
  set at launch, so the session restarts with `--resume` once quiet. AskUserQuestion is off: it asks in plain text.
  After 30 quiet minutes with nothing running the session sleeps; the next message resumes it (or starts a new one,
  pointing it at the chat's log, if it can't be resumed). One host per chat, held by `host.lock`.
- **Reports, plots and data** (2026-12-08): what it makes for the owner goes in `reports/<project>/` (not committed
  unless asked). A file a reply names (a path from the top folder, or a full one inside it) is a link that opens in
  the app's viewer; images show under the reply, documents get View, Open (the Mac's default app; never for a
  script) and Finder (`bld-file`), and the Running panel's Files list holds every output the chat named, with its
  current size and time (`builder.chat_files`, read incrementally from the log). The hub serves .tex, .csv, .py and
  the like as plain text so the viewer shows them. `hub/labdata.py` finds tasks across projects by words or ids:
  records here, figures with the scripts that drew them, plot data already captured, folders on the cluster.
  From the cluster it takes plot-ready numbers only, into `reports/<project>/data/<task>/` with their sources
  (CHAT.md: no raw outputs, no POTCARs, Python on cluster data as a Slurm job).
- **Records** (gitignored), `hub/builds/chats/<chat>/`: `meta.json` (the hub), `state.json` and `log.jsonl` (the
  host), `inbox/` (the hub's requests, one file each). The window polls `GET /api/builder?chat=&since=`; the hub's
  10-second tick banners an approval waiting 15 s and a turn of a minute or more that ended.
- **Safety:** the hub's API answers only requests addressed to `127.0.0.1:<port>` or `localhost:<port>` (no DNS
  rebinding); actions still need the page's token.

### The old one-shot builder (`hub/build.py`, role and settings `hub/lab/builder/ROLE.md`, `settings.json`)
- **Retired 2026-12-07** for the builder chat. Its Merge, View changes and Discard stay for a change it left ready.

#### How it worked
- **What:** a hub-fix open item, sent with **Send to builder** in the office's open items, becomes one Claude Code
  run (Opus, effort high) on a separate copy of the code: a git worktree on its own branch in `hub/builds/<item>/`.
  Its settings allow reading, editing and the test commands only (no ssh, rsync, push, commit, deploy, rm or web).
  `build.tests()` finds every test script (`hub/test_*.py`, `hub/lab/test_*.py`, `cluster/hooks/test_*.py`,
  `cluster/station/test_*.py`); each run's settings (`hub/builds/<item>.settings.json`) add an allow rule for
  each one, and the hub runs them all after the build, so a new test file needs no list.
- **Then:** the hub commits the run's work on that branch (its `BUILD.md` becomes the summary), runs every test
  suite there, and notifies the user. The item shows the summary, the changed files, each test's result and what to do
  after merging, with **View changes** (the diff), **Merge** (cherry-picks the commit onto main and marks the item
  done) and **Discard**. Merge and Discard refuse to run in any agent's run. One build at a time; state in
  `hub/lab/builds.json`.

### Desk cards (`hub/ui_state.py`, `hub/timeline.py`, `ui/office.js`)
- **The card:** the lab master's `CARD.json` when it covers the task's current step and no report is newer
  than his review; otherwise the researcher's SUMMARY, read-only until he reviews it.
- **Timeline:** who said what on the task, newest first and grouped by day, one line each; a click opens
  the full text (reports load on demand). Collapsed by default. Sources, all on the Mac:
  - researcher steps: `.rcc/task.json`, each step's brief (`.rcc/steps/`) and its report (`.rcc/reports/`
    copies, or the current `REPORT-<role>.md`);
  - jobs: `.rcc/jobs.tsv` (each sbatch and who approved it) and `.rcc/checks/<job>.json` (the station's
    check), with Slurm's elapsed time from the step that followed;
  - the lab master: `REVIEW-labmaster.md` (one line per pass) and each card version
    (`hub/lab/card-history.jsonl`, logged by the hub from 2026-10-16);
  - The user: card choices (`decisions.jsonl`), replies, corrections and Review it again (`actions.log`; reply
    text from 2026-10-16), accept, cancel and allow-untested (`task.json`), and Discuss (`discuss/<task>.json`).
  Station times are in each cluster's clock (`RCC_TZ_<ID>` in site.env). Older review passes carry only a date; they
  sit after the step they name.
- **Out of date:** a lab master card is out of date when, after the card was saved, a job of the task was
  submitted or ended, a researcher step ran, a report or summary changed, a review pass was added (over 30
  min after the card), or Approve would send a folder the card never names. The card says so ("Written 2 Oct ·
  4 jobs, 1 researcher step since"), and Review it again queues `hub/labmaster card` in his slot
  (`hub/lab/card-reviews.json`; the refresher starts it once he's free). He rewrites the card and touches
  the review only if his verdict changes. His answer lands as the latest review.

### Cartoons in the office (`ui/cartoon.js`; the dog is `officeDog()` in `ui/yale.js`)
- **The office dog** (Handsome Dan in the Yale theme; 2026-10-18, in the scene, option A): each status line (`toast()`, the green or red line at the
  top of the side panel, which stays as it was) also brings the lab mascot into the view in front of you, under the
  office's camera and lights, at half a researcher's height.
  - Way in (`danRoute()` in `ui/office.js`): on a floor, out of the lift and down the clear strip by the right edge to
    the front corner; in the whole-building view, out of the front door, down the step to the plaza (beside his statue in the Yale theme).
    About 1.5 s at a trot; he pops in at the door. If the view changes while he's up, he's already sitting on the new one.
  - His line: an office tag over him with a green or red dot, one row or two balanced rows (72 characters at most; the
    status bar has it all). In the scene within a frame, opaque by 0.2 s, riding with him as he trots in.
  - Seated, he reacts. Green: a hop, the pack's nod, a wiggle and a wagging tail. Red: the pack's head shake, then a
    head tilt and a droop.
  - He stays 6 s like the status bar, then the tag fades and he trots back out. A click on him or his tag sends him off
    (and opens what he brought, if anything). A new line while he's up swaps the tag and replays the reaction; one dog.
  - Model: Kenney's Cube Pets dog (CC0, `assets/kenney-cube-pets/`), loaded at startup in the background, with a stub
    tail. In the Yale theme he is dressed once as Handsome Dan: the pack colours everything from one palette texture (a
    shaded column per colour), so his fur's UVs move to the cream column, the ears and the pack's flank patches to fawn
    (the patch again round his left eye), plus a Yale-blue sweater with a white rib and "Y". Posed by hand in the pack's motions (no mixer), so trotting,
    sitting and reacting mix; nothing allocated per frame.
  - Switch: 🐶 at the foot of the side panel (`rcc-dan` in localStorage, on by default). Sounds only with Sound effects on.
- **Scenes for notifications:** each new notification plays once (none for those already there when the office
  opens), by its kind:

  | Kind | For | Scene |
  |---|---|---|
  | good | a job converged or stopped cleanly, a task done, results in, a reading list ready, a review with nothing for the user | the delivery truck parks by the entrance; a courier carries a parcel into the lobby under a green tag |
  | trouble | a job failed, timed out or didn't converge; a station stopped or restarted; a hub or run error | the fire truck races in, lights flashing, two-tone siren (WebAudio, with Sound effects on), red tag |
  | chatter | the lab master's plan or review; Fock's and Hartree's replies (seen by the office, no notification) | a speech bubble over the agent for 7 s |
  | info | approvals and choices on the desk, auto-review paused | none: the list and the banner |

  - Queue: one scene at a time, at most one start every 17 s; trouble first, then good news, then chatter. A burst of
    one kind plays as one scene ("3 deliveries", "2 alarms").
  - Out of view: the street shows only in the whole-building and Lobby views, an agent's bubble only when his floor (or
    the whole building) is in view; otherwise Dan brings the news as his tag, after any status line he's showing. A reply the
    status line already announced isn't repeated by Dan.
  - A click on a tag's line or a bubble opens what it's about: the task's card (its notebook once it's off the desk),
    the reading list, Fock's thread, the lab master's latest plan or review, or the cluster's section.
  - Kinds: `hub/board.py` (`notification_kind`, `notification_link`) classifies by title and wording, stores the kind
    with each new notification and fills it in for older ones when read. After each refresh `notify_results` in
    `hub/actions.py` adds "Jobs" (each job the station checked since the last pass, several of one task in one line)
    and "Tasks" (each task done) to the list, each with a macOS banner too (2026-10-18).
  - Cost: both trucks load on first use (the delivery truck no longer drives in the traffic) and are disposed after
    each scene with the parcel, the lights and the tags; no per-frame allocation.
  - Test: `?scenes=test` (or `?dan=test`) sets `window.rccTest` to `{ toast, frame, news }` for local status lines and
    scenes (`news.add({ kind, title, text, open })`, `news.chatter(who, line, open)`, `news.gap = 0`). Nothing is posted.

### 3D structure viewer (`ui/structure.js`; exports by `rcc-structure`, `cluster/station/viz_io.py`)
- **Where:** the structure on desk cards, project rooms, metro maps and slides. Thumbnails and the default view are
  unchanged; the modal adds opt-in buttons, each shown only when its data exists: Trajectory, Density, Moments, plus
  Measure (always). A tool's panel opens on the right and the structure shifts left to clear it.
- **Finding the data:** next to `analysis/<name>.vasp` the viewer reads `analysis/<name>.view.json`, the manifest
  `rcc-structure` writes and merges (one GET; no manifest, no extra buttons). A card's `structure.view` can name
  another manifest; nobody edits cards by hand.
- **Files** (all in `analysis/`, same name as the structure; each capped at 8 MB by the tool):

  | File | Holds |
  |---|---|
  | `<name>.view.json` | `rcc-view-1`: the files below, plus every ionic step (global number, run and its own step, frame when positions exist, E0 and F in eV, max force on free atoms in eV/Å) and the runs |
  | `<name>.xdatcar` | trajectory, VASP's XDATCAR with the cell per frame (vc-relax, ISIF 3); VESTA, OVITO and ASE read it |
  | `<name>.moments.json` | moment per atom in μB (`magn`, a number or `[mx, my, mz]`), mapped to the POSCAR's order (`poscar_index`), the total |
  | `<name>.density.bin` | `RCCDENS1`, uint32 header length, JSON header (cell, atoms, grid, origin, channels with label, unit, min, max, integral), then float32 little-endian per channel, x fastest, point i at i/n; channels `total` (e/Å³), `spin` (μB/Å³), `difference` |
- **Trajectory:** slider, play, step number of all steps, E0 above the lowest, max force, run; two small log-scale
  sparklines (energy above the lowest, max force; steps without positions dashed; hover for values, click to jump).
  The drawn atoms are fixed from the last frame and each moves by its own unwrapped displacement, so atoms never jump
  across the cell; bonds and polyhedra are recomputed per frame, and the cell follows a vc-relax.
- **Density:** total, spin or difference; a log slider sets the level (e/Å³ and e/bohr³). Isosurfaces by surface nets
  on the periodic grid over the drawn range (repeats, a layer's vacuum axis), closed with flat caps where the range cuts
  a lobe; + lobes orange, − blue (the same pair as the moment arrows). Atoms are drawn at half size while it is on.
- **Moments:** arrows through the atoms, length proportional to |m| (the longest 2 Å; none under 0.01 μB); collinear
  along the layer normal (c), up orange, down blue; noncollinear as vectors. Legend with the scale and the total.
- **Measure:** 2 atoms a distance, 3 an angle, 4 a dihedral, between drawn atoms (periodic images count), labels in
  the scene and a list; values follow the trajectory frame; Clear, or any change of the drawn atoms, resets them.
- **Tests:** `ui/structure-test.html` (a kept lab task's export and the synthetic fixture
  `ui/test-fixtures/viewer/`) drives every tool; the default view and thumbnails were checked pixel-identical to
  the earlier viewer.

### Hartree (`hub/hartree`, `hub/lit`, `hub/readinglists.py`, `hub/literature/`)
- **Runs:** Claude Code headless (Opus 5.5 since 2026-12-06, effort high), one turn per message, streamed (stream-json with partial
  messages). His only tool is `hub/lit`, fenced by `hub/literature/guard.py`: one command at a time, no pipes or
  substitutions, no `hub/lit new`, fails closed. Read is for images the user attached and, since 2026-12-04, the PDFs in
  the lab's library and his notes on them (`hub/lit library` lists them; `hub/lit show` marks list papers
  that have one); PDF pages need poppler (`brew install poppler`) on the Mac. `hub/lit pdf <id>` fetches an
  open-access copy into the library (arXiv, or OpenAlex's open-access locations; a plain user agent, no contact
  address, at publishers' sites; 10 a day, logged in `hub/literature/.pdf-fetches`). It records `pdf_by` and
  `pdf_source` and queues no note: the Library window shows "fetched by Hartree" and an "Ask for his note" button. In a turn `hub/lit` changes only that
  thread's list (other lists are read-only).
- **Library notes** (2026-12-06; the lab master wrote them before): `hub/hartree note <pid>` reads one library
  PDF whole and writes `hub/library/notes/<pid>.md` (fixed shape: what they did, key values with where they are,
  methods, open problems, our projects), then `hub/library.py noted`. Opus 5.5 at medium effort, 25 turns, tools Read
  and Write only; the guard allows Write for that one file (`RCC_NOTE_PAPER`). An uploaded PDF queues a note;
  `hartree_next` starts it in his slot (one try an hour), Ask for Hartree's note starts it at once if he's free.
  The office shows him "reading". No Stop for a note run yet.
  His prompt is `hub/literature/ROLE.md` plus the writing rule, the facts in the lab's memory that
  name him, and the lab's reading lists (`hub/lit lists`), rendered fresh every turn (`--system-prompt-snapshot
  off`), so role edits reach old lists too. No skills, no auto memory.
- **Working with Fock and the lab master:** read-only `hub/lit project <slug>` and `hub/lit question [<slug>]` (the
  project page, Fock's question note); `hub/lit suggest` leaves up to 3 suggestions per list for the lab master;
  `hub/lit tell-fock "<note>"` puts a note in the thread of the work order the list came from (shown as Hartree in
  Fock's window), which waits for the user's next message there (at most 3 a day per list; no turn on its own).
- **Searches:** OpenAlex, arXiv and Semantic Scholar (`--from`, `--until` years). Every paper is checked against
  Crossref or arXiv and for retractions before it's added. He never reads the papers.
- **Reading lists:** `hub/literature/L###-slug/list.json`, rendered to `READING-LIST.md` and
  `notebooks/html/literature/`.
- **Threads** (2026-10-17): one per list, `thread.json` in its folder (messages, his Claude session id,
  status, what waits for him); while he writes, `thread.part` holds the reply so far. Each turn resumes the session
  that made the list; when it's gone ("No conversation found"), the turn starts afresh with a recap of the request,
  scope, assumptions, the papers and the last messages. A list from before the threads gets its thread when the user
  first writes in it (the request, his closing note, the session id from his log).
- **Clarifying questions:** a new search from the user starts the list as `clarifying`; he titles it and asks one or two
  questions (scope, years, theory or experiment, what it's for; deeper ones when the request is vague) and searches
  once the user answers. Search now (the window, the side panel) skips them. Fock's work orders and the lab master's
  suggested searches the user sent never ask; he records his assumptions in the list (`hub/lit assume`).
- **Revisions in place:** a refinement (explain picks, refined searches, citations of papers the user likes, add, drop,
  reorder, retag, scope) keeps the id. Rev 1 is the first list (or an older list as it stood before its first
  change); `hub/lit revise "<what changed>" "<why>"` logs each one in list.json `revisions` with what changed
  against the previous revision (added, dropped with their names and reasons, moved, retagged, reworded, scope) and
  a snapshot of the papers. `render` refuses unlogged changes; the runner's `render --final` logs them itself
  ("logged by the hub"). READING-LIST.md and the notebook show a Changes section and mark new papers.
- **Deleting** (2026-12-03; `hub/readinglists.py` delete_list, drop_paper; two clicks in the window, refused
  while Hartree works on the list): Delete on a paper logs a revision in the user's name ("the user deleted it"), renders the
  list again and leaves a silent note for Hartree's next turn (and Fock's, for a work order's list) without starting
  one. Delete on a list removes it for good: its folder, notebook, page, Hartree's logs for it and its project link;
  not while Fock's work order is still waiting for it. Papers in the library stay; Fock's thread marks the list
  deleted. `hub/literature/last-number.txt` keeps the highest deleted number, so `hub/lit new` never reuses it.
- **Statuses** (the window, the office): queued, replying, searching, clarifying (waiting for the user), ready.
- **Window** (`ui/hartree.js`, `GET /api/hartree?list=<L###>`, polled every 1.5 s while he works): lists on the left,
  the thread in the middle, the list on the right (papers with reasons, tags and links, scope, assumptions, the
  change log). Opened from his tag in HQ (it says when he's searching, replying or asking), the side panel's
  Hartree section (Ask Hartree for papers…, Talk to Hartree, each list) and the list cards in Fock's window.

### Fock (`hub/fock`, `hub/questions.py`, `hub/lab/fock/`)
- **Runs:** Claude Code headless, Opus at effort max, one turn per message, streamed (stream-json with
  partial messages). Each thread keeps its Claude session id and resumes it. His prompt is
  `hub/lab/fock/ROLE.md` plus the writing rule and the lab's memory kept for him (lab-wide and the thread's
  project), sent fresh every turn; nothing else about the lab is preloaded, he reads what a question needs. No
  skills, no auto memory.
- **Threads:** one per question, `hub/lab/fock/threads/<slug>.json` (messages, session, status, what waits
  for him). While he writes, `<slug>.part` holds the reply so far; the Fock window polls
  `GET /api/fock?thread=<slug>` every 1.5 s.
- **Question notes:** `hub/lab/questions/<slug>.md`, Markdown with YAML frontmatter (title, status,
  project, codes, programs, cluster, created, updated, reading lists, handed over, plan, tasks). Fock keeps
  the text and the tools (which code, programs and cluster the question needs, settled with the user, with
  the reasons in a Tools section); the hub keeps the reading lists, the hand-over record, the plan link
  and the task links. Make it work carries the tools to the lab master, whose drafts set task.json
  "code", "programs" and "cluster" from them.
- **Approved checks** (2026-12-07, after a held-out test went missing): a note's "Approved checks"
  section lists each check the user approved, one line each, `- [<task> | open] <check> (the user, <date>)`, closed with
  `· done: ...` or `· dropped (...)`. Fock keeps it; the lab master's plan puts each line in a draft's brief, and
  `labprompt.py` gives each reviewed task (review and card runs) its own and the still-open lines, which the
  review shows done or files as open items (`questions.checks_in`).
- **His own fixes don't hide his card** (2026-12-07, after a card's choices vanished): `hub/rcc run` records
  "requested by the lab master" when `RCC_LABMASTER` is set; the station's `fixes_only` is true when every step that
  ended after his review (or is running) was his; the office then keeps his card and a finished task's choices on
  the desk, while the task still waits for his next review.
- **Card choices on another task** (same day, after a fit choice for the next task was only recorded): a choice's
  `{"type": "followup", "task": ...}` starts that researcher on the task named (`actions.followup_run`), with
  the append rule; a `record` choice starts nothing.
- **Work orders:** `hub/fock order "<what>" "<why>"` files W### in `hub/lab/fock/orders.json` (one open per
  thread, three a day). When it's the oldest in Hartree's queue the hub makes its list and thread (`RCC_ORDER`,
  `RCC_QUESTION`; `hub/lit new` tags the list with both) and Hartree searches without questions. When the list is
  ready, a card goes in the thread and Fock gets one turn to read it and tell the user what it changes. When the user later
  has Hartree revise it, each revision is a card in Fock's thread too: one that adds or drops papers or changes the
  scope also gives Fock one turn (merged per list while it waits); a reorder, retag or reworded reason is a silent
  note for his next turn (`questions.revised`).
- **Make it work:** `hub/labmaster question <slug>` gets the whole note as a request (plan-first, drafts
  only) in the lab master's slot, queued if he's busy. His plan lands as the latest plan and in History,
  and the note links it.
- **Sent back:** his answer starts with `Ready: yes` or `Not ready: <what's missing>`
  (`questions.verdict`; with no such line it counts as ready only if he drafted a task naming the question
  during the run). Not ready makes the hand-over `returned`: his reason goes in the thread as a card, and
  Fock gets one turn to fix the note and tell the user what is still needed. Only the user's Make it work goes back.
- **Results:** drafts carry `"question": "<slug>"`; `push_task.py` links the new task to the thread and the
  note (`tasks`). After each refresh the hub checks the linked tasks (`questions.results_due`): one that is
  done, reviewed (a `CARD.json` for its last step) and off the user's desk is closed, and Fock gets one turn per
  thread to read the card(s), fill in What the results say and tell the user. Each task is reported once (the
  thread's `reported`).
- **Office:** Fock sits at the round table in his office (HQ, front left). He walks each new work order over to
  Hartree and asks for it in a speech bubble, carries the note to the lab master's desk on Make it work (the lab
  master then runs to his desk), the lab master carries a note he sends back to Fock's table, and Hartree carries
  finished lists to him; each says a line as he hands it over.
- **Permissions** (`hub/lab/fock/settings.json`, fenced by `hub/lab/fock/guard.py`, fails closed):
  - Read and search anywhere except POTCARs, credentials, `~/.ssh` and the user's board; web search and fetch.
  - Write and edit only `hub/lab/questions/*.md`.
  - Bash runs only `hub/fock order "<what>" "<why>"` and `hub/fock remember "<fact>" "<why>"` (a memory
    suggestion): no ssh, rm, `hub/rcc`, `hub/labmaster`, `hub/hartree`.

### Library, slides, notebooks
- **Library** (`hub/library.py`, `hub/library/`):
  - one lab-wide list of papers the user picked, tagged by project;
  - PDFs in `papers/`, Hartree's notes in `notes/`, a reference cache in `refs.json`;
  - read by the lab master (listed in his prompt), Hartree, and Fock (`hub/library.py brief` in his prompt; he
    reads the note first and the PDF for what it lacks).
- **Slides:**
  - `hub/deck.py` builds decks from lab state into `hub/lab/decks/<id>.json`; the lab master adds
    `<id>.narrative.json`.
  - `ui/deck.js` shows them. `hub/export.py` saves a PDF (webpdf) or PowerPoint
    (`hub/export_pptx.py`, Anaconda's python-pptx) to `~/Downloads`.
  - Daily decks are kept 14 days.
- **Notebooks** (`hub/notebooks.py`):
  - rsyncs each task's small files into `results/<task>/`;
  - writes `notebooks/tasks/<task>.ipynb`, `lab-notebook.ipynb` and `lab-standards.ipynb`;
  - converts them to `notebooks/html/` with Jupyter.

### Station (`cluster/station/station.py`, one per cluster)
- **Runs:** in the background on the login node, Python 3.6 stdlib, no model. Every 3 min (sooner after
  a `run/poke`) it does one cycle:
  1. writes a heartbeat;
  2. runs inbox actions from the hub: `submit`, `rerun`, `accept`, `run`, `cancel`, `allow_untested`, `recheck`.
     `recheck` unmarks the newest batch of a task still at "job running", so the next cycle checks and routes it
     again (`hub/rcc <cluster> recheck`, the panel's Recheck on a stuck task).
     `cancel` stops the task's jobs and drops researcher runs still queued for it; a task with no jobs is simply
     closed (2026-12-03). It refuses while a researcher is working on the task. `hub/rcc <cluster> cancel` waits
     up to a minute for this answer, so the desk shows what happened (`hub/cancel_verdict.py`);
  3. notices researchers that finished, and queues `new` tasks;
  4. makes one `sacct` call for every control-center job;
  5. for each finished job (or batch), copies back what its stage-out missed and clears a stale `RUNNING` (Time
     limits, below), runs `vasp_check`, records usage in the ledger, and queues the
     plan's `on_success` (usually analysis) or `on_failure` (triage) step. QE outputs are checked per
     program (pw.x, ph.x, q2r.x, matdyn.x, hp.x, neb.x, wannier90.x, post-processing, epw.x; the rules are
     in STANDARDS.md). A check that raises keeps the error and where it happened in the task's `check_error`
     (and the event log), and the office marks the task "job check failed" with Recheck instead of "job running";
  6. starts queued researchers, at most 6 at once.
  Each cycle, for every task without an active researcher, `fix_structures` moves a summary's 3D-viewer structure
  into `analysis/` when a researcher pointed it elsewhere (a POSCAR, CONTCAR or .vasp file in the task): it copies
  it to `analysis/<path, dashed>.vasp` and rewrites the summary, since the Mac fetches only `analysis/` and the
  reports (event `structure_copied`; 2026-12-06, after two viewer 404s).
- **Triage:** at most 2 fixes in a row per job; after that the task waits for the user. A continuation after a clean stop
  before the time limit isn't a fix and uses no round (below).
- **Time limits** (2026-10-17): when a job ends, in any state, `stage_back` runs `rcc-stage out --since <its sbatch
  time> --list` for the job's calculation folders (login-node file copies; only files the job itself wrote) and removes
  a `RUNNING` marker it left, unless another job of the task is queued or running. What it copied is in the check
  (`recovered`), the event log (`stage_out_repaired`), the triage brief and the desk-card timeline. The check reads
  `rcc-stop.txt` as a clean stop: "Stopped cleanly before the time limit" (unconverged but intact; triage proposes a
  continuation), like QE's "Maximum CPU time exceeded" and "Program stopped by user request". The job is marked
  `clean_stop` when it ended on its own (COMPLETED or FAILED, not TIMEOUT) and every calculation that didn't converge
  stopped cleanly with nothing else wrong.
- **Continuations** (2026-10-17): a clean stop goes to triage without using one of the 2 rounds, and a
  `triage-N/` job that continued one doesn't count as a fix. Two safety stops send the task to the user instead: 6 clean
  stops in a row (`max_clean_stops` in `run/settings.json`), or a continuation that lowered a relaxation's energy by
  less than 1 meV (`min_progress_eV`; VASP relaxations stopped by LSTOP alone and QE relaxations, not MD or after
  LABORT). Real failures count as before.
- **Failed runs** (2026-12-03: "so I know why it failed"): when a researcher ends without a report, the station
  reads the result line of its `.rcc/run.jsonl` (`run_error`). An error there (Claude signed out, the turn limit) makes
  the step `RUN_FAILED` with the reason. `rcc-station json` gives the hub the reason and a Try again brief: what each
  failed step in a row was asked, matched to its archived log in `.rcc/history/`. The desk says why, with Try again
  (the same step again; the hub first checks the sign-in with `hub/rcc <cluster> auth`) and Reply.
- **Frozen jobs** (`frozen_jobs`): a running job (or array element) is flagged on the desk, with Stop the frozen job
  and Keep running, when its Slurm log shows an out-of-memory kill, a crash followed by 15 min of silence, or
  nothing it writes has changed for 3 h. For that last rule the station first reads the job's CPU time with
  `sstat` (`cpu_activity`): still growing means computing without writing (pw.x bands, one k-point per pool) or
  spinning in an MPI hang, so it gets 12 h; the first look waits a cycle (2026-12-07).
- **One researcher per task** (2026-12-06, after a task got three at once): a run is active while its process
  lives, whatever its log says (claude -p writes a result line at the usage limit, then waits and carries on).
  `.rcc/pid` holds the pid and login node; a run on the other node is checked over ssh (one `ps` per node per minute;
  an unreachable node counts as active unless the log has ended). `rcc-run` refuses to start beside a live run, and
  the station keeps that request queued for the next cycle.
- **Claude sign-in:** `claude auth status`, cached in `run/claude-auth.json` (every 30 min while signed in, every cycle
  while signed out, at once after a sign-in failure). Signed out shows on the cluster's section and floor and as a
  banner.
- **Submitting:** only the station runs `sbatch`, and only after an approval.
  - A `submit.txt` next to `job.sh` turns one approval into several sbatch lines of different sizes.
  - Slurm checks every line first (`--test-only`), and the batch is routed once all of its jobs end.
- **Helpers:**
  - `vasp_check.py`: plain-code convergence checks for VASP and QE (one rule per QE program);
  - `qe_io.py`: QE inputs, structures, moments, UPF identity and stale restart data (stdlib parsers);
  - `viz_io.py`: `rcc-structure`, VASP and QE alike (structures, trajectories, moments, densities; stdlib only: some
    clusters' system python3 has no usable numpy). A job folder with its own job.sh, a `done` marker and no VASP
    or QE inputs passes `vasp_check` as post-processing (a density reduction too large for the login node), unless
    its job.sh runs VASP or QE (then it fails: its calculations weren't found). `vasp_check` finds calculation folders
    up to 3 levels down (`<run>/<cell>/`), not inside another calculation folder;
  - `usage.py`: the ledger `run/usage.jsonl` and `rcc-usage` (every QE program recorded);
  - `plan.py`: layout and cost planner, and the approval card's resource check (QE: `-nk` pools; `nosym` counts
    k-points with time reversal only, `noinv` without it, and the plan says when no record ran without symmetry; ph.x,
    hp.x and neb.x sized from the pw.x run they build on, by a rough rule until records exist). A static run's SCF
    steps come from converged records of similar cells: with vacuum or without as the planned cell (`usage.vacuum_dirs`),
    then same elements and comparable size; a cell with vacuum sized from other sizes takes at least 45. It warns, without
    blocking, about a job.sh that runs VASP or a QE program without `rcc-stop-before` ("No stop timer"), also when
    there are no records to size it from;
  - `test_qe.py`: self-test of the QE checks and parsers; `test_steps.py`: vacuum detection and the SCF step count
    from similar cells; `test_viz.py`: `rcc-structure`'s readers, the grid reduction
    (against a brute-force average), the density file, manifests, runs in order and the fences; `test_stage.py`: stage-out order and atomic copies,
    `rcc-stop-before`'s timing and stop files, the station's repair and the clean-stop checks, on a throwaway kit
    copy (`hub/deploy.sh` runs all three with the guard's).

### Researchers (`cluster/bin/rcc-run`, `cluster/config/roles/`)
- **Runs:** headless Claude Code (Sonnet; effort medium, high for triage), started by the station in
  the task folder. Roles: setup, analysis, triage.
- **Prompt:** the role file, the task's code notes (`code-vasp.md` or `code-qe.md` from task.json
  "code", with only this role's section), cluster notes, standards (without the other code's section),
  the system page, and the lab's memory for this role, code, cluster and project (one line per fact; the facts are
  in `config/memory/`). The step's brief is in `.rcc/steps/`.
- **Guard** (`cluster/hooks/guard.py`, fails closed):
  - blocks sbatch, srun, mpirun, `rcc-stop-before`, VASP and every QE executable (any `*.x`), and wrappers such as `timeout`;
  - blocks ssh, scp, rsync, curl and other network copies; rm and mv;
  - blocks writes outside the task, into `.rcc/` or folders with a `RUNNING` marker, or to REVIEW and
    CARD files;
  - blocks reading POTCARs, and reading UPFs whole (`rcc-upf` gives their identity).
- **Tools on the cluster** (`cluster/bin/`):
  - `rcc-py`: sandboxed Python;
  - `rcc-potcar`: builds a POTCAR, prints only TITEL lines;
  - `rcc-upf`: a UPF's identity (element, US/PAW/NC, functional, cutoffs, md5 against SSSP), a QE input's
    species and cutoffs, or an SSSP set's entries;
  - `rcc-structure`: VASP or QE files to `analysis/<name>.vasp` for the desk card, plus the 3D viewer's extras with
    the same name (above): `--trajectory` from OUTCAR, XDATCAR (+ OSZICAR), vasprun.xml or pw.x outputs, several runs in
    order (an OSZICAR or Slurm output adds energies only); `--moments` from OUTCAR's "magnetization (x/y/z)" or pw.x;
    `--density` from a CHGCAR (ISPIN 2: the spin channel; `--minus` a difference on the same grid) or pp.x's cube or
    filplot (`--spin`); also QE cards and a k-mesh for a spacing. Researchers export a trajectory for every relaxation,
    moments for every spin-polarized result, a density only for bonding, charge transfer or spin localization, or
    when the user asks (analysis role).
  - **Where densities are reduced:** CHGCARs, WAVECARs and `.save` folders stay in scratch. `rcc-structure` reads the
    CHGCAR where it is and box-averages it (width f around every f-th point, periodic; the cell's integral is kept) to
    at most 64³ points per channel, about 1 MB. On a login node it takes at most 400 MB of input in total (about 22M
    grid values; 270 MB took 6 s and 0.35 GB on the Mac, the login nodes are slower) under a 240 s CPU limit; above that it refuses and
    the researcher proposes a one-core Slurm job (`density/job.sh`, which `vasp_check` passes as post-processing), or
    a setup adds the same command to the job.sh that writes the CHGCAR (after VASP, on the compute node).
  - `rcc-context`: a context pack for a calculation folder (QE: inputs, UPF identity, the station's check);
  - `rcc-usage plan|like|scaling`;
  - `rcc-stage`: job inputs to scratch, small outputs back; moves aside restart data from another
    structure (VASP WAVECAR and CHGCAR; QE `outdir/<prefix>.save`, compared with its XML). `out` copies the files the
    check reads first (rcc-stop.txt, done, CONTCAR, OSZICAR, QE `*.in`/`*.out`, OUTCAR; smallest first), then the
    rest, each to `.<name>.rcc-part` and renamed, skipping files already there; `in` removes an earlier job's stop
    requests from scratch;
  - `rcc-stop-before`: run by job.sh only; stops the code before Slurm's limit (Job scripts, below).

### Job scripts (`job.sh`; the pattern is in each cluster's notes, `cluster/config/clusters/<c>.md`)
- Written by setup and triage researchers, submitted only by the station. The task folder stays in project space and
  the run happens in scratch:
  1. `touch RUNNING`, then an EXIT trap that runs `rcc-stage out <dirs>` and removes `RUNNING` however the job ends;
  2. `RUN=$(rcc-stage in <dirs>)`;
  3. `trap 'exit 143' TERM`, so the time limit's TERM still runs the EXIT trap;
  4. `STOP=$(rcc-stop-before <margin> "$RUN/<dir>"...)`, the program (srun or mpirun, as the cluster notes say) in the
     foreground, never with `&` (a triage job once ran srun with `&` and every rank failed to read INCAR), `kill $STOP`.
- **Ending at the time limit:** `rcc-stop-before` reads the time left from Slurm (`SLURM_JOB_END_TIME`, else `squeue
  %L`; never the script's `-t`, which a submit.txt line can change). At the margin it writes STOPCAR `LSTOP = .TRUE.`
  (VASP stops after its ionic step) and `<prefix>.EXIT` (QE stops at its next check); QE inputs' `max_seconds` is set
  in the scratch copy at job start to the seconds until then. A third of the margin before the limit it adds `LABORT =
  .TRUE.` (VASP stops after its electronic step), for a step that ran long. It keeps these in place until killed (a
  program started later stops at once), removes them when killed, and leaves `rcc-stop.txt` (job, times) in each
  folder for the check. If the limit still comes first, Slurm kills the EXIT trap 30 s after its TERM (KillWait on
  both clusters): stage-out has brought the decisive files back first, and the station copies the rest when it sees
  the job end.
- **Margin:** max(15 min, 1.5 x the longest stretch the code runs before it can stop: one ionic step of a VASP
  relaxation or MD, otherwise one SCF step). `rcc-usage plan` prints it (`stop:`). A job shorter than twice the margin
  stops at half its time.

## How the Mac and clusters talk

Everything goes through the SSH master connection in `~/.ssh/config`: `ControlMaster auto`,
`ControlPersist 8h`, sockets `~/.ssh/cm-*`. The user logs in once per cluster with its two-factor login; every later ssh,
scp and rsync reuses that connection. If it drops, `hub/rcc` says to run `ssh <cluster>` again. Work on
the clusters keeps going without it.

| What | How | Code |
|---|---|---|
| Cluster state for the office | `ssh <c> rcc-station json` (stdout) | `hub/ui_state.py` |
| Task results to the Mac | rsync with an include list: BRIEF, REPORT, REVIEW, SUMMARY, `analysis/` plots and scripts, the viewer's exports (`*.vasp`, `*.view.json`, `*.xdatcar`, `*.moments.json`, `*.density.bin`, each at most 8 MB), and the station's small records (`.rcc/task.json`, `jobs.tsv`, `checks/`, `steps/`, `reports/`). Never POTCARs or bulk outputs | `hub/notebooks.py` |
| Approvals, cancels, follow-ups | JSON piped into `ssh <c> "cat > run/inbox/<x>.json"`, then `touch run/poke` | `hub/rcc` |
| New tasks | rsync the draft folder, then pipe `task.json` | `hub/push_task.py` |
| Code, roles, standards, specs | rsync, never `--delete`; then restart the station | `hub/deploy.sh` |
| Single files (review, paper PDF) | scp (SFTP protocol underneath; the review with `-p`) | `hub/rcc put-review` (`hub/reviewhold.py`), `put-paper` |

## A task's life

1. **Plan.** The user asks the lab master on the desk. New work gets a plain-text plan first. He writes
   drafts (`hub/drafts/<slug>/`: BRIEF.md, task.json).
2. **Create.** The user clicks Create. `push_task.py` checks the systems gate (a system must be converged,
   unless the user overrides) and the code (task.json "code" is script, vasp or qe and matches its system's;
   "programs" are that code's executables; no override), gives the next id for the project's code (`SIL003`; `LAB###` with no project; `hub/taskid.py`), copies the
   draft, and writes `.rcc/task.json` with status `new`.
3. **Setup.** The station starts a setup researcher. It writes inputs, `job.sh` (and `submit.txt` if
   the parts need different sizes), and `REPORT-setup.md`, sized with `rcc-usage plan`. Status:
   `waiting_owner`.
4. **Review and approve.** The lab master reviews it and writes the desk card. The card shows the
   resource check (requested vs suggested, flags). The user clicks Approve, the hub drops a `submit` file
   in the inbox, and the station runs `sbatch`. Status: `job_running`.
5. **Check.** When the job (or every job in its batch) ends, the station copies back anything its stage-out missed,
   then `vasp_check` decides converged or not, in code. A run stopped before the time limit is unconverged but intact.
6. **Next step.** Converged goes to analysis (plots, numbers, `REPORT-analysis.md`). Not converged goes
   to triage, which proposes a fix in `triage-N/` for the user to approve. A third failed fix waits for
   the user.
7. **Close.** The lab master reviews the analysis and the user accepts the card. Status: `done`. Results
   appear in the notebooks and the next slide deck.

Task statuses: `new`, `queued`, `working` (a researcher is running), `job_running`, `waiting_owner`,
`done`, `cancelled`.

## Where state lives

### On the Mac

| Path | Holds |
|---|---|
| `ui/state.json` | Everything the office shows, rebuilt every minute |
| `results/<task>/` | Small copies of each task's reports, plots, `CARD.json` |
| `notebooks/` | Generated Jupyter notebooks and their HTML pages |
| `hub/drafts/` | Drafts waiting for Create; `pushed/` keeps the created ones |
| `Talk/` | the user's own talks (untracked). No agent reads it (2026-12-03): `Read(**/Talk/**)` and `Edit(**/Talk/**)` are denied in every hub agent's settings (which also hides it from Grep and Glob), and the lab master's guard blocks Bash that names it |
| `hub/lab/` | Lab master's world: `ROLE.md`, `memory/` (the lab's memory), `nightly/` (the nightly run's role and settings), `state/` (each run's state file), `runs.jsonl` (his last runs), `STANDARDS.md`, `systems/`, `projects/`, `open-items.json`, `board.json` (the user's to-dos), `decisions.jsonl` (desk clicks), `card-history.jsonl` (every desk card version), `card-reviews.json` (Review it again queue), `requests.json` (requests waiting for him), `auto-review.json` (the switch, today's count, what was reviewed), `notifications.json` (each with its kind, for the office's scenes), `decks/`, `discuss/`, `history/`, `logs/`, `task-ids.txt` (the T### ledger) |
| `hub/lab/questions/` | Fock's question notes, one Markdown file per question (for an Obsidian vault later) |
| `hub/lab/fock/` | Fock's `ROLE.md`, `settings.json`, `guard.py`; `threads/`, `orders.json` (work orders), `logs/`, `activity.json` while he writes |
| `hub/literature/` | Hartree's role, settings and guard; reading lists (`L###-slug/`: `list.json` with its revisions, `thread.json`, `READING-LIST.md`, `searches/`); `activity.json` while he works; `logs/` |
| `hub/library/` | Papers, PDFs, notes, reference cache |
| `cluster/` | The kit deployed to each cluster (source of truth; edit here, then `hub/deploy.sh <c>`) |
| `ROADMAP.md` | Planned, tabled and done |
| `site.env` | This lab's owner, accounts and places: the owner's name, pronouns and one-line bio (`RCC_OWNER`, ...), the email Hartree's searches send, the clusters (`RCC_CLUSTERS`) with each one's kit folder, office label, floor style and clock (template `site.example.env`; read by `hub/site_config.py`); with `cluster/config/clusters/<c>.env` and `.md` it is the only place they live, and none of them leave the Mac |

### On each cluster (`<RCC>`: the kit folder set in `site.env`, `RCC_KIT_<CLUSTER>`)

| Path | Holds |
|---|---|
| `bin/`, `station/`, `hooks/`, `config/` | The deployed kit (owner-only, `chmod 700`) |
| `run/` | `heartbeat.json`, `events.jsonl`, `state.json` (jobs, queue), `settings.json`, `inbox/`, `usage.jsonl` (ledger) |
| `tasks/<ID>-slug/` | One folder per task (below): `<CODE><NNN>`, the project's code (SIL001) or LAB for work with no project |
| scratch | Where jobs run: `RCC_SCRATCH_RUNS` in `cluster/config/clusters/<cluster>.env` (often purged after a few weeks) |
| pseudopotentials | The DFT pack's QE sets (SSSP from Materials Cloud, with their JSON of cutoffs), where local.env's `RCC_SSSP_PBE` and `RCC_SSSP_PBESOL` say |

A task folder:
- `BRIEF.md`; `REPORT-<role>.md` with a Status line (READY, NEEDS_DECISION, BLOCKED); a later step appends its
  own part with its own Status line, and the station and the timeline read the last one;
  `SUMMARY-<role>.json`; `REVIEW-labmaster.md`;
- `job.sh`, optional `submit.txt`, the calculation folders (with `rcc-stop.txt` after a stop before the time limit),
  `triage-N/`, `analysis/`, `refs/`;
- `.rcc/`:
  - `task.json`: status, steps, plan;
  - `jobs.tsv`: every sbatch, with batches;
  - `steps/`: briefs; `checks/`: one JSON per job; `reports/`: earlier reports;
  - `resources.json`: the cached resource check.

## Fences

- **Approvals:** only the station submits, and only on an approval from the hub. Researchers can't
  run sbatch, srun or VASP (guard hook). The lab master drafts and reviews; approving is the user's:
  - his guard (`hub/lab/guard.py`, PreToolUse, fails closed; tests in `hub/lab/test_guard.py`) blocks
    `hub/rcc <cluster> approve | rerun | accept | cancel | allow-untested` in any spelling (a path, env
    prefixes and wrappers, `bash -c`, eval, substitutions, scripts, heredocs or pipes into a shell or an
    interpreter), and `new-task` in headless runs (in his terminal session Claude Code asks the user);
  - behind it, `hub/rcc` refuses the same commands when `RCC_LABMASTER` (set by `hub/labmaster`) is in its
    environment, and his settings deny them. The hub's own calls, for the user's clicks, don't carry the mark.
- **Hartree:** runs only `hub/lit`, one command at a time (`hub/literature/guard.py`), and Reads only attached images
  and the library's PDFs and notes; in a thread it changes only that list, and lists are started by the hub. Every paper is verified before it's added.
- **Fock:** writes only question notes and runs only the work order command (`hub/lab/fock/guard.py`).
  He never creates tasks or drafts; work starts only when the user clicks Make it work, and then the lab
  master drafts as usual. A note sent back and closed results each give him one turn and start nothing else.
- **Standards gate:** a task on a system that isn't converged can't be created or approved without
  the user's override (`hub/systems.py`). A task's code must be its system's (a system is one code, one
  functional and one pseudopotential set), with no override.
- **POTCARs:** never leave the cluster. The results rsync excludes them, the guard blocks reading them,
  and `rcc-potcar` prints only TITEL lines.
- **No local copies of cluster data** beyond the small result files (keep them out of folders a cloud drive syncs).
- **The hub:** listens on 127.0.0.1 only; actions need its per-run token.

## Known gaps

- The approve block can't see a command that runs in a fresh environment and hides its words (Terminal through
  `osascript` or `open`, launchd). None of those is in the lab master's allow list, so headless runs can't use them.
- The hub serves the whole project folder over GET on localhost, `hub/lab/` included.
- Stale comments: `ui/deck.js` mentions headless Chrome
  (exports use WebKit), and `ui_state.py`'s docstring describes the old `serve.sh` loop.
- A desk card's timeline has no SUs per job: the stations keep them only in their ledger (`run/usage.jsonl`).
  The timeline shows them once the station writes `elapsed` and `su` into `.rcc/checks/<job>.json` (not
  built). Desk approvals the station refused, and terminal reruns told apart from approvals, aren't in it.

## Operating it

| To | Do |
|---|---|
| Start | Open the app (it starts the hub) |
| Restart the hub after editing `hub/server.py` | Quit and reopen the app, when no lab master, Hartree or Fock run is active. Edits to `hub/actions.py`, `ui_state.py`, `notebooks.py` and their helpers apply within seconds without one |
| Ship cluster code | `hub/deploy.sh <cluster>`: copies the kit, fills in the owner's name, and restarts the station |
| See a station | `hub/rcc <cluster> status`; its log is `run/events.jsonl` |
| Reconnect | `ssh <cluster>` in Terminal (its two-factor login); check with `ssh -O check <cluster>` |
| Rebuild the app and tools | `app/build.sh` |
| Refresh the guide's screenshots (a lab's own guide) | `python3 docs/guide/make_shots.py` |
| Logs | App `~/Library/Logs/ResearchCommandCenter.log`; hub `hub/lab/server.log`, `hub/lab/actions.log`; agents `hub/lab/logs/`, `hub/literature/logs/`, `hub/lab/fock/logs/` |
| See Fock's threads | `python3 hub/questions.py list`, or `show <slug>` for one thread |
| See Hartree's lists and threads | `python3 hub/readinglists.py list`, or `show L009`; a list's revisions: `hub/lit log --list L009` |
| Ask Hartree from a terminal | `hub/hartree "<request>"`: a new list, searched at once (no questions); its thread is in the window afterwards |
| See a task's timeline | `python3 hub/timeline.py LAB015` (what its desk card shows, newest first) |
| Version history | Local git repo, no remote. Commit after each build (`git add -A && git commit`); `git log`, `git diff` and `git restore <file>` review or undo a change. `.gitignore` leaves out logs, generated notebooks and screenshots, app builds, assets, PDFs and `hub/lab/board.json` (private). The tool alone (code, agent roles, settings and guards, docs: an allowlist, committed files only) goes to a public GitHub repo (research-control-center-tool) with `python3 hub/tool_backup.py` (`--dry-run` lists it), along with the setup skill and the MIT license; the lab's repo has no remote |
