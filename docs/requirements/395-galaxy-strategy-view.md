# 395 - Galaxy Strategy View

## User Story

As the operator, I want to look down on my galaxy like on a strategy map, fly from the whole galaxy into one sun system with a real-time-strategy camera, read size, activity and CI of every planet and moon from its shape, glow and colour, and watch pull requests, deploys and queue jobs travel as sailing spaceships, so that I see where work moves and where it is stuck without opening a single list.

The world itself is defined in 394. This document draws its two upper zoom levels, Z0 (galaxy) and Z1 (sun system). Surfaces are 397, the citadel 396, walking 398, the quality tiers 408.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Strategy camera**: a real-time-strategy camera from above. W, A, S, D or the arrow keys pan, moving the pointer to a screen edge pans too, the wheel zooms about the pointer, Q and E rotate about the point looked at, Home and H fly to the citadel. Today the island has three fixed cameras and a zoom factor only (`CAMERAS` and `camera()` in `orchestrator/templates/harbour/island/stage.js`), and the flat map a camera of x, y and scale (`fit()` in `orchestrator/templates/harbour/view/camera.js`). Rejected: a free trackball camera, because it loses the horizon and with it the map feeling.
2. **Two levels, one flight**: Z0 shows every sun with its system as a small disc of lights; Z1 shows one sun with its planets on orbit rings, their moons, the host stations on the inner orbit (406) and the ships. Zooming in on a sun past the Z1 threshold flies into it; a double-click flies one level in, with Shift one out, as `jump()` does on the flat map today.
3. **Things hold their place**: every object stands at the orbit slot of 394 decision 4. Planets, moons and stations do not revolve; they turn about their own axis and breathe, and only ships travel. Rejected: revolving orbits, because a planet would be somewhere else on every visit.
4. **What a planet shows**: its radius is its repository size, its glow and atmosphere the activity of the last 24 hours in five steps, its ring colour the CI state (green, red, amber for pending, no ring while unknown). A moon's distance is its commits ahead of plus behind the default branch, clamped to the planet's moon band, its colour its CI state. The signal colours come from the hub at run time and are never baked into a model, as the style guide rules (`docs/harbour-art/STYLE.md`).
5. **Ships are sailing spaceships**: a pull request is a solar-sail ship on the lane from its moon to its planet; each sail is one check (green, red, amber while running), at most twelve sails are drawn and a thirteenth "more" sail takes the worst state of the rest; the flag at the masthead is the review state (approved, changes requested, review pending, draft). A deploy is a ship from its planet to the host station it deploys to (406). Queue jobs are hulls at the citadel's shipyard, on the slipways while running and at anchor while waiting (396, continuing 317). External people (391) are guest ships at the guest pier.
6. **Where a ship is**: a pull request ship stands at the share of its finished checks along its lane and docks at the planet when merged; closed without a merge it turns back to its moon and fades. A deploy ship travels with the job's elapsed share of its expected duration and waits outside the station with a red lantern when the job failed.
7. **Paper cut in 3D**: style C carried into space. Bodies and ships are layered paper planes with bright cut edges under toon shading, coloured from the 14-colour dusk palette of the style guide; lanterns glow at night; the galaxy backdrop is a starfield cut as silhouettes. Rejected: physically based shading, because it breaks with the island and the map.
8. **View toggle**: the key V toggles between today's pseudo-3D map (`#harbour/bay`, the Canvas-2D bay with its four zoom levels and interiors, `levelOf()` in `harbour/view/camera.js`) and the full 3D galaxy (`#harbour/galaxy`), and the camera keeps the same spot: the object in focus stays in focus on the other side (a planet is its pier on the map, a citadel building its station, an agent its worker; an object the map does not draw focuses its nearest drawn parent). Without WebGL or under reduced motion the Harbour opens the pseudo-3D map by itself; today a failed WebGL start only leaves a note on the island (`islandStart()` in `orchestrator/templates/harbour/island/page.js`). Under reduced motion V still opens the galaxy on request, with flights cut to jumps and no idle animation, like the island's `calm` argument today.
9. **Loading**: three.js stays a lazy import as on the island (`ISLAND_THREE` in `harbour/island/page.js`; `orchestrator/vendor/three` weighs 2.1 MB), so no other hub page pays for it. The GLB loader of three.js is added through `orchestrator/vendor/fetch.py`.
10. **Reaching things**: one labelled, focusable DOM spot lies over every sun, planet, moon, station and ship, as the map and the island already do for their entities, so Tab walks the level and a screen reader reads it. A click selects, a right-click opens the grouped context menu (345) with the entries of 399, 400 and 401.
11. **Keys and pad**: every key above is an entry of kind stage in the Harbour scope of the shortcut table, so the operator's own bindings and the pad profiles of 344 apply, as `keyOf()` in `orchestrator/templates/harbour/ui/input.js` resolves them today. Q and E rotate only in the strategy view; on foot E inspects (398). While a Match overlay is open, the world takes no key (399).
12. **Assets before code**: nothing of this view is implemented before the models of 407 exist and Higgsfield is connected (394 decision 8).
13. **One key table with modes** (2026-12-19): the galaxy's keys are entries of the hub shortcut table (`orchestrator/templates/shortcuts.js`) with the modes of the table below, the map's stage keys carry the mode map, and `harbour/galaxy/keys.js` reads that table as its one source, so the key remap page shows both. One clash check over the whole Harbour scope counts two entries as a clash when their modes share one; an entry with a mode wins over a hub-wide entry of the same key inside its mode only, so H flies to the citadel while the galaxy has focus and looks at the sky everywhere else. Rejected: Home alone for the citadel, because decision 1 names H; moving the sky off H, because the sky key is hub-wide.

