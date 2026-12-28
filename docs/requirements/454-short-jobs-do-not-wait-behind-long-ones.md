# 454 - Short Jobs Do Not Wait Behind Long Ones

## User Story

On 2026-12-23 a job of 18 seconds waited 30 minutes in the queue, and 326 of
2719 jobs waited more than ten minutes. An agent that waits does nothing else,
or it starts another job and the queue grows.

As the operator, I want a job that takes less than a minute to run at once, and
an agent to know how long it will wait, so that agents work instead of waiting.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **What stops the agents is prevented by mechanisms**, not by rules in a text.
2. **A tenth of the processor stays free**
   ([448](448-a-tenth-of-the-processor-stays-free.md)). No lane changes that.

## Decisions of the agent (not confirmed)

1. **Small is what was measured, never what is claimed**: at least three runs of
   the same kind and command, the slowest below 60 seconds, one core and 1 GB.
   The values come from what the queue learned
   ([270](270-queue-learning-layers.md)).
2. **A small job passes the ones before it** while the processor is below the
   upper edge of the band ([256](256-light-runs-gated-by-the-band.md)) and the
   memory is not on stop. At most two at a time, so a stream of small jobs
   never starves a long one.
3. **A small job that runs over its minute** is not cut. It loses the lane until
   three new runs prove it.
4. **The expected wait is said before the job is queued**: the sum of the learned
   times ahead of it, with "unknown" where one of them was never measured.
5. **A job that waits for an event is parked** with its reason and lets the
   others pass. It comes back to its old place.
6. Rejected: the strategy "shortest first" of
   [334](334-queue-strategies.md) for all. A long job would wait forever on a
   busy day.

## Approach

```mermaid
flowchart TD
    A1["📥 Job arrives"] --> A2{"📏 Three runs below a minute?"}
    A2 -- "yes" --> A3{"🌡️ Band and memory free?"}
    A3 -- "yes" --> A4["🏃 Runs at once, at most two"]
    A3 -- "no" --> B1
    A2 -- "no" --> B1["⏳ Usual place, expected wait shown"]
    A4 --> C1{"⏱️ Below a minute again?"}
    C1 -- "no" --> C2["🔁 Usual place until proven again"]
```

## Acceptance Criteria

- [x] A job with three runs of 20 seconds starts while a job of 30 minutes waits
      before it.
- [x] A third small job waits while two run.
- [x] A command that was never measured gets no lane, whatever its caller says.
- [x] No small job starts above the upper edge of the band or on memory stop.
- [x] `queue.py hold` prints the expected wait before it waits.
- [x] A parked job shows its reason in the hub and does not hold others up.
- [x] After a day the hub shows the share of jobs that waited more than ten
      minutes, before and after.

### Tests

- Unit: the size rule, the two places, the lost lane, the estimate with an
  unknown job; negative control: a claimed time alone gives no lane:
  `tests/kvb_org_queue/test_short_lane.py`, `test_waits.py`; no long job starves:
  `test_short_lane_day.py`.
- Integration: a queue with one long and three small jobs in a temporary folder:
  `test_short_lane.py::TestRealQueue`; the page: `tests/test_hub_queue_waits.py`.
- E2E: n/a: the queue page shows existing fields.
