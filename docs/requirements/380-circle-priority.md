# 380 - Circle Priority

## User Story

As the operator, I want gates to win across every circle and, below them,
circles to rank before the agents inside them, with one documented chain
the hub shows for every place, so that I steer whole circles first and
still order the agents within each.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **One chain** (card 84ecc965): what runs next is decided by these
   layers, in this order, and by nothing else:
   1. absolute gates (absolute overrides and absolute priority rules),
      across every circle;
   2. flexible overrides, then jump, then hotfix;
   3. circle rank, set by the operator;
   4. agent rank inside the circle;
   5. task prio, then WSJF;
   6. FIFO.
   Rejected: weighted circle shares (no strict order); circles that only
   group (no circle rank).
2. **The task names its circle** (card 85a2be9a): every register task
   carries the circle it is done for, default the agent's first circle;
   its queue jobs rank by that circle. Rejected: the agent's highest circle;
   one home circle per agent.
3. **Strict order with a starvation alarm** (card a396c026): waiting moves
   nothing; a job waiting longer than a limit (default 60 minutes,
   configurable) raises a warning to the operator in the hub with a
   one-click Jump. Rejected: aging inside the circle; strict order without
   an alarm.
4. **Builds on 373**: circles and their members come from requirement 373;
   this requirement adds the circle rank, the task's circle and the chain.
5. **One place shows why**: every queue entry and register task shows the
   layer that placed it (for example `circle B rank 2, agent rank 1`).

## Proposed, not confirmed yet

- **6. Where the order lives.** The operator signs
   `circles.py order <id>...` on Controls › Circles; it lies beside the
   circles in the durable council root. A task names its circle with
   `rasci.py set <task> --circle <id>`. Without an order nothing changes.
   An agent may name any circle that exists, as it may set a pin: the place
   of a task names the circle it ranks by, so the operator sees it.
- **7. Which jobs raise the warning.** A job the queue
   ranks. One the operator set aside, one that waits for another task and
   one that a jump pins raise none. All late jobs share one warning.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes, after 373" --> A1
    subgraph A["🔗 A · Chain"]
        A1["🎯 Circle rank and task circle"] --> A2["📐 One ranking function for queue and register"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🚨 B · Alarm and reasons"]
        B1["⏰ Starvation alarm with Jump"] --> B2["🔎 Reason of each place"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Chain

- [ ] One function ranks both the queue's waiting line and the register;
      `queue.py` and `rasci.py` call it, and no other ordering code is left.
      Open: `skills/kvb-org-rasci/scripts/core/ranking.py` ranks for
      `rasci.py`, `queue.py` and the list of tasks the hub serves
      (`tests/test_circle_rank.py`, `tests/test_hub_circle_rank.py`), but the
      board still sorts the cards within a lane by pin and WSJF alone
      (`ranked()` in `orchestrator/templates/kanban.js`), without the circle.
- [x] An absolute override of a circle C job runs before any job of a
      higher-ranked circle.
      Evidence:
      `test_an_absolute_priority_of_a_lower_circle_goes_before_a_higher_one`.
- [x] Without overrides, a job of circle A (rank 1) runs before a job of
      circle B (rank 2) even when B's agent has the higher agent rank.
      Evidence:
      `test_a_circle_ranked_first_goes_first_even_when_the_other_ones_agent_ranks_higher`.
- [x] Inside one circle, agent rank decides, then task prio, then WSJF, then
      FIFO.
      Evidence: `test_each_layer_outranks_every_layer_below_it` and
      `test_tasks_that_differ_by_their_name_alone_share_a_rank_so_arrival_decides`.
- [x] A task without a circle ranks by its agent's first circle.
      Evidence:
      `test_a_task_belongs_to_the_circle_it_names_else_to_the_first_one_of_its_agent`.

### Alarm

- [x] A job waiting past the limit raises one hub warning naming the job,
      its wait and its blocker, with a Jump action.
      Evidence: `tests/e2e/test_circle_rank_e2e.py`, by mouse and by
      keyboard at 390 and 1920 px; the limit is `policy.warn_minutes`,
      60 by default.
- [x] Jump from that warning moves the job to the front; waiting alone
      never moves a job.
      Evidence:
      `test_jump_moves_a_late_job_to_the_front_and_waiting_alone_does_not`,
      and the browser test signs `queue.py jump` from the warning.

### Reasons

- [x] Every queue entry and register task shows the layer that placed it.
      Evidence: `test_every_task_names_the_layer_that_placed_it`; the sheets
      of a job and of a task show it in the browser test, `rasci.py
      get` on its line place. While nothing can be ranked, the page says why
      above the tasks:
      `test_a_missing_skill_or_a_broken_order_places_no_task_and_the_page_hears_why`.

### Tests

- Unit: the chain over every pair of layers; the default circle; the
  alarm threshold.
- Integration: queue.py and rasci.py return the same order for the same
  inputs through the shared function.
- E2E: the reason text and the starvation warning with Jump; Chromium and
  Firefox.
