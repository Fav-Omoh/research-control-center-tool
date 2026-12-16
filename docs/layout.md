# The office: a building plan

This is the plan of the 3D office in my own lab, in words and numbers, so your agent can build one like it (or
unlike it) from the models in `assets/`. There's no code here on purpose: what fits your lab is for you and your
agent to decide. The pictures in `images/` show what this plan looks like when it's built.

| | |
|---|---|
| ![The whole building](images/overview.jpg) | ![The building at night](images/night.jpg) |
| ![The top floor: the planner, the thinking partner, the literature scout and your desk](images/floor-hq.jpg) | ![A cluster floor](images/floor-alpha.jpg) |
| ![A second cluster floor in the other style](images/floor-beta.jpg) | ![The lobby](images/floor-lobby.jpg) |

## The idea

The lab is a building you look into from above. Each floor is a place where work happens, and what you see is the
lab's real state: a researcher typing at a desk is an agent running on a task; a light on a server rack is a job on
the cluster; a red dot on a label is something waiting for you. Nothing in the scene is decoration for its own
sake: every person and object either stands for something in the lab or makes the place feel lived in.

From the street up:

1. **The lobby** at street level: a reception desk, a directory of who's where, a screen with today's news, and a
   game corner where researchers take a break while their jobs run.
2. **One floor per cluster** (or per machine you compute on). Each has eight desks, a server room whose lights
   show the jobs, and a coffee corner. The first cluster in your settings is the floor just under the top.
3. **The top floor (HQ)**: your desk, the planner's office, the thinking partner's office, the literature
   scout's office, a lounge, the task board and the lab's memory as a shelf of binders.

A glass lift outside the right edge joins the floors; the planner rides it to visit researchers.

## Units and axes

- One unit is one tile of the furniture kit. Each floor is **10 units wide (x) and 7 deep (z)**.
- The origin is a floor's back-left corner: x runs to the right along the long back wall, z runs toward the
  street and the viewer, y is up.
- Floors are **2.3 units apart**; walls are **1.29 high**. The ground is at y = -0.2.
- Below, `(x, z)` is a position on a floor and `rot` a turn about y, in radians.

## Loading the models

All six kits are Kenney's (CC0). Every model is a `.glb`, although two kits keep them in a folder called
`GLTF format`:

| Kit | Folder | Used for |
|---|---|---|
| Furniture Kit | `assets/kenney-furniture-kit/Models/GLTF format/` | walls, desks, chairs, sofas, lamps, kitchen, shelves |
| Nature Kit | `assets/kenney-nature-kit/Models/GLTF format/` | trees, flowers, a palm and a cactus |
| Mini Characters | `assets/kenney-mini-characters/Models/GLB format/` | every person in the office |
| City Kit (Suburban) | `assets/kenney-city-kit-suburban/Models/GLB format/` | the houses behind the building |
| Car Kit | `assets/kenney-car-kit/Models/GLB format/` | cars on the street, the delivery and fire trucks |
| Cube Pets | `assets/kenney-cube-pets/Models/GLB format/` | an office dog, if you want one |

Things worth knowing before your agent starts (each cost me an afternoon):

- **Serve the folder over http** (any small local server). Opened as a `file://` page, the browser refuses to
  load the models.
- **Place a model by its footprint.** Measure each model's bounding box after loading and set its position so
  the box's minimum corner sits at the `(x, z)` you want (or its centre, for round things like tables and rugs),
  with its bottom on the floor. The positions in this plan are those corners.
- **Nature Kit materials are metallic** and render black without an environment map: set metalness to 0 and
  roughness to about 0.85 as each model loads.
- **People need a skeleton-aware clone.** Mini characters are rigged; copying one with a plain clone breaks its
  animation. In three.js that's `SkeletonUtils.clone`. Load each file once and clone it per use.
- **Tint by cloning the material**, or every copy of that model changes colour.
- **Sounds are MP3** (Safari can't play the kits' original OGG files), and a browser plays nothing until the
  first click.

## The street

In front of the building (larger z), all flat shapes except the models:

- A lawn (green, 0x8fb56a) under everything; a pale plaza (0xd6d0c2) around the building, about 17 by 12.5.
- A road at z ≈ 12.3, 3.2 wide, dark grey with white dashes, a light curb on the building's side.
- **Trees** from the Nature Kit (`tree_default`, `tree_detailed`, `tree_oak`) at scale 2.2 along the street, and
  a few at 2.6 to the sides and behind.
