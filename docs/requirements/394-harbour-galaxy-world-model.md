# 394 - Harbour Galaxy World Model

## User Story

As the operator, I want everything the hub steers to live in one galaxy with a fixed place for every thing (the hub as the galaxy, each account as a sun, each repository as a planet, each branch as a moon, each host as a station), served as one read model, so that every later Harbour view draws the same world, I find a thing again where I left it, and a second hub can join later as a second galaxy without a new model.

This document is the root of the Harbour galaxy generation. Its siblings build on its model and never restate it: the strategy view (395), the citadel (396), planet surfaces (397), walking and first-person view (398), in-world control (399), world creation (400), the craftsmen game loop (401), hero agents (402), talking to agents (403), the resource HUD (404), the simulation timeline (405), host stations (406), the asset plan (407) and the performance tiers (408).

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Hierarchy** (Match cards 2026-12-17 20:15 to 20:48, overriding the earlier drafts): a moon is a branch, a planet is a repository or software product, a sun is an account or organisation unit (`github:kevinveenbirkenbach`, `github:infinito-nexus`, a Gitea organisation and so on), the galaxy is the hub (this orchestrator). Rejected: the earlier draft in which a planet was an account and a moon a repository, because the operator steers products, not accounts.
2. **Other hubs are other galaxies, prepared only**: every object of the model carries the id of its galaxy and the model holds a list of galaxies with exactly one entry, the own hub. No network protocol, no discovery and no remote read is built now. Rejected: a federation protocol in this generation, because no second hub exists yet.
3. **Zoom levels**: Z0 is the galaxy, Z1 a sun system, Z2 a planet or moon surface (walkable), Z3 a building interior, and the Match card is the micro overlay above every level. Home and H always fly to the citadel at the galaxy core (396).
4. **Stable orbits**: a thing never jumps. Every sun, planet, moon and station gets an orbit slot the first time the hub sees it, the slot is stored and never reassigned, and a removed thing leaves its slot empty. A planet's size is its repository's size, its glow and atmosphere the activity of the last 24 hours, its ring colour its CI state. A moon's distance from its planet is the number of commits its branch is ahead of plus behind the default branch, its colour its CI state. Rejected: a force-directed layout as in `orchestrator/vendor/3d-force-graph`, because positions change with every new node and spatial memory is lost.
5. **One read model, the page draws**: the hub builds the whole world in one answer of `/api/galaxy`; the page computes no fact of its own and reads no forge. Today the Harbour reads `/api/harbour` every 15 s (`HARBOUR_VIEW` and `HARBOUR_READ_MS` in `orchestrator/templates/page-harbour.js`), and that answer carries only the repository names and the memory stage (`view()` in `orchestrator/kvb_orchestrator/harbour.py`), with the releases and the CPU band added by the handler (the `harbour.VIEW_ROUTE` branch in `orchestrator/kvb_orchestrator/handler.py`). The galaxy keeps the 15 s cadence and the one-answer shape for Z0 and Z1. The only second read is the surface detail of the one planet or moon the operator stands on (397), in the same cycle. Rejected: one request per sun or planet, because the idle cost of the hub page (requirement 059) grows with the world.
6. **Scale**: on a walkable surface and in an interior one scene unit is one metre, so the scene is ready for WebXR (398). Z0 and Z1 are an orrery: distances and radii are compressed by a documented function of the model's numbers, never free-hand.
7. **Game as a front end**: the model is read-only. Nothing in `/api/galaxy` changes state; every change goes through a Match card (399).
8. **Assets before code** (binding operator rule, 2026-12-17): the asset generation with Higgsfield (407) comes before any Harbour implementation. Implementation of this and of every sibling starts only after the graphics exist and Higgsfield is connected to the session again. Rejected: placeholder geometry first, because the 346 line showed that code built against stand-ins is rebuilt once the art arrives.
9. **Build order** (pick b10cf0cd, verified 2026-12-17 20:52): a vertical slice first. One planet, the skills repository, is built end to end from the galaxy view down to a signed build-order card (401); breadth follows. Rejected: breadth first with every zoom level thin, because nothing is usable until the last level lands; the citadel first, because it proves the art and not the loop.
10. **Build funnel** (pick e8a5bcd8, verified 2026-12-17 20:52): at most three parallel Opus lanes on disjoint files: data model and API, renderer with camera and quality, asset pipeline. The Skills session integrates the lanes and runs one gate over the merged tree. Rejected: one serial lane, because the three file sets do not touch; a wide swarm, because the heat-limited queue admits no more than three heavy lanes and every further lane adds merge work.
11. **Relation to 346**: the island diorama stays and becomes the citadel (396). The conveyor of repositories round the island (346 decision 4) is superseded by planets in orbit; the three fixed cameras (`CAMERAS` in `orchestrator/templates/harbour/island/stage.js`) are superseded by the free cameras of 395 and survive as three lookout points (398).

