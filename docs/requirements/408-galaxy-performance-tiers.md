# 408 - Galaxy Performance Tiers

## User Story

As the operator, I want the galaxy to pick its quality from the graphics chip it actually runs on, let me override that choice, start my hub browser on the NVIDIA chip through one signed operator row, step down by itself when frames or heat demand it, and stop drawing while its tab is in the background, so that the world is smooth on the RTX 3080 Ti Mobile, usable on the Iris Xe, and never the reason the queue waits for a cooler machine.

The world is 394; what is drawn is 395 to 398, 402 and 406; the models and their triangle budgets are produced by 407. The operator row follows the rules of operator scripts (307) and is a Match card (399).

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Automatic, with an override** (pick 8c7db647, verified 2026-12-17 20:52): the galaxy chooses its quality tier from the GPU, the operator can set a tier by hand, and an operator row makes the hub's launcher start the browser with NVIDIA PRIME offload. Rejected: one fixed quality, because it is either too heavy for the Iris Xe or wastes the RTX; automatic without an override, because only the operator can trade detail against heat and battery on a given day; manual only, because the first opening would start on a guess.
2. **The machine**: the workstation has an RTX 3080 Ti Mobile and an Iris Xe with 64 GB RAM. Without offload a browser draws on the Iris Xe.
3. **Four tiers**: low, medium, high and ultra. Each tier fixes the same set of dials; the values below are the starting set and are corrected once in the hardening phase from measurements on both chips (394, phase 6).

   | Dial | Low | Medium | High | Ultra |
   | --- | --- | --- | --- | --- |
   | Pixel ratio cap | 1 | 1.5 | 2 | the display's |
   | Shadows | none | blob under figures | one shadow map | soft shadow map |
   | Paper edge pass | off | off | on | on |
   | Rigged figures at once | 4 | 8 | 16 | 32 |
   | Near distance for models (402) | 8 m | 15 m | 30 m | 50 m |
   | Triangles per frame | 150,000 | 400,000 | 1,200,000 | 2,500,000 |
   | Texture edge | 512 px | 1024 px | 1024 px | 1024 px |
   | Frame budget | 33.4 ms | 22.2 ms | 16.7 ms | 16.7 ms |

