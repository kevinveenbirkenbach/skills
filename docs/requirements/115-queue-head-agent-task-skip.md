# 115 - Queue Head List with Agent, Task and Skip

## User Story

As the operator, I want the queue head popup of the Resources chart to show
who owns each waiting job, open its task and let me skip the queue, so that
I can act on a blocked queue from where I see it.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Agent per row**: every row of the queue head popup shows the owning
   agent's avatar and name; a click opens the agent menu of 053.
2. **Task per row**: the row names the job's task; a click opens its task
   popup.
3. **Skip queue**: a job that still waits offers `Skip queue`, which is the
   Start now override of 073 with the same passkey. Rejected: a skip
   without the passkey.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚦 A · Queue head list"]
        A1["🧑 Agent and task per row"] --> A2["⏭️ Skip queue through 073"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Rows

- [x] Every row shows the agent's avatar and name; a click opens the agent
      menu.
- [x] Every row names the task; a click opens the task popup.

### Skip

- [x] Only a job that still waits shows `Skip queue`; it runs the Start
      now override after the passkey, and a canceled passkey changes
      nothing.

### Tests

- Unit:
  - [x] Row content and the Skip queue condition (node).
- Integration:
  - n/a: the override endpoint of 073 stays as it is.
- E2E:
  - [ ] A Resources spec opens the queue head popup, opens the agent menu
        and the task popup, and sees Skip queue only on a waiting job.
