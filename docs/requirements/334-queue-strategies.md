# 334 - Queue Strategies at One Control Point

## User Story

As the operator, I want to pick a queue strategy and tune every queue value
in one place, so that I steer how jobs are ordered and admitted without
hunting through tabs or editing code.

## Decisions (operator-confirmed 2026-12-10; do not re-litigate)

1. **Strategy = preset plus order rule** (card 0490791c): a strategy is a
   named package of every queue value plus one order rule. Order rules:
   FIFO (default), LIFO, shortest first (learned minutes), fair per agent
   (round robin over agents), WSJF (estimates of `kvb-org-wsjf`), smallest
   RAM first; see decisions 11 to 13. Changing
   any single value turns the active strategy into "Custom (from <name>)".
   Rejected: presets without an order rule (no real behaviour change),
   goal-based self-tuning (hard to predict and test), separate pickers per
   part (more controls).
2. **Shipped strategies** (card e7a3a7b2): Balanced (today's values,
   FIFO), Throughput (shortest first, backfill on, high band, CPU
   overbooking 120 %), Fair (fair per agent), Hotfix (strict rank), Cool
   (low band, temperature cap 80 °C, held jobs niced, CPU overbooking
   100 %). Rejected for
   now: Serial and Night presets (a Custom strategy covers both).
3. **One control point: Controls › Queue** (card d12297dc): the strategy
   picker on top, below it every queue value grouped (order, admission
   with band and temperature cap, jam handling with drain and backfill,
   times and logs, priority rules and profiles of 285 decision 9), each
   with its source (strategy or own) and bounds, one passkey save. The
   band sliders, the temperature cap and "Jobs nachrangig" move here from
   Controls › Machine (313 decision 1 amended); Controls › Machine keeps
   the energy preference; Resources › Machine shows readings and links
   here. Rejected: a Rules › Queue section (two queue places), one merged
   machine and queue leaf (largest page).
4. **Policy values become config keys** (card 3bfaec57): drain after,
   idle, ramp, admit, temperature window, log cap and age, override
   hours, temperature cap, slot limits and priority rules are bounded keys
   of the one queue config, set by `queue.py config set`; poll, claim,
   debounce, pump and display sizes stay constants. Running queues read the
   config each pass, so no restart.
5. **Stall fix recorded** (card 8b1b1b8a, built 2026-12-10): backfill past
   a drained head lends no band room the head lacks, CPU included; a drain
   head short only of CPU starts niced once no heavy queue job runs; RAM
   still binds. The strategies keep this rule.
6. **Visual control panel last**: strategy cards and gauges come after the
   picker and the values work; the operator ranked them lowest.
7. **Builders**: the queue lane (a253cea6ee6884629) builds queue.py and the
   config keys, the tasks/queue panel lane C3 (a2d154d35532a9fc3) the
   Controls › Queue page, serially after the hub line's push. Decisions 8
   to 11 ship first as a hotfix of the live queue; the page then shows
   their keys.
8. **Autopilot per resource** (card b34e2f70): memory pressure (PSI) and
   swap-out lower only the RAM target; the CPU target falls only while CPU
   load passes its upper limit and rises while the 10-minute CPU average
   lies below the upper limit (`aimd.stepped()`). Rejected: only splitting
   the signals (CPU stays low for long), no CPU autopilot, unchanged.
9. **CPU margin at most ×1.2** (card d79bb07f): a learned margin books RAM
   up to ×2 as before, CPU at most ×1.2 (`history.booked_margin()`): a
   CPU share booked too small only slows jobs. Rejected: no CPU margin,
   unchanged.
10. **CPU overbooking** (card 6063ab7f): `load_limits.cpu_overbook_percent`,
    whole percent 100 to 150, default 110, scales the CPU low, high and
    target of the band at admission (`overbooked()`); RAM keeps its
    limits. Each strategy of decision 2 sets its own value. Rejected: a
    fixed 110 % without a control, no overbooking.
11. **Order without aging** (operator 2026-12-10 ~23:5x): the time a job
    waited never moves it; hotfix, priority profile (285), register rank
    and agent order come first, then the order rule `strategy.order`:
    `fifo` (default), `lifo`, `shortest` (fewest learned minutes, unknown
    last), `fair` (round robin per agent), set by `queue.py config set
    strategy.order <rule>`. The head of that order is drained for at once
    while it is blocked and could start on an idle queue, not after an
    hour; a job behind the head waits for the head and is never drained
    for; backfill past the head stays bounded by 267 and the stall fix of
    decision 5. Rejected: aging (2 h ahead of
    ranked jobs, one rank per hour waited), the 1 h drain trigger.