4. **Triangle budgets per model class**, binding for the processing of 407: a building 20,000, an interior 30,000, a station 25,000, a figure 15,000, a ship 12,000, a machine 8,000, a kit piece 3,000. Processing also writes two reduced levels of every model, at half and at 15 % of its triangles, and the scene picks the level by distance and tier.
5. **Detection**: at the first opening the page reads the renderer's name from the WebGL context. An NVIDIA RTX or GTX starts on high, an Intel Iris or UHD on low, any other hardware renderer on medium; a software renderer opens the pseudo-3D map instead (395 decision 8). A two-second probe scene then measures the median frame time and steps one tier down if it exceeds the tier's budget. Ultra is never chosen automatically.
6. **Stepping down while running**: when the median frame time over five seconds exceeds the tier's budget by a quarter, the galaxy steps down one tier and says so once. It never steps up by itself; that avoids a quality that swings. The operator steps up in the menu.
7. **Override**: a quality menu in the Harbour's top bar offers Auto, Low, Medium, High and Ultra, and shows the detected renderer and the current median frame time. The choice is kept per browser.
8. **PRIME operator row**: an operator script under `operator-scripts/` sets the hub launcher's environment so the browser starts with NVIDIA PRIME render offload (`__NV_PRIME_RENDER_OFFLOAD=1`, `__GLX_VENDOR_LIBRARY_NAME=nvidia`, and `__VK_LAYER_NV_optimus=NVIDIA_only` for Vulkan). It is offered as a signed operator row from the quality menu when the page draws on the Intel chip while the machine reports an NVIDIA one (396 decision 4). The script changes one launcher file, is safe to run twice, and has a twin that removes the lines again.
9. **Heat comes first**: the queue's thermal admission (308) outranks the picture. While that admission holds jobs, or the temperature is within five degrees of its cap, the galaxy runs one tier lower than chosen and at no more than 30 frames per second, and a chip in the HUD (404) says why.
10. **A hidden tab costs nothing**: while the document is hidden the galaxy draws no frame, reads no feed (394) and suspends its audio. The island already hangs its painting on the visibility event (`islandScreen()` in `orchestrator/templates/harbour/island/page.js`); the galaxy makes zero the rule. When nothing moves and no input arrived for ten seconds, low and medium draw only on change.
11. **Loading**: three.js stays lazy (395 decision 9). Models load per level: Z0 and Z1 load bodies, ships and stations, a surface loads its town on landing, an interior on entering. A surface left for a minute releases its models.
12. **Memory**: the Harbour tab's process stays below 1.5 GB at high with the real feed, measured in the hardening phase, because the browser's memory is outside the queue's own accounting and still presses on the RAM band (259).
13. **Assets before code**: implemented only after the models of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, models of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no models" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎚️ A · Tiers"]
        A1["🔍 Detect renderer, probe scene, four tiers"] --> A2["📉 Step down on slow frames, override menu"]
        A2 --> A3{"🧪 Unit and e2e green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🟢 B · PRIME row"]
        B1["📜 Operator script and its twin, signed row from the menu"] --> B2{"🧪 Script tests green, Security reviews the script?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator runs the row: menu shows the NVIDIA renderer?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🌡️ C · Heat, idle, memory"]
        C1["🔥 Tier down under thermal hold, zero frames hidden"] --> C2["📏 Bench on RTX and on Iris Xe with the real feed"]
        C2 --> C3{"🧪 Budgets met on both chips?"}
        C3 -- "🔴 no: correct dials or code" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback after a working day with the galaxy open?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Tiers

- [x] A renderer name of an RTX chip yields high, of an Iris Xe low, of an unknown hardware chip medium, and of a software renderer the pseudo-3D map (unit over four names) (`tests/test_hub_galaxy_view_rules.py` `test_detection_maps_the_four_renderer_classes_and_never_starts_on_ultra`).
- [x] No renderer name yields ultra (unit over the name table) (`tests/test_hub_galaxy_view_rules.py` `test_detection_maps_the_four_renderer_classes_and_never_starts_on_ultra`).
- [x] Every dial of decision 3 is equal or more demanding from low to ultra (unit over the tier table) (`tests/test_hub_galaxy_view_rules.py` `test_every_dial_grows_from_low_to_ultra`).
- [x] A probe whose median frame time is above the tier's budget starts one tier lower; one below it keeps the tier (unit with fake frame times) (`tests/test_hub_galaxy_view_rules.py` `test_the_probe_starts_one_tier_lower_when_its_median_misses_the_budget`).
- [x] Five seconds of frames a quarter over budget step down exactly one tier and raise one notice; the next five slow seconds step down again, and fast frames never step up (unit) (`tests/test_hub_galaxy_view_rules.py` `test_five_slow_seconds_step_down_once_each_with_a_notice_and_never_back_up`).
- [ ] At low no more than four figures are rigged models at once with ten figures in near distance; the other six are cut-outs (unit, with 402).
      Open: the figures of 402 are not built.
- [ ] Every model of the manifest of 407 is at or below its class's triangle budget and has its two reduced levels (asset test, shared with 407).

### Override

- [x] The quality menu lists Auto and the four tiers and shows the renderer's name and a frame time in milliseconds (e2e) (`tests/e2e/test_harbour_galaxy_quality_e2e.py` `test_a_tier_chosen_in_the_menu_survives_a_reload_and_auto_returns_to_the_detected_tier`).
- [x] Choosing Low sets `data-quality="low"` on the screen element and survives a reload (e2e) (`tests/e2e/test_harbour_galaxy_quality_e2e.py` `test_a_tier_chosen_in_the_menu_survives_a_reload_and_auto_returns_to_the_detected_tier`).
- [x] Choosing Auto after a manual tier returns to the detected tier (e2e) (`tests/e2e/test_harbour_galaxy_quality_e2e.py` `test_a_tier_chosen_in_the_menu_survives_a_reload_and_auto_returns_to_the_detected_tier`).

