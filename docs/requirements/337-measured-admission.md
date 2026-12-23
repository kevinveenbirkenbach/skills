# 337 - Measured Admission

## User Story

As the operator, I want the queue to admit jobs, reviews and agents by what they measurably use instead of by the cores they declare, so that capacity is released deterministically and no chair has to judge when the host is really full.

## Decisions (operator-confirmed 2026-12-12 and 2026-12-13; do not re-litigate)

1. **Measured admission** (card 702e8d2ad4397202, chair handover 14:23):
   the queue books each job at its learned usage, not at its declared
   cores. Rejected: static levers only (overbook 150, two review runs,
   the next mismatch needs the chair again); kernel CPU sharing by
   `CPUWeight` (gates get slower under load, wall-clock unpredictable).
2. **Root cause it fixes**: `cores.committed()` counts every core an
   active entry holds as 100 % busy whatever its job uses
   (`skills/kvb-org-queue/scripts/cores.py`), so 38 % real CPU read as
   111 % committed on 12-12.
3. **Review kind gate** (operator pick ab28f4d6ca521c42 on Main 2.0's
   decision a54eeb19, 2026-12-13): a review run books its learned need and
   is admitted only while `MemAvailable` minus that booking stays at or
   above a floor of 20 % of host RAM; at most 2 review runs at once; a
   running lens is stopped when `MemAvailable` falls under 20 %. It
   replaces the chair's radio rule (pick d6b16761: `MemAvailable` >= 50 %,
   fewer than 2 open, FIFO).
4. **Review learning** (pick eae97b9067ad8270 on decision
   7649d32a98aabfd7): the review kind learns RAM only from its own process
   tree's peak, never from the host-wide rise; its runs pool over every
   sidetree of the same origin repository instead of the sidetree's name;
   `review.py` names a size bucket by changed files (S <= 20, M <= 150,
   L > 150) as the subkind, so the layers of requirement 270 learn each
   bucket, and the first run of a bucket books the next wider layer, never
   `MIN_SHARE_PERCENT`. Deploy and Docker jobs keep today's learning: their
   RAM sits in dockerd, not in the tree. Evidence (Skills queue history
   2026-12-13): a quality lens peaked at 22.2 GB on a 1 % (0.7 GB) booking,
   a security lens at 3.9 GB on 13.1 % (8.8 GB), and 10-second quality runs
   booked up to 20 % from the host-wide rise. Rejected: no buckets (small
   runs book the big runs' RAM), a per-file slope (a regression, and the
   cold start stays), a fixed table (it ages and is a second source).

## Defaults (agent, 2026-12-12; the operator may change them before the build)

1. **Booking**: a held core counts at the larger of its measured busy
   percent and the job's learned share per core (the p95 `cpu_share` of
   its signature that `history.learn` already keeps); with fewer than
   `MIN_RUNS` rows it counts whole, as today.
2. **Live guard**: admission also needs a calm host: PSI CPU and memory,
   `MemAvailable` and swap-out within their configured limits; the
   existing RAM projection stays.
3. **Settle window**: one admission per window (default 60 s), then
   re-measure, so a burst of starts cannot overshoot on stale samples.
4. **Review slots as a queue kind**: kind `review` with its own slot
   count (2, decision 3) replaces the radio convention; script lenses started
   inside a granted review pass through without a second hold, so the
   deadlock of 12-05 (`review.py` inside `queue.py hold`) cannot recur;
   the pass-through applies to holds of kind `review` only (pick bf322ec6).
   The queue defaults `slot_need_gb.review` itself, and an unlearned review
   kind books its `--seed-gb` instead of `budget_percent.ram` (pick
   42cfb6c9). The size buckets are the subkinds `review/s`, `review/m` and
   `review/l`, as subkind names are lower case (pick bf322ec6).
5. **Thermal steps** (operator pick de01c55d, 2026-12-18):
   `load_limits.temp_cap_c` is the hard bound, default 90 C, and nothing
   new is admitted at or above it (a Start now override still starts); from
   10 C under the cap (80 C by default) only light kinds are admitted;
   below that full admission. The step is kept in the store between polls,
   with 5 C hysteresis downward: the hard bound lifts above cap-5 C, the
   light step above cap-15 C. Since operator pick a3f4f02a (2026-12-18)
   the span is `load_limits.light_span_c` (whole C, 0 to 30, default 10;
   0 drops the light step); the operator's value 5 puts the light step at
   85 C under the 90 C cap.
6. **Overbook**: `cpu_overbook_percent` stays as a ceiling on the
   learned booking, not on declared cores.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📏 A · Booking by measurement"]
        A1["🧮 committed() books learned share per held core"] --> A2["🩺 Live guard: PSI, MemAvailable, swap-out"]
        A2 --> A3["⏱️ Settle window between admissions"]
        A3 --> A4{"🧪 Unit + negative controls green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🧾 B · Review kind and thermal steps"]
        B1["🔍 Kind review, 2 slots, nested lenses pass through"] --> B2["🌡️ Thermal steps 80/85/90 C with hysteresis"]
        B2 --> B3{"🧪 Tests green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on a replayed 12-12 day?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Booking

- [x] With one active job holding 8 cores whose signature learned a 20 % share per core and measured busy 15 %, `cores.committed()` returns the learned value, not 100 % per held core (unit).
- [x] A signature with fewer than `MIN_RUNS` rows books its held cores at the measurement alone, as today (operator pick 59ec5ed3; unit).
- [ ] Replaying the 12-12 14:2x sample (loadavg 7.6 of 20, the active entries of that time) admits the job the band refused then (unit with the recorded sample). Open: the recorded sample is not in the repository.

### Guards

- [x] A PSI, `MemAvailable` or swap-out value over its limit holds the next job with that reason in `queue.py status` (unit per guard).
- [x] Two entries ready in the same settle window are admitted one after the other, the second only after a fresh sample (unit with a fake clock).
- [x] With the cap at 90 C, package temperature 84 C admits a light kind and holds any other; 91 C holds both; falling to 86 C keeps the hold until 85 C (unit, `tests/test_queue_thermal.py`).

### Review kind

- [x] `queue.py hold --kind review` grants at most two at a time; a third waits with reason `review slots 2/2` (unit).
- [x] A lens hold started inside a granted review passes through at once and never waits behind its parent (unit; negative control: without the pass-through the test deadlocks within its timeout).
- [x] A review run whose booking would leave `MemAvailable` under 20 % of host RAM waits with reason `review RAM floor 20 %: books <n> % of <m> % available` (unit with a fake sample).
- [x] A running review lens is stopped when `MemAvailable` falls under 20 %, and its history row carries `capped` and its peak (unit).
- [x] A review row without a tree measurement leaves the review kind's learned RAM unchanged (unit; negative control: today's `used()` takes the host-wide rise).
- [x] A review run in a new sidetree of a repository books that repository's pooled layer, not `MIN_SHARE_PERCENT` (unit).
- [x] `review.py` passes the size bucket of its changed files; after three L runs an L run books their weighted share times the margin, and an S run without history books the next wider layer; an unlearned review kind books its `--seed-gb`, and the queue defaults `slot_need_gb.review` (unit; subkinds `review/s`, `review/m`, `review/l`).
- [x] A deploy or Docker job without a tree measurement still learns from the host-wide rise (unit; negative control for the review-only rule).

### Tests

- Unit: every criterion above, each with a negative control that fails on the current `cores.committed()`.
- Integration: a queue with three fake jobs of learned shares runs through admission, settle window and thermal step on a fake clock and sample source.
- E2E: n/a: admission has no browser surface; the hub's existing queue view shows the new reasons through the unchanged status text.
