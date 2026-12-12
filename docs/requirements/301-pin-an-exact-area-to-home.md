# 301 - Pin an Exact Area to Home

## User Story

As the operator, I want to pin exactly the part of a page I point at to
Home, choosing it from a list of the nested areas under my pointer while
each one lights up, so that Home shows what I need and nothing around it.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Highlight + nested area list**: right-click lists the pinnable areas
   under the pointer, innermost first. Hovering an entry outlines exactly
   that area on the page. Choosing it pins it; the Home widget renders
   only that area.
   - Rejected: a separate pick mode; pinning only whole pages.
2. **Relation**: refines requirement 054 (pin only by menu); the queue
   widget's content rule is requirement 299.
3. **Files**: `orchestrator/templates/page-home.js` (pins),
   `page-dom.js`, `page-boot.js` (context menu), `panels.js`,
   `style-home.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎯 A · Area menu"]
        A1["🏷️ Mark pinnable areas with an id and a name"] --> A2["🖱️ Right-click lists areas under the pointer, innermost first"]
        A2 --> A3["🔲 Hovering an entry outlines that area"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🏠 B · Home widget"]
        B1["📌 Pin stores the area id"] --> B2["🖼️ Widget renders only that area"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (pin flow screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Menu

- [x] Right-clicking inside three nested pinnable areas lists all three,
      innermost first, each by name.
- [x] Hovering an entry draws an outline whose rectangle equals that
      area's bounding rectangle (±1 px); leaving the entry removes it.
- [x] Right-clicking where no pinnable area is offers no pin entry.

### Widget

- [x] Pinning the innermost area adds a Home widget whose content is that
      area only: no sibling or parent content renders in it.
- [x] The pin survives a reload.

### Tests

- Unit (`tests/test_hub_pin_areas.py`):
  - [x] area lookup from a point over a nested fixture, innermost first;
  - [x] negative control: an element without a pinnable mark is never
        listed.
- Integration:
  - [ ] the existing Home pin store (`homePins()`, `Panels` in
        `panels.js`) round-trips an area pin next to today's panel and
        metric pins.
- E2E:
  - [x] Chromium (`tests/e2e/test_pin_by_menu_e2e.py`): right-click a
        nested area on the Queue page, hover each entry and compare the
        outline, pin the innermost, open Home, assert only that area
        renders, reload, assert it stays.
