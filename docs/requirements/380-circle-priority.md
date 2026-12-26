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
- [ ] An absolute override of a circle C job runs before any job of a
      higher-ranked circle.
- [ ] Without overrides, a job of circle A (rank 1) runs before a job of
      circle B (rank 2) even when B's agent has the higher agent rank.
- [ ] Inside one circle, agent rank decides, then task prio, then WSJF, then
      FIFO.
- [ ] A task without a circle ranks by its agent's first circle.

### Alarm

- [ ] A job waiting past the limit raises one hub warning naming the job,
      its wait and its blocker, with a Jump action.
- [ ] Jump from that warning moves the job to the front; waiting alone
      never moves a job.

### Reasons

- [ ] Every queue entry and register task shows the layer that placed it.

### Tests

- Unit: the chain over every pair of layers; the default circle; the
  alarm threshold.
- Integration: queue.py and rasci.py return the same order for the same
  inputs through the shared function.
- E2E: the reason text and the starvation warning with Jump; Chromium and
  Firefox.
