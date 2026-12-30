# 249 - Queue Cards: Start Asked and Why Here

## User Story

As the operator, I want Start now to show at once that I pressed it, and
the card's sheet to explain why the job stands where it stands, with each
reason one click away from the setting that changes it, so that I never
press twice and can move a job by fixing its cause.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 ~19:20. Start now stays
   green for 2 to 22 seconds after the click because the hub caches the
   queue list for 20 seconds; the queue's `trace` (why a job stands where
   it does) reaches the hub but only the Kanban "Why here" shows it.
2. **Start asked at once, refresh, timeout** (card b781832f08079bc2):
   right after the passkey the button reads `Start asked…` with a spinner,
   disabled and outlined; the hub refreshes its queue list at once after
   its own change; when no override shows within 60 seconds, the button
   returns and a toast names the cause. Rejected: the pressed look only.
3. **Plain steps, jobs ahead, and every step editable** (card
   26cadf5d70f6dca8, operator addition): the sheet lists the sort keys as
   numbered plain sentences (hotfix, task rank minus hours waited, agent
   order, arrival, a move pin, the worktree line), then each job ahead with
   its deciding key, then what the job waits for now. A click on a step
   opens the control that changes it, signed as today:
   - agent order: the rank field of the Agent Priority list (requirement
     251) for that agent;
   - task rank: the task's priority pin (`rasci.py set <task> --prio`);
   - move pin or arrival: the drag order of requirement 240 (`queue.py
     move`);
   - worktree line: the job it waits behind.
   The hotfix step only links the task; whether a task is a hotfix stays
   the agent's call. Rejected: sort keys only, one sentence.
4. **Out of scope**: the card's rows and time bar (requirement 248).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + two decision cards"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚡ A · Start asked"]
        A1["⏳ Pending state after the passkey"] --> A2["🔄 Hub refreshes the queue after its own change"]
        A2 --> A3["⏰ 60 s timeout with a toast"]
        A3 --> A4{"🧪 Unit + integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["❓ B · Why here"]
        B1["📝 Steps, jobs ahead, waiting for"] --> B2["🖱️ Each step opens its control"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Start asked

- [x] Within 200 ms after the passkey the button reads `Start asked…`, is
      disabled and shows a spinner.
- [x] After the hub accepts the override the next `/api/state` carries
      the job's `override` without waiting for the 20-second cache.
- [x] With no override after 60 seconds the button is enabled again and a
      toast names the cause.

### Why here

- [x] A waiting job's sheet lists its sort keys as numbered sentences, the
      jobs ahead with their deciding key, and its current reason.
- [ ] ~~A click on the agent order step opens that agent's rank field.~~
      superseded by 305 decision 6 (no rank numbers: the click marks the
      agent's row in the Agent priority list)
- [x] A click on the task rank step opens the task's priority pin; on a move
      or arrival step the drag order; each change is one passkey signature.
- [x] The hotfix step links the task and offers no switch.

### Tests

- Unit:
  - [x] steps and jobs ahead rendered from a fixed `trace`; negative
        control: without the trace the sheet shows no steps.
- Integration:
  - [x] after `POST /api/queue` with an override the hub's queue cache is
        refreshed for the next state.
- E2E:
  - [x] Chromium at 1366 and 390 px: Start now turns `Start asked…` at
        once; a sheet shows the steps; screenshots.
  - [ ] ~~Clicking the agent step opens the rank field.~~ superseded by 305
        decision 6 (the test finds the agent's row marked in the list)
