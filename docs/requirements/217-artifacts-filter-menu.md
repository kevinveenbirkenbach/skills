# 217 - Artifacts Filter Menu

## User Story

As the operator, I want one filter menu for Artifacts built like the Tasks
filter, working across repositories, branches, worktrees and flows, so that I
narrow the lists by what matters instead of scrolling.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **The Tasks panel, for Artifacts**: the two-pane funnel panel of 156
   (categories left, options right, fixed size, full-screen sheet at 390 px)
   at the top right of the Artifacts bar.
2. **Across every type**: one shared filter for Repos, Branches, Worktrees
   and Flow (218); a category that does not apply to the active type greys
   out instead of vanishing.
3. **Categories** (operator pick): Repository and forge (repository, owner,
   forge, fork or not); State (merged, ahead or behind, gone, dirty, open
   work, gate red or green, flow edge red); Agent and task (worker, task,
   session); Age and size (last activity, size on disk, artefact kind:
   cache, image, volume).
4. **Kept per browser** like the tree type, with the 142 badge counting the
   active filters.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · Filter"]
        A1["🧮 Pure filter module over repos, branches, worktrees, flows"] --> A2["🎛️ Funnel panel in the Artifacts bar"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Menu

- [x] The Artifacts bar has one filter button at its top right that opens
      the two-pane panel of 156 with the four categories (`page-artifacts.js`
      artifactsScreen, `page-artfilter.js` artFilterButton on
      `funnel.js` Funnel.button panes; the 390 px sheet is the
      `style-funnel.css` media rule of 156; the rendered panel runs after the
      install).
- [x] Each option shows its count over the active type; a category that
      does not apply to the active type is greyed with a tooltip saying why
      (`artfilter.js` ArtFilter.categories, `funnel.js` fillPanes data-off,
      `page-artfilter.js` artFilterPick; `tests/test_hub_art_filter.py`
      test_counts_per_option_follow_the_active_type,
      test_on_the_flow_type_agent_and_age_grey_out_and_only_flow_edge_red_narrows).
- [x] The badge counts the active filters; Clear resets them
      (`artfilter.js` ArtFilter.active, `page-artfilter.js` artFilterButton
      reset; `tests/test_hub_art_filter.py`
      test_the_badge_counts_only_picks_that_narrow_the_active_type; the Clear
      click runs after the install).

Greyed options, with their reason as the tooltip:

- "Flow edge red": 218 hands the flow edges in as `context.flows`
  ({id, repo, red}, `flowlayout.js`); the option greys only while
  `/api/flows` has not been read. On the Flow type, Agent and
  task and Age and size grey out (a flow edge names no worker, age or
  artefact).
- Gap "Size on disk": neither pkgmgr's `branch tree` JSON nor `/api/tree`
  carries a size per worktree; the option stays greyed until pkgmgr reports
  one.
- Session comes from the snapshot's session nodes (`state.graph`) per worker
  name; Forge and Owner from the origin remote, else the repository's folder
  host/owner/name; Last activity from the branch's swimlane events (reviews,
  gates, pushes), so a branch without one has no age.

### Filter

- [x] A filter set under Worktrees stays active under Branches and Repos
      where its category applies (`artfilter.js` ArtFilter.matches,
      ArtFilter.passing, stored type-free under `artifacts-filter`;
      `tests/test_hub_art_filter.py`
      test_a_filter_set_under_worktrees_holds_under_branches_and_repos).
- [x] The filter and the text search combine (both must match)
      (`page-tree.js` treeCards, flatCards with `only`;
      `tests/test_hub_art_filter.py`
      test_the_list_shows_what_the_filter_and_the_text_search_both_keep).
- [x] The state survives a reload in the same browser (`page-artfilter.js`
      artFilter and setArtFilter through `stored` and `keep`; runs after the
      install).

### Tests

- Unit:
  - [x] each category's predicate over a fixture tree, counts per type, and
        a negative control (a predicate that ignores its option)
        (`tests/test_hub_art_filter.py`
        test_each_category_keeps_exactly_the_rows_carrying_its_option_in_every_type,
        test_negative_control_a_predicate_ignoring_its_option_keeps_every_row_so_each_pick_narrows).
- Integration:
  - n/a: page only; the tree reaches the page through `/api/tree`.
- E2E:
  - [x] Chromium: pick "dirty" and an agent under Worktrees, switch to
        Branches, the filter holds and the counts match, at 1366 and 390
        (`tests/e2e/test_artifacts_filter_e2e.py`; runs after the install).