## World Objects and Their Sources

| Object | Fed today by | New on the server |
| --- | --- | --- |
| Galaxy (this hub) | the hub's own settings behind `/api/settings` (`handler.py`) | `galaxy.py`: id, label, `home: true` |
| Other galaxies | nothing | the `galaxies` list, own entry only |
| Sun (account, organisation) | the first two parts of a repository name of the pkgmgr tree, host and owner (`repo()` in `tree.py`), the connected accounts of `/api/accounts` (`handler.py`) and `/api/connections` (`connections.py`) | the sun list with provider, owner and kind; link records of 400 |
| Planet (repository) | the pkgmgr tree as `Tree.get()` serves it (read by `view()` in `harbour.py`), its CI state (`ci_of()` in `harbour_release.py`), its GitHub facts under the hub's kept GitHub folder (`releases()` in `harbour_release.py`) | size in bytes, the 24 h activity count, the orbit slot |
| Moon (branch) | the tree's branch rows with `ahead` and `behind` against the upstream (`branch()` in `tree.py`) | ahead and behind against the default branch, CI state per branch from the GitHub or Gitea checks API |
| Station (host) | nothing | the host reader of 406: the computer-inventory repository and the Infinito.Nexus inventories |
| Citadel engine room | `/api/machine` (`Machine.machine_view()` in `machine.py`), `/api/resources` (`handler.py`), `/api/containers` (`Containers.containers_view()` in `containers.py`) | nothing but the mapping of 396 |
| Pull request ship | `/api/github` (`handler.py`) | one entry per check with its state |
| Deploy ship | queue jobs of kind deploy (`DEPLOYS` in `harbour_release.py`), `/api/queue` (`handler.py`) | the target host per job |
| Queue hull | `state.queue_jobs` as the Harbour model reads it (`queue()` in `harbour/scene/model.js`) | nothing |
| Guest ship | the external principals of `/api/externals` (`externalagents.py`), the channels of 391 | nothing |
| Hero and crew | principals and presence of `/api/state` (`principals()` in `harbour/scene/model.js`), the RASCI register behind `/api/tasks` (`handler.py`), the model per session of `/api/models` (`handler.py`) | home planet and speciality (402) |
| Construction site | the requirement documents under `docs/requirements/` of each checkout | the blueprint reader of 401 |
| Radio traffic | the radio files as `/api/state` and `/api/events` serve them (`handler.py`) | nothing |
| History | `Timeline.timeline()` in `timeline.py` | the replay reader of 405 |

The Python files named above lie under `orchestrator/kvb_orchestrator/`, the script under `orchestrator/templates/`. Citations name the file and its symbol, never a line, because line numbers go stale with the next edit of the cited file.

