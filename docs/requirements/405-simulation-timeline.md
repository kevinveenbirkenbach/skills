# 405 - Simulation Timeline

## User Story

As the operator, I want one timeline under my galaxy: dragging it left replays what happened in the last hours and days (who worked where, what the queue did, when CI turned red, how RAM ran), and dragging it right of now lets me plan in a copy of the world (assign tasks, reorder the queue, start deploys) and see the estimated queue times, RAM peak, credits and conflicts before one "Apply" turns the plan into Match cards, so that I understand a bad night afterwards and try a busy day before I spend it.

The world is 394. Replay draws the same views as the live world (395 to 398, 402, 406). The plan's numbers come from the estimator of 404; "Apply" produces the cards of 399.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Replay first, then what-if**: replay is built and accepted before the what-if mode starts. Rejected: what-if first, because its estimates can only be trusted once they have been checked against the replayed past.
2. **One timeline**: a single bar in the Harbour's bottom dock with the now line; the recorded past lies left of it, the projected future right of it. Rejected: separate screens for replay and planning, because the plan's worth is seeing it continue what just happened.
3. **Replay from existing logs**: the past is rebuilt from what the hub already keeps: the radio files, the queue's history (the rows the handler passes to `releases()` in `orchestrator/kvb_orchestrator/harbour_release.py`), the register's task changes and claims, the kept CI runs, and the resource samples behind `/api/resources`. `Timeline.timeline()` in `orchestrator/kvb_orchestrator/timeline.py` already merges tasks, claims and radio over a span. Replay adds no new log.
4. **The world at a time**: a new server module `orchestrator/kvb_orchestrator/galaxy_replay.py` answers `/api/galaxy?at=<time>` in the shape of the live answer (394), folded from the logs up to that time. Orbit slots are the current ones: a body that did not exist yet at that time is absent, never elsewhere.
5. **How far back**: the bar's left end is the earliest time the longest log reaches. A span one source no longer covers shows that source's row hatched on the bar and its objects marked "no record", because the hub's files are bounded (061).
6. **Driving time**: dragging the handle, the wheel over the bar, the keys comma and period for one step back and forward, Space for play and pause, the speeds 1, 10, 60 and 600 times, and End for back to now. All are entries of the Harbour scope, remappable (344).
7. **Replay is read-only and looks it**: while the handle is left of now the scene carries a paper tint and a banner with the replayed time, every lever is disabled with the reason "replay", and no card can be created. The attention chip (404) stays live, and a live card that arrives is announced as usual, so a signature is never missed while looking at the past.
8. **What-if plans in a copy**: dragging the handle right of now, or the dock's "plan" switch, opens a copy of the live world, tinted blueprint blue. In it the operator performs the gestures of 399 and 401 (assign a task, reorder the queue, start a deploy, start an agent); each gesture adds a planned step instead of a card. The live world is not touched: no route but the plan's own store is called.
9. **Projection**: a new server module `galaxy_plan.py` takes the live state plus the planned steps and returns the projected future: per job its estimated start and end, the RAM curve with its band and peak, tokens and credits spent, runner minutes, each with the spread of 404 decision 6. It uses the estimator of 404 and the queue's own ordering and admission rules by calling them; it does not carry a second copy of those rules.
10. **Conflicts**: the projection lists conflicts as marks on the bar and at the objects: two planned steps on the same branch or worktree; a deploy to a station while another deploy to it is running or planned; an agent planned beyond its work-in-progress limit (329); a RAM peak above the band's upper edge; Higgsfield credits below the budget's reserve.
11. **Apply**: "Apply" turns the plan into Match cards, one per planned step in the plan's order, each the ordinary card of its action and each signed on its own (399). A rejected card leaves its step in the plan; an accepted one removes it. Nothing is applied by the plan itself.
12. **A plan survives**: the draft plan is kept in the hub's view store per operator, so a reload or another browser shows it. There is one draft plan at a time; "discard" empties it.
13. **Assets before code**: implemented only after the assets of 407 exist and Higgsfield is connected (394 decision 8).

## Proposed, not confirmed yet

