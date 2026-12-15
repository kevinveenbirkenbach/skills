# 293 - Leaf Pages Without Scrolling

## User Story

As the operator, I want every section of the hub to be its own leaf page
that fits the window, so that I never scroll to find something and the hub
only renders what I look at.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **One leaf page per section**: every section is a leaf of the
   navigation tree (requirement 292) and fits the viewport; the page
   itself never scrolls.
   - Rejected: sections with an inner scroll area; an accordion.
2. **Paging**: a list longer than its leaf pages with ◀ 1/3 ▶ instead of
   scrolling; the page size follows the available height.
3. **Rules and Controls** split into leaves, one per section of today's
   long pages (extends requirement 189).
4. **Lazy**: a sub-view renders only when its leaf opens.
5. **Files**: `orchestrator/templates/page-rules.js`,
   `controlsoverview.js`, `page-frame.js`, `panels.js`, `view-store.js`,
   `style-frame.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📄 A · Leaves"]
        A1["✂️ Split Rules and Controls into leaves"] --> A2["📏 Leaf frame fixed to the viewport"]
        A2 --> A3["◀▶ Pager for long lists, size from height"]
        A3 --> A4["💤 Lazy render on open"]
        A4 --> A5{"🧪 Unit + E2E green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback (leaf screenshots at 1080p and laptop size)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### No scrolling

- [x] On every leaf at 1920×1080 and 1366×768, the document and the leaf
      frame have `scrollHeight <= clientHeight`.
- [x] No leaf contains an element with `overflow: auto|scroll` that
      actually overflows, except code and diff boxes.

### Paging

- [x] A list with more items than fit shows ◀ n/m ▶; ▶ shows the next
      page, ◀ on page 1 is disabled.
- [x] Shrinking the window raises the page count without a scrollbar
      appearing.

### Split

- [x] Rules and Controls offer one leaf per section of their former long
      page; each leaf has its own route.

### Lazy

- [x] Before a leaf opens, its sub-view has no DOM nodes and makes no
      requests of its own.

### Tests

- Unit:
  - [x] page size from height for 3 heights; pager bounds;
  - [x] negative control: a list fixture taller than the leaf without the
        pager fails the overflow check.
- Integration:
  - [x] hub request log: opening Home issues no request of an unopened
        Rules leaf.
- E2E:
  - [x] Chromium at 1920×1080 and 1366×768: visit every leaf, assert no
        overflow; page a long list; assert the lazy mount.