Ids are stable strings: a sun is `<host>/<owner>`, a planet `<host>/<owner>/<repository>` (the tree's name, built by `repo()` in `tree.py`), a moon `<planet>@<branch>`, a station `host:<inventory name>`, a galaxy `hub:<hub id>`.

## Feed Shape

The answer of `/api/galaxy`, shortened to one entry per list. Lane A serves it and lane B draws it; a key added later is added here first.

```json
{
  "galaxy": {"id": "hub:home", "label": "Orchestrator", "home": true},
  "galaxies": [{"id": "hub:home", "label": "Orchestrator", "home": true}],
  "suns": [{"id": "github.com/kevinveenbirkenbach", "galaxy": "hub:home", "provider": "github", "owner": "kevinveenbirkenbach", "kind": "user", "linked": true, "orbit": {"slot": 0}}],
  "planets": [{"id": "github.com/kevinveenbirkenbach/skills", "sun": "github.com/kevinveenbirkenbach", "size": 48211968, "activity": 37, "ci": "green", "building": false, "sites": 2, "orbit": {"ring": 1, "slot": 3}}],
  "moons": [{"id": "github.com/kevinveenbirkenbach/skills@feature/394-harbour-galaxy", "planet": "github.com/kevinveenbirkenbach/skills", "branch": "feature/394-harbour-galaxy", "ahead": 4, "behind": 0, "distance": 4, "ci": null, "orbit": {"slot": 2}}],
  "stations": [{"id": "host:example", "sun": "github.com/kevinveenbirkenbach", "type": "server", "health": "green", "orbit": {"slot": 0}}],
  "ships": [{"id": "pr:github.com/kevinveenbirkenbach/skills#1", "kind": "pull-request", "from": "github.com/kevinveenbirkenbach/skills@feature/394-harbour-galaxy", "to": "github.com/kevinveenbirkenbach/skills", "sails": ["green", "amber"], "flag": "review-pending", "progress": 0.5}],
  "heroes": [{"id": "agent:skills", "label": "Skills", "tier": "architect", "rank": 3, "home": "github.com/kevinveenbirkenbach/skills", "speciality": "build", "crew": []}],
  "hud": {"attention": {"value": 3, "unit": "cards", "band": "ok", "read_at": 1797540000}},
  "orbits": "ok",
  "read_at": 1797540000
}
```

The numbers in the example are made up; the keys and their types are the contract. `ships`, `heroes` and `hud` are filled by 395, 402 and 404, `stations` by 406.

## Implementation Phases

No plan file accompanies the existing requirement documents, so the phases stand here.

| Phase | Content | Lanes and their file sets |
| --- | --- | --- |
| 0 Assets | 407 complete, Higgsfield connected, every model on disk and reviewed | one lane: the art working folder `.state/harbour-art/`, `docs/harbour-art/`, `orchestrator/models/` |
| 1 Vertical slice | the skills planet from Z0 to a signed build-order card: 394, the needed parts of 395, 397, 399 and 401 | A data model and API: `orchestrator/kvb_orchestrator/galaxy*.py`, `tests/test_hub_galaxy_model*.py`. B renderer, camera, quality: `orchestrator/templates/harbour/galaxy/*.js`, `tests/test_hub_galaxy_view*.py`. C asset pipeline: `orchestrator/models/`, `orchestrator/vendor/fetch.py` (the GLB loader of three.js), `.state/harbour-art/tools/`, `tests/test_hub_galaxy_assets*.py` |
| 2 Breadth | every sun, planet and moon, the citadel (396), host stations (406), ships (395) | the same three lanes |
| 3 Presence | walking and first-person view (398), hero agents (402), talking (403) | A talk routes, B walk and figures, C loading of the rigged figures and their levels of detail |
| 4 Steering | in-world control (399), world creation (400), the full game loop (401), the HUD (404) | A cards and costs, B overlays and menus, C loading of the site models |
| 5 Time | the simulation timeline (405): replay, then what-if | A replay and plan readers, B timeline bar |
| 6 Hardening | performance tiers (408) measured on both GPUs, the full e2e in CI | B only |

Skills integrates after every phase; one gate runs over the merged tree, never one per lane. Nothing is generated after phase 0: from phase 1 on, lane C loads and processes what 407 delivered.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirements 394 to 408 written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3["🎨 Asset plan 407 generated with Higgsfield"]
        P3 --> P4{"🖼️ Graphics exist, Higgsfield connected?"}
        P4 -- "⏳ no: wait, no code" --> P3
    end
    P4 -- "🟢 yes" --> A1
    subgraph A["🪐 A · Model"]
        A1["🧮 galaxy.py: suns, planets, moons from tree and accounts"] --> A2["📌 Orbit slots stored, never reassigned"]
        A2 --> A3["🌌 galaxies list with the own hub only"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📡 B · Feed"]
        B1["🔌 /api/galaxy in one answer"] --> B2["📏 Size, activity, CI, ahead and behind"]
        B2 --> B3{"🧪 Feed tests green, idle cost kept?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on the listed world?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Skills integrates the lanes, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Hierarchy

- [x] `GET /api/galaxy` answers with the keys `galaxy`, `galaxies`, `suns`, `planets`, `moons` and `stations` (integration test on the route) (`tests/test_hub_galaxy_feed.py` `test_the_feed_holds_two_suns_three_planets_and_five_moons_with_every_socket_refused`).
- [x] Every repository name of the pkgmgr tree appears exactly once in `planets`, with `sun` set to its host and owner (unit over a tree fixture with two owners) (`tests/test_hub_galaxy_model.py` `test_every_tree_repository_is_one_planet_under_the_sun_of_its_host_and_owner`).
- [x] Every branch row of a repository appears exactly once in `moons` with `planet` set to its repository (unit) (`tests/test_hub_galaxy_model.py` `test_every_branch_row_is_one_moon_of_its_planet`).
- [x] A repository of the tree whose owner has no connected account still yields a sun, marked `linked: false` (unit) (`tests/test_hub_galaxy_model.py` `test_an_owner_the_hubs_account_does_not_read_still_has_a_sun_marked_unlinked`).
- [x] `galaxies` has exactly one entry and it carries `home: true`; every sun carries that entry's id in `galaxy` (unit) (`tests/test_hub_galaxy_model.py` `test_the_one_galaxy_is_the_own_hub_and_every_sun_names_it`).
- [x] With every outbound socket of the test hub refused, `/api/galaxy` still answers completely: building the model reaches no other hub (integration with a socket guard) (`tests/test_hub_galaxy_feed.py` `test_the_feed_holds_two_suns_three_planets_and_five_moons_with_every_socket_refused`).

### Stable orbits

- [x] A planet seen for the first time gets the lowest free slot of its sun and the slot is written to `galaxy-orbits.json` in the council directory (unit) (`tests/test_hub_galaxy_model.py` `test_a_new_planet_takes_the_lowest_free_slot_of_its_sun_and_the_store_keeps_it`).
- [x] Reading the same tree twice yields byte-identical `orbit` values for every object (unit) (`tests/test_hub_galaxy_model.py` `test_two_reads_of_one_tree_give_byte_identical_orbits`).
- [x] Removing one planet from the tree leaves every other planet's `orbit` unchanged and its own slot unused by a later planet (unit) (`tests/test_hub_galaxy_model.py` `test_a_removed_planet_moves_no_other_and_its_slot_stays_empty`).
- [x] A new branch never changes the `orbit` of an older moon of the same planet (unit) (`tests/test_hub_galaxy_model.py` `test_a_new_branch_never_moves_an_older_moon`).
- [x] A corrupt or missing `galaxy-orbits.json` yields the documented error state `orbits: null` and writes nothing (unit) (`tests/test_hub_galaxy_model.py` `test_a_corrupt_store_is_the_error_state_and_stays_untouched` and `test_a_store_gone_after_the_first_read_is_the_error_state_and_nothing_is_written`).

### Facts on the objects

- [x] `planets[].size` is the repository's size in bytes, `null` while unknown (unit with a fixture checkout) (`tests/test_hub_galaxy_model.py` `test_size_is_the_byte_count_the_host_client_posted_and_unknown_without_its_facts`).
- [x] `planets[].activity` counts the commits, queue jobs, task changes and radio posts of the last 24 hours that name the repository (unit over a clock fixture at 23 h 59 min and 24 h 01 min) (`tests/test_hub_galaxy_model.py` `test_activity_counts_commits_jobs_task_changes_and_posts_of_the_last_24_hours`).
- [x] `planets[].ci` is one of `green`, `red`, `pending` or `null`, taken from the release facts (unit over the four cases) (`tests/test_hub_galaxy_model.py` `test_a_planets_ci_is_green_red_pending_or_null_from_its_release_facts`).
- [x] `moons[].distance` equals ahead plus behind against the default branch; the default branch itself has distance 0 (unit) (`tests/test_hub_galaxy_model.py` `test_a_moons_distance_is_ahead_plus_behind_as_the_host_client_counted_and_null_without_its_facts`).
- [x] `moons[].ci` is `null` for a branch without a run, never a guessed colour (unit) (`tests/test_hub_galaxy_model.py` `test_a_moons_ci_is_its_open_pull_requests_checks_and_null_without_a_run`).

### Scale

- [x] The orrery function maps a size of 0 bytes and the largest size of the fixture to the documented minimum and maximum radius, monotonic in between (unit over five sizes) (`tests/test_hub_galaxy_view.py` `test_zero_bytes_and_the_largest_size_map_to_the_documented_radii_monotonic_in_between`).
- [x] A figure model placed on a surface measures between 1.5 and 1.9 scene units from sole to crown, so one unit reads as one metre (asset test over the bounding box) (`tests/test_hub_galaxy_assets_loader.py` `test_every_figure_stands_between_one_and_a_half_and_one_point_nine_units_sole_to_crown_with_its_listed_clips`).

### Read-only

- [x] `POST /api/galaxy` answers 405 and no state file changes (integration, directory digest before and after) (`tests/test_hub_galaxy_feed.py` `test_a_post_to_a_galaxy_read_route_answers_405_from_the_page_and_403_without_its_guard_and_changes_no_file`).
- [x] The Harbour reads `/api/galaxy` at most once per 15 s while visible and never while `document.hidden` (unit over the read scheduler with a fake clock) (`tests/test_hub_galaxy_view_rules.py` `test_a_visible_page_reads_once_per_fifteen_seconds` and `test_negative_control_a_hidden_page_reads_nothing`).
- [x] At Z0 and Z1 one read cycle sends exactly one request; at Z2 and Z3 exactly two, the second for the surface stood on (unit over the scheduler) (`tests/test_hub_galaxy_view_rules.py` `test_the_galaxy_and_sun_levels_send_one_request_per_cycle` and `test_standing_on_a_planet_or_moon_sends_the_feed_and_its_surface`).

### Sequencing

- [ ] The first commit that adds a file under `orchestrator/templates/harbour/galaxy/` comes after the commit that completes the 407 ledger (`git log --diff-filter=A` on both paths).
- [ ] The vertical slice's e2e walks from Z0 to the signed build-order card on the skills planet before any second planet has a surface (the slice's e2e spec exists and is green in the phase 1 gate log).

### Tests

- Unit:
  - [x] Model building, orbit slots, activity window, distance, orrery function, read scheduler (the tests named above for model, orbits, activity, distance, size and reads).
- Integration:
  - [x] `/api/galaxy` against a hub with a tree fixture of two suns, three planets and five branches (`tests/test_hub_galaxy_feed.py` `test_the_feed_holds_two_suns_three_planets_and_five_moons_with_every_socket_refused`).
  - [x] The orbit file survives a hub restart with identical slots (`tests/test_hub_galaxy_feed.py` `test_the_orbit_file_survives_a_hub_restart_with_identical_slots`).
- E2E:
  - [x] n/a for this document: the model has no page of its own; the strategy view (395) carries the first e2e.
