# 317 - Shipyard Busy Picture

## User Story

As the operator, I want the whole software factory shown as one zoomable
busy picture of a shipyard at the docks, where every worker, crate, letter,
lamp and ship is a real agent, job, message, gate or release, so that I see
at a glance where work piles up, steer it straight from the picture, and
explain to anyone standing next to me what the agents are doing.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Busy picture, shipyard at the docks**: one 2D picture in a detailed
   flat illustration style; the metaphor is a shipyard with cargo sailing
   ships. Rejected: a side-view factory hall, a top-down plan, isometric,
   picture-book watercolour, pixel art, blueprint.
2. **Campus layout**: one pier with a slipway and its shipyard per
   repository; in the middle the lighthouse (radio), the queue railway
   between the piers, the forge and warehouse (machine), the harbour master's
   office (operator), the guest pier (external principals), the horizon with
   the server islands (deploy targets). Rejected: one giant hall, a city.
3. **Ship = the next release**: each repository's slipway carries its next
   release, growing by milestones: keel = first merged PR after the last
   release, hull = further merged PRs, masts = changelog written, sails =
   gate and CI green, flag = tag; then the ship sails with the version on
   its flag and reaching the server islands is the deploy. Rejected: a
   freighter loaded with commit crates, both at once.
   GitHub confirms: the Harbour takes a repository's release tags and its
   default head from the host's GitHub sampler; local git refs no longer
   count (a local tag or a moved origin ref fakes no ship). Accepted cost:
   one more sampler query per repository, repositories without GitHub show
   no ship (operator pick 2026-12-09).
4. **Process mapping**: issue or request = raw material at the goods entrance;
   requirement = blueprint in the design office; RASCI task = work order on
   the noticeboard; agent / subagent = shipwright / apprentice at a
   workbench; sidetree = its own workbench; queue = crane queue and railway
   (priority = crane slot, hold = harbour boom); tests and gates = test basin
   and inspection shed with lamps; MEDUSA = customs at the quay; Match card
   and commit = the harbour master's wax seal; push and PR = crate at the
   gangway, CodeRabbit = surveyor's notes on it; CI = harbour pilots with a
   green or red flag; merge = loaded into the ship; hotfix = pilot cutter;
   Dependabot = supply barge; security alerts = coast guard; CPU temperature
   = forge fire, RAM = warehouse, memory STOP = the red "harbour closed"
   signal ball and the railway halts.
5. **Humans**: the operator sits in the harbour master's office (review desk,
   pile height = Match cards waiting); external contributors arrive by their
   own boat at the guest pier with their PR crates; every human shows the
   avatar, rings and belt of 310 and 311. Rejected: humans as captains,
   humans drawn like agents.
6. **v1 content**: agents, subagents and humans; queue, gates, tests,
   deploys; radio; PRs, CI, issues and alerts.
7. **Zoom**: smooth zoom (wheel, pinch) plus a double-click that jumps to the
   next level; four levels: Z0 the bay, Z1 one pier, Z2 one workshop, Z3 one
   workbench. Each level loads finer art and more data for the visible area
   only.
8. **Z3 workbench**: the workpiece is the diff (files as boards, diffstat as
   a size mark, a click opens the Match or diff view); a log ticker on the
   wall shows the running job's last console lines and turns red on an
   error; a tool board lights the tools and skills in use; a notebook shows
   the task with its key results.
9. **Radio carriers**: a carrier per message type, one icon and colour table
   shared with the Radio page (SPOT): post = a letter flying into the
   recipient's mailbox, whose flag stays up while unread, with a counter;
   call = the phone on the recipient's desk rings, a line lights between the
   desks; broadcast = waves from the lighthouse, every worker's radio blinks
   once; newsletter = a newspaper on every bench until read; security =
   red-blue light on the lighthouse and a shield banner over every hall;
   pan-pan = amber beacon at the sender; mayday = red siren, every worker
   looks up, the screen edge glows; operator row result = stamp on the
   harbour master's desk, the sheet flies back green or red; Match card =
   onto the pile on the review desk. By zoom: Z0 coloured dots, Z1 carrier
   and icon, Z2 plus first line and sender to recipient avatars, Z3 full
   text, a click opens the radio thread; reduced motion: a fading trail line.
   Rejected: an icon bubble with a line, dots only.
