# 156 - One Filter Menu Across All Views

## User Story

As the operator, I want one calm filter menu at the same spot in every task
view, with one shared filter and a section for the view at hand, so that
filtering feels the same in Match, List, Kanban, Gantt and every other view.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Same spot everywhere**: one filter button at the top right of the
   view's own bar: in Match next to "Next card", in Tasks at the right of
   the toolbar, and at the same spot in List, Kanban, Gantt, Timeline and
   every other task view, with the same design.
2. **Two-pane panel**: a fixed-size panel lists the categories on the left
   (Status, Source, Agents, Kind, Repository, Bookmarks, then "This view")
   and the picked category's options on the right; switching changes only
   the right pane, without flyout or motion. Agents and Repository get a
   search field. At 390 px the panel is a full-screen sheet. Rejected:
   inline chip groups, too long; an accordion, it moves.
3. **One shared filter**: the general filter is one server-synced state for
   every view; only the "This view" section is stored per view. Rejected:
   a filter per view.
4. **View sections**: Match: kinds, states, show hidden cards; Kanban:
   columns, lanes, board ticks, show members; Gantt and Timeline: range and
   grouping; List: sort and columns.
5. **Built on req 142**: the panel is the funnel component of req 142,
   restyled; it replaces every old flyout submenu and keeps 142's active
   count and its warning on hidden waiting cards.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔽 A · Panel"]
        A1["🧩 Two-pane panel on the 142 funnel"] --> A2["🔁 Shared filter, view sections, same spot in every bar"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Menu

- [x] The filter button sits at the top right of the view's bar in Match,
      List, Kanban, Gantt and Timeline (`page-tasks-filter.js` filterButton).
- [x] Switching a category changes only the right pane; the panel keeps its
      size and plays no animation (`style-funnel.css` .funnel-panes).
- [x] No flyout submenu of the old filter menu remains in the templates.
- [x] At 1920, 1366 and 390 the panel does not overflow; at 390 it is a
      full-screen sheet (`style-funnel.css` media rule).

### Filter

- [x] "Agent: Store" set in Match stays active in Kanban and Gantt.
- [x] The "This view" section shows the sections of decision 4 for each
      view, and its state is kept per view (`funnel.js` categoriesOf).

### Tests

- Unit:
  - [x] Shared state, per-view sections, category switch, negative control
        with a per-view general filter.
- Integration:
  - [x] The view store keeps the shared filter across a reload.
- E2E:
  - [x] The panel in every view at 1920, 1366 and 390, the shared filter
        across a view switch (`test_filter_panel_e2e.py`, runs after the
        install).
