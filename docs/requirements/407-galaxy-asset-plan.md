# 407 - Galaxy Asset Plan

## User Story

As the operator, I want every model the galaxy needs (citadel buildings with their interiors, the engine room's machines, the planet town in its three states, rigged figures, solar-sail ships, stations) generated with Higgsfield in the paper-cut style, reviewed by me batch by batch and paid from one capped ledger, before a single line of the Harbour is implemented, so that the code is built against the real art once and the credits go where the detail pays.

This document comes first in time: 394 decision 8 makes it the gate of every sibling (394 to 406 and 408). It produces files and a ledger, no Harbour code.

## Decisions (operator-confirmed 2026-12-17, amended 2026-12-18; do not re-litigate)

1. **Assets before code** (binding operator rule, 2026-12-17): the asset generation comes before any Harbour implementation. Implementation of 394 to 406 and 408 starts only after the graphics of this plan exist on disk, are reviewed, and Higgsfield is connected to the session again. Rejected: placeholder boxes first, because code written against stand-ins was rebuilt in the 346 line once the art arrived.
2. **Budget** (pick 55d9c70f, verified 2026-12-17 20:52; raised by pick 78ee3375, 2026-12-18): a generous cap of 1000 credits for the 3D set, reserve included. The first cap was 800; the operator raised it to 1000 while the figure clips were bought, to be spent without asking again. The balance stood at 1538.13 credits after the last batch of the ledger before this plan (`BUDGET.md` in the art working folder `.state/harbour-art/`) and must stay at or above 525 credits after the plan's last batch. The earlier Harbour art (style previews, the 2D asset set, the pose sprites of 346, the island angles and the three ship models) cost about 330 credits in all and is not part of this cap. Rejected: the recommended 450 credits, because interiors, the three building states and the figure variants would have been cut; a lean set below that, because the citadel would stay the only place with detail.
3. **Pictures and image-to-3D only**: the plan buys still pictures and 3D models made from pictures. No video is generated, for any purpose.
4. **Style C in space**: paper cut in 3D, as the style guide defines the look (`docs/harbour-art/STYLE.md`): layered paper planes with bright cut edges, made for toon shading, coloured from the 14-colour dusk palette, lamps as their own meshes so they can glow at night. No sky, no text, no letters, no logos and no signal colour in any asset; rings, flags, beams, plates and faces are drawn at run time.
5. **Pipeline per model**: one source picture in three-quarter view, or the existing angle pictures where they exist, then image-to-3D, then processing. The three ship models of the ledger were made this way (a source picture at 1 credit and a model at 3 credits each). Processing scales the model to metres with its origin on the ground, names its lamp meshes `lamp-*` and its run-time meshes `signal-*`, `face`, `plate` and `badge`, reduces it to the triangle budget of its class (408) and writes it as GLB under `orchestrator/models/` with one entry in `orchestrator/models/models.json` (name, digest, triangles, size in metres, source job ids).
6. **Figures**: the rigged figures are made by Higgsfield's multi-image-to-3D from the existing pose sheets (front, side and top of each pose, `poses3d/` of the art folder), rigged, with the clips idle, walk, sit, work and wave, and five further clips (carry, hammer, talk, cheer, sleep) for the states the pose table already knows.
7. **Probe first**: the first item of every row is generated alone. Its price and its quality decide whether the row continues as planned, shrinks, or changes its recipe; prices in the table are estimates until then.
8. **Ledger discipline**: before every batch the price is quoted and the balance read; after it the balance is read again and the batch is written to the ledger with items, settings, credits each, credits and the running total of this plan. The plan's ledger section and its job files are committed as `docs/harbour-art/BUDGET.md` and `docs/harbour-art/models-jobs.json`, beside the style guide, so the ledger tests run in the gate; the raw takes stay in the art working folder. Generation stops when the running total reaches 1000. Rejected takes stay listed with their reason in the job file.
9. **Operator sees the set** (pick 78ee3375, 2026-12-18, replacing one review card per batch): the agent judges each batch from contact sheets and Blender renders and lists every rejected take with its reason; the operator accepts the whole set on one closing card (afd3284d, "Accept, update doc, start phase C"), whose id and answer every batch without a card of its own carries in the job file.
10. **Reuse before buying**: the cargo ship, the cloud ship and the cutter of the ledger's "Ships 3D" batch are used as they are; the thirteen station angle sets and the pose sheets are the sources of rows 2 and 9 and are not generated again.
11. **Served like the poses**: models are served under a route that carries their digest and are cached like the pose pictures (`pose()` and `POSE_ROUTE` in `orchestrator/kvb_orchestrator/harbour.py`); a name the manifest does not list is not served.
12. **Lane choices** (2026-12-18, recorded with the closing card afd3284d): the robot of the probe mesh is the journeyman, and the four robot tiers (apprentice, journeyman, master, architect) differ by their headgear (402 decision 3). The cargo ship of the ledger is the deploy ship and the cloud ship the guest ship; the cutter stays the hero cutter of 402. The rigging service's clip library has no typing clip, so the work clip is `Collect_Object`. The apprentice is rigged at 1.55 m, the other figures at 1.7 m. The red-white barrier post and the two red pennants of the customs-gate exterior come from the 2026-12-16 angle pictures; processing paints them out by a material swap instead of a new take.

## Credit Table

| Row | Batch | Items | Estimate each | Credits |
| --- | --- | --- | --- | --- |
| 1 | Concept sketches: galaxy, sun island, town, underground, interiors, station deck | 24 pictures | 1 | 24 |
| 2 | Citadel buildings from the thirteen existing angle sets | 13 models | 6 (model 4, one retake 2) | 78 |
| 3 | New citadel pieces: sun-island base, slipways, key stand with the release key, engine-room stairwell | 4 models | 9 (pictures 3, model 4, retake 2) | 36 |
| 4 | Citadel interiors, one cutaway room per building | 13 models | 6 (picture 1, model 4, share of retakes 1) | 78 |
| 5 | Engine-room machines: furnace, water tank, pressure gauge, dynamo, silo, thermometer, container machine | 7 models | 7 | 49 |
| 6 | Planet town, finished: README tower, CI lighthouse, requirement library, issue market, release harbour, workshop, branch bridge, moon workshop, commit house, three district houses | 12 models | 8 (pictures 3, model 4, retake 1) | 96 |
| 7 | Town states: construction site and damaged for the six town buildings | 12 models | 6 (picture 2, model 4) | 72 |
| 8 | Construction-site kit: pegs with sign, easel with blueprint, scaffold, part blocks | 4 models | 6 | 24 |
| 9 | Rigged figures: robot architect, master, journeyman, apprentice, human operator, human guest | 6 figures | 24 (model 6, rig 8, five clips 10) | 144 |
| 10 | Further clips: carry, hammer, talk, cheer, sleep for each figure | 30 clips | 1 | 30 |
| 11 | Ships: pull-request solar sailer, deploy ship, queue hull, guest ship, release ship, sail and flag kit | 6 models | 7.5 | 45 |
| 12 | Stations: server, cluster, storage, small node | 4 models | 8 | 32 |
| 13 | Bodies and backdrop: surface plate, moon plate, sun corona layers, three starfield silhouettes | 6 pictures | 2 | 12 |
| Sum | Planned, rows 1 to 13 | 141 items | n/a | 720 |
| Reserve | Cap minus planned (pick 78ee3375) | n/a | n/a | 280 |
| Cap | Planned plus reserve | n/a | n/a | 1000 |

The reserve pays retakes beyond a row's own share and a probe that came out dearer than estimated; a row may draw on it only with a ledger line that names the reason.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirements 394 to 408 written"] --> P2{"✅ Operator approves the plan and the table?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3{"🔌 Session restarted with Higgsfield connected?"}
        P3 -- "⏳ no: wait" --> P3
    end
    P3 -- "🟢 yes" --> A1
    subgraph A["🖼️ A · Sketches and probes"]
        A1["✏️ Row 1: concept sketches"] --> A2["🧪 One probe per row 2 to 13: price and quality"]
        A2 --> AF{"💬 Operator feedback on sketches and probes?"}
        AF -- "✏️ change recipe or shrink a row" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🏭 B · Batches"]
        B1["💳 Quote, read balance, generate one batch"] --> B2["📒 Ledger line, balance read again"]
        B2 --> B3{"🛑 Running total below 1000?"}
        B3 -- "🟢 yes" --> BF{"💬 Operator reviews the batch card?"}
        BF -- "✏️ retake from the row or the reserve" --> B1
        BF -- "👍 next batch" --> B1
    end
    B3 -- "🔴 no: stop generating" --> C1
    BF -- "🏁 all rows done" --> C1
    subgraph C["🧰 C · Processing"]
        C1["📏 Scale to metres, name meshes, reduce triangles, GLB and manifest"] --> C2{"🧪 Asset tests green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator approves the model sheet?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Assets committed with operator OK: the gate of 394 to 406 and 408 opens"]
```

## Acceptance Criteria

### Ledger

- [x] `docs/harbour-art/BUDGET.md` has a section for this plan whose rows sum to its running total, and the running total is at or below 1000 (a ledger test adds the credits column).
- [x] Every batch row names its items, settings, credits each and credits, and the section ends with a balance read (ledger test over the columns).
- [x] The balance read after the last batch is at or above 525 credits (the ledger's last balance line).
- [x] No row of the section names a video model or a video job (ledger test over the settings column against the list of picture and 3D models used).
- [x] Every draw on the reserve has a ledger line with a reason (ledger test: a reserve row without a reason fails) (`tests/test_harbour_ledger.py` `test_every_draw_on_the_reserve_names_its_reason`).
- [x] Each of the rows 2 to 13 has a probe line dated before its other batches (ledger test over the order) (`tests/test_harbour_ledger.py` `test_each_of_the_rows_2_to_13_has_a_probe_line_before_its_other_batches`).
- [x] Every batch has the id of its review card and that card's answer in `docs/harbour-art/models-jobs.json`, or the closing card afd3284d and its answer where pick 78ee3375 replaced the batch's card (test over the job file).

### Models

- [x] `orchestrator/models/models.json` lists every model of rows 2 to 9, 11 and 12 with name, digest, triangles, size and source job ids, and every listed file exists with that digest (asset test).
- [x] Every building, machine and station model stands with its lowest point at height 0 and its footprint centred on the origin within 5 cm (asset test over the bounding boxes).
- [x] Every figure model measures between 1.5 and 1.9 units from sole to crown (asset test, shared with 394).
- [x] Every model's triangle count is at or below the budget of its class in 408 (asset test).
- [x] Every model with a lamp has at least one mesh named `lamp-*`, and no model has a mesh material brighter than the lamp colours outside those meshes (asset test over mesh names and material values) (`tests/test_hub_harbour_models.py` `test_a_model_with_lamps_has_lamp_meshes_and_nothing_else_glows_or_outshines_the_lamps`).
- [ ] No texture of any model contains a glyph: the review card of each batch, or the closing card afd3284d, carries the operator's tick on "no text, no logo" (the card's answer in the job file).
- [x] Each figure file carries the ten clips idle, walk, sit, work, wave, carry, hammer, talk, cheer and sleep by name (asset test over the animation names).
- [x] Each of the six town buildings exists in the three states finished, construction site and damaged (asset test over the manifest names).
- [x] The model route serves a listed model with its digest in the URL and answers 404 for another digest and for an unlisted name (integration) (`tests/test_hub_harbour_models.py` `test_a_listed_model_comes_from_the_hubs_own_files_immutable` and `test_negative_control_another_digest_an_unlisted_name_a_path_or_another_type_is_404`).

### Sequencing

- [ ] The commit that adds `orchestrator/models/models.json` is an ancestor of the first commit that adds a file under `orchestrator/templates/harbour/galaxy/` (`git merge-base --is-ancestor` on the two commits).
- [x] The ledger section's first batch is dated after the session's Higgsfield connection was restored, noted as the section's first line (ledger test over the dates) (`tests/test_harbour_ledger.py` `test_the_first_batch_is_dated_after_the_higgsfield_connection_was_restored`).

### Tests

- Unit:
  - [x] Ledger arithmetic and order, manifest schema, mesh naming, bounding boxes, triangle budgets, clip names (`tests/test_harbour_ledger.py`, `tests/test_hub_harbour_models.py` and `tests/test_hub_galaxy_assets.py`).
- Integration:
  - [x] The model route with a listed, an unlisted and a wrongly hashed name (`tests/test_hub_harbour_models.py` `test_a_listed_model_comes_from_the_hubs_own_files_immutable` and `test_negative_control_another_digest_an_unlisted_name_a_path_or_another_type_is_404`).
- E2E:
  - [x] n/a: the plan ships files and a ledger; the first page that draws them is 395.
