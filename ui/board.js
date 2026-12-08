// The side panel's "My board" (the user's to-dos and milestones) and the lab master's open items.
// office.js calls boardHTML() and itemsHTML() inside renderPanel, then wireBoard() once the panel is
// drawn. The data comes from ui/state.json (board, open_items); edits go through hub/server.py.

document.head.appendChild(Object.assign(document.createElement("style"), { textContent: `
  #panel .board .bh, #panel .items .bh { display: flex; justify-content: space-between; align-items: baseline; margin: 2px 0 4px; }
  #panel .board .bh + .bh, #panel .board .split { margin-top: 10px; }
  #panel .board .bh .sub { display: inline; margin: 0; font-size: 11px; }
  #panel .todo, #panel .ms .line, #panel .item .line { display: flex; align-items: baseline; gap: 6px; padding: 3px 0; }
  #panel .todo input, #panel .ms input { margin: 0; flex: none; position: relative; top: 1px; }
  #panel .todo .t, #panel .ms .t { flex: 1; min-width: 0; }
  #panel .todo .meta, #panel .ms .meta { flex: none; color: var(--muted); font-size: 11px; }
  #panel .todo.done .t, #panel .ms.done .t { text-decoration: line-through; color: var(--muted); }
  #panel .todo .x { border: 0; background: none; color: #a0a7b4; cursor: pointer; font-size: 14px; line-height: 1; padding: 0 2px; visibility: hidden; }
  #panel .todo:hover .x { visibility: visible; }
  #panel .late { color: #b3413b; font-weight: 600; }
  #panel .soon { color: #b7862a; font-weight: 600; }
  #panel .ms .t, #panel .item .line { cursor: pointer; }
  #panel .ms .bar { height: 4px; background: #eef0f4; border-radius: 2px; margin: 1px 0 5px 20px; overflow: hidden; }
  #panel .ms .bar i { display: block; height: 100%; background: #46c37b; }
  #panel .ms .more, #panel .item .more { margin: 2px 0 6px 20px; font-size: 12px; }
  #panel .item { border-bottom: 1px solid #eef0f4; }
  #panel .item:last-of-type { border-bottom: 0; }
  #panel .item .line { align-items: flex-start; }
  #panel .item .t { flex: 1; min-width: 0; }
  #panel .item .more { margin-left: 0; line-height: 1.45; }
  #panel .item .t, #panel .item .more { overflow-wrap: anywhere; }        /* long file paths wrap inside the card */
  #panel .item .more pre { white-space: pre-wrap; overflow-wrap: anywhere; max-width: 100%; }
  #panel .item .more table { display: block; max-width: 100%; overflow-x: auto; }
  #panel .item.done, #panel .item.moved { opacity: .6; }
  #panel .kind { flex: none; font-size: 10px; font-weight: 700; color: #fff; border-radius: 3px; padding: 1px 5px; position: relative; top: -1px; }
  #panel .tag-sent { flex: none; font-size: 10px; font-weight: 700; color: #2563eb; }
  #panel .bform input[type=text], #panel .bform select, #panel .bform input[type=date] { font: 12px/1.3 -apple-system, "Inter", "Helvetica Neue", sans-serif; border: 1px solid #d6dbe4;
      border-radius: 6px; padding: 5px 6px; box-sizing: border-box; background: #fff; color: var(--ink); }
  #panel .bform input[type=text] { width: 100%; margin-top: 6px; }
  #panel .bform .row2 { display: flex; gap: 6px; margin-top: 6px; }
  #panel .bform .row2 > * { flex: 1; min-width: 0; }
  #panel .todo .t { cursor: pointer; }
  #panel .tmore { margin: 0 0 8px 20px; font-size: 12px; }
  #panel .todo .t.open { white-space: pre-wrap; }
  #panel .bnote, #panel .bform textarea { width: 100%; box-sizing: border-box; min-height: 44px; margin-top: 6px; font: 12px/1.4 -apple-system, "Inter", "Helvetica Neue", sans-serif;
      border: 1px solid #d6dbe4; border-radius: 6px; padding: 5px 6px; resize: vertical; }
  #panel .shared { font-size: 10px; font-weight: 700; color: #2f7d4f; }
  #panel .tag-answered { flex: none; font-size: 10px; font-weight: 700; color: #2f7d4f; }
  #panel .todo .from { font-size: 10px; font-weight: 700; color: var(--muted); }
` }));

