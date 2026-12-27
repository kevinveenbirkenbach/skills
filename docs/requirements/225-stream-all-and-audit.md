# 225 - Stream: All and Audit

## User Story

As the operator, I want Audit as one of the Stream views and a default view
that shows everything unfiltered, so that every stream lives in one place.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Audit moves into Stream**: the separate Audit button leaves the main
   navigation; Audit becomes a Stream view button next to For You, Radio,
   Work and Transcripts.
2. **All**: a new Stream view showing every row unfiltered; it is the
   default when Stream opens.
3. The Stream view buttons sit in the bottom bar's left part (219).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🌊 A · Stream views"]
        A1["🗂️ All (default) and Audit as views"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] The main navigation has no Audit button; `#stream/audit` still opens
      the Audit view (`nav.js` SUBS keeps only Controls, PANES routes
      `audit` under Stream; the palette and the right-click menu list
      "Stream: Audit" after the categories, `page-palette.js` paletteItems;
      `tests/test_hub_stream_views.py`, `tests/test_hub_context_menu.py`).
- [x] Stream shows the views All, For You, Radio, Work, Transcripts, Audit;
      All is preselected on first open (`page-filters.js` streamViewChips,
      drawn by drawFilters on Stream and by `page-audit.js` auditScreen in
      the bottom bar with Audit pressed; `page-state.js` STREAM_START, the
      first view of `events.py` VIEWS; `tests/test_hub_stream_views.py`).
- [x] All lists every stream row without a filter (`events.py` VIEWS
      `all`: every kind, no waiting filter;
      `tests/test_hub_stream_views.py`, `tests/test_hub_surface.py`).

### Tests

- Unit:
  - [x] the view list and the default, with a negative control: a view list
        without All first opens elsewhere, and For you drops rows All keeps
        (`tests/test_hub_stream_views.py`).
- Integration:
  - n/a: the rows already reach the page.
- E2E:
  - [x] Chromium: Stream opens on All; Audit view lists audit rows; no Audit
        button in the navigation (`tests/e2e/test_stream_views_e2e.py`,
        runs after the install).
