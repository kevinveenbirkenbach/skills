# 194 - Branch Delete Sheet: Traffic Lights

## User Story

As the operator, I want the "Delete merged branches" sheet to show each
branch as one compact row with traffic lights for its worktree, merge,
remote and upstream state, so that I see at a glance whether deleting it
loses any change.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Layout**: one table row per branch, grouped by repository, worst row
   first; a summary bar on top counts green, yellow and red rows. The
   dry-run plan moves from an unwrapped `<pre>` (which overflowed the sheet)
   into the row's tooltip. Rejected: green rows folded (hides what is
   deleted), one light per row (needs a click per row).
2. **Four lights**, each with a tooltip on the light and on its column head
   that says what its colour means:
   - 🌳 **Tree**: green clean, yellow only untracked files, red staged or
     changed files, grey no worktree.
   - 🔀 **Merge**: green ancestor of the default branch, yellow merged by
     pull request, squash or patch, red not merged.
   - ☁️ **Remote**: green on its upstream with 0 commits ahead, yellow
     commits not pushed, red only local and unmerged, grey upstream gone
     after the merge.
   - 🏛️ **Upstream**: green the tip is in `upstream/<default>`, yellow only
     in `origin/<default>`, red in neither, grey unknown (no `upstream`
     remote, or pkgmgr does not report it yet).
3. **Red rows**: shown with their reason, never handed to the host; Delete
   counts only the other rows. Rejected: unchecked checkbox (one misclick
   loses work).
4. **Upstream source**: pkgmgr's branch tree reports per branch whether its
   tip is an ancestor of `upstream/<default>` (SPOT of branch state); until
   it does, the hub shows the light grey.

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Hub"]
        A1["🚦 lights() per branch"] --> A2["📋 table rows + tooltips"]
        A2 --> A3["⛔ red rows not deletable"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📦 B · pkgmgr"]
        B1["🏛️ upstream ancestry field in branch tree"] --> B2{"🧪 pkgmgr tests green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshot?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Sheet

- [x] No row is wider than the sheet at 1280 px; branch names ellipsize with the full name in the tooltip (`style-ancestry.css` `.dry-branch`, `tests/e2e/test_delete_sheet_e2e.py`; operator screenshot open).
- [x] Each light and each column head has a tooltip naming the colour's meaning (`branchlights.js` COLUMNS, `page-cleanup.js` lightCell).
- [x] Rows sort red, yellow, green; the summary bar counts each.
- [x] A row with any red light has no Delete share and is never in the signed items (`dryRow().deletable`).

### pkgmgr

- [ ] `pkgmgr branch tree --json` reports the upstream ancestry of every branch tip; a repository without an `upstream` remote reports none.

### Tests

- [x] Unit: the light of every state of each column and the worst tone (`test_hub_branch_lights.py`).
- [ ] Integration: a tree fixture with one row per colour renders the sheet with the matching lights and signs only the deletable rows.
- [ ] E2E: the sheet with 20 branches fits the viewport and a red row's Delete is impossible.