const KIND = { correction: ["correction", "#b3413b"], suggestion: ["follow-up", "#2563eb"], check: ["check", "#5b6475"],
               decision: ["for you", "#b7862a"], hub: ["hub fix", "#7a4fb5"] };
const RESEARCHER_WORK = ["correction", "suggestion", "check"];
const today = () => new Date().toLocaleDateString("en-CA");                       // YYYY-MM-DD, local time
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
function when(date, closed) {                                                      // "today", "Oct 2", red when overdue
  if (!date) return "";
  const days = Math.round((new Date(date + "T12:00") - new Date(today() + "T12:00")) / 864e5);
  const text = closed ? "" : days === 0 ? "today" : days === 1 ? "tomorrow" : "";
  const cls = closed ? "" : days < 0 ? "late" : days <= 2 ? "soon" : "";
  return `<span class="${cls}">${text || new Date(date + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric" })}</span>`;
}
const allTasks = (state) => Object.entries(state.floors || {}).flatMap(([c, d]) => (d.tasks || []).map((t) => ({ ...t, cluster: c })));
const taskName = (t) => (t.title || t.id.slice(5)).split(/[(,:]/)[0].trim();

// One-line summaries for the collapsible section headers.
export function boardMeta(state) {
  const b = state.board || {}, open = (b.todos || []).filter((t) => !t.done);
  const late = open.filter((t) => t.due && t.due < today()).length;
  const answered = open.filter((t) => t.answer && !t.answer.pending).length;
  const ms = (b.milestones || []).filter((m) => !m.reached).length;
  const parts = [open.length ? `${open.length} to-do${open.length === 1 ? "" : "s"}` : "", ms ? `${ms} milestone${ms === 1 ? "" : "s"}` : ""].filter(Boolean);
  return (parts.join(" · ") || "empty") + (answered ? ` · <span class="hot">${answered} answered</span>` : "") + (late ? ` · <span class="hot">${late} overdue</span>` : "");
}

export function itemsMeta(state) {
  const live = (state.open_items || []).filter((i) => ["open", "sent"].includes(i.status));
  const mine = live.filter((i) => i.kind === "decision").length;
  return live.length ? `${live.length} open` + (mine ? ` · <span class="hot">${mine} for you</span>` : "") : "none";
}

export function boardHTML(state, { esc, md, api, openCards, drafts, STATUS_COLOR, STATUS_TEXT, hex }) {
  const b = state.board || {}, todos = b.todos || [], milestones = b.milestones || [];
  const tasks = allTasks(state), byNum = Object.fromEntries(tasks.map((t) => [t.id.split("-")[0], t]));
  const edit = !!api.token;
  const byDue = (x, y) => (x.due || "9999").localeCompare(y.due || "9999") || x.created.localeCompare(y.created);
  const open = todos.filter((t) => !t.done).sort(byDue);
  const done = todos.filter((t) => t.done).sort((x, y) => (y.done_at || "").localeCompare(x.done_at || ""));
  const late = open.filter((t) => t.due && t.due < today()).length;
  const all = openCards.has("board-todos"), shown = all ? open : open.slice(0, 5);
  const link = (id) => `<a href="/notebooks/html/tasks/${esc(id)}.html" target="_blank">${esc(id.split("-")[0])}</a>`;
  // A to-do is private until the user sends it: to the lab master, or to the researcher on its linked task.
  const todo = (t) => {
    const key = "todo-" + t.id, opened = openCards.has(key), o = t.origin || {}, sent = t.sent || [], a = t.answer;
    const badge = a && !a.pending ? ` <span class="tag-answered">ANSWERED</span>` : sent.length ? ` <span class="tag-sent">SENT</span>` : "";
    const tk = t.task ? byNum[t.task.split("-")[0]] : null;
    const busy = tk && (["job_running", "working", "queued"].includes(tk.status) || tk.researcher_active);
    let h = `<div class="todo${t.done ? " done" : ""}" data-id="${esc(t.id)}">` +
      (edit ? `<input type="checkbox" data-b="todo-toggle" ${t.done ? "checked" : ""} title="${t.done ? "Mark not done" : "Mark done"}">` : "") +
      `<span class="t${opened ? " open" : ""}" data-expand="${key}">${o.id ? `<span class="from">${esc(o.id)}</span> ` : ""}${esc(opened ? t.text : clip(t.text, 110))}${badge}</span>` +
      `<span class="meta">${[t.task ? link(t.task) : "", when(t.due, t.done)].filter(Boolean).join(" · ")}</span>` +
      (edit ? `<button class="x" data-b="todo-delete" title="Delete">×</button>` : "") + `</div>`;
    if (!opened) return h;
    const ek = "tedit-" + t.id, dk = "__" + ek, editing = edit && openCards.has(ek);   // inline edit: text, due date, task
    if (!editing) delete drafts[dk];
    const dr = editing && (drafts[dk] ||= { text: t.text, due: t.due || "", task: t.task ? t.task.split("-")[0] : "" });
    h += `<div class="tmore" data-id="${esc(t.id)}">` + (editing ? `<div class="bform" data-form="${esc(dk)}">` +
        `<textarea name="text" maxlength="${o.id ? 1500 : 300}" rows="${Math.min(8, 2 + Math.floor(dr.text.length / 60))}">${esc(dr.text)}</textarea>` +
        `<div class="row2"><input type="date" name="due" value="${esc(dr.due)}" title="Due date (optional)"><select name="task" title="Link a task (optional)">${options(dr.task)}` +
        `${dr.task && !byNum[dr.task] ? `<option value="${esc(dr.task)}" selected>${esc(dr.task)}</option>` : ""}</select></div>` +
        `<div class="actions"><button class="primary" data-b="todo-edit">Save</button><button data-toggle="${esc(ek)}">Cancel</button></div></div>`
      : "") +
      sent.map((x) => `<div class="sub">Sent to ${esc(x.to)} · ${esc(x.time.slice(5, 16).replace("T", " "))}</div>`).join("");
    if (a?.pending) h += `<div class="sub">${a.offline ? "Can't see that cluster right now." : a.by === "lab master" ? "Waiting for the lab master's answer." : "Waiting for the researcher's report."}</div>`;
    else if (a?.by === "lab master") h += `<div class="sub">Answered by the lab master · ${esc(a.time.slice(5, 16).replace("T", " "))}</div>` +
      `<div class="actions"><button data-toggle="ans-${esc(t.id)}">${openCards.has("ans-" + t.id) ? "Hide answer" : "Read answer"}</button></div>` +
      (openCards.has("ans-" + t.id) ? `<div class="details">${md(a.text)}</div>` : "");
    else if (a) h += `<div class="sub">Answered: ${esc(a.status)} · <a href="/notebooks/html/tasks/${esc(a.task)}.html" target="_blank">Read the report</a></div>`;
    if (a && !a.pending && !t.done) h += `<div class="sub">Tick the box when you're done with it.</div>`;
    if (editing) return h + `</div>`;
    const editBtn = edit ? `<button data-toggle="${esc(ek)}">Edit</button>` : "";
    if (edit && !t.done && o.kind === "hub") h += `<div class="sub">A code fix to the app itself: ask Claude Code in the terminal. Agents can't change the app's code.</div><div class="actions">${editBtn}</div>`;
    else if (edit && !t.done) h += `<textarea class="bnote" data-note="${esc(t.id)}" placeholder="Note (optional): your decision or instructions">${esc(drafts["__note-" + t.id] || "")}</textarea>` +
      `<div class="actions"><button data-b="todo-ask" title="He plans it, drafts tasks or updates his open items">Ask the lab master</button>` +
      (t.task ? `<button data-b="todo-send" ${busy ? `disabled title="${esc(t.task.split("-")[0])} is busy; send it when that finishes"` : `title="Starts one researcher on ${esc(t.task.split("-")[0])} that does only this"`}>Send to researcher</button>` : "") + editBtn + `</div>`;
    else if (edit) h += `<div class="actions">${editBtn}</div>`;
    return h + `</div>`;
  };
  const milestone = (m) => {
    const linked = (m.tasks || []).map((id) => byNum[id.split("-")[0]] || { id, status: "unknown" });
    const n = linked.filter((t) => t.status === "done").length, key = "ms-" + m.id;
    const pct = m.reached ? 100 : linked.length ? Math.round((100 * n) / linked.length) : 0;
    return `<div class="ms${m.reached ? " done" : ""}" data-id="${esc(m.id)}"><div class="line">` +
      (edit ? `<input type="checkbox" data-b="milestone-toggle" ${m.reached ? "checked" : ""} title="${m.reached ? "Reopen" : "Mark reached"}">` : "") +
      `<span class="t" data-expand="${key}">${esc(m.title)}${m.shared ? ` <span class="shared" title="The lab master plans toward it">SHARED</span>` : ""}</span><span class="meta">${[when(m.target, m.reached), linked.length ? `${n}/${linked.length} tasks` : ""].filter(Boolean).join(" · ")}</span></div>` +
      `<div class="bar"><i style="width:${pct}%"></i></div>` +
      (openCards.has(key) ? `<div class="more">` + (linked.map((t) => `<div><span class="dot" style="display:inline-block;background:${hex(STATUS_COLOR[t.status] ?? 0x9aa3b2)}"></span> ` +
          `${t.title ? link(t.id) : `<b>${esc(t.id.split("-")[0])}</b>`} ${esc(t.title ? taskName(t) : "")} <span class="sub" style="display:inline">${esc(STATUS_TEXT[t.status] || t.status)}</span></div>`).join("") ||
          `<div class="sub">No linked tasks: tick it when you get there.</div>`) +
        (edit ? `<div class="actions"><button data-b="milestone-share" title="Shared milestones go into the lab master's instructions; the rest of your board stays private">${m.shared ? "Stop sharing" : "Share with lab master"}</button>` +
                `<button data-b="milestone-delete">Delete milestone</button></div>` : "") + `</div>` : "") + `</div>`;
  };
  const options = (sel) => `<option value="">No task</option>` + tasks.slice().sort((x, y) => y.id.localeCompare(x.id)).map((t) =>
    `<option value="${esc(t.id.split("-")[0])}" ${sel === t.id.split("-")[0] ? "selected" : ""}>${esc(t.id.split("-")[0])} ${esc(clip(taskName(t), 34))}</option>`).join("");
  const td = drafts.__todo ||= { text: "", due: "", task: "" }, mf = drafts.__ms ||= { title: "", target: "", tasks: "" };

  let html = `<div class="card board">`;
  html += `<div class="bh"><b>To-dos</b><span class="sub">${open.length ? `${open.length} open` : "all clear"}${late ? ` · <span class="late">${late} overdue</span>` : ""}</span></div>`;
  html += shown.map(todo).join("") + (all ? done.slice(0, 20).map(todo).join("") : "");
  if (!todos.length) html += `<div class="empty">Nothing on your list yet.</div>`;
  const more = open.length - shown.length;
  const moreText = all ? "Show less" : [more > 0 ? `${more} more` : "", done.length ? `${done.length} done` : ""].filter(Boolean).join(" · ");
  html += `<div class="actions">${edit ? `<button data-toggle="board-add">${openCards.has("board-add") ? "Close" : "+ To-do"}</button>` : ""}` +
          `${moreText ? `<button data-toggle="board-todos">${moreText}</button>` : ""}</div>`;
  if (edit && openCards.has("board-add")) html += `<div class="bform" data-form="__todo">` +
    `<input type="text" name="text" maxlength="300" placeholder="What needs doing?" value="${esc(td.text)}">` +
    `<div class="row2"><input type="date" name="due" value="${esc(td.due)}" title="Due date (optional)"><select name="task" title="Link a task (optional)">${options(td.task)}</select></div>` +
    `<div class="actions"><button class="primary" data-b="todo-add">Add</button></div></div>`;

  const pending = milestones.filter((m) => !m.reached).sort((x, y) => (x.target || "9999").localeCompare(y.target || "9999"));
  const reached = milestones.filter((m) => m.reached);
  const allMs = openCards.has("board-ms");
  html += `<div class="bh split"><b>Milestones</b><span class="sub">${milestones.length ? `${reached.length} of ${milestones.length} reached` : ""}</span></div>`;
  html += pending.map(milestone).join("") + (allMs ? reached.map(milestone).join("") : "");
  if (!milestones.length) html += `<div class="empty">No milestones yet.</div>`;
  html += `<div class="actions">${edit ? `<button data-toggle="ms-add">${openCards.has("ms-add") ? "Close" : "+ Milestone"}</button>` : ""}` +
          `${reached.length ? `<button data-toggle="board-ms">${allMs ? "Hide reached" : `${reached.length} reached`}</button>` : ""}</div>`;
  if (edit && openCards.has("ms-add")) html += `<div class="bform" data-form="__ms">` +
    `<input type="text" name="title" maxlength="160" placeholder="Milestone, e.g. Gap comparison ready for the group meeting" value="${esc(mf.title)}">` +
    `<div class="row2"><input type="date" name="target" value="${esc(mf.target)}" title="Target date (optional)">` +
    `<input type="text" name="tasks" placeholder="Tasks, e.g. SIL011 LAB003" value="${esc(mf.tasks)}" title="Linked tasks: progress counts the ones that are done"></div>` +
    `<div class="actions"><button class="primary" data-b="milestone-add">Add</button></div></div>`;
  return html + `</div>`;
}

export function itemsHTML(state, { esc, md, api, openCards }) {
  const items = state.open_items || [];
  const live = items.filter((i) => ["open", "sent"].includes(i.status)), shut = items.filter((i) => !["open", "sent"].includes(i.status));
  const all = openCards.has("items-all"), shown = all ? live : live.slice(0, 5);
  const row = (i) => {
    const [label, color] = KIND[i.kind] || [i.kind, "#5b6475"], key = "item-" + i.id, opened = openCards.has(key);
    const b = [];
    if (api.token && i.status === "open" && i.task && RESEARCHER_WORK.includes(i.kind))
      b.push(`<button class="primary" data-b="item-send" title="Starts one ${esc(i.role)} researcher on ${esc(i.task.split("-")[0])} that does only this">Send to researcher</button>`);
    const bd = (state.builds || {})[i.id], live = ["open", "sent"].includes(i.status);   // the old builder's change (hub/build.py)
    const chat = (state.builder?.items || {})[i.id];                   // the builder chat on it (hub/builder.py)
    if (api.token && live) {
      if (bd?.status === "ready") b.push(`<button class="primary" data-b="build-merge" title="Applies the builder's commit to the code and marks this done">Merge</button>`,
                                         `<button data-build-diff>View changes</button>`, `<button data-b="build-discard">Discard</button>`);
      else if (chat) b.push(`<button class="primary" data-builder-open="${esc(chat)}">Open builder chat</button>`);
      else b.push(`<button${i.kind === "hub" ? ' class="primary"' : ""} data-b="item-build" title="Opens a builder chat on it: Claude Code on the live code, as in your terminal. It asks before risky steps and commits its change">Send to builder</button>`);
    }
    if (api.token && live) b.push(`<button data-b="item-done">Mark done</button>`, `<button data-b="item-to-board">Move to my board</button>`);
    const buildTag = live && chat && bd?.status !== "ready" ? `<span class="tag-sent" style="background:#4f8ef7">WITH BUILDER</span>` : !live || !bd ? "" : bd.status === "running" ? `<span class="tag-sent" style="background:#4f8ef7">BUILDER WORKING</span>` :
      bd.status === "ready" ? `<span class="tag-sent" style="background:#127a75">CHANGE READY</span>` : "";
    const buildMore = !live || !bd ? "" : bd.status === "running" ? `<div class="sub">The builder has been working on it since ${esc((bd.started || "").slice(11, 16))}.</div>` :
      bd.status === "ready" ? `<div class="build"><div class="sub"><b>The builder's change</b> · ${esc(bd.stat || "")}</div>${md(String(bd.summary || "").replace(/^# /, "### "))}` +
        `<div class="sub">Tests: ${(bd.tests || []).map((t) => `${t.ok ? "✓" : "✗"} ${esc(t.test)}`).join(" · ")}</div>` +
        (bd.after ? `<div class="sub">After merging: ${esc(bd.after)}</div>` : "") + `</div>` :
      ["no change", "failed"].includes(bd.status) ? `<div class="sub">Builder: ${esc(bd.status)}${bd.why ? " (" + esc(bd.why) + ")" : ""}. You can send it again.</div>` : "";
    const status = buildTag || (i.status === "sent" ? `<span class="tag-sent">SENT</span>` : ["done", "moved"].includes(i.status) ? `<span class="sub" style="display:inline">${i.status === "moved" ? "on your board" : "done"}</span>` : "");
    return `<div class="item ${esc(i.status)}" data-id="${esc(i.id)}"><div class="line" data-expand="${key}">` +
      `<span class="kind" style="background:${color}">${esc(label)}</span><b>${esc(i.task && i.kind !== "hub" ? i.task.split("-")[0] : i.id)}</b>` +
      `<span class="t">${opened ? "" : esc(clip(i.text, 96))}</span>${status}</div>` +
      (opened ? `<div class="more">${md(i.text)}<div class="sub">${esc(i.id)} · filed ${esc((i.created || "").slice(0, 10))} by ${esc(i.by || "the lab master")}` +
        `${i.task && RESEARCHER_WORK.includes(i.kind) ? ` · for the ${esc(i.role)} researcher` : ""}${i.sent ? ` · sent ${esc(i.sent.slice(5, 16).replace("T", " "))}` : ""}${i.note ? ` · ${esc(i.note)}` : ""}</div>` + buildMore +
        (b.length ? `<div class="actions">${b.join("")}</div>` : "") + `</div>` : "") + `</div>`;
  };
  let html = `<div class="card items">`;
  html += shown.map(row).join("") || `<div class="empty">Nothing open. Corrections and follow-ups from his reviews land here.</div>`;
  if (openCards.has("items-closed")) html += shut.map(row).join("");
  const more = live.length - shown.length;
  const buttons = [more > 0 || all && live.length > 5 ? `<button data-toggle="items-all">${all ? "Show less" : `${more} more`}</button>` : "",
                   shut.length ? `<button data-toggle="items-closed">${openCards.has("items-closed") ? "Hide closed" : `${shut.length} closed`}</button>` : ""].filter(Boolean);
  return html + (buttons.length ? `<div class="actions">${buttons.join("")}</div>` : "") + `</div>`;
}

export function wireBoard(panelEl, { doAction, drafts, openCards, rerender, flush }) {
  panelEl.querySelectorAll("[data-expand]").forEach((el) => {
    el.onclick = (e) => {
      if (e.target.closest("a, button, input")) return;
      const k = el.dataset.expand;
      openCards.has(k) ? openCards.delete(k) : openCards.add(k);
      rerender();
    };
  });
  panelEl.querySelectorAll(".bform").forEach((form) => {
    const draft = drafts[form.dataset.form];
    form.querySelectorAll("input, select, textarea").forEach((input) => {
      input.oninput = input.onchange = () => { draft[input.name] = input.value; };
      input.onblur = flush;
      if (["text", "textarea"].includes(input.type)) input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); form.querySelector("[data-b]").click(); } };
    });
  });
  panelEl.querySelectorAll(".bnote").forEach((ta) => {
    ta.oninput = () => { drafts["__note-" + ta.dataset.note] = ta.value; };
    ta.onblur = flush;
  });
  panelEl.querySelectorAll("[data-build-diff]").forEach((el) => {    // the builder's change, as a diff in a window
    el.onclick = async (e) => {
      e.stopPropagation();
      const id = el.closest("[data-id]").dataset.id;
      const j = await (await fetch(`/api/build?item=${encodeURIComponent(id)}`, { cache: "no-store" })).json().catch(() => ({ error: "The hub didn't answer." }));
      const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
      const lines = String(j.diff || j.error || "").split("\n").map((l) => `<span style="${l.startsWith("+") && !l.startsWith("+++") ? "background:#d7f5e6;color:#03543f" :
        l.startsWith("-") && !l.startsWith("---") ? "background:#fde2e2;color:#9b1c1c" : l.startsWith("@@") ? "color:#7a6a58" : l.startsWith("diff ") ? "font-weight:700" : ""}">${esc(l)}</span>`).join("\n");
      const m = Object.assign(document.createElement("div"), { className: "build-diff" });
      m.style.cssText = "position:fixed;inset:0;z-index:60;background:rgba(12,14,20,.86);display:flex;align-items:center;justify-content:center";
      m.innerHTML = `<div class="bd-view" style="width:min(92vw,1100px);height:86vh;background:#fbf5ea;border-radius:8px;display:flex;flex-direction:column;padding:16px 20px">` +
        `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px"><b>${esc(id)}: the builder's change</b><button data-close>Close (Esc)</button></div>` +
        `<pre style="flex:1;overflow:auto;margin:0;font:12px/1.45 ui-monospace,Menlo,monospace;white-space:pre-wrap;background:#fff;border:1px solid #eadfcd;border-radius:6px;padding:10px">${lines}</pre></div>`;
      const close = () => { m.remove(); document.removeEventListener("keydown", key, true); };
      const key = (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); close(); } };
      document.addEventListener("keydown", key, true);
      m.onclick = (ev) => { if (ev.target === m || ev.target.dataset.close !== undefined) close(); };
      document.body.appendChild(m);
    };
  });
  panelEl.querySelectorAll("[data-b]").forEach((el) => {
    const action = el.dataset.b;
    const go = async (e) => {
      e.stopPropagation();
      if (action === "todo-add" || action === "milestone-add") {
        const form = el.closest(".bform"), draft = drafts[form.dataset.form];
        document.activeElement?.blur();
        const body = action === "todo-add" ? { action, text: draft.text, due: draft.due, task: draft.task }
                                           : { action, title: draft.title, target: draft.target, tasks: draft.tasks };
        if (await doAction(body, el)) {
          delete drafts[form.dataset.form];
          openCards.delete(action === "todo-add" ? "board-add" : "ms-add");
          rerender();
        }
        return;
      }
      const id = el.closest("[data-id]").dataset.id;
      if (action === "todo-edit") {
        const key = "__tedit-" + id;
        document.activeElement?.blur();
        if (await doAction({ action, id, ...drafts[key] }, el)) { delete drafts[key]; openCards.delete("tedit-" + id); rerender(); }
        return;
      }
      if (action === "todo-ask" || action === "todo-send") {
        if (await doAction({ action, id, note: drafts["__note-" + id] || "" }, el)) { delete drafts["__note-" + id]; rerender(); }
        return;
      }
      doAction({ action, id }, el);
    };
    if (el.type === "checkbox") el.onchange = go; else el.onclick = go;
  });
}