- **14. The bay first** (1 January 2027): the replay that exists is the bay's
    (317). It now steps a minute back and on by button and by comma and
    period, End goes back to live, and no entry or drag steers while the past
    is shown. The keys work while the picture has the focus, because the comma
    opens the settings everywhere else. The galaxy's own time stays open.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, live galaxy of 394 to 398 built?"}
        P2 -- "✏️ corrections or ⏳ not yet" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏪ A · Replay"]
        A1["🗃️ galaxy_replay.py folds radio, queue, tasks, CI, RAM"] --> A2["🎚️ Timeline bar: drag, step, play, speeds"]
        A2 --> A3["🔒 Read-only tint, levers off, attention live"]
        A3 --> A4{"🧪 Unit, integration and e2e green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator replays last night: does it match his memory and the logs?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🔮 B · What-if"]
        B1["📋 Plan copy: gestures become planned steps"] --> B2["📈 galaxy_plan.py: starts, RAM curve, credits, conflicts"]
        B2 --> B3{"🧪 Unit and integration green, backtest printed?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator judges the backtest error and a planned day?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["✅ C · Apply"]
        C1["🃏 One ordinary Match card per step, in order"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator applies a real plan: feedback?"}
        CF -- "✏️ changes" --> B1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Replay

- [ ] `/api/galaxy?at=<time>` answers with the same top-level keys as the live answer (integration).
      Open: the galaxy has no time of its own yet; most of its facts keep no
      history, so a past galaxy would show today's. The same holds for the
      boxes up to the digest.
- [ ] For a time before a fixture job started the job is waiting, between start and end it is running, after its end it is absent from the running list (unit over three times on `tests/queue-replay-20261114.json`).
- [ ] A radio post of the fixture appears as a bubble at its sender for the replayed minute it was posted in and not a minute earlier (unit).
- [ ] A planet whose repository was created after the replayed time is absent at that time, and every other planet stands in its current slot (unit).
- [ ] A span not covered by the resource samples shows the RAM row hatched and the tank labelled "no record" (unit and e2e on the label).
- [ ] `at` in the future or not a number answers 400 (integration).
- [ ] The replay route changes no state file (integration, directory digest over 20 calls).

### Driving time

- [ ] Dragging the handle to a time sets `data-time` on the screen element to that time and requests the galaxy for it (e2e).
      Open: the handle is the bay's and asks the hub for nothing; the
      galaxy's comes with `at`.
- [x] Comma and period move the time by one step back and forward; End returns to now and removes the tint (e2e).
      Evidence: `tests/e2e/test_harbour_replay_e2e.py`, by mouse and by
      keyboard at 390 and 1920 px, for the bay; a step is one minute.
- [x] At speed 60 one second of wall clock advances the replayed time by one minute, within one frame (unit with a fake clock).
      Evidence: `tests/test_hub_harbour_engine.py`
      `test_a_second_at_sixty_times_replays_a_minute_and_the_replay_is_live_once_it_reaches_now`,
      for the bay.
- [x] Play stops at the now line and the world is live again (unit).
      Evidence: the same test.

### Read-only

- [x] While the handle is left of now, every action entry of 399 decision 2 is disabled and names "replay" (e2e over the list).
      Evidence: the same test over every entry of a pier's menu, for the
      bay: each is greyed, names the replay and changes nothing. The other
      entries of that list belong to the galaxy, which has no replay yet.
- [ ] While replaying, a card arriving live raises the attention chip's number (e2e with a pushed fixture card).
      Open: the attention chip is 404, not built; the badge of Match stays
      live meanwhile.
- [x] The banner shows the replayed time in the hub's time format (e2e).
      Evidence: the same test reads the clock beside the handle.

### What-if

- [ ] In plan mode the gesture "pause the queue" adds one planned step and shows no card (e2e).
      Open: there is no plan mode: it needs the estimates of 404 and the
      card overlay of 399. The same holds for every box of What-if and
      Apply.
- [ ] Between entering plan mode and "Apply", the hub's request log shows only read routes, the projection route and the plan's view-store route (e2e over the log).
- [ ] A plan of two jobs of a kind with a known duration projects the second job's start at or after the first one's projected end when the queue runs them in turn (unit).
- [ ] The projection's queue order for a set of planned jobs equals the order the queue's own ordering returns for the same set (integration against the queue module).
- [ ] Each of the five conflicts of decision 10 is reported for its fixture and for no other (unit over five fixtures).
- [ ] A step whose estimate is unknown projects no bar for it and lists it under "not estimated" (unit).
- [ ] The backtest command replays a recorded day from its first state, projects it and prints the mean error of start times and of the RAM peak against what was recorded (integration: the command exits 0 and prints both figures).
- [ ] The draft plan stored in one browser profile is shown in a second profile of the same operator (integration).

### Apply

- [ ] "Apply" on a plan of three steps shows three Match cards in the plan's order, each of its action's ordinary kind (e2e).
- [ ] Accepting the first and rejecting the second leaves a plan of two steps: the rejected one and the third still waiting (e2e).
- [ ] No step takes effect without its own signature: after "Apply" and before any answer the queue, the register and the agent list are unchanged (integration).
- [ ] "Discard" empties the plan and removes every projected bar (e2e).

### Tests

- Unit:
  - [ ] Folding logs to a time, bubbles by minute, absent bodies, speeds, projection order, conflicts, unknown estimates.
- Integration:
  - [ ] Replay against the recorded queue fixture and recorded radio and sample files; projection against the queue module; the backtest; plan store across sessions.
- E2E:
  - [ ] In CI: drag, step, play, End, disabled levers, a live card during replay, plan mode without cards, Apply with accept and reject, Discard.
