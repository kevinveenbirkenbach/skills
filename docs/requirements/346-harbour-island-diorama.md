# 346 - Harbour Island Diorama

## User Story

As the operator, I want the Harbour rebuilt as a living pseudo-3D island floating in the Cosmos sky, full-bleed between the hub's bars, with animated figures, clear ships and processes, weather and a spatial soundscape, so that I see at a glance what every agent, task and cloud session is doing and enjoy watching it.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **3D (H1)**: a three.js diorama (vendor/three exists) in the paper-cut
   look of style C, three cameras (strategy overview, harbour close-up,
   side view) and zoom. Rejected: staying on Canvas2D.
2. **Island (H2)**: the island floats in the cosmos; the sea is a disc
   whose rim and horizon flow into the Cosmos star sky.
3. **Layout and bars (H3, H3b)**: full-bleed between the top navigation
   and the bottom dock, no inner monitor frame. While the Harbour page is
   open, and only there, the top bar carries camera 1/2/3, zoom −/+,
   fullscreen and presentation mode, and the bottom dock carries the
   filter chips (principal, repository, type, problems), search and the
   sound mixer. Right-click on a figure, crate, station or ship opens the
   grouped context menu (requirement 345); the pad works through
   requirement 344, the right stick moving the camera.
4. **Processes (H4)**: a conveyor runs around the island with
   repositories as cargo; ships are larger and clearer, one per running
   process kind.
5. **Figures (H5, H5b)**: pose sprites generated with Higgsfield in style
   C: every pose in three viewing angles matching the three cameras, for
   robot (agent) and human figures; more detail and extra animations such
   as speech bubbles (radio), dream clouds (suspended agents) and the like;
   procedural bobbing between frames. Budget 800 credits for this set,
   images only, no videos; generation stops when the budget is reached.
   The rank patch (requirement 342 decision 5) is laid on the chest or
   shield at runtime, never baked into a sprite.
6. **Sound (H6)**: a spatial mixer: ship sounds, harbour ambience and
   weather placed in 3D, louder near the camera, with volume per channel
   in the bottom dock.
7. **Cosmos (H7)**: the hub loads Cosmos pinned at v0.6.4; page-sky.js and
   ambience.js's sky duplicate go. Only code that truly belongs to the
   cosmos domain (sky, stars, celestial objects and their tags) goes to
   Cosmos as a PR; Harbour-specific code (island, sea, ships, figures)
   stays in the hub.
8. **Weather (H8)**: rain, snow, wind, fog and day light from Open-Meteo
   for the place set in the hub settings. The weather effects are built in
   the weather framework repository (`<weather-layer>`) and the hub only
   uses them; what the Harbour needs and the framework lacks is added there.
9. **Frameworks stay universal**: Cosmos and the weather framework are
   frameworks for their own domain. Nothing hub- or Harbour-specific goes
   into them; every addition is generic (configurable, documented, tested
   in its own repository) and useful to any consumer, each as its own PR
   in that repository. (Operator correction on the confirmation card,
   2026-12-13.)
10. **Extras (H9)**: every extra offered on card 0150ec2a (a to h).
11. **Cloud (F4 of requirement 341)**: a cloud task is a ship sailing to a
    cloud island and back.
12. **Branch and tests**: built in its own sidetree; e2e runs locally
    here (the only requirement allowed to), and the branch reaches local
    only after its e2e is green; pushing then is fine.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, session restarted with Higgsfield?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🌌 A · Sky and island"]
        A1["🔭 Cosmos v0.6.4 pinned, hub sky removed, PR to Cosmos"] --> A2["🏝️ three.js island, sea disc into the sky, 3 cameras"]
        A2 --> A3["🌦️ Weather from Open-Meteo"]
        A3 --> A4{"🧪 Unit and local e2e green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🧑‍🚀 B · Life"]
        B1["🎨 Higgsfield pose sprites, 3 angles, budget 800"] --> B2["🚢 Ships, conveyor, cloud island"]
        B2 --> B3["💬 Bubbles, dreams, rank patches"]
        B3 --> B4{"🧪 Unit and local e2e green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> C1
    subgraph C["🎛️ C · Bars and sound"]
        C1["🧭 Top bar view, bottom dock filters and mixer"] --> C2["🔊 Spatial mixer"]
        C2 --> C3{"🧪 Local e2e green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, merge into local, push"]
```

## Acceptance Criteria

### Sky and island

- [ ] The Harbour page loads Cosmos v0.6.4 and no longer loads page-sky.js (static asset test).
- [x] The scene fills the viewport between the top bar's bottom edge and the dock's top edge within 1 px (e2e bounding boxes).
- [ ] Keys 1, 2, 3 and the top-bar buttons switch between three distinct camera matrices (unit).
- [ ] Weather "rain" from a stubbed Open-Meteo answer shows the rain layer (unit).

### Life

- [ ] Every agent figure shows a pose sprite matching its state (working, walking, carrying, hammering, typing, waving, sleeping, thinking) and its camera angle (unit over the state-to-sprite map).
- [ ] A suspended agent shows a dream cloud; a radio post shows a speech bubble for its duration (unit).
- [ ] The rank patch sits on the chest or shield of its figure (e2e screenshot region check).
- [ ] A running cloud task shows a ship between the island and the cloud island (unit).
- [ ] Higgsfield spend for the set stays at or below 800 credits (balance before and after).

### Bars and sound

- [ ] The Harbour controls appear in the top bar and the dock only while the Harbour page is open (e2e: absent on Home).
- [ ] Right-click on a ship opens the grouped context menu (e2e).
- [ ] The mixer changes one channel's gain without changing the others (unit over the audio graph).

### Tests

- Unit: camera matrices, sprite map, weather mapping, audio graph, bar contents per page.
- Integration: Open-Meteo client against a recorded answer.
- E2E: locally allowed for this requirement, then in CI: layout, cameras, context menu, bars per page.
