# 216 - Artifacts Lists: Spacing and Order

## User Story

As the operator, I want the Worktrees and Branches lists of Artifacts to keep
room to their frame and read in a clear order, so that rows no longer sit on
top of each other.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Room to the frame**: every list keeps an inner padding to its card,
   most of all on the left, where the repository column and the bracket of
   the row group now touch the frame.
2. **One row, one grid**: a row lays out in fixed columns (light, repository,
   counters, path, commit, owner, actions), aligned from row to row; the
   artefact lines of a worktree indent under it with their own grid.
3. **Order**: rows sort by repository, then the worst light first, then the
   path; a repository's rows stay together under one repository label
   instead of repeating it per row.
4. Follows the [design rules](../design-rules.md); long paths and commands use
   the one-line chip of 215.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📐 A · Layout"]
        A1["📏 Padding, row grid, grouped order"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Layout

- [x] At 1920, 1366 and 390 no row content lies closer than 12 px to its
      card's left or right inner edge (`style-ancestry.css` .card.repo.art-list,
      .art-line; runs after the install).
- [x] The columns of all rows of one list share their left edges (within
      1 px) (`style-ancestry.css` .art-line grid; runs after the install).
- [x] Artefact lines under a worktree indent by one step and align among
      themselves (`page-tree.js` worktreeLine, `style-ancestry.css` .art-sub,
      .art-sub .leaf; `tests/test_hub_art_lists.py` TestFlatLists; the
      measured alignment runs after the install).

### Order

- [x] Rows group under one label per repository; within it the worst light
      comes first, then the path (`artlists.js` ArtLists.grouped,
      `page-tree.js` flatCards).
- [x] No row repeats its repository name (`page-tree.js` branchLine,
      worktreeLine).

### Tests

- Unit:
  - [x] the sort order and the grouping, with a negative control
        (`tests/test_hub_art_lists.py` TestGrouped, TestFlatLists).
- Integration:
  - n/a: page only.
- E2E:
  - [x] Chromium at 1920, 1366 and 390: edge distance, column alignment and
        grouping of the Worktrees and Branches lists
        (`tests/e2e/test_artifacts_lists_e2e.py`; runs after the install).