- **Street lamps**: a thin dark post with an arm and a lamp head (simple boxes), three along the curb, each with a
  warm point light that comes on at night.
- **Two park benches**, each between two small stone flower beds planted with the kit's `flower_*` models. (The
  kit's bench looks like a kitchen chair: I built the park bench from boxes, wooden slats on dark iron ends.)
- **Houses** behind and to the left of the building: the City Kit's `building-type-*` at scale 3.1, a row behind
  and a short column on the left, so the building sits in a neighbourhood.
- **Cars** in both lanes (`sedan`, `taxi`, `sedan-sports`, `van`, `suv`, `hatchback-sports` at scale 0.55), looping
  past at slightly different speeds.
- **A sign** on the lobby's front: the lab's name in cream serif capitals on a dark board, drawn on a canvas and
  used as a texture (not a floating label).

## Every floor

- **A slab** a little larger than the floor, its edge in the floor's band colour, and **one checkered floor surface**
  (a canvas texture of 10 by 7 squares in two close shades with faint grout lines) instead of 70 tile models: same
  look, far fewer draw calls.
- **A cutaway:** walls only on the two back sides (z = 0 and x = 0), from the kit's `wall`, with a `wallWindow` every
  third piece, tinted the floor's wall colour. Above them, a faint glass band up to the next slab. The front and right
  sides are open, so you see in.
- **Wall lamps** (`lampWall`, scale 1.8) on the back walls between the windows, each with a real warm light at night.
- **The lift shaft:** a glass column outside the right edge at about (10.6, 0.8) with two dark corner posts.
- **The floor's label** just outside the right edge: its name, and under it a line (where the cluster is, or how many
  tasks are active).

Colours (hex) and the footstep sound each floor uses:

| Floor | Walls | Floor | Slab edge | Rugs | Footsteps |
|---|---|---|---|---|---|
| Lobby | e9e4da | d9d4c9 | 6b7383 | | concrete |
| HQ | dfe3ea | 8d96a6 | 3b4352 | 5b6b8c | carpet |
| Cluster, "brick" style | 9b4d3c | a8744a | 8a3f31 | 1f3f6e | wood |
| Cluster, "stucco" style | f3eee4 | e6d3ad | f1ede4 | 7fc8c4 | concrete |

The two cluster styles are moods for where a cluster lives: brick is warm wood and a library corner (a New England
campus, in autumn), stucco is bright with plants and a palm (California). Make your own: a style is a palette and a
few things that dress the floor.

## The lobby

- **The front:** a glass storefront along the street side (z ≈ 7) with an entrance gap from x 3.1 to 4.5, a
  `rugDoormat` inside it, and the sign above.
- **Reception:** a `deskCorner` at (2.0, 2.0) with a `computerScreen` and a `lampRoundTable` on it.
- **The directory:** a dark panel on the back wall, 1.8 wide, centred at x 4.9. Its label lists the floors and who is
  on each.
- **Today in the lab:** a `cabinetTelevision` and `televisionModern` against the left wall at about z 3, turned to
  face the room. Its label shows the day's summary.
- **Seating:** a `loungeSofaLong` at (0.5, 5.0) and a `tableCoffeeGlassSquare` at (0.9, 4.2).
- **The game corner** (right side), built from boxes: a ping-pong table (green top, white line and net) centred at
  (7.4, 3.8), an arcade cabinet (purple, with a glowing cyan screen) at (8.8, 0.35), a foosball table at (6.2, 6.0),
  and two bean bags (squashed spheres, orange and blue) near (9.2, 5.8).
- **Plants:** `pottedPlant` and `plantSmall1` in the corners.
- **Break spots,** where a researcher whose job is running stands or sits: at either end of the ping-pong table
  (`interact-right` and `interact-left`), at the arcade, at either side of the foosball table, and on the bean bags
  and the sofa (`sit`).

## A cluster floor

- **Eight desks** in two rows of four, at x = 1.4, 3.2, 5.0 and 6.8, in a back row at z = 1.5 and a front row at
  z = 4.3. Each is a `desk` with a `computerScreen` and `computerKeyboard` on top (y 0.38, turned to face the back
  wall), and a `chairDesk` behind it at (x + 0.14, z - 0.5). The researcher sits on the far side, facing you.
- **A screen glow** for each desk: a soft additive sprite in front of the screen, shown only while that researcher's
  agent is running. (Real lights here would slow every material down.)