12. **WSJF and smallest RAM as order rules** (card 6c679f49): `wsjf`
    lines up the highest WSJF score of the job's register task first
    (`rasci.wsjf()`), `smallest_ram` the smallest booked RAM footprint
    first; a job without a value goes last, then arrival. Rejected: only
    the four rules of decision 11.
13. **Agent order before the order rule** (card 9cae323a): hotfix >
    priority profile > register rank > agent order > order rule, as
    before; `fair` round-robins only among agents of equal place.
    Rejected: the order rule ahead of the agent order.
14. **Controls are paged by section group** (decision 26110afb, operator
    pick "Page the sections" 2026-12-11): Tasks › Queue › Controls shows
    one section group per page behind the leaf pager (293) with one named
    dot per page, no inner scroll: Admission first (band sliders,
    temperature cap, "Jobs nachrangig", load band), Pause and swap, then
    Strategy with the order, Profiles (285, rings by 305) with the
    priority rules, the Priority ladder with Why? (335), Kinds and
    overrides, Agent feedback, Advanced. A page builds only while it
    shows; opening a kind from a queue card lands on the Kinds page.
    Rejected: sub-tabs, collapsed sections, an inner scroll.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · queue.py"]
        A1["🔑 Policy constants to bounded config keys"] --> A2["📦 strategies + order rules"]
        A2 --> A3{"🧪 Unit tests + negative controls green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Controls › Queue"]
        B1["🧭 Strategy picker + grouped values"] --> B2["🚚 Band, cap, nachrangig from Machine"]
        B2 --> B3{"🧪 Node probes + E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🎨 C · Visual panel"]
        C1["🖼️ Strategy cards and gauges"] --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Queue

- [x] `queue.py config set strategy <name>` accepts the five strategies and
      refuses an unknown name; `queue.py list` names the active strategy.
- [x] Each order rule orders a fixed set of waiting jobs as specified:
      FIFO by arrival, LIFO newest first, shortest first by learned
      minutes, fair per agent round robin, WSJF by score, smallest RAM
      first (`test_the_order_rule_lines_up_jobs_of_equal_priority`); the
      agent order still comes first
      (`test_the_agent_order_still_comes_before_the_order_rule`).
- [x] A job waiting 30 hours never passes a higher rank
      (`test_the_time_waited_never_moves_a_job_ahead_of_a_higher_rank`);
      the blocked head is drained at once and a job waiting behind an
      exclusive head never is
      (`test_a_blocked_first_job_is_drained_for_at_once_without_waiting_an_hour`).
- [x] Memory pressure lowers only the RAM target; CPU margin stays at most
      ×1.2; `cpu_overbook_percent` 110 scales every CPU limit and leaves RAM
      (`test_queue_aimd.py`, `test_cpu_overbooking_scales_every_cpu_limit_and_leaves_ram`,
      `test_queue_strategies.py::TestCpuMargin`).
- [ ] The live queue runs decisions 8 to 11 as a hotfix before the hub line
      lands: `queue.py config set strategy.order lifo` is accepted there.
- [x] Setting any single value after a strategy reports "Custom (from
      <name>)"; picking a strategy again resets every value to its preset.
- [x] Every policy value of decision 4 is a config key with bounds; a value
      out of bounds is refused with the bound named (`policy.*` of
      `strategy.py`; no "temperature window" constant exists, see the
      speed-run decision log).
- [x] A changed value takes effect on the next pass of a running queue.

### Hub

- [x] Controls › Queue shows the strategy picker and every value grouped,
      each with its source and bounds; one passkey assertion signs a batch
      (Tasks › Queue › Controls, where `#rules/queue` leads since 316).
- [x] Controls › Machine holds no band slider, temperature cap or
      "Jobs nachrangig"; Resources › Machine links to Controls › Queue
      (`machineControls("queue")` in Tasks › Queue › Controls, the energy
      preference alone stays in Controls › Machine; a second Resources link
      leads there).
- [ ] Decision 14 (26110afb): Tasks › Queue › Controls pages one section
      group per page with a named dot per page and no inner scroll,
      Admission first, at 1920, 1366, 900 and 390 px; a thumb drag on the
      Admission page lands on screen at 1366×900 (test_machine_panel_e2e,
      test_queue_tab_subtabs_e2e).

### Tests

- Unit: order rules over a fixed job set; config bounds and refusals;
  Custom marking; negative control: with Balanced the grant order equals
  today's for every existing evaluate() test.
- Integration: a fake queue switched from Balanced to Fair grants the next
  job of the waiting agent.
- E2E: Chromium picks Throughput in Controls › Queue, signs once, and the
  queue tab names the strategy.