## Default Keys of the Galaxy

One table for the whole generation, so a clash shows before it is built. Every row is a remappable entry of the Harbour scope (344); the mode column says where the key means this.

| Key | Mode | Action | Defined in |
| --- | --- | --- | --- |
| W, A, S, D, arrows | strategy | pan | 395 |
| Pointer at a stage edge | strategy | pan | 395 |
| Wheel | strategy | zoom about the pointer | 395 |
| Q, E | strategy | rotate | 395 |
| Home, H | every mode | fly to the citadel | 395, 396 |
| V | every mode | pseudo-3D map or full 3D | 395 |
| U | surface | underground folder town | 397 |
| T | strategy, tactics | drop the figure, lift back | 398 |
| W, A, S, D, mouse, Shift | tactics | walk, turn, run | 398 |
| E | tactics | inspect | 398 |
| F | every mode | first person, placement by click | 398 |
| 1, 2, 3 | citadel | lookout points | 398 |
| Ctrl+1 to 9, Ctrl+Shift+1 to 9 | every mode | recall and store a bookmark | 398 |
| Talk key of 129, Enter | tactics, next to a figure | speak, type | 403 |
| Comma, period, Space, End | timeline | step, play, back to now | 405 |
| Escape | every mode | free the pointer, close a sheet or card, end a ride | 398, 399 |

