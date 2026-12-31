# 397 - Planet Surfaces

## User Story

As the operator, I want to land on any planet and find the same small town on each (a README tower, a CI lighthouse, a requirement library, an issue market, a release harbour and a workshop with bridges to the moons), with the repository's folders as a town beneath it, so that I know my way on a repository I have never opened and read its state from lights, beams and building heights.

The world model is 394, the flight down from the sun system 395. Walking on the surface is 398; build orders and construction sites on it are 401; every change is a Match card (399).

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **One curated town on every planet**: every planet carries the same six buildings at the same places relative to its landing place, so the way from the harbour to the library is the same everywhere. Rejected: a town generated per repository, because nothing learned on one planet would hold on the next.

   | Building | Shows | Inside (Z3) | Fed by |
   | --- | --- | --- | --- |
   | README tower | height by the README's length in five steps; a dark stump without a README | the README as rendered text on the wall | the checkout's README file |
   | CI lighthouse | beam colour is the last run on the default branch | the last ten runs as a row of lamps | the forge's checks, as 394 serves `ci` |
   | Requirement library | one lit window per requirement with open checkboxes, at most 24, then a number | one book per requirement document, its spine showing ticked of total boxes | `docs/requirements/*.md` of the checkout |
   | Issue market | one stall per open issue label, its size the number of issues | the issues of a stall as crates with their titles | the forge's issue list |
   | Release harbour | the latest tag on the harbour's flag, older tags as moored hulls, at most eight | the tags with their dates on plaques | the checkout's tags |
   | Workshop | one bridge per moon, coloured by that branch's CI | one bench per worktree | the tree's branch rows (`branch()` in `orchestrator/kvb_orchestrator/tree.py`) |

