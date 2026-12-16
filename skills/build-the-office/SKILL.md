---
name: build-the-office
description: Build or change the lab's 3D office, a building drawn in the browser from the Kenney models in assets/, with a floor per cluster, desks where researcher agents work on tasks, offices for the agents on the person's computer, server racks whose lights are jobs, and labels showing the lab's live state. Follows the building plan in docs/layout.md and adapts it to the person's lab. Use when someone wants the office, wants it to show their lab's state, or wants to change its floors, rooms, styles, characters, night mode, sounds or music.
---

# Build the office

The office is a web page that draws the lab as a building you look into: the plan is `docs/layout.md`, and
`docs/images/` shows it built. Read both first, and `PLAN.md` if the person has one (`skills/plan-your-lab/`).

The office shows; the hub decides. The page draws whatever the lab's state says and sends the person's clicks to the
hub. It never writes files or talks to a cluster itself.

## 1. Agree what it shows

Ask, unless PLAN.md already says:
- **Floors:** one per cluster (my lab's choice), or per project, per instrument, per collaborator. And whether HQ, the
  top floor, has offices for the planner, the thinking partner and the literature scout, or only the agents they chose.
- **Names and moods:** what each agent is called; a style per floor (the plan has two, "brick" and "stucco"; they can
  invent their own palette and dressing).
- **Now or later:** whether the hub exists yet. If not, build the office against a sample state file (step 3), and
  connect it when the hub writes the same file.

## 2. Pick the tools

Default, unless the person prefers something else:
- **One static web page** using three.js as ES modules, loaded through an import map from a CDN with a pinned version,
  or copied into the project. No build step.
- From three.js's addons: `GLTFLoader` (the models), `CSS2DRenderer` (HTML labels over the scene), `SkeletonUtils`
  (cloning rigged characters).
- **Served over http** from the folder that holds `assets/`, by the hub or, before there is one, any small local
  server bound to the local machine (for example `python3 -m http.server --bind 127.0.0.1 8000`). Pages opened as
  `file://` can't load the models.

Other stacks (React Three Fiber, Babylon.js, a game engine) work too: the plan is in units and model names, not code.

## 3. The state it draws

The office polls one JSON document (every 20 seconds is plenty) and draws from it. Agree its shape with the hub
(`skills/hub-and-agents/`); until the hub exists, write a sample by hand. A shape that works:

```json
{
  "generated": "2026-01-15T10:20:00",
  "site": {"owner": "Alex", "pronouns": "they/them",
           "clusters": [{"id": "alpha", "name": "Alpha", "place": "University cluster", "style": "brick"}]},
  "floors": {
    "alpha": {"online": true,
              "tasks": [{"id": "LAB001-membrane-md", "title": "Membrane protein MD at 310 K",
                         "status": "job_running", "agent_running": false, "role": "setup"}],
              "jobs": [{"id": "812345", "state": "RUNNING", "task": "LAB001-membrane-md"}]}},
  "agents": {"planner": "idle", "thinking_partner": "thinking", "literature": "idle"},
  "waiting_on_you": [{"task": "LAB002-mesh-study", "ask": "Approve the job"}]
}
```

Task statuses in my lab: `new`, `queued`, `working` (an agent is running), `job_running`, `waiting_owner`, `done`,
`cancelled`. Use theirs if they differ, and keep the colours in `docs/layout.md` consistent everywhere.

## 4. Build it in this order

Look at the result after each step (step 5) before going on.

1. **Scene, camera, light, ground:** the orthographic camera at the plan's angle, day light, the lawn and the plaza.
2. **The building's shell** for the number of floors in the state's `site` (from the street up: the lobby, a floor per
   cluster with the first cluster just under the top, HQ): slabs, checkered floor surfaces, cutaway walls with
   windows, the lift shaft, floor labels.
3. **Furniture** for the lobby, the cluster floors (both styles) and HQ, from the plan's positions. Write a single
   helper that places a model by its footprint corner (or centre) and reuse it everywhere.
4. **People:** a researcher at each desk, the agents in their offices, seated and animated (`sit`, and the typing
   mix described in the plan).
5. **Labels** for people, floors and objects, with a status dot and details on click.
6. **Drawing the state:** each open task at a desk (always the same desk for the same task: its number modulo eight,
   or the next free one), the glow while its agent runs, rack lights for jobs, researchers on a break in the lobby
   while their job runs, papers on the person's desk when something waits for them. Redraw only the live parts on
   each poll, never the building.
7. **Controls:** floor buttons, orbit and zoom, hiding the walls and houses between the camera and the building.
8. **Night, sound and music:** the night lights and lamps, following the computer's light or dark setting; sound
   effects off until switched on; music modes over whatever is in `assets/music/`, evened out with the loudness levels
   in its CREDITS.md.
9. **Walks:** people walking between rooms door to door along the walkway, the lift between floors, hand-overs with a
   carried note and a speech bubble. This is the most work and the most charm; leave it for last.
10. **The desk panel** beside the scene, once the hub has actions (`skills/hub-and-agents/`): cards with buttons that
    post to the hub with its token.

## 5. Check it by looking

- Take screenshots after each step (a headless browser such as Playwright, or ask the person to look) and compare
  with `docs/images/`.
- Watch the browser console: no errors, no failed model loads (a 404 names the model and the folder).
- Try the edge cases: no cluster, one cluster, three; a task title too long for a label; many jobs at once; night;
  a cluster offline (its floor says so); a narrow window.
- Leave it open for a few minutes: memory and frame rate should hold steady while the state refreshes.

## 6. Make it theirs

- Their palette, their floors' dressing, a university or institute theme (mine has an optional one with a mascot and
  pennants), touches only their copy has.
- More music: `assets/music/CREDITS.md` lists 69 public-domain tracks and where to download them; two ship here.
- Keep names, places and anything personal in the lab's settings and state, never in the office's code, so the code
  could be shared without them.