10. **Threads**: the chain requirement → task → agent → job → PR → CI shows
    as glowing threads on hover or selection only. Rejected: always on, a
    layer.
11. **Filters**: by principal (spotlight dims the rest), by repository and
    type, by state (one-click "problems only"), and a search that flies the
    camera to the object.
12. **Explaining**: a presentation mode (controls hidden, bigger labels,
    legend); guided tours "From request to ship", "What happens on an error",
    "Who does what", "Today in 60 seconds"; a one-line plain-language caption
    per station at Z1; a replay of the last 24 h on a timeline.
13. **Strategy-game building**: build menu: a new pier creates a repository
    (signed operator row; the pier is built while the row runs); piers and
    halls move by drag and drop, positions stored per operator on top of a
    deterministic layout rule (new items always land on the same spot); a new
    workbench starts an agent with a task (signed); upgrading a building
    enables more CI or tests for the repository (signed config change).
    Rejected: fully automatic layout, hand placement only.
14. **Steering**: drag a crate onto a worker = assign; within the crane
    queue = priority; place a boom = hold; the lever = pause the queue;
    right-click offers the hub's existing actions; every change is
    passkey-signed exactly like its Row-mode twin.
15. **Performance budget**: only the visible area is drawn; a sprite
    animates only for a few seconds after a real event and then rests; at
    most 30 fps, 0 fps in a hidden tab; the detail level drops by itself
    when a frame takes too long; the picture throttles itself while the
    hub's CPU band is above its upper limit. Rejected: a user-set budget,
    animation as opt-in.
16. **Real state only**: every sprite is bound to a real state entity;
    nothing moves without a real event.
17. **Atmosphere**: day and night follow the real time; the picture follows
    the hub's dark or light theme; weather is the real weather from the
    weather layer of the separate repository `kevinveenbirkenbach/weather`
    (wind fills the sails and moves flags and smoke, rain and fog over the
    bay); sun, stars and the night sky come from Cosmos, which stays the
    single source for everything star-related. Until the weather layer
    exists the picture runs without weather.
18. **Sound**: muted by default; harbour ambience scaled by load (waves,
    gulls, hammering), event sounds (ship's bell on a release, foghorn on a
    red CI, radio crackle on a call, siren on a mayday), weather sounds from
    the weather layer, all spatial: only the zoomed area is audible.
19. **Art**: Higgsfield, from a style guide and a versioned asset list per
    zoom level; every asset lives in the repository and is generated
    against the style guide only. The style (operator pick 2026-12-09 from
    six previews): layered paper cut without outlines, seen side-on from
    the water like a cross-section, depth layers with soft shadows between
    them, a dusk palette of indigo, dark teal, charcoal and slate with
    amber lamps. The quay runs left to right; piers stand side by side and
    a new pier extends the quay. Assets carry no sky, sun, moon or stars
    (17) and lamps are their own layer. Rejected: whole generated scenes
    per hall, assets generated on demand; the isometric night-blue vector
    style and the bird's-eye picture-book style of the same preview round.
    Sources (operator pick 2026-12-09, "Own repository harbour-art"): the
    sources, raw takes, the style guide and the processing steps get their
    own repository, harbour-art; this repository keeps the built atlas, the
    asset list and `scripts/harbour/atlas.py`, and names harbour-art as the
    source of the pictures.
20. **Technique**: Canvas 2D for the scene, a DOM overlay for text and
    bubbles (sharp and accessible), a tiled sprite atlas per zoom level,
    tweens; no new dependency; with reduced motion a static picture; every
    action has a keyboard path.
21. **Place**: its own top-level tab "Harbour" (fullscreen, the start for
    presentations) and the third mode of Tasks › Queue (316), which opens
    the Harbour on the crane queue.