- **The server room:** three `bookcaseClosedDoors` tinted almost black (2a2f38) against the right side at x 8.35,
  z 1.9 to 3.1, turned to face the room. On their tops, a small glowing light per job: green running, amber queued,
  up to twelve. Its label says how many jobs and lists them.
- **The coffee corner:** a `kitchenBar` in the back-left corner with a `kitchenCoffeeMachine` on it.
- **A rug** (`rugRectangle`, the floor's rug colour) at (2.2, 5.6) and a `trashcan` at (7.9, 6.4).
- **Brick style:** a `bookcaseClosedWide` with `books` against the left wall, a `coatRackStanding`, a
  `loungeChairRelax` with a `lampRoundFloor` beside it (a reading lamp with a real light at night), a `radio` on the
  bar, a `tree_oak_fall` in a pot in the front-right corner, and two small pumpkins (orange boxes) by it.
- **Stucco style:** a `loungeDesignSofa` with a `pillowBlue` against the left wall, a `kitchenBlender` on the bar (a
  smoothie bar), `pottedPlant` and `plantSmall*`, a `tree_palmShort` in a pot, a `cactus_short`, and a surfboard (a
  flattened capsule, coral) leaning in the back-right corner.

## The top floor (HQ)

An open-plan floor with three glass offices. Partitions are a low wooden base (0.22 high), glass above it to 1.05
and thin grey frame posts; each office has a wooden door that swings open when someone comes within reach and closes
behind them.

| Room | Where (x, z) | Door |
|---|---|---|
| The thinking partner's office | front left: x 0 to 3.4, z 4.3 to 7 | at x 2.8 in the wall at z 4.3 |
| The literature scout's office | front right: x 6.3 to 10, z 4.0 to 7 | at x 6.85 in the wall at z 4.0 |
| The planner's office | back right: x 6.2 to 9.1, z 0 to 2.6 | at x 6.85 in the wall at z 2.6 |
| The lounge and kitchenette | back left, open: x 0 to 2.4, z 0 to 4.3 | none |
| To the lift | right edge: x 9.1 and beyond, z 0 to 2.6 | none |

**A walkway** runs across the middle at z = 3.3. Everyone walks door to door: out of their room by its door, along
the walkway, in by the other door. That one rule makes the walks look natural and keeps people out of the furniture.

- **Your desk,** in the shared middle: a `deskCorner` at (4.2, 3.8) with a `laptop`, a `chairDesk` facing the back
  wall, a `lampSquareTable`, and an open lab notebook (two thin cream pages). Papers stack on it when something waits
  for you.
- **The task board** on the back wall: a white board 2.6 wide centred at x 3.4, with one sticky note per open task in
  its status colour.
- **The lab's memory:** a wooden bookcase on the back wall from x 4.95 to 5.9: one binder for the standards (darker,
  thicker) and one per method page the lab has validated, box files and archive boxes below, a tray of index cards on
  top. A change waiting for your approval is a loose page on top.
- **The planner's office:** a `desk` at (7.1, 0.9) with a `computerScreen` and a `lampRoundTable`, a `chairDesk`, the
  planner sitting with their back to the room; a `bookcaseOpen` with `books`, a `loungeDesignChair`, a `rugSquare`, a
  `plantSmall2`.
- **The thinking partner's office:** a `tableRound` (scale 1.2) on a lilac `rugRound` (cdb8d8) centred at (1.75,
  5.75), a `chairCushion` on their side with their `laptop` (it glows while they think), a second `chairCushion` across for
  you, a whiteboard on the left wall (drawn on a canvas: a big "Q?", two columns headed "known" and "assumed", a red
  curve), and a `pottedPlant`.
- **The literature scout's office:** a `desk` facing the room at (7.55, 5.3) set up like a cluster desk, a
  `bookcaseOpen` and a `bookcaseOpenLow` with `books` along the right edge, a pale blue rug (b9c7d9), and a
  `lampRoundFloor` reading lamp with a real light.
- **The lounge:** a `kitchenBar` with a `kitchenCoffeeMachine` and a `stoolBar` in the back-left corner, a
  `cabinetTelevision` and `televisionModern` against the left wall, a `speaker`, a `tableCoffee`, and a `loungeSofa`
  facing the TV on a `rugRounded`.

## People