### PRIME row

- [ ] The script and its twin exist under `operator-scripts/` and pass the repository's script lint (the lint target's log).
      Open: no launcher file of the hub exists in this repository, so the
      script has nothing it could change. The operator names the file first.
      The other open boxes of this section wait for it.
- [ ] Run against a fixture launcher file, the script adds the offload variables; run a second time the file is byte-equal to the first result (script test).
- [ ] The twin restores the fixture file byte-equal to its original (script test).
- [ ] With an Intel renderer and an NVIDIA chip in the machine reading, the menu offers the row; with an NVIDIA renderer it does not (unit).
- [ ] Choosing the row opens a Match card of an operator row and runs nothing before the signature (e2e over the request log).
- [ ] On the workstation, after the row and a start through the launcher, the quality menu shows an NVIDIA renderer (observed state at the operator checkpoint, screenshot on the card).

### Heat and idle

- [x] With the thermal admission holding, the effective tier is one below the chosen one and the frame interval is at least 33 ms; when the hold ends the chosen tier returns (unit with a fake machine reading) (`tests/test_hub_galaxy_view_rules.py` `test_heat_drops_one_tier_and_caps_the_frame_rate`).
- [ ] With the document hidden for five seconds the frame counter and the feed's request counter do not rise and the audio context is suspended (e2e with a visibility stub).
      Open: frames and reads are proven by
      `tests/e2e/test_galaxy_hidden_e2e.py`
      `test_a_hidden_page_draws_no_frame_and_reads_no_galaxy_until_it_is_shown_again`;
      the galaxy has no sound of its own yet, so there is no audio context
      to suspend.
- [x] At low, ten seconds without input or change draw no frame; a feed change draws one (unit with a fake clock) (`tests/test_hub_galaxy_view_rules.py` `test_every_tier_stops_drawing_after_ten_idle_seconds_unless_something_changed_or_moves`).
- [x] Leaving a surface for a minute releases its models: the renderer's geometry count returns to its Z1 value (unit with a fake clock).
      Evidence: `tests/test_hub_galaxy_harbour.py`
      `test_a_released_surface_holds_no_geometry_and_no_model_any_more`; the
      minute itself is `releaseDue()` in
      `tests/test_hub_galaxy_view_rules.py`.

### Measured budgets

- [ ] On the RTX with offload, tier high, 1920×1080, Z1 of the largest sun with the real feed: the bench prints a median frame time at or below 16.7 ms (bench log in the hardening gate).
- [ ] On the Iris Xe, tier low, same scene: the bench prints a median frame time at or below 33.4 ms (bench log).
- [ ] At high on the citadel with sixteen rigged figures the bench prints a median at or below 16.7 ms (bench log).
- [ ] The Harbour tab's process memory after ten minutes at high with the real feed is below 1.5 GB (bench log, the browser's own process figure).
- [ ] On a warm cache the first galaxy frame appears within three seconds of opening `#harbour/galaxy` at high (bench log).

### Tests

- Unit:
  - [x] Detection table, tier order, probe, step-down rule, heat rule, idle drawing, release of models, the row's offer (the unit tests of `TestQualityTiers` in `tests/test_hub_galaxy_view_rules.py`, one per rule named here).
- Integration:
  - [ ] The script and its twin against fixture launcher files.
- E2E:
  - [ ] In CI with a software renderer: fallback to the map, the menu, the stored choice, the hidden tab, the row's card. The measured budgets run on the workstation in the hardening phase, not in CI.
