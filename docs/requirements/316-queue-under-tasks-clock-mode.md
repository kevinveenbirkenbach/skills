# 316 - Queue Under Tasks, Clock Mode

## User Story

As the operator, I want the queue as its own view under Tasks with a Clock
mode beside today's row, so that I find the queue where the work is, and I
see at one glance how many jobs wait, which one runs and how they move.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Tasks › Queue**: the queue leaves Controls › Queue (`#rules/queue`,
   `nav.js:19`, `page-rules.js:303`) and becomes its own sub-item of Tasks
   (`nav.js:8` `TASK_VIEWS`), `#tasks/queue`.
2. **Three modes**: Row, Clock, Harbour (317: opens the Harbour busy
   picture on its crane queue).
3. **Row**: today's row (`page-queue.js:1059` `queue-now-row`); Slow (6 s)
   and Normal (3 s) of today's carousel (`queuetab.js:33-35`) become Row's
   speed setting.
4. **Clock**: N cards share 360 degrees by slot. A new card fades in and
   moves from 12 o'clock to its slot; a done card rotates past 12 and fades
   out; all cards glide to their new angles when N changes. The centre
   shows the running job, the load and the counts. Above 24 cards the
   cards become dots with a hover card.
5. **Clockwise from 12** (proposal, operator may revise): slot 0 (next to
   run) sits just past 12 o'clock and the slots follow clockwise.
6. **Off stays** (proposal, operator may revise): today's carousel "Off"
   is kept as a third Row speed.
7. **Old link redirects** (proposal, operator may revise): `#rules/queue`
   lands on `#tasks/queue`, like `nav.js:5` `MOVED`.
8. **Flow time in the centre** (amendment 2026-12-09, card
   4724ebc93b26e530; requirement 333): the centre shows today's p50 flow
   time of the queue jobs large, wait | work below it, then the counts. A
   thin ring around the centre draws the running job's elapsed time as an
   arc, full at the p85 of its kind, amber beyond p85 and red beyond p95;
   it moves with the clock's animation. Rejected: switch by click, hover
   only.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧭 A · Tasks › Queue"]
        A1["🚚 Queue leaf under Tasks, redirect old hash"] --> A2["🔀 Mode switch Row, Clock, Harbour"]
        A2 --> A3["🐢 Row speed setting"]
        A3 --> A4{"🧪 Nav tests + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🕰️ B · Clock mode"]
        B1["📐 Angles by slot"] --> B2["✨ Enter from 12, leave past 12, glide on N"]
        B2 --> B3["🎯 Centre: running job, load, counts"]
        B3 --> B4["⚫ Dots with hover card above 24"]
        B4 --> B5{"🧪 Geometry unit + motion E2E green?"}
        B5 -- "🔴 no: fix" --> B1
        B5 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots and a screen recording?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Tasks › Queue

- [x] `nav.js` `TASK_VIEWS` holds `queue`; `#tasks/queue` shows the queue;
      `CONTROL_VIEWS` no longer holds it.
- [x] `#rules/queue` lands on `#tasks/queue`.
- [x] The mode switch offers Row, Clock and Harbour as icons with
      tooltips; the choice survives a reload.
- [x] Row behaves as today; its speed setting offers Slow (6000 ms) and
      Normal (3000 ms) (`queuetab.js:35`).

### Clock

- [x] With N cards each card's angle is `slot × 360 / N` (unit test for
      N = 1, 5, 24).
- [x] A new job's card starts at 12 o'clock with opacity 0 and ends at its
      slot with opacity 1 (E2E samples the start and end frame).
- [x] A done job's card passes 12 o'clock and ends with opacity 0, then
      leaves the DOM.
- [x] When N changes from 5 to 6, every remaining card moves to its new
      angle with a transition, none jumps (computed `transition` on the
      cards).
- [x] The centre shows the running job's title, the load in % and the
      counts of waiting, held and running jobs.
- [x] While no job shows, the centre says what the row view says: the queue
      gave no answer, a filter hides the jobs, or nothing waits. Without a
      listed job it shows no load and no counts
      (`tests/e2e/test_queue_says_e2e.py`).
- [x] When the queue gives the hub no list, the last one stays with the jobs
      that still live, says of when it is, and the hub asks again after 15
      seconds (`tests/test_hub_queue_overlay.py`,
      `tests/e2e/test_queue_says_e2e.py`).
- [x] The centre shows today's p50 flow time of the queue jobs from the
      flow records of requirement 333, with wait | work below it
      (`state.flow_today`, `FlowTime.centre()`, `tests/test_flowtime.py`).
- [x] The ring's arc grows with the running job's elapsed time, is full at
      the p85 of its kind, turns amber beyond p85 and red beyond p95
      (`queue.py run_spread()`, `QueueClock.arc()`,
      `tests/test_hub_queue_arc.py`).
- [x] With 25 cards every card renders as a dot; hovering a dot opens its
      card; with 24 they stay cards.
- [x] With `prefers-reduced-motion: reduce` cards take their slots
      without motion.

### Tests

- Unit: angle per slot for several N, dot threshold 24/25, the enter and
  leave paths, mode persistence; negative controls (angle off by one slot
  fails, threshold 23 fails).
- Integration: the Clock view renders from the same queue state as Row
  (`QueueTab.cards`); a job turning done in the state leaves the clock.
- E2E: `tests/e2e/test_queue_clock_e2e.py` (`make e2e`):
  `#tasks/queue` opens, `#rules/queue` redirects, Clock shows N cards at
  their angles, a new fixture job enters from 12, a done one leaves past
  12, 25 fixture jobs become dots with a hover card, reduced motion jumps;
  306 design check green at 900 and 1440 px.
