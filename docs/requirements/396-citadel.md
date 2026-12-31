# 396 - Citadel

## User Story

As the operator, I want a home at the core of my galaxy: today's island, floating there like a central sun, with one building for each thing I do every day (Match, kanban, queue, radio, archive, release key, CI, guests) and my workstation as the engine room beneath it, so that one key always brings me back to the place where I decide, and I read the machine's load from furnaces, a water tank and turning machines instead of from numbers.

The world model is 394, the view from above 395. Walking through the citadel and inspecting its objects is 398; every lever in it produces a Match card (399). This document extends 346: the island diorama is not replaced, it becomes the citadel.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Sun island**: the citadel is a walkable island at the galaxy core, in the style of today's island (`orchestrator/templates/harbour/island/diorama.js`), floating and glowing like a central sun; every sun system lies around it. Home and H fly to it from everywhere (395 decision 1), and the galaxy opens on it the first time. Rejected: an abstract menu hub at the core, because the operator wants a place.
2. **Buildings**: the citadel carries the thirteen station models of the existing angle pictures (the art working folder `.state/harbour-art/angles/` of the skills checkout, one folder per station, listed in its `jobs.json`), each with one job:

   | Building | Model from | Shows | Opens |
   | --- | --- | --- | --- |
   | Match office | harbour-office | the number of open Match cards as a lit window per card, at most twelve | Match |
   | Kanban hall | noticeboard | the board's columns as wall panels with their card counts | Tasks, board |
   | Queue shipyard | inspection-shed with the slipways | running jobs as hulls on the slipways, waiting jobs at anchor (317) | Tasks, queue |
   | Radio tower | signal-mast | a light per radio post of the last minute, red for mayday | Radio |
   | Archive | warehouse | shelves filling with the audit rows of the day | Audit |
   | Vault with the release key | customs-gate | the release key on its stand, a red seal per open credential leak | Release tab, leaks |
   | CI lighthouse | lighthouse | a beam in the worst CI state of all planets | GitHub actions |
   | Guest pier | guest-pier | one guest ship per external principal (391) | Agents, externals |
   | Engine room entrance | forge | smoke by CPU load; stairs lead down | the engine room |
   | Break room | break-room | idle heroes | Agents |
   | Bunkhouse | bunkhouse | drained and suspended heroes, with dream clouds (346) | Agents |
   | Design office | design-office | the build orders waiting for a blueprint (401) | the requirement index |
   | Goods entrance | goods-entrance | new issues and requests of the GitHub inbox | GitHub inbox |

   Today the stations are the twelve of `STATIONS` plus `GUEST_PIER` in `orchestrator/templates/harbour/scene/model.js`, and `HARBOUR_OPENS` in `orchestrator/templates/page-harbour.js` maps them to hub pages. The lighthouse changes its job from radio to CI, the signal mast from the memory stage to radio, the warehouse from RAM to the archive, the customs gate from security to the vault; forge, RAM and memory stage move into the engine room.
3. **Engine room**: beneath the citadel lies the operator's workstation. Each CPU core is a furnace whose flame height is the core's load; RAM is a water tank whose level is the used share, with the band marks of the limits painted on its gauge glass; swap is the pressure gauge on the tank; the GPU is a dynamo whose speed is its load and whose glow is its memory in use; each disk is a silo filled to its used share; the temperature read by msi-thermal is a thermometer on the wall and tints the room; each Docker container is a machine that turns while running and stands while exited, at most the 24 the hub keeps (`CONTAINER_LIMIT` in `orchestrator/kvb_orchestrator/containers.py`).
4. **Engine room data**: the room reads `/api/machine` (`Machine.machine_view()` in `machine.py`), `/api/resources` and `/api/containers`. What these lack of decision 3 (load per core, GPU load and memory, fill per disk) is added to the hub's resource sampler; the room starts no sampler of its own and adds no poll beyond the Harbour's 15 s read.
5. **Only cards change the machine**: restarting a container, changing a limit or the energy preference from the engine room produces the Match card the machine panel produces today (308, 313, and `Machine.sign_machine()`); the room has no direct switch (399).
6. **Interiors**: every building of decision 2 has a Z3 interior drawn as a cutaway room, as the style guide rules, with the objects one can inspect (398): the kanban board, the card table of the Match office, the slipway winch, the radio set, the shelves, the key stand, the lamp, the pier's guest book.
7. **Day and weather**: lanterns and windows glow at night, tinted from the Cosmos stage as today; the Open-Meteo weather of 346 decision 8 falls on the citadel and nowhere else in the galaxy. The cloud island of 346 decision 11 keeps floating beside the citadel.
8. **What happens to 346**: its twelve open acceptance items are carried as follows.

   | 346 item | Fate |
   | --- | --- |
   | Cosmos v0.6.4, no page-sky.js | stays in 346; the galaxy backdrop is the same sky |
   | Scene fills the viewport between the bars | stays in 346 and holds for the galaxy too |
   | Keys 1, 2, 3 switch three cameras | superseded: they become the three lookout points of 398 |
   | Rain layer from Open-Meteo | stays in 346, shown on the citadel |
   | Pose sprite per state and camera angle | superseded by 402: models near, the same sprites as billboards far |
   | Dream cloud and speech bubble | stays in 346; 403 adds the spoken text |
   | Rank patch on chest or shield | stays in 346; 402 lays it on the model |
   | Cloud task ship to the cloud island | stays in 346 |
   | Spend of the pose set at or below 800 credits | stays in 346; its ledger is closed and separate from 407 |
   | Harbour controls only on the Harbour page | stays in 346; the galaxy controls join the same bars |
   | Right-click on a ship opens the grouped menu | stays in 346, extended by 399 |
   | Mixer changes one channel only | stays in 346; 398 places the channels in space |