2. **Three states per building**: a building is a construction site while its thing does not exist yet (no README, no requirement folder, no tag, no issue tracker), finished while it does, and damaged while its own signal is red (the lighthouse after a failed run on the default branch, the release harbour after a failed release run, the workshop while a branch of an open pull request is red). The three models per building come from 407.
3. **Underground folder town**: the key U opens the town beneath the surface: one district per top-level folder of the repository, in it one building per direct subfolder plus one for the district's own files, and the building's height is the number of tracked files beneath it, in storeys on a logarithmic scale. A district draws at most 40 buildings; the rest stand as one block labelled with their count. U again returns to the surface at the same spot. Rejected: the folder town on the surface, because it would bury the six buildings that are the same everywhere.
4. **Moons**: a moon carries a workshop and the commits its branch is ahead of the default branch as small houses, the newest nearest the workshop, at most 50 houses and then a number. The commits it is behind show as empty plots along the bridge. A moon has no other building.
5. **A plate, not a globe**: a surface is a round paper-cut plate like the island, walkable at one unit per metre (394 decision 6), with the planet's curve drawn as cut layers on the horizon. Rejected: a walkable sphere, because every building and path would need curved placement for no gain in reading.
6. **Surface detail on landing**: the galaxy feed carries nothing of the town. Landing reads `/api/galaxy/surface?planet=<id>` once and then in the Harbour's 15 s cycle while the operator stays (394 decision 5). A new server module `orchestrator/kvb_orchestrator/galaxy/surface.py` builds the answer from the checkout the pkgmgr tree names for the repository and from the hub's kept forge data.
7. **What the reader may read**: only files tracked by git inside that checkout, never through a link that leaves it. Of file contents it serves the README and the requirement documents' titles and checkbox counts; every other file is a name and a count. README text is untrusted data and is rendered as text, never as markup that runs.
8. **A planet without a checkout**: a repository known to the forge and not cloned shows its town from the forge's facts alone; the README tower, the library and the underground are shuttered and labelled "no checkout".
9. **Landing place**: zooming in on a planet past the Z2 threshold lands at the quay of the release harbour, facing the town. Leaving upward returns to Z1 with the planet in focus.
10. **Assets before code**: surfaces are implemented only after the building set of 407 exists and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, building set of 407 exists?"}
        P2 -- "✏️ corrections or ⏳ no models" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📖 A · Surface reader"]
        A1["🗂️ galaxy/surface.py: README, requirements, tags, folders"] --> A2["🔒 Tracked files only, text untrusted"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🏘️ B · Town"]
        B1["🗼 Six buildings, three states, same places"] --> B2["🌙 Moons: workshop and commit houses"]
        B2 --> B3{"🧪 Unit and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on the skills planet?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["⛏️ C · Underground"]
        C1["🏙️ Districts per folder, heights by files, key U"] --> C2{"🧪 Unit and e2e green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback on a large repository?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Surface reader

- [x] `GET /api/galaxy/surface?planet=<id>` of a fixture checkout answers with the keys `readme`, `ci`, `requirements`, `issues`, `tags`, `workshop` and `folders` (integration) (`tests/test_hub_galaxy_feed.py` `test_the_surface_of_a_fixture_checkout_holds_every_key_and_both_unfinished_sites`).
- [x] A requirement file with three boxes, one ticked, yields `{open: 2, total: 3}` for that file (unit) (`tests/test_hub_galaxy_model_sites.py` `test_three_boxes_one_ticked_count_two_open_of_three_and_a_fenced_box_never_counts`).
- [x] A file present in the checkout and not tracked by git appears in no count (unit with an untracked file) (`tests/test_hub_galaxy_planets.py` `test_the_facts_count_only_what_git_tracks_and_an_untracked_file_appears_nowhere`).
- [x] A tracked symbolic link pointing outside the checkout is counted as one file and never read (unit) (`tests/test_hub_galaxy_planets.py` `test_a_tracked_link_out_of_the_checkout_counts_as_one_file_and_is_never_read`).
- [ ] A README containing a script tag reaches the page as text and the rendered wall contains no script element (e2e on the DOM).
- [x] An unknown planet id answers 404; an id with path separators beyond the three name parts answers 400 (integration) (`tests/test_hub_galaxy_feed.py` `test_an_unknown_planet_answers_404_and_an_id_with_extra_separators_400`).
- [x] A repository without a checkout answers with `checkout: false` and `readme`, `requirements` and `folders` set to `null` (unit) (`tests/test_hub_galaxy_model_surface.py` `test_a_planet_without_posted_facts_answers_checkout_false_and_null_reads`).

### Town

- [x] The six buildings stand at the same offsets from the landing place on two different planets (unit over two surface models) (`tests/test_hub_galaxy_view_rules.py` `test_every_planet_places_its_six_buildings_at_the_same_offsets`).
- [x] A repository without a README shows the README tower as a construction site; with one, finished (unit) (`tests/test_hub_galaxy_view_rules.py` `test_a_missing_thing_is_a_construction_site_and_a_present_one_finished`).
- [x] A failed last run on the default branch shows the CI lighthouse damaged with a red beam; a green run shows it finished with a green beam (unit) (`tests/test_hub_galaxy_view_rules.py` `test_red_ci_damages_the_lighthouse_with_a_red_beam_and_green_lights_it_green`).
- [x] Thirty requirements with open boxes light 24 library windows and show the number 30 (unit) (`tests/test_hub_galaxy_view_rules.py` `test_thirty_open_requirements_light_twenty_four_windows_and_carry_the_number`).
- [x] Ten tags show the latest on the flag and eight hulls (unit) (`tests/test_hub_galaxy_view_rules.py` `test_ten_tags_fly_the_newest_and_moor_eight_hulls`).
- [x] A planet with three moons shows three bridges at the workshop, each in its branch's CI colour (unit) (`tests/test_hub_galaxy_view_rules.py` `test_workshop_bridges_carry_their_ci_colours_and_only_a_red_pull_request_damages`).
- [x] Zooming into a planet lands at the release harbour quay with `data-level="z2"` and `data-planet` set (e2e) (`tests/e2e/test_harbour_galaxy_e2e.py` `test_chromium_walks_from_the_galaxy_to_the_build_order_on_the_skills_planet`; the quay: `tests/test_hub_galaxy_view_rules.py` `test_the_town_lands_on_the_quay_facing_the_middle_of_its_buildings`).
- [ ] A planet without a checkout shows the three shuttered buildings with the label "no checkout" (e2e on the accessible names).

### Moons

- [ ] A branch four commits ahead and two behind shows four houses and two empty plots (unit).
- [ ] A branch 80 commits ahead shows 50 houses and the number 80 (unit).
- [ ] The newest commit's house is the one nearest the workshop (unit over the order).

### Underground

- [ ] U on a surface sets `data-layer="underground"`; U again restores the surface with the figure or camera at the same position (e2e).
- [x] A repository with four top-level folders yields four districts (unit) (`tests/test_hub_galaxy_planets.py` `test_four_top_level_folders_are_four_districts`).
- [x] A folder with 1, 10, 100 and 1000 tracked files yields four distinct, rising storey counts (unit) (`tests/test_hub_galaxy_planets.py` `test_one_ten_hundred_and_thousand_files_give_four_distinct_rising_storeys`).
- [ ] A district with 55 subfolders draws 40 buildings and one block labelled 15 (unit).
- [x] Files in the repository root form their own district labelled with the repository's name (unit) (`tests/test_hub_galaxy_planets.py` `test_the_roots_own_files_form_a_district_named_after_the_repository`).

### Tests

- Unit:
  - [x] Checkbox counting, tracked-file filter, link handling, building states, window and hull caps, moon houses, districts and storeys (the unit tests named above, the houses in `tests/test_hub_galaxy_planets.py` `test_a_branch_four_ahead_and_two_behind_has_four_houses_newest_first`).
- Integration:
  - [x] The surface route against a fixture repository with a README, three requirements, five tags and two worktrees (`tests/test_hub_galaxy_feed.py` `test_the_surface_of_a_fixture_checkout_holds_every_key_and_both_unfinished_sites`).
  - [ ] The surface route against the real skills checkout answers within 500 ms (timing printed in the gate log).
- E2E:
  - [ ] In CI: landing, the six spots, the shuttered case, the README rendered as text, U down and back.
