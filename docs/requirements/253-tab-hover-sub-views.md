# 253 - Tabs Show Their Sub-Views on Hover

## User Story

As the operator, I want each top tab to show its sub-views as icons when I
hover over it and to open one with a click, so that I reach any view in one
move and the dock below stays free for the filter.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator message 2026-12-06 ~19:20. Sub-views live in three
   places today: `Nav.VIEWS` and `Nav.TASK_VIEWS` with `ICONS` (Agents,
   Tasks, Artifacts), the server's stream views with `VIEW_ICONS` (Stream)
   and `CONTROL_TABS` (Controls); each page draws its own switcher into
   the dock's bottom left.
2. **One registry of sub-views**: every tab's sub-views (id, label, icon,
   route) come from one list in `nav.js`, used by the flyout, the palette
   and the shortcuts. Stream: All, For you, Radio, Work, Transcripts,
   Audit; Controls: Overview, Tools, Rules, Schedules, Queue, Models,
   Diffs; Agents: Orbit, Chord, Swimlane, Tree, 3D, Hierarchy; Tasks:
   Match, List, Board, RASCI, Gantt, Burn, Graph, Repos, 3D, Queue;
   Artifacts and Data by their views. Match leads the row since the
   operator's word of 2026-12-29: the cards are always one click away.
3. **Only in the nav; long-press on touch** (card 2317da9f855365dc):
   hovering or focusing a tab opens a flyout under it with one icon button
   per sub-view; a click opens that sub-view; the icon's tooltip names it.
   The dock's sub-view switchers go. On touch a tap opens the tab and a
   long-press opens its flyout. Rejected: keeping the dock switcher too, a
   permanent second row under the active tab.
4. **Icons first** (operator message): navigation is by icon; the text is
   the tooltip.
5. **Out of scope**: key remapping of the entries (requirement 254).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + decision card"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Registry and flyout"]
        A1["📚 One sub-view registry in nav.js"] --> A2["🪂 Flyout on hover and focus"]
        A2 --> A3["👆 Long-press on touch"]
        A3 --> A4["🧹 Dock switchers removed"]
        A4 --> A5{"🧪 Unit + E2E green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Registry

- [x] `Nav.subViews(tab)` returns id, label, icon and route for every tab
      with sub-views; the palette and the flyout read only it.

### Flyout

- [x] Hovering or focusing a tab with sub-views opens its flyout within
      200 ms; it closes when the pointer and focus leave both.
- [x] Each flyout button is an icon with `aria-label` and tooltip; a click
      opens its route.
- [x] A long-press on a tab (touch) opens its flyout; a tap opens the tab.
- [x] No sub-view switcher remains in `#page-tools`; the Match button of the
      task bars (165) stays.

### Tests

- Unit:
  - [x] the registry lists the decided sub-views per tab; negative
        control: a missing icon fails the registry check.
- Integration:
  - n/a: no API change.
- E2E:
  - [x] Chromium at 1366 px (hover) and 390 px (long-press): open a
        sub-view of Stream, Controls, Agents and Tasks from the flyout;
        screenshots of each flyout.
