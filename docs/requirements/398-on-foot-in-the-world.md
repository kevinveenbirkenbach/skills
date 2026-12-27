# 398 - On Foot in the World

## User Story

As the operator, I want to step into my galaxy as a figure of my own: walk the citadel and any surface in third person, switch to first person anywhere I click, save my favourite places, ride along on an agent or a ship, and do all of it in fullscreen with a pad and sound that comes from where things are, so that steering feels like being there, and a headset can later replace the screen without a rebuild.

The world is 394, the view from above 395, the places 396 and 397. What E opens is a hub view or a Match card (399); speaking to a figure is 403; who the figures are is 402.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Three scales of steering**: strategy is the camera from above (395), tactics is the operator's own figure on foot in third person, micro is the Match card. This document is tactics.
2. **Walking**: W, A, S and D walk, the mouse turns the figure and the camera behind it, holding Shift runs. A click on the stage captures the pointer; Escape frees it. The figure is the operator's human figure with the operator's face (402). It walks on the ground of the plate it stands on, as `groundAt()` gives the island's height today (`orchestrator/templates/harbour/island/stage.js`), cannot step over the plate's edge and enters a building through its door.
3. **Entering tactics**: the key T drops the figure at the point in the middle of the strategy view and T again lifts back to the strategy camera above the figure. T, F and the keys below are default bindings of the Harbour scope and remappable through the profiles of 344.
4. **Inspect**: E inspects the nearest inspectable object within two metres in front of the figure; that object carries a bright paper edge while it is in reach. Inspecting a board, a shipyard winch, a radio set or any object of 396 and 397 opens that object's hub view as a sheet over the world; an object that changes something opens its Match card (399). Escape closes the sheet and the figure stands where it stood. In the strategy view E rotates (395); the meaning follows the mode.
5. **First person** (pick 17247c30, verified 2026-12-17 20:52): F switches between third and first person at the figure's place. In the strategy view F turns the pointer into a footprint and the next click places the operator there in first person, looking along the camera's heading: free placement by click, anywhere a figure can stand. Rejected: lookout points alone, because the interesting place is rarely a prepared one; free placement without stored places, because a good spot is lost with the next flight.
6. **Lookout points**: prepared places one can jump to from the context menu and the top bar: on the citadel the three former island cameras under the keys 1, 2 and 3 (`CAMERAS` in `harbour/island/stage.js`, 396 decision 8), on every planet the harbour quay, the lighthouse gallery and the tower top, on every station its dock.
7. **Own bookmarks** (same pick): Ctrl+Shift+1 to 9 stores the current place and view, Ctrl+1 to 9 returns to it from anywhere in the galaxy. Bookmarks are kept by the hub per operator, so they hold across browsers. A browser keeps Ctrl+1 to 9 for its own tabs in a tabbed window; the chords therefore reach the page in fullscreen and in the hub's own window, and the same nine actions stand in the context menu and stay remappable (344).
8. **Ride along** (same pick): "ride along" in the context menu of an agent figure or a ship fixes the camera to it, in first or third person as chosen, until Escape. Riding a ship is the way from one body to another on foot: the operator boards at a harbour and steps off where the ship docks.
9. **Desktop immersion first**: fullscreen as the island offers it today, pointer capture, the pad through the 344 profiles (left stick walks, right stick looks), and spatial sound: the existing synth's loops (`LOOPS` in `orchestrator/templates/harbour/sound/synth.js`) and cues are placed at their sources, the listener is the camera, and volume falls with distance. Voice is 403.
10. **Ready for WebXR, not built**: one scene unit is one metre on every walkable ground (394 decision 6). Every interaction is resolved by one ray with an origin and a direction, fed by the pointer, the screen centre or the pad, so a controller ray can feed the same function later. The frame loop runs through the renderer's own loop hook, so an XR session can take it over. A WebXR session, controllers and Match cards as panels in space are a later switch and out of scope here. Rejected: mouse coordinates in the interaction code, because every such place would be rewritten for a headset.
11. **Calm mode**: under reduced motion there is no head bob and no camera sway, and every jump between places cuts instead of flying.
12. **Assets before code**: nothing here is implemented before the rigged figures of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, rigged figures of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no figures" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚶 A · Walking"]
        A1["🎮 Figure, ground, doors, pointer capture"] --> A2["🔎 E inspects by one ray"]
        A2 --> A3{"🧪 Unit and e2e green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator walks the citadel: feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["👁️ B · First person and places"]
        B1["👣 Placement by click, lookout points"] --> B2["🔖 Bookmarks, 🚢 ride along"]
        B2 --> B3{"🧪 Unit and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🎧 C · Immersion"]
        C1["🖥️ Fullscreen, pad, spatial sound"] --> C2["🥽 Ray-only interaction, loop hook, metre scale"]
        C2 --> C3{"🧪 Unit green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback with pad and headphones?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Walking

- [ ] W moves the figure forward along its heading, S back, A and D sideways; with Shift held the same key covers more ground in the same time (unit over the step function).
- [ ] A mouse movement to the right turns figure and camera to the right by the same angle (unit).
- [ ] A step that would leave the plate ends at its edge (unit at four edge points).
- [ ] The figure's feet stand on the ground height at its position on the hill and on the grass of the citadel (unit over two points).
- [ ] T in the strategy view places the figure at the ground point under the stage centre and sets `data-mode="tactics"`; T again sets `data-mode="strategy"` with the camera target at the figure (e2e).
- [ ] Escape releases the pointer capture and stops the figure (e2e).
- [ ] Rebinding "walk forward" in the keymap moves the figure on the new key and no longer on W (unit over the binding lookup).

### Inspect

- [ ] An inspectable object at 1.5 m in front is marked in reach; the same object at 3 m or behind the figure is not (unit over the ray test).
- [ ] With two objects in reach, E takes the nearer (unit).
- [ ] E on the kanban board of the kanban hall opens the board as a sheet over the world; Escape closes it and the figure's position is unchanged (e2e).
- [ ] With a sheet or a Match overlay open, W, A, S, D and E do not move or inspect (e2e, shared with 399).

### First person and places

- [ ] F at the figure switches `data-person` between `third` and `first` without changing the figure's position (e2e).
- [ ] F in the strategy view followed by a click on the citadel's grass places the camera at eye height above that point in first person (e2e).
- [ ] A click on a spot where no figure can stand (open space, a roof) places nothing and shows one notice (e2e).
- [ ] The keys 1, 2 and 3 on the citadel jump to the three lookout points that carry the ids of the former island cameras (unit).
- [ ] Every planet surface lists the three lookout points of decision 6 in its context menu (unit over the surface model).

### Bookmarks

- [ ] Storing slot 4 and recalling it from another planet returns to the stored body, position, heading and person within 1 cm and 1 degree (unit over the stored record).
- [ ] A stored bookmark is returned by the hub to a second browser profile of the same operator (integration).
- [ ] A bookmark whose body no longer exists recalls to the citadel and says so in one notice (unit).
- [ ] The nine recall and nine store actions appear in the context menu and in the keymap list (e2e on the menu, unit on the list).
- [ ] In fullscreen Ctrl+2 recalls slot 2 (e2e in a fullscreen context).

### Ride along

- [ ] "Ride along" on a walking agent keeps the camera within its follow distance of that agent over 10 s of frames (unit).
- [ ] Riding a deploy ship ends on the station's dock when the ship docks, with the operator's figure standing there (unit over the ship's end event).
- [ ] Escape ends the ride and leaves the operator at the nearest standing place (unit).

### Immersion

- [ ] A sound source 2 m to the left of the listener plays louder in the left channel, and the same source at 40 m is quieter than at 2 m (unit over the audio graph's gains).
- [ ] Moving the left stick walks and the right stick turns under the default pad profile (unit over the pad mapping).
- [ ] Under reduced motion a recall changes the camera in one frame and the head bob amplitude is zero (unit).

### WebXR readiness

- [ ] The inspect, select and placement functions take a ray as their only spatial input: none reads a pointer event (unit calling each with a ray and no event).
- [ ] The frame loop is started through the renderer's loop hook and stops when the hook is cleared (unit with a fake renderer).
- [ ] No WebXR session is requested anywhere on the Harbour page (e2e asserting the session request is never called).

### Tests

- Unit:
  - [ ] Step function, ground, edge, ray tests, bookmarks, follow camera, audio gains, pad mapping, calm mode, the ray-only interfaces.
- Integration:
  - [ ] Bookmarks stored and read through the hub's view store across two sessions.
- E2E:
  - [ ] In CI: T and F, placement by click, inspect and close, keys blocked under an overlay, the fullscreen chord.
