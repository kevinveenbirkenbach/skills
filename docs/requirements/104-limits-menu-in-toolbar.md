# 104 - Limits Menu in the Resources Toolbar

## User Story

As the operator, I want the limit controls in one simple menu at the top
right of Resources, also on a right click on the chart, with every metric
explained on hover, so that the chart keeps its space and I find and
understand the limits in one place.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Toolbar place**: the `Limits ▾` menu moves from above the Hardware
   chart into the Resources toolbar at the top right, beside Panels and
   View.
2. **One simple menu**: sections in this order: Metric (CPU, RAM, Swap,
   Disk, PSI as a radio list), Lines (lower, upper, STOP, MAYDAY and target
   checkboxes), Profile (Calm, Balanced, Max), Matrix…. The metric tabs
   above the chart go. Rejected: moving only the button and keeping the
   tabs.
3. **Right click**: a right click on the Hardware chart opens the same
   menu at the pointer through the hub's context menu of 097; today it
   opens the Matrix, which stays one entry of the menu. Rejected: inline
   editing of a line in the right-click menu.
4. **Staged lines stay**: the bar of staged lines (Save, Discard) stays
   above the chart.
5. **Meaning on hover**: every metric name (CPU, RAM, Swap, Disk, PSI)
   shows what it measures as its tooltip wherever it appears: in the menu,
   in the Matrix row heads and in the chart's series chips; the level
   names keep their tooltips.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎚️ A · Limits menu"]
        A1["🧭 Menu in the toolbar with four sections"] --> A2["🖱️ Right click opens it at the pointer"]
        A2 --> A3["💡 Metric meanings on hover"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Menu

- [ ] ~~The Resources toolbar holds `.res-limits-menu` after the View menu;
      no `.limit-metrics` row remains above the Hardware chart.~~ superseded
      by 313 decision 4 (the menu goes, the limits stand in Controls › Rules)
- [ ] ~~The menu shows the sections Metric, Lines, Profile and Matrix… in
      this order; picking a metric redraws the chart's limit lines.~~
      superseded by 313 decision 4 (lines, profiles and matrix form the leaf
      Limits)
- [ ] ~~A right click on the Hardware chart opens the same menu at the
      pointer; Escape and a click outside close it; the arrow keys move
      between its entries and Enter picks one.~~ superseded by 313 decision 4
      (the right-click menu offers no Limits section)
- [x] The staged-lines bar still shows above the chart after a dragged
      line.

### Meanings

- [x] CPU, RAM, Swap, Disk and PSI carry a tooltip naming what they
      measure in the Matrix row heads and the series chips.
- [ ] ~~The entries of the menu carry it too.~~ superseded by 313 decision 4
      (the menu goes)

### Tests

- Unit:
  - [x] Every metric of `Limits.METRICS` has a meaning (node).
- Integration:
  - n/a: no server change.
- E2E:
  - [ ] ~~`tests/e2e/test_resource_limits_e2e.py`: the toolbar menu, the
        right-click menu at the pointer, the metric switch and the
        tooltips.~~ superseded by 313 decision 4 (the same file tests the
        leaf Limits)