9. **Assets before code**: the citadel is implemented only after its models exist (407) and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, citadel models of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no models" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏝️ A · Sun island"]
        A1["☀️ Island at the galaxy core, Home flies here"] --> A2["🏛️ Thirteen buildings with their live signs"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots, day and night?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["⚙️ B · Engine room"]
        B1["🔥 Furnaces, 💧 tank, 🌡️ thermometer, 🛢️ silos, dynamo"] --> B2["🐳 Containers as machines"]
        B2 --> B3{"🧪 Unit and integration green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback under real load?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🚪 C · Interiors"]
        C1["🪟 Cutaway rooms with inspectable objects"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Sun island

- [x] The citadel's world position is the galaxy origin in every read of the feed (unit).
- [x] The first visit of `#harbour/galaxy` in a browser profile opens with the citadel in the centre of the stage (e2e with empty storage) (`tests/e2e/test_harbour_galaxy_citadel_e2e.py` `test_the_first_visit_shows_the_citadel_whose_buildings_open_their_pages_and_one_is_entered_and_left_at_its_door`).
- [x] Each of the thirteen buildings of decision 2 has one focusable spot whose accessible name carries the building's name and its live reading (e2e count and names) (`tests/e2e/test_harbour_galaxy_citadel_e2e.py` `test_the_first_visit_shows_the_citadel_whose_buildings_open_their_pages_and_one_is_entered_and_left_at_its_door`).
- [x] Three open Match cards light three windows of the Match office; fourteen light twelve (unit).
- [x] The lighthouse beam is red when any planet's CI is red, amber when none is red and one is pending, green when all known are green, dark when none is known (unit over the four cases).
- [x] A mayday on the radio within the last minute turns the radio tower's light red (unit with a clock fixture).
- [x] One open credential leak shows one red seal on the vault; none shows none (unit).
- [ ] Activating a building's spot opens the hub page of its "Opens" column (e2e over the thirteen).
- [x] At a Cosmos stage of night the lantern layer of every building is visible; at noon it is hidden (unit over the stage-to-light map).

### Engine room

- [x] A resource sample with n cores yields n furnaces, and a core at 0 % and one at 100 % the minimum and maximum flame (unit).
- [x] The tank level equals the used RAM share of the sample within one percent, and its gauge shows one mark per band edge of the limits (unit).
- [x] The pressure gauge reads the used swap share; without swap it rests at zero and is labelled "no swap" (unit).
- [x] Each disk of the sample is one silo filled to its used share (unit over two disks).
- [x] A sample without a GPU shows the dynamo standing and labelled "no GPU reading", never a guessed speed (unit).
- [x] The thermometer shows the sampled temperature; a missing reading shows "unknown" and the neutral room tint (unit).
- [x] A running container turns, an exited one stands, and 30 reported containers yield 24 machines plus one sign naming the 6 not shown (unit).
- [ ] Opening the engine room adds no request beyond the Harbour's read cycle (e2e over the network log for 60 s).
- [ ] Choosing "restart" on a container machine opens a Match card and sends nothing before its signature (e2e; the card's kind is asserted in 399).

### Interiors

- [x] Each of the thirteen buildings has an interior with at least one inspectable object, listed in the scene's object table (unit over the table).
- [x] Entering a building sets `data-level="z3"` and `data-building` to its name; leaving restores Z2 at the door (e2e) (`tests/e2e/test_harbour_galaxy_citadel_e2e.py` `test_the_first_visit_shows_the_citadel_whose_buildings_open_their_pages_and_one_is_entered_and_left_at_its_door`).

### Relation to 346

- [x] The island view `#harbour/island` still opens and its existing tests stay green (the test files `tests/test_hub_harbour_island.py` and its siblings in the gate log) (`tests/test_hub_harbour_island.py` and `tests/e2e/test_harbour_island_e2e.py`, both green unchanged).
- [ ] The keys 1, 2 and 3 on the citadel fly to the three lookout points that carry the former cameras' ids (unit, shared with 398).

### Tests

- Unit:
  - [x] Building signs, the beam, the light layer, every engine room mapping including the missing-reading cases.
- Integration:
  - [ ] The engine room model built from a recorded answer of `/api/machine`, `/api/resources` and `/api/containers` of the real workstation.
- E2E:
  - [ ] In CI: the thirteen spots and their pages, first-visit home, entering and leaving an interior, the request count, the restart card.