The hub-wide Match keys (055, 106, 296) take over while a card overlay is open (399 decision 4), so W and S browse cards there and move nothing in the world.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, assets of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no assets" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎥 A · Camera and levels"]
        A1["🧭 RTS camera: pan, edge pan, zoom, rotate, home"] --> A2["🌌 Z0 galaxy and Z1 sun system from /api/galaxy"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🪐 B · Bodies and ships"]
        B1["🎨 Paper-cut bodies: size, glow, ring, moon distance"] --> B2["⛵ Ships: sails per check, flag, lanes"]
        B2 --> B3{"🧪 Unit and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots of Z0 and Z1?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🔀 C · Toggle and fallback"]
        C1["🗺️ V keeps the focus between map and galaxy"] --> C2["♿ Fallback without WebGL or with reduced motion, DOM spots"]
        C2 --> C3{"🧪 E2E green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Camera

- [x] W, A, S, D and the four arrow keys each move the camera target along the ground plane in the direction of the view; the height above the plane stays the same (unit over the eight keys).
- [x] The pointer within 12 px of a stage edge pans toward that edge; leaving the stage stops the pan (unit with a fake pointer).
- [x] The wheel zooms about the point under the pointer: that point's screen position moves less than 2 px per step (unit).
- [x] Q and E rotate the camera about its target by the same angle in opposite directions; the target does not move (unit).
- [x] Home and H end with the citadel in the centre of the stage from any start (unit on the flight's end state).
- [x] The camera never leaves the galaxy's bounding sphere and never dips below the orbit plane (unit over extreme inputs).
- [x] No two entries of the Harbour scope share a default chord within one mode of the key table (unit over the shortcut table).
- [x] Rebinding "rotate left" in the keymap rotates on the new key and no longer on Q (unit over the binding lookup).

### Levels

- [x] At Z0 every sun of `/api/galaxy` has exactly one spot; at Z1 every planet, moon and station of the shown sun has one (e2e count against the feed fixture) (`tests/e2e/test_harbour_galaxy_e2e.py` `test_chromium_walks_from_the_galaxy_to_the_build_order_on_the_skills_planet`).
- [x] Zooming in on a sun past the threshold sets `data-level="z1"` and `data-sun` to its id on the screen element; zooming out past it sets `data-level="z0"` (e2e) (`tests/e2e/test_harbour_galaxy_toggle_e2e.py` `test_the_wheel_and_a_double_click_go_one_level_in_and_with_shift_one_out`).
- [x] A double-click on a sun flies one level in, with Shift one level out (e2e) (`tests/e2e/test_harbour_galaxy_toggle_e2e.py` `test_the_wheel_and_a_double_click_go_one_level_in_and_with_shift_one_out`).
- [x] Two reads of the same feed place every body at the same world position, to 1e-6 (unit).
- [x] Over 60 s of frames a planet's world position changes by 0 units; only its rotation changes (unit over the frame function).

### Bodies

- [x] The planet with the largest size of the fixture has the largest radius and the one with size `null` the documented minimum (unit).
- [x] Activity 0 yields glow step 0 and the fixture's maximum step 4 (unit over five activities).
- [x] CI `green`, `red`, `pending` and `null` yield a green ring, a red ring, an amber ring and no ring (unit).
- [x] A moon with distance 0 sits on the innermost moon orbit; a distance above the clamp sits on the outermost and carries the true number in its label (unit).
- [x] No model file under `orchestrator/models/` contains a signal colour as a baked texture region: the ring and flag meshes are named `signal-*` and coloured at run time (asset test over the mesh names).

### Ships

- [x] A pull request with three checks in the states success, failure and running shows three sails, green, red and amber in the checks' order (unit).
- [x] A pull request with 20 checks shows 12 sails and one "more" sail in the worst state of the other eight (unit).
- [x] The flag shows approved, changes requested, review pending and draft as four distinct flags (unit over the four states).
- [x] A ship with two of four checks finished stands at half its lane; a merged one stands at the planet (unit).
- [x] A running deploy job with a known target shows one ship between its planet and that station; a failed one shows the red lantern (unit).
- [x] A queue job is never drawn as a travelling ship at Z1: it appears only at the citadel shipyard (unit over the ship list).

### Toggle and fallback

- [x] With a planet in focus V opens `#harbour/bay` with that repository's pier in focus; V again returns to `#harbour/galaxy` with the same planet in focus (e2e) (`tests/e2e/test_harbour_galaxy_toggle_e2e.py` `test_v_keeps_a_planet_in_focus_both_ways_and_a_moon_focuses_its_planets_pier`).
- [x] With a moon in focus V focuses its planet's pier on the map (e2e) (`tests/e2e/test_harbour_galaxy_toggle_e2e.py` `test_v_keeps_a_planet_in_focus_both_ways_and_a_moon_focuses_its_planets_pier`).
- [x] With WebGL disabled the Harbour opens `#harbour/bay` and shows one notice naming the reason (e2e with the context creation stubbed to fail) (`tests/e2e/test_harbour_galaxy_e2e.py` `test_chromium_without_webgl_opens_the_map_with_one_notice_naming_the_reason`).
- [x] With `prefers-reduced-motion: reduce` the Harbour opens `#harbour/bay`; after V the galaxy draws with no flight animation and no idle rotation (e2e) (`tests/e2e/test_harbour_galaxy_toggle_e2e.py` `test_reduced_motion_opens_the_map_and_v_draws_the_galaxy_without_flights_or_idle_turns`).
- [x] Tab reaches every spot of the shown level and each spot has an accessible name with the object's kind and label (e2e) (`tests/e2e/test_harbour_galaxy_toggle_e2e.py` `test_tab_reaches_every_spot_of_the_shown_level_and_each_names_its_kind_and_label`).
- [x] A hub page other than the Harbour requests neither `three.module.js` nor a GLB file (e2e over the network log of Home) (`tests/e2e/test_harbour_galaxy_e2e.py`, the network log of Home).

### Tests

- Unit:
  - [x] Camera moves and limits, level thresholds, body encodings, ship sails, flags and positions, focus mapping between map and galaxy.
- Integration:
  - [ ] The page model built from a recorded `/api/galaxy` answer of the real hub equals the stored expectation.
- E2E:
  - [ ] In CI: Z0 and Z1 spot counts, the flights, V in both directions, both fallbacks, the network log of Home.