22. **Phases**: F1 static live picture (layout, bindings, zoom levels,
    filters, placeholder atlas); F2 motion (events, radio carriers, ship
    growth, replay); F3 steering and building; F4 Higgsfield art, weather
    hook and sound; F5 tours and presentation mode.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3["🎨 Style guide + three reference images"]
        P3 --> P4{"🖼️ Operator picks the look?"}
        P4 -- "✏️ another look" --> P3
    end
    P4 -- "👍 picked" --> F11
    subgraph F1["🗺️ F1 · Static live picture"]
        F11["⚓ Layout rule: piers, lighthouse, railway, office"] --> F12["🔗 Every sprite bound to a state entity"]
        F12 --> F13["🔍 Zoom Z0-Z3, tiles, filters, search"]
        F13 --> F14{"🧪 Unit + E2E green?"}
        F14 -- "🔴 no: fix" --> F11
        F14 -- "🟢 yes" --> F1F{"💬 Operator feedback on screenshots?"}
        F1F -- "✏️ changes" --> F11
    end
    F1F -- "👍 fits" --> F21
    subgraph F2["🎞️ F2 · Motion"]
        F21["📨 Radio carriers on real messages"] --> F22["⛵ Ship grows by milestones, sails on the tag"]
        F22 --> F23["⏪ 24 h replay"]
        F23 --> F24{"🧪 Event-to-tween + budget tests green?"}
        F24 -- "🔴 no: fix" --> F21
        F24 -- "🟢 yes" --> F2F{"💬 Operator feedback on a recording?"}
        F2F -- "✏️ changes" --> F21
    end
    F2F -- "👍 fits" --> F31
    subgraph F3["🕹️ F3 · Steering and building"]
        F31["✋ Crates, boom, lever, worker panel"] --> F32["🏗️ Build menu: pier, workbench, upgrade"]
        F32 --> F33{"🧪 Signed-action integration + E2E green?"}
        F33 -- "🔴 no: fix" --> F31
        F33 -- "🟢 yes" --> F3F{"💬 Operator feedback on screenshots?"}
        F3F -- "✏️ changes" --> F31
    end
    F3F -- "👍 fits" --> F41
    subgraph F4["🎨 F4 · Art, weather, sound"]
        F41["🖌️ Higgsfield atlas per zoom level"] --> F42["🌦️ Weather layer hook, Cosmos sky"]
        F42 --> F43["🔊 Spatial sound, muted by default"]
        F43 --> F44{"🧪 Atlas + audio + network tests green?"}
        F44 -- "🔴 no: fix" --> F41
        F44 -- "🟢 yes" --> F4F{"💬 Operator feedback on screenshots and sound?"}
        F4F -- "✏️ changes" --> F41
    end
    F4F -- "👍 fits" --> F51
    subgraph F5["🎤 F5 · Tours and presentation"]
        F51["🧭 Four guided tours, captions"] --> F52["📺 Presentation mode"]
        F52 --> F53{"🧪 Tour E2E green?"}
        F53 -- "🔴 no: fix" --> F51
        F53 -- "🟢 yes" --> F5F{"💬 Operator rehearsal?"}
        F5F -- "✏️ changes" --> F51
    end
    F5F -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### F1 Static live picture

- [x] `#harbour` opens a fullscreen `canvas` with one pier per repository in
      the hub state, the lighthouse, the railway, the forge, the warehouse,
      the harbour master's office and the guest pier.
- [x] The layout rule places a given repository set on the same coordinates
      on every load; an operator-moved pier keeps its stored position
      (unit test over a fixture set, twice the same output).
- [x] Each agent has a workbench on its repository's pier; a subagent stands
      at its parent's bench; an idle agent is in the break room; a drained or
      suspended one is on night shift (unit test per state).
- [x] Each waiting job is a crate in its crane slot; a hold is a boom; the
      memory STOP shows the red signal ball and halts the railway.
- [x] External principals stand at the guest pier and offer no assign action.
- [x] Zoom crosses Z0 to Z3 smoothly; a double-click jumps one level; each
      level requests only the atlas tiles of the visible area (E2E network
      log per level).
