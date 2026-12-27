# 335 - Queue Priority Ladder

## User Story

As the operator, I want one place in Rules › Queue that shows every step deciding which queued job starts next, in the order the steps take effect, and lets me reorder and switch the soft steps, so that I can see and steer why a job waits where it waits.

## Decisions (operator-confirmed 2026-12-11; do not re-litigate)

1. **Reorderable ladder, guards locked** (card 693e8eae): Rules › Queue
   shows a vertical ladder of every step with a one-line meaning. Steps:
   1. 🔒 Safety guards: live load guard, memory stage, disk floor, radio
      silence, temperature cap.
   2. 🔒 Start now: the operator's override.
   3. 🔒 Barrier: nothing behind it starts first.
   4. ⠿ Jump: pinned ahead of every waiting job.
   5. ⠿ Move: pinned right before another job.
   6. ⠿ Hotfix: 🚑 jobs first.
   7. ⠿ Profile: jobs whose profile `leads` (requirement 285).
   8. ⠿ Operator rank: the manual order.
   9. ⠿ Agent order: the agents' order (requirement 251).
   10. ⠿ Order rule: FIFO, LIFO, shortest, fair, WSJF, smallest RAM
       (requirement 334).
   11. 🔒 Line: FIFO within one worktree and task.
   12. 🔒 Backfill and drain: free room is filled, a blocked head drains.
   Steps 4 to 10 can be dragged into another order and switched off;
   steps 1 to 3, 11 and 12 are locked, because safety, the operator's
   direct orders and the line's order must never be overruled.
2. **One stored order**: `priority_ladder` in the queue config lists the
   soft steps in order with an `on` flag; missing means today's order
   (4 to 10 as listed, all on). `ordered()` and `grant_order()` follow it.
3. **"Why?" picker**: picking a waiting job highlights the step that put
   it where it stands and shows its trace line (`queue.py list --trace`).
4. **Layout** (card c58b3c0f): the ladder sits below the profile cards of
   requirement 285 decision 11; dragging changes a preview order of the
   live waiting jobs; one passkey save writes it. A "Reset" restores
   today's order.
5. **Build** (cards da4296d6, b329848b): queue lane a253cea6 builds it
   after requirement 334, serially on the hub line.
6. Rejected: a read-only ladder (transparency without steering); ladder
   presets (a fixed set of orders the operator would outgrow); unlocking
   the safety guards (a reorder could start a job past the memory stage).
7. **Ladder on its own Controls page** (decision 26110afb, operator pick
   "Page the sections" 2026-12-11; amends the placement of decision 4):
   the ladder with its preview, Why? picker, Reset and Save is the
   "Priority ladder" page of Tasks › Queue › Controls, right after the
   Profiles page, reached by its named pager dot (334 decision 14).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the brainstorm picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚙️ A · Ladder in queue.py"]
        A1["🧾 priority_ladder schema + default"] --> A2["🪜 ordered() follows the ladder, off steps skipped"]
        A2 --> A3["🔎 Trace names the deciding step"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Rules › Queue ladder"]
        B1["🪜 Ladder with locks, drag handles, switches"] --> B2["🔎 Why? picker"]
        B2 --> B3["🔑 One passkey save, Reset"]
        B3 --> B4{"🧪 E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Queue

- [x] Without `priority_ladder` the grant order of every existing
      `tests/test_queue*.py` case is unchanged.
- [x] With Agent order moved above Hotfix, a non-hotfix job of a higher
      ranked agent is granted before a hotfix job of a lower ranked agent.
- [x] With Hotfix switched off, a hotfix job waits in its order-rule
      place.
- [x] A `priority_ladder` that names a locked step, repeats a step or
      names an unknown one is refused by `queue.py config set` with exit 2.
- [x] `queue.py list --trace` names the deciding ladder step per waiting
      job.

### Rules › Queue

- [x] The ladder shows 12 steps with their one-line meaning; steps 1 to 3,
      11 and 12 carry a lock and no drag handle or switch.
- [x] Dragging a soft step reorders the preview of the waiting jobs before
      the save; one passkey save writes `priority_ladder`; Reset restores
      the default.
- [x] Picking a job in "Why?" highlights its deciding step (the rung gets
      `.why` and `aria-current="step"`, styled in `style-firewall.css`;
      `tests/test_hub_queue_strategy.py::TestWhyPicker`).
- [ ] Decision 7 (26110afb): the ladder fills its own page of Tasks ›
      Queue › Controls with no inner scroll; the Profiles page comes
      before it.

### Tests

- Unit: ladder default, validation, `ordered()` under a reordered and a
  switched-off ladder.
- Integration: `queue.py config set priority_ladder` round trip and the
  trace line.
- E2E: Chromium drags Agent order above Hotfix, signs, and the queue tab
  shows the new order; Reset restores it.