All from the Mini Characters kit (`character-female-a` to `-f`, `character-male-a` to `-f`), at scale 1.15. Each
file carries the animations `idle`, `walk`, `sprint`, `sit`, `interact-right`, `interact-left`, `holding-right`,
`holding-left`, `holding-both`, `pick-up`, `emote-yes`, `emote-no` and others. Two I made by mixing tracks:

- **Typing:** the legs and body of `sit` with the arms of `interact-right`, played fast while an agent works and
  slowly while it waits on you.
- **Carrying papers:** the legs and body of `walk` with the arms of `holding-right`, for a note taken to another
  office.

Who is where:

- **Researchers:** a team of eight per cluster floor, one per desk, always there. A task takes the desk its number
  maps to. Free researchers sit and read; one whose agent is running types (and the screen glows); one whose job is
  running on the cluster goes down to the lobby for a break and comes back when it ends. I named mine after pioneers of
  my field; name yours after yours.
- **The planner** works at their desk on HQ, rides the lift to a cluster floor to talk to a researcher whose report
  they review, and takes breaks in the lounge.
- **The thinking partner** sits at their round table; they walk a question note to the planner when you hand work over,
  and visit the literature scout with a request.
- **The literature scout** types at their desk while they search, and brings a finished reading list back.
- **When agents hand each other something,** they walk to meet and say a line in a speech bubble.
- **An office dog** (Cube Pets `animal-dog`) can bring status lines into the scene: it trots out of the lift, sits
  near the front and reacts (a hop and a wag for good news, a head shake for bad). A delivery truck pulling up for
  good news, a fire truck for trouble: small scenes like these make the office fun to keep open.

## Labels

Labels are HTML drawn over the scene (three.js's `CSS2DRenderer`), not 3D text: crisp, clickable, styled with CSS.
A label has a short head (a name and a status dot) and details that open on a click and stay open across refreshes.
People's labels sit above their heads; objects' labels (the task board, the directory, the server room) above the
object.

Status colours, used everywhere (dots, sticky notes, the panel):

| Status | Colour |
|---|---|
| new, queued | grey 9aa3b2 |
| an agent working | blue 4f8ef7 |
| a job on the cluster | amber f5b942 |
| waiting on you | red ef5b5b |
| done | green 46c37b |
| cancelled | dark grey 6b7280 |

## Camera and controls

- **An orthographic camera** at an isometric-style angle: 35° above the horizon looking at one floor, 22° for the
  whole building. Drag to orbit, scroll or pinch to zoom, double-click to go back.
- **Floor buttons** in the top-left corner: "Whole building", then each floor from the top down. Looking at one
  floor hides the floors above it.
- **As the view turns,** the back walls (and what hangs on them) and the houses between the camera and the building
  hide, so nothing blocks the view.

## Light, night and sound

- **Day:** a hemisphere light (sky e6efff, ground 6a5d4a, intensity 1.7) and a warm sun (fff4e0, 2.3) with soft
  shadows.
- **Night:** the same lights at moonlight values (sky 7385bd, ground 1d1b27, 0.45; sun a9bcff, 0.55) and a night sky
  behind the page; every lamp comes on: wall lamps, floor lamps and street lamps with real lights, desk and table
  lamps as a glowing shade with a soft halo. Fade between the two over about three seconds. Follow the computer's
  light or dark setting, with a switch to pin either one.
- **Sound effects** (`assets/sfx/`, off until switched on): a floor button (`select_001`), a setting changed
  (`toggle_001`), the lift arriving (`bong_001`), a note put down (`drop_002`), something new for you
  (`drop_002` then `confirmation_002`), an answer from an agent (`confirmation_002`), a job starting (`click_003`),
  a job finishing (`tick_002`), a decision waiting on you (`question_001`), your click accepted (`confirmation_001`),
  and footsteps on each floor's surface (`footstep_carpet_*`, `footstep_concrete_*`, `footstep_wood_*`), quiet, and
  only for the floor in view.
- **Music** (`assets/music/`): modes (off, lofi, piano, jazz, a mix) that shuffle what's in the folder, with the
  loudness of each track evened out (the levels are in `assets/music/CREDITS.md`) and a slow fade between tracks.

## Keeping it fast

- Load each model once and clone it; build plain shapes from boxes.
- One canvas texture per floor surface, sprites for glows, real lights only where they matter (wall lamps, reading
  lamps, street lamps), and shadows from the sun alone.
- Rebuild only what changed when the lab's state updates (people, labels, lights on racks), not the building.