- [x] The four filters and the search work; the search flies the camera to
      the found object.
- [x] The sprite list has no entry without a state id (unit test, negative
      control: an unbound sprite fails).
- [x] With `prefers-reduced-motion: reduce` a static picture renders; every
      station, worker and crate is reachable by Tab with a visible focus and
      a text label.
- [ ] `orchestrator/requirements.txt` and `orchestrator/vendor/` gain no
      entry.

### F2 Motion

- [x] A sprite moves only on a state event; with a frozen state for 60 s no
      sprite position changes (E2E samples).
- [x] Each radio class draws its carrier from the shared icon and colour
      table; the Radio page and the Harbour read the same table (unit test).
- [x] A post raises the recipient's mailbox flag until it is read.
- [x] The slipway ship shows keel, hull, masts, sails and flag from the
      repository's release state (unit test per milestone over fixtures); a
      tag sails the ship off with the version on its flag.
- [x] The replay reproduces the recorded positions of a fixture history at
      three chosen instants.
- [x] The frame loop runs at no more than 30 fps, stops in a hidden tab, and
      lowers the detail level when a frame exceeds its budget (E2E with a
      throttled CPU).
- [x] The loop of the 3D island lowers its detail level too when a frame
      exceeds its budget: first half the resolution without the pictures
      beside the figures, then a still picture that is drawn only when
      something changes, and back one step per ten seconds.
      Evidence: `tests/test_hub_island_pace.py` (each level, the way back);
      `tests/e2e/test_harbour_island_e2e.py` (frames of 60 ms).

### F3 Steering and building

- [x] Dragging a crate onto a worker, within the crane queue, placing a boom
      and pulling the lever send the same signed requests as their Row-mode
      twins (integration test against `queue.py`).
- [x] The build menu's new pier creates a signed operator row for the new
      repository; the pier shows as a construction site until the row ends.
- [ ] A new workbench starts an agent with a task through a signed request;
      an upgrade changes the repository's CI config through a signed request.
- [x] Right-click offers the hub's existing actions for the object.
- [x] Every action has a keyboard path (E2E without a pointer).

### F4 Art, weather, sound

- [x] The atlas per zoom level loads from the hub's own files; no request
      leaves the hub (E2E network log).
- [x] Every asset in the atlas appears in the versioned asset list with its
      style-guide reference.
- [x] With the weather layer present, its wind state turns the sails and
      flags; without it the picture renders without weather and without an
      error.
- [x] Sound is muted on first load; unmuted, only the zoomed area is audible,
      a release rings the bell, a red CI the foghorn, a call the radio
      crackle, a mayday the siren, and the ambience gain follows the load
      (Web Audio node probe with a fake audio context).

### F5 Tours and presentation

- [x] Each of the four tours runs end to end on fixture state with its
      captions.
- [x] The presentation mode hides every control, enlarges labels and shows
      the legend; one key toggles it.

### Tests

- Unit: layout determinism, placement per agent state, crate per job and
  slot per priority, boom per hold, sprite-to-state binding with a negative
  control, shared radio icon table, mailbox flag, ship milestones, replay
  positions, frame budget and detail drop, sound triggers with a fake audio
  context.
- Integration: a queue event stream drives crates through the crane queue;
  reorder, hold, pause, new pier, new workbench and upgrade reach their
  backends signed like Row mode.
- E2E (`tests/e2e`, the repo's CDP/BiDi driver, `make e2e`):
  `test_harbour_map_e2e.py` (F1 layout, zoom levels with network log,
  filters, search, reduced motion, keyboard walk),
  `test_harbour_motion_e2e.py` (frozen state stays still, radio carriers,
  ship milestones, replay, 30 fps cap), `test_harbour_steer_e2e.py` (signed
  actions, build menu), `test_harbour_art_sound_e2e.py` (no external
  request, muted default, weather absent and present),
  `test_harbour_tours_e2e.py` (four tours, presentation mode); 306 design
  check green.
