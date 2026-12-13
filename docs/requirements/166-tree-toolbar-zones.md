# 166 - Tree Toolbar Zones

## User Story

As the operator, I want the Artifacts toolbar split into three clear zones
with equal-height controls, so that I read the tree's state at a glance and
find refresh, delete and the key without searching.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Three zones**: left the view switch (and the repository picker or the
   3D tools), middle the filter, right one summary chip and a "…" menu.
   Rejected: the row of chips and buttons of requirement 045.
2. **Summary chip**: "97 repos · 15:28"; a click opens the counts with
   their meaning, read from `deleteAll()`: deletable now, waiting for the
   GitHub token, held by a worktree, kept by the `--local` dry run, and why
   delete is blocked.
3. **"…" menu**: Refresh; Delete and keys with Delete all merged, its
   blocked state and reason, and Store token.
4. **32 px**: every control of the head is 32 px high; below 640 px the
   filter takes its own row.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧰 A · Toolbar"]
        A1["🧱 Zones, chip, menu"] --> A2{"🧪 E2E green at three widths?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Toolbar

- [x] `.art-head` holds `.art-left`, `.art-middle`, `.art-right` in order.
- [x] The chip reads `<n> repos · HH:MM`; its box lists the four labelled
      counts.
- [x] The "…" menu holds Refresh and Delete and keys.

### Tests

- Unit:
  - n/a: page code; the page and motion checks parse it.
- Integration:
  - n/a: the tree route is unchanged.
- E2E:
  - [x] `test_artifacts_head_e2e.py`: zones, one height of 32 px, counts,
        menu sections, one line from 1024 px, at three widths.
