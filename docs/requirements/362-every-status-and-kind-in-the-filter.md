# 362 - Every Status and Kind in the Filter

## User Story

As the operator, I want the filter menu to offer every status, Running
included, and every kind of task and queue job, several at once, so that
every view, the queue clock included, shows exactly what I picked.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Grouped checkboxes** (card 22bc7707): Status becomes checkboxes in two
   groups, Tasks (Open, Open work, Waits on you, Ended) and Queue jobs
   (Running, Waiting, Held, Failed); nothing ticked means all. Rejected:
   one pick plus Running, the filter syntax.
2. **Every kind**: Kind lists every task kind and every queue job kind the
   hub's data holds, with its count (test, test/review, deploy, build,
   swarm and the rest), never a fixed list.
3. **Everywhere**: every view honours Status and Kind; the queue clock
   shows exactly the picked states and kinds, and its switches of 361 are
   the same setting.
4. **Live counts**: every entry shows its count.
5. **Pause menu as overlay** (card 22bc7707): the pause menu of Tasks ›
   Queue opens as an overlay anchored to its button and no longer pushes
   the Now and Controls toolbar aside.
6. **Files**: `page-tasks.js` (the status entries), the filter menu
   (`funnel.js`, `page-funnel.js`), the queue views and their
   stylesheets.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["☑️ Grouped statuses, every kind"] --> A2["🧭 Views honour the filter"]
        A2 --> A3["📌 Pause menu overlay"]
        A3 --> A4{"🧪 Unit, integration, E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Status and kind

- [x] Status shows the two groups as checkboxes; Queue jobs holds Running,
      Waiting, Held and Failed, each with its count.
- [x] Nothing ticked shows everything; ticking several shows their union.
- [x] Kind lists every kind present in the hub's data with its count,
      test/review included.

### Views

- [x] Ticking only Running makes the queue clock show only running jobs
      and the list and board show only running items.
- [x] The queue clock's switches and the filter's queue statuses change
      together.

### Pause menu

- [x] Opening the pause menu leaves the Now and Controls toolbar where it
      was (same bounding box before and after).

### Tests

- Unit:
  - [x] The predicates of the new queue states; the kind list built from
        fixture data.
- Integration:
  - [x] The counts the page shows equal the hub's task and queue state
        (`tests/e2e/test_status_kind_filter_e2e.py`).
- E2E:
  - [x] Tick Running only: the clock shows running jobs only; the pause
        menu opens without moving the toolbar.
