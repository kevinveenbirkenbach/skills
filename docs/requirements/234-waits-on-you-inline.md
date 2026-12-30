# 234 - Waits on You Inline

Source: operator 2026-12-04 ~20:10, screenshot of the Tasks list: every view
shows a separate "WAITS ON OPERATOR" block under the tasks with whole long
commands.

## User Story

As the operator, I want what waits on me to stand among the tasks with a
waving hand and in its own Kanban column, so that I see it at once without a
second list under every view.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Inline with a waving 🙋** (card 5655b840): no separate block in any
   view (list, table, cards, timeline, graph, 3D); each item is a row among
   the tasks with an orange "Waits on you" pill and a thin orange left edge.
   The hand waves: two icons alternate (✋ and 👋, about once a second) so
   it is recognised at a glance; with reduced motion the hand stands still.
   The command shows on one line through the chip of 215, whole on click.
   A filter chip `waits:operator` shows only these. Rejected: pinned on
   top, only a header counter.
2. **Kanban column first** (card dac9ec43): "🙋 Waits on you" is the first
   column on the left, before Open, Running, Blocked and Done. Rejected:
   between Running and Done, last. **Replaced by
   [480](480-the-board-steers-all-work.md) in one point:** the columns after
   it come from the shown cards; Laptop, Remote and Done always stand.
3. **At its task** (card c135b41e): an item with a task hangs under that
   task as a sub-item (opened on click), and the task carries a waving
   🙋 badge with the count; in Kanban the task stands in the 🙋 column while
   something of it waits. An item without a task is its own entry with the
   marker. Rejected: always own entries, a catch-all "Operator" task.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🙋 A · Inline"]
        A1["🧹 Block removed from every view"] --> A2["🙋 Rows and task badges with the waving hand"]
        A2 --> A3["🗂️ Kanban column first"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] No Tasks view renders a "Waits on Operator" block (`page-tasks.js`
      drawTasks; `tests/test_hub_waits_inline.py` TestNoBlock).
- [x] An operator row with a task shows under that task, and the task
      carries a 🙋 badge with the count; a row without a task is its own
      entry with the 🙋 pill and orange edge (`waits.js` taskOf, arrange;
      `page-waits.js` waitsEntry, waitsUnder; `style-tasks.css` li.waits-row;
      the edge is proven only by the E2E).
- [x] The hand alternates ✋ and 👋; with `prefers-reduced-motion` it does
      not change (`waits.js` hand, `page-waits.js` waveHands,
      `page-timers.js`; `tests/test_hub_waits_inline.py` TestPage).
- [x] Each row's command is one line, whole on click (`page-waits.js`
      waitsWhat through the chip of 215; proven only by the E2E).
- [x] `waits:operator` filters to the waiting rows and their tasks
      (`taskquery.js` waits, `page-tasks-filter.js` taskQueryContext and the
      Waits on you category; `tests/test_hub_waits_inline.py` TestFilter).
- [x] The Kanban board's first column is "🙋 Waits on you" and holds every
      task with a waiting row and every task-less row (`kanban.js` WAITS,
      flowColumn, flowBoard; `page-kanban.js` kanbanBoard, waitsCard;
      `tests/test_hub_waits_inline.py` TestBoard).

### Tests

- Unit:
  - [x] grouping rows under tasks, task-less rows standalone, the column
        assignment, the filter; negative control (the old block render is
        found) (`tests/test_hub_waits_inline.py`).
- Integration:
  - n/a: the rows already reach the page.
- E2E:
  - [x] Chromium at 1366 and 390: list, table and Kanban show the rows
        inline and in the first column, no block, the hand waves
        (`tests/e2e/test_waits_inline_e2e.py`; runs after the install).
