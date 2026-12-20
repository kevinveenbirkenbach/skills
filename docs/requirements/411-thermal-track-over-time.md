# 411 - Thermal track over time

## User Story

As the operator, I want every temperature metric, the upper and lower thresholds in force, the queue's thermal step and the fan's stage recorded over time and counted per range, so that I can measure how each threshold behaved before I tune it.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **Tracking only here** (operator 2026-12-19): the skills repo keeps the history; msi-thermal only reports its current state (its requirement 001).
2. **Every metric in every row**: the host sampler (`orchestrator/client/resources.py sample`, user unit `kvb-orchestrator-resources`, one row a minute) adds to each `samples.jsonl` row `temp_min_c`, `temp_median_c` and `temp_max_c` beside `temp_c` (the package), the queue's `thermal_step` and the upper and lower maps in force (`thermal_limits`), so a changed threshold shows at the minute it changed.
3. **Counted, not sampled**: the queue keeps cumulative counters in its store, per step its starts and seconds and per metric the starts it caused; each row copies them, and a range reads their difference, the way `throttle_pct` reads its kernel counter today. Rejected: counting step changes between rows, because a one-minute row misses the short early starts this track exists to find.
4. **The fan beside the queue**: when the fan guard's state file exists (the unit's `--fan-state`, `/run/msi-thermal/state.json` on this host), each row also carries its `stage` and `limits`; without the file the row has neither. Fan stages are counted from the rows, since msi-thermal keeps no counters; its hold time keeps its stages from flapping.
5. **Shown and measured over a range**: the Resources view (requirement 007) draws the four temperatures as series, both steps' upper and lower values as step lines through the range (read-only; they are set in the Machine panel), and the queue step and the fan stage as bands; below the chart, a table gives each step and fan stage its starts and time share over the range, and each metric the starts it caused.
6. **Retention as today**: the new fields follow `retain()` like every other sample field; no second file.
7. **Out of scope**: thresholds that tune themselves from the track; the track is the evidence a later requirement would need.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement 411"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📈 A · Recording"]
        A1["🧾 Sample rows carry every metric and the limits in force"] --> A2["🔢 Queue counts starts and seconds per step and metric"]
        A2 --> A3["🌀 Fan stage and limits from its state file"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📊 B · Measuring"]
        B1["📉 Resources view: series, limit lines, step and stage bands"] --> B2["🧮 Range table: starts and time share per step, stage, metric"]
        B2 --> B3{"🧪 e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Rows

- [ ] `resources.py sample` over a fixture `/sys` with six core inputs writes a row with `temp_c`, `temp_min_c`, `temp_median_c`, `temp_max_c`, `thermal_step` and `thermal_limits` (integration).
- [ ] After a threshold change through `queue.py config set`, the next row carries the new `thermal_limits` (integration).
- [x] A fixture fan state file adds `fan_stage` and `fan_limits` to the row; without it the row has neither and the sampler logs nothing (unit).

### Counters

- [x] A step that starts and ends between two rows raises its start count, its seconds and the count of the metric that started it (unit over the queue's poll with a fake clock).
- [x] The counters survive a queue restart, since they live in the store (unit).
- [ ] A range's starts per step equal the counter difference between its first and last row, and a counter reset restarts the difference instead of going negative (unit).

### View

- [ ] The Resources view draws the four temperature series, the step lines of both steps' upper and lower values, and the step and stage bands for a stub feed (e2e).
- [ ] For a stub feed with two hold starts by `median` and one by `max`, the range table shows 3 hold starts, 2 by median, 1 by max and the hold's time share (e2e).

### Tests

- **Unit**: the counters, the fan state reading, the range differences.
- **Integration**: `resources.py sample` over a fixture `/sys` and a stub queue store.
- **E2E**: Chromium on the Resources view with a stub `samples.jsonl` feed.
